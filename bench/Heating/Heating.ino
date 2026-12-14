/*
  Bioreactor heating subsystem - Arduino Nano ESP32
  Based on UCL-CSEEE-Team6/bioreactor /heating (thermistor+heating, dec 3 code thermi)

  Bench wiring assumptions. Confirm them against the revised circuit before energising:
    A0  <- node T : 3V3 - R1(10k) - node T - NTC(10k) - GND, C1 100nF across the NTC
    D9  -> MCP6281 comparator (+IN, 1.65 V reference on -IN) -> R6 -> IRLB8748 gate
           D9 HIGH = heater ON, D9 LOW = heater OFF (pulled low by R5 at boot)
    Heater (3 ohm, 30 W) is on the +9 V bench supply. Bench PSU GND must be tied to Nano GND.

  Serial (USB-C, 9600 baud, line ending = Newline). Same commands as the repo:
    change-temperature        then send 25–35 C on the next line (or: change-temperature 30)
    temperature-check         -> prints the temperature in C
    start-heating             -> enable the thermostat after a valid sensor check
    stop-heating              -> switch the heater off and disable the thermostat
    STOP also disables heating. A detected USB monitor disconnect disables heating.
    Heating is off at startup. Reset a fault before sending start-heating again.
  Extra commands:
    status | raw | target-reached | reset-fault | stream-on | stream-off | help
  Calibration (saved in flash, survives power-off):
    calibrate <thermometer C>   thermistor and lab thermometer in the same water, heater off, reading
                                settled. The first point sets the offset. For the second point, the raw
                                and reference values must move at least 5 C in the same direction.
    calibration                 show saved points
    calibrate-clear             remove calibration
*/

#include <Arduino.h>
#include <math.h>
#include <Preferences.h>

#if !defined(ARDUINO_NANO_ESP32) || !ARDUINO_USB_CDC_ON_BOOT || ARDUINO_USB_MODE
#error "Select Arduino Nano ESP32 with the default Normal (TinyUSB) USB mode."
#endif


// ============================ PINS ==================================================
const int THERMISTOR_PIN = A0;
const int HEATER_PIN     = D9;

// ============================ THERMISTOR ============================================
// NTC is on the LOW side of the divider (to GND), R1 on the 3V3 side.
const float R_FIXED_OHMS = 9940.0;    // R1. Value used in the repo; put your multimeter reading here.
const float VREF_MV      = 3300.0;    // 3V3 rail
// Steinhart-Hart coefficients from the repo ("dec 3 code thermi" / heating sketch)
const float SH_C1 = 0.00180018234165587;
const float SH_C2 = 0.000125303859529376;
const float SH_C3 = 5.10399949700750e-07;
const int   ADC_SAMPLES = 32;
const float ADC_MIN_MV  = 80.0;       // below  -> thermistor shorted / wire to GND
const float ADC_MAX_MV  = 3100.0;     // above  -> thermistor open / wire off

// ============================ CONTROL ===============================================
float setpointC = 29.25;
const float HYSTERESIS_C   = 0.25;          // initial switching band for bench tuning
const float TARGET_TOLERANCE_C = 0.5;      // course hold tolerance
const float SETPOINT_MIN_C = 25.0;
const float SETPOINT_MAX_C = 35.0;
const float OVER_TEMP_C    = 42.0;          // software cutoff on raw or corrected temperature

const unsigned long NO_RISE_TIMEOUT_MS = 5UL * 60UL * 1000UL;  // heater on this long...
const float         NO_RISE_DELTA_C    = 0.5;                  // ...with less rise than this -> fault

const unsigned long CONTROL_PERIOD_MS = 250;
const unsigned long STREAM_PERIOD_MS  = 1000;

// ============================ STATE =================================================
enum Fault { FAULT_NONE, FAULT_SENSOR, FAULT_CALIBRATION, FAULT_OVERTEMP, FAULT_NO_RISE };
Fault checkSafety();
void latchFault(Fault nextFault);

