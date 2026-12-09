#include <Arduino.h>

#if !defined(ARDUINO_NANO_ESP32) || !ARDUINO_USB_CDC_ON_BOOT
#error "Select Arduino Nano ESP32 with USB CDC enabled for the RigBench pin map."
#endif

#include "RigPins.h"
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

void stopAll(unsigned long now) {
  Stirrer::stopMotor();
  Pumps::stopPumps(now);
}

void printStatus() {
  Serial.printf("RPM=%.1f target=%d | pumps=%s | pH input=%.0f mV\n",
                Stirrer::measuredRpm, Stirrer::targetRpm, Pumps::activeName(), probeMillivolts);
}

void printHelp() {
  Serial.println("RPM 600 | STOP-MOTOR | HALL | ACID | ALKALI | STOP-PUMPS | STOP");
  Serial.println("STATUS | STREAM-ON | STREAM-OFF | HELP");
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
}

void loop() {
  const unsigned long now = millis();
  const bool connected = Serial;
  if (connected) {
    if (!wasConnected) Serial.println("Rig bench ready. Send HELP or STATUS.");
    readSerial();
  } else {
    if (wasConnected) stopAll(now);
    commandLength = 0;
    discardLine = false;
    streaming = false;
    if (Serial.available() > 0) Serial.read();
  }
  wasConnected = connected;

  const unsigned long controlNow = millis();
  Pumps::updatePumps(controlNow);
  Stirrer::update();
  if (controlNow - lastPhSample >= phSampleMs) {
    lastPhSample = controlNow;
    const float millivolts = analogReadMilliVolts(RigPins::phProbe);
    probeMillivolts = isfinite(probeMillivolts) ? (probeMillivolts * 7 + millivolts) / 8 : millivolts;
  }
  if (streaming && controlNow - lastStatus >= statusPeriodMs) {
    lastStatus = controlNow;
    printStatus();
  }
}
