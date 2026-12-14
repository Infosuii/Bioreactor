#include <Arduino.h>
#include <Preferences.h>
#include <stdio.h>
#include <string.h>

#if !defined(ARDUINO_NANO_ESP32) || !ARDUINO_USB_CDC_ON_BOOT || ARDUINO_USB_MODE
#error "Select Arduino Nano ESP32 with the default Normal (TinyUSB) USB mode."
#endif

#include "RigPins.h"
#include "PhCalibration.h"
#include "Pumps.h"
#include "Stirrer.h"

constexpr unsigned long phSampleMs = 25;
constexpr unsigned long statusPeriodMs = 1000;
constexpr size_t maxCommandLength = 48;

unsigned long lastPhSample = 0;
unsigned long lastStatus = 0;
float probeMillivolts = NAN;
bool streaming = false;
bool wasConnected = false;
char commandLine[maxCommandLength + 1];
size_t commandLength = 0;
bool discardLine = false;

Preferences phStore;
bool phStoreReady = false;
bool hasPhFit = false;
RigPH::Fit phFit = {};
RigPH::Points savedPh = {}, pendingPh = {};
uint8_t capturedPh = 0;
constexpr size_t phWindowSize = 40;
float phWindow[phWindowSize] = {};
size_t phWindowNext = 0, phWindowCount = 0;

bool stableProbe() {
  if (phWindowCount < phWindowSize || !isfinite(probeMillivolts)) return false;
  float low = phWindow[0], high = low;
  for (float mv : phWindow) {
    if (!isfinite(mv)) return false;
    low = fminf(low, mv);
    high = fmaxf(high, mv);
  }
  return high - low <= 8.0f;
}

void savePh(const RigPH::Points &p) {
  if (Pumps::activePump != Pumps::Pump::Off || Stirrer::targetRpm != 0) {
    Serial.println("ERR stop pumps and stirrer before saving pH calibration");
    return;
  }
  RigPH::Fit candidate = {};
  if (!RigPH::fit(p, candidate)) {
    Serial.println("ERR pH 4/7/10 voltages must be in order with at least 5 mV between each");
    return;
  }
  if (!phStoreReady || phStore.putBytes("buffers-v1", &p, sizeof(p)) != sizeof(p)) {
    Serial.println("ERR pH calibration not saved; previous calibration unchanged");
    return;
  }
  phFit = candidate;
  savedPh = p;
  hasPhFit = true;
  capturedPh = 0;
  Serial.println("OK saved pH 4/7/10 calibration");
}

void reportPh() {
  if (hasPhFit)
    Serial.printf("PH-CAL saved: 4=%.2f mV | 7=%.2f mV | 10=%.2f mV\n",
                  savedPh.mv4, savedPh.mv7, savedPh.mv10);
  else Serial.println("PH-CAL: no stored Nano calibration");
  Serial.printf("PH-CAL pending: 4=%s 7=%s 10=%s\n", capturedPh & 1 ? "yes" : "no",
                capturedPh & 2 ? "yes" : "no", capturedPh & 4 ? "yes" : "no");
}

void capturePh(const String &cmd) {
  if (strcmp(Pumps::activeName(), "off") != 0 || Stirrer::targetRpm != 0) {
    Serial.println("ERR turn off pump and stirrer outputs before capturing pH references");
    return;
  }
  if (!stableProbe()) {
    Serial.println("ERR pH signal unstable; let the buffer reading settle");
    return;
  }
  if (cmd == "ph-cal 4") { pendingPh.mv4 = probeMillivolts; capturedPh |= 1; }
  else if (cmd == "ph-cal 7") { pendingPh.mv7 = probeMillivolts; capturedPh |= 2; }
  else if (cmd == "ph-cal 10") { pendingPh.mv10 = probeMillivolts; capturedPh |= 4; }
  else { Serial.println("ERR use PH-CAL 4, PH-CAL 7, or PH-CAL 10"); return; }
  Serial.printf("OK captured buffer %s at %.2f mV\n", cmd.c_str() + 7, probeMillivolts);
  if (capturedPh == 7) savePh(pendingPh);
}

void stopAll(unsigned long now) {
  Stirrer::stopMotor();
  Pumps::stopPumps(now);
}

void printStatus() {
  Serial.printf("RPM=%.1f target=%d | pumps=%s | pH input=%.0f mV\n",
                Stirrer::measuredRpm, Stirrer::targetRpm, Pumps::activeName(), probeMillivolts);
  float ph;
  if (!hasPhFit) Serial.println("pH=unavailable (no stored Nano calibration)");
  else if (!phFit.read(probeMillivolts, ph)) Serial.println("pH=unavailable (signal out of calibrated span)");
  else Serial.printf("pH=%.2f (estimate)\n", ph);
}

void printHelp() {
  Serial.println("RPM 600 | STOP-MOTOR | HALL | ACID | ALKALI | STOP-PUMPS | STOP");
  Serial.println("STATUS | STREAM-ON | STREAM-OFF | HELP");
  Serial.println("PH-CAL | PH-CAL 4 | PH-CAL 7 | PH-CAL 10 | PH-CAL RESET");
  Serial.println("PH-SET <mV at 4> <mV at 7> <mV at 10>");
}