Fault fault              = FAULT_NONE;
bool  heaterOn           = false;
bool  thermostatEnabled  = false;
bool  streaming          = true;
bool  awaitingSetpoint   = false;
bool  sensorValid        = false;
float temperatureC       = NAN;     // calibrated
float rawTemperatureC    = NAN;     // straight from the thermistor maths
unsigned long heaterOnSince = 0;
float tempAtHeaterOn        = 0;
unsigned long lastControl = 0, lastStream = 0;
String rxLine;
bool discardingLine = false;
const size_t MAX_SERIAL_LINE = 64;

const char CMD_CHANGE[] = "change-temperature";

// ---- calibration ----
const float CAL_MIN_SPAN_C = 5.0;
const char CALIBRATION_KEY[] = "cal-v1";
struct Calibration {
  uint32_t count;  // 0 = none, 1 = offset, 2 = offset and gain
  float raw[2];
  float reference[2];
};

bool isCalibrationValid(const Calibration &candidate);
bool saveCalibration(const Calibration &candidate);

Preferences prefs;
Calibration calibration{};
bool storageReady = false;
bool calibrationReady = false;

// ============================ HELPERS ===============================================
const char *faultName() {
  switch (fault) {
    case FAULT_SENSOR:      return "SENSOR";
    case FAULT_CALIBRATION: return "CALIBRATION";
    case FAULT_OVERTEMP: return "OVERTEMP";
    case FAULT_NO_RISE:  return "NO_TEMP_RISE";
    default:             return "NONE";
  }
}

void setHeater(bool on, float t) {
  if (on == heaterOn) return;
  heaterOn = on;
  digitalWrite(HEATER_PIN, on ? HIGH : LOW);
  if (on) { heaterOnSince = millis(); tempAtHeaterOn = t; }
}

void stopHeating() {
  thermostatEnabled = false;
  setHeater(false, temperatureC);
}

void latchFault(Fault nextFault) {
  if (fault == FAULT_NONE || nextFault == FAULT_OVERTEMP) fault = nextFault;
  stopHeating();
}

bool isRawTemperatureValid(float value) {
  return value > -10.0f && value < 120.0f;
}

// Averaged, calibrated ADC reading -> temperature in C. valid=false on a bad reading.
float readTemperatureC(bool &valid) {
  uint32_t sum = 0;
  for (int i = 0; i < ADC_SAMPLES; i++) {
    sum += analogReadMilliVolts(THERMISTOR_PIN);
    delayMicroseconds(200);
  }
  float mv = (float)sum / ADC_SAMPLES;
  if (mv <= ADC_MIN_MV || mv >= ADC_MAX_MV) { valid = false; return NAN; }

  // NTC to GND:  V = Vref * Rt / (R1 + Rt)   ->   Rt = R1 * V / (Vref - V)
  float rt   = R_FIXED_OHMS * mv / (VREF_MV - mv);
  float lnR  = log(rt);
  float tK   = 1.0 / (SH_C1 + SH_C2 * lnR + SH_C3 * lnR * lnR * lnR);
  float tC   = tK - 273.15;
  valid = isRawTemperatureValid(tC);
  return tC;
}

bool isCalibrationValid(const Calibration &candidate) {
  if (candidate.count > 2) return false;
  for (uint32_t i = 0; i < candidate.count; ++i) {
    const float reference = candidate.reference[i];
    if (!isRawTemperatureValid(candidate.raw[i]) || !(reference >= 0 && reference <= 100)) {
      return false;
    }
  }

  if (candidate.count < 2) return true;
  const float rawSpan = candidate.raw[1] - candidate.raw[0];
  const float referenceSpan = candidate.reference[1] - candidate.reference[0];
  return (rawSpan >= CAL_MIN_SPAN_C && referenceSpan >= CAL_MIN_SPAN_C) ||
         (rawSpan <= -CAL_MIN_SPAN_C && referenceSpan <= -CAL_MIN_SPAN_C);
}

float correctTemperature(float raw) {
  if (calibration.count == 0) return raw;
  const float ref0 = calibration.reference[0];
  if (calibration.count == 1) return raw + (ref0 - calibration.raw[0]);

  const float fraction = (raw - calibration.raw[0]) / (calibration.raw[1] - calibration.raw[0]);
  return ref0 + fraction * (calibration.reference[1] - ref0);
}

bool saveCalibration(const Calibration &candidate) {
  // Save the complete record under one key so a partial update cannot mix points.
  if (!storageReady || prefs.putBytes(CALIBRATION_KEY, &candidate, sizeof(candidate)) != sizeof(candidate)) {
    Serial.println("ERR calibration-storage");
    return false;
  }
  calibration = candidate;
  calibrationReady = true;
  return true;
}

void loadCalibration() {
  calibrationReady = false;
  storageReady = prefs.begin("heatcal", false);
  if (!storageReady) return;

  Calibration saved{};
  if (prefs.isKey(CALIBRATION_KEY)) {
    if (prefs.getBytes(CALIBRATION_KEY, &saved, sizeof(saved)) != sizeof(saved)) return;
  } else {
    // Read valid calibration records written by the earlier sketch.
    const int count = prefs.getInt("n", prefs.isKey("n") ? -1 : 0);
    if (count < 0 || count > 2) return;
    saved.count = count;
    if (count >= 1) {
      saved.raw[0] = prefs.getFloat("r0", NAN);
      saved.reference[0] = prefs.getFloat("f0", NAN);
    }
    if (count == 2) {
      saved.raw[1] = prefs.getFloat("r1", NAN);
      saved.reference[1] = prefs.getFloat("f1", NAN);
    }
  }

  if (isCalibrationValid(saved)) {
    calibration = saved;
    calibrationReady = true;
  }
}

Fault checkSafety() {
  rawTemperatureC = readTemperatureC(sensorValid);
  temperatureC = sensorValid && calibrationReady ? correctTemperature(rawTemperatureC) : NAN;

  if (!sensorValid) return FAULT_SENSOR;
  if (rawTemperatureC >= OVER_TEMP_C || temperatureC >= OVER_TEMP_C) return FAULT_OVERTEMP;
  if (!isfinite(temperatureC)) return FAULT_CALIBRATION;
  return FAULT_NONE;
}

// ============================ CONTROL LOOP ==========================================
void runControl() {
  const Fault currentFault = checkSafety();
  if (currentFault != FAULT_NONE) latchFault(currentFault);
  if (fault != FAULT_NONE || !thermostatEnabled) return;

  // Thermostat with hysteresis
  if (temperatureC <= setpointC - HYSTERESIS_C)      setHeater(true,  temperatureC);
  else if (temperatureC >= setpointC + HYSTERESIS_C) setHeater(false, temperatureC);

  // Heater on for a long time but temperature not rising -> thermistor not in the liquid / heater dead
  if (heaterOn && millis() - heaterOnSince >= NO_RISE_TIMEOUT_MS) {
    if (temperatureC - tempAtHeaterOn < NO_RISE_DELTA_C) {
      latchFault(FAULT_NO_RISE);
    } else {
      // An initial rise must not mask a later stall during the same on cycle.
      heaterOnSince = millis();
      tempAtHeaterOn = temperatureC;
    }
  }
}

// ============================ SERIAL COMMANDS =======================================
void printStatus() {
  Serial.printf("Temperature: %.2f C | Setpoint: %.2f C | Heater: %s | Thermostat: %s | Fault: %s\n",
                temperatureC, setpointC, heaterOn ? "ON" : "OFF",
                thermostatEnabled ? "ON" : "OFF", faultName());
}