void handleCommand(const char *line) {
  String cmd(line);
  cmd.trim();
  cmd.toLowerCase();
  if (cmd.isEmpty()) return;

  if (cmd == "stop") {
    stopAll(millis());
    Serial.println("OK all actuators off");
  } else if (cmd == "stop-motor") {
    Stirrer::stopMotor();
    Serial.println("OK stirrer off");
  } else if (cmd == "hall") {
    Stirrer::printFeedback();
  } else if (cmd == "stop-pumps") {
    Pumps::stopPumps(millis());
    Serial.println("OK both pump outputs off");
  } else if (cmd.startsWith("rpm ")) {
    const char *value = cmd.c_str() + 4;
    char *end = nullptr;
    const long rpm = strtol(value, &end, 10);
    if (end == value || *end != '\0' || rpm < 500 || rpm > 1000) {
      Serial.println("ERR use RPM 500..1000");
    } else if (!Stirrer::start(static_cast<int>(rpm))) {
      Serial.println("ERR stirrer PWM unavailable");
    } else {
      Serial.printf("OK stirrer target=%ld RPM\n", rpm);
    }
  } else if (cmd == "acid" || cmd == "alkali") {
    const Pumps::Pump pump = cmd == "acid" ? Pumps::Pump::Acid : Pumps::Pump::Alkali;
    if (Pumps::startPump(pump, millis())) Serial.printf("OK %s pump started\n", Pumps::activeName());
    else if (!Pumps::acidReady || !Pumps::alkaliReady) Serial.println("ERR pump PWM unavailable");
    else Serial.println("ERR pump busy; command discarded");
  } else if (cmd == "ph-cal") {
    reportPh();
  } else if (cmd == "ph-cal reset") {
    capturedPh = 0;
    Serial.println("OK pending pH captures cleared; saved calibration unchanged");
  } else if (cmd.startsWith("ph-cal ")) {
    capturePh(cmd);
  } else if (cmd.startsWith("ph-set ")) {
    RigPH::Points p = {};
    char extra;
    if (sscanf(cmd.c_str() + 7, "%f %f %f %c", &p.mv4, &p.mv7, &p.mv10, &extra) == 3)
      savePh(p);
    else Serial.println("ERR PH-SET expects exactly three Nano mV values in buffer order 4 7 10");
  } else if (cmd == "status") {
    printStatus();
  } else if (cmd == "stream-on" || cmd == "stream-off") {
    streaming = cmd == "stream-on";
    Serial.println("OK");
  } else if (cmd == "help") {
    printHelp();
  } else {
    Serial.println("ERR unknown command; send HELP");
  }
}

void readSerial() {
  // Read one byte per pass so a full receive buffer can't starve control.
  if (Serial.available() <= 0) return;
  const char ch = Serial.read();
  if (ch == '\n' || ch == '\r') {
    if (discardLine) Serial.println("ERR invalid command line");
    else if (commandLength > 0) {
      commandLine[commandLength] = '\0';
      handleCommand(commandLine);
    }
    commandLength = 0;
    discardLine = false;
  } else if (!discardLine) {
    if (commandLength >= maxCommandLength || (ch < ' ' && ch != '\t')) discardLine = true;
    else commandLine[commandLength++] = ch;
  }
}

void setup() {
  analogReadResolution(12);
  Pumps::begin();
  Stirrer::begin();
  analogSetPinAttenuation(RigPins::phProbe, ADC_11db);
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0);
  phStoreReady = phStore.begin("rig-ph-a0", false);
  if (phStoreReady && phStore.getBytesLength("buffers-v1") == sizeof(savedPh) &&
      phStore.getBytes("buffers-v1", &savedPh, sizeof(savedPh)) == sizeof(savedPh))
    hasPhFit = RigPH::fit(savedPh, phFit);
}

void loop() {
  const unsigned long now = millis();
  const bool connected = Serial;
  if (connected) {
    if (!wasConnected) {
      Serial.println("Rig bench ready. Send HELP or STATUS.");
      if (!Stirrer::pwmReady) Serial.println("ERR stirrer PWM unavailable");
      if (!Pumps::acidReady || !Pumps::alkaliReady) Serial.println("ERR pump PWM unavailable");
    }
    readSerial();
  } else {
    if (wasConnected) stopAll(now);
    commandLength = 0;
    discardLine = false;
    streaming = false;
    for (size_t i = 0; i <= maxCommandLength && Serial.available(); ++i) Serial.read();
  }
  wasConnected = connected;

  const unsigned long controlNow = millis();
  Pumps::updatePumps(controlNow);
  Stirrer::update();
  if (controlNow - lastPhSample >= phSampleMs) {
    lastPhSample = controlNow;
    const float millivolts = analogReadMilliVolts(RigPins::phProbe);
    probeMillivolts = isfinite(probeMillivolts) ? (probeMillivolts * 7 + millivolts) / 8 : millivolts;
    phWindow[phWindowNext] = probeMillivolts;
    phWindowNext = (phWindowNext + 1) % phWindowSize;
    if (phWindowCount < phWindowSize) ++phWindowCount;
  }
  if (streaming && controlNow - lastStatus >= statusPeriodMs) {
    lastStatus = controlNow;
    printStatus();
  }
}