bool parseTemperature(const String &text, float &value) {
  const char *start = text.c_str();
  char *end;
  value = strtof(start, &end);
  return end != start && *end == '\0' && isfinite(value);
}

void applySetpoint(const String &text) {
  float value;
  if (!parseTemperature(text, value)) { Serial.println("ERR bad-value"); return; }
  if (value < SETPOINT_MIN_C || value > SETPOINT_MAX_C) {
    Serial.printf("ERR out-of-range (%.0f to %.0f C)\n", SETPOINT_MIN_C, SETPOINT_MAX_C);
    return;
  }
  setpointC = value;
  Serial.printf("OK setpoint=%.2f\n", setpointC);
}

void applyCalibration(String arg) {
  arg.trim();
  float reference;
  if (!parseTemperature(arg, reference) || reference < 0 || reference > 100) {
    Serial.println("ERR usage: calibrate <lab thermometer temperature in C>");
    return;
  }
  if (thermostatEnabled) { Serial.println("ERR stop-heating before calibration"); return; }

  bool valid;
  const float raw = readTemperatureC(valid);
  if (!valid) { Serial.println("ERR sensor"); return; }

  Calibration candidate{};
  if (calibrationReady && calibration.count == 1) candidate = calibration;
  const uint32_t point = candidate.count++;
  candidate.raw[point] = raw;
  candidate.reference[point] = reference;
  if (!isCalibrationValid(candidate)) {
    Serial.println("ERR second raw and reference readings must move at least 5 C in the same direction");
    return;
  }
  if (saveCalibration(candidate)) {
    Serial.printf("OK point saved: sensor %.2f C = thermometer %.2f C | mode: %s\n", raw, reference,
                  calibration.count == 2 ? "2-point (offset+gain)" : "1-point (offset)");
  }
}

void handleCommand(String cmd) {
  cmd.trim();
  cmd.toLowerCase();
  if (cmd.length() == 0) return;

  // A stop command must take precedence over a pending setpoint entry.
  if (cmd == "stop-heating" || cmd == "stop") {
    awaitingSetpoint = false;
    stopHeating();
    Serial.println("OK heating-disabled");
    return;
  }
  if (awaitingSetpoint) { awaitingSetpoint = false; applySetpoint(cmd); return; }

  const size_t changeCommandLength = sizeof(CMD_CHANGE) - 1;
  if (cmd == CMD_CHANGE ||
      (cmd.startsWith(CMD_CHANGE) && isspace(static_cast<unsigned char>(cmd[changeCommandLength])))) {
    String arg = cmd.substring(changeCommandLength);
    arg.trim();
    if (arg.length() == 0) awaitingSetpoint = true;   // value comes on the next line
    else                   applySetpoint(arg);
  } else if (cmd == "temperature-check") {
    if (isfinite(temperatureC)) Serial.println(temperatureC, 2);
    else Serial.printf("ERR fault=%s\n", faultName());
  } else if (cmd == "start-heating") {
    const Fault currentFault = checkSafety();
    if (currentFault != FAULT_NONE) latchFault(currentFault);
    if (fault != FAULT_NONE) {
      Serial.printf("ERR fault=%s\n", faultName());
      return;
    }
    thermostatEnabled = true;
    Serial.println("OK heating-enabled");
  } else if (cmd == "target-reached") {
    const bool inBand = fault == FAULT_NONE && fabs(temperatureC - setpointC) <= TARGET_TOLERANCE_C;
    Serial.println(inBand ? "TRUE" : "FALSE");
  } else if (cmd == "status") {
    printStatus();
  } else if (cmd == "calibrate-clear") {
    if (thermostatEnabled) Serial.println("ERR stop-heating before calibration");
    else if (saveCalibration(Calibration{})) Serial.println("OK calibration-cleared");
  } else if (cmd == "calibration") {
    if (!calibrationReady) {
      Serial.println("ERR invalid-calibration");
      return;
    }
    Serial.printf("Calibration points: %lu\n", static_cast<unsigned long>(calibration.count));
    for (uint32_t i = 0; i < calibration.count; ++i) {
      Serial.printf("  sensor %.2f C = thermometer %.2f C\n", calibration.raw[i], calibration.reference[i]);
    }
  } else if (cmd == "calibrate" || cmd.startsWith("calibrate ") || cmd.startsWith("calibrate\t")) {
    applyCalibration(cmd.substring(9));
  } else if (cmd == "raw") {                      // debug: raw A0 voltage and thermistor resistance
    uint32_t sum = 0;
    for (int i = 0; i < ADC_SAMPLES; i++) { sum += analogReadMilliVolts(THERMISTOR_PIN); delayMicroseconds(200); }
    float mv = (float)sum / ADC_SAMPLES;
    Serial.printf("A0 = %.0f mV | thermistor = %.0f ohm (expect ~10000 ohm and ~1650 mV at 25 C)\n",
                  mv, R_FIXED_OHMS * mv / (VREF_MV - mv));
    Serial.printf("Uncorrected: %.2f C | Calibrated: %.2f C\n", rawTemperatureC, temperatureC);
  } else if (cmd == "reset-fault") {
    stopHeating();
    fault = checkSafety();
    if (fault == FAULT_NONE) Serial.println("OK fault-cleared; heating disabled");
    else Serial.printf("ERR fault=%s\n", faultName());
  } else if (cmd == "stream-on")  { streaming = true;  Serial.println("OK"); }
  else if (cmd == "stream-off")   { streaming = false; Serial.println("OK"); }
  else if (cmd == "help") {
    Serial.println("change-temperature [value] | temperature-check | start-heating | stop-heating |");
    Serial.println("target-reached | status | raw | calibrate <C> | calibration | calibrate-clear |");
    Serial.println("reset-fault | stream-on | stream-off");
  } else {
    Serial.println("ERR unknown-command");
  }
}

void readSerial() {
  // Leave time for the control loop even if input arrives continuously.
  for (size_t read = 0; read < MAX_SERIAL_LINE && Serial.available(); ++read) {
    const char ch = static_cast<char>(Serial.read());
    if (ch == '\r' || ch == '\n') {
      if (discardingLine) {
        awaitingSetpoint = false;
        Serial.println("ERR invalid-command-line");
      } else {
        handleCommand(rxLine);
      }
      rxLine = "";
      discardingLine = false;
    } else if (!discardingLine) {
      if (rxLine.length() == MAX_SERIAL_LINE || (ch < ' ' && ch != '\t')) {
        discardingLine = true;
      } else {
        rxLine += ch;
      }
    }
  }
}

// ============================ ARDUINO ENTRY POINTS ==================================
void setup() {
  pinMode(HEATER_PIN, OUTPUT);
  digitalWrite(HEATER_PIN, LOW);                 // heater OFF before anything else

  analogReadResolution(12);
  analogSetPinAttenuation(THERMISTOR_PIN, ADC_11db);

  Serial.begin(9600);                            // baud is ignored by USB-CDC, kept as in the repo
  Serial.setTxTimeoutMs(0);                      // never stall the control loop if no monitor is open
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 2000) delay(10);

  loadCalibration();

  runControl();
  lastControl = lastStream = millis();
  Serial.println("Heating controller ready. Type 'help' for commands.");
}

void loop() {
  if (!Serial) {
    stopHeating();
    awaitingSetpoint = false;
    rxLine = "";
    discardingLine = false;
    for (size_t i = 0; i < MAX_SERIAL_LINE && Serial.available(); ++i) Serial.read();
  } else {
    readSerial();
  }

  unsigned long now = millis();
  if (now - lastControl >= CONTROL_PERIOD_MS) { lastControl = now; runControl(); }
  if (streaming && now - lastStream >= STREAM_PERIOD_MS) { lastStream = now; printStatus(); }
}
