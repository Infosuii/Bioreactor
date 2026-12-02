/*
  Bioreactor heating subsystem - Arduino Nano ESP32
  Based on UCL-CSEEE-Team6/bioreactor /heating (thermistor+heating, dec 3 code thermi)

  Hardware (see circuit diagram):
    A0  <- node T : 3V3 - R1(10k) - node T - NTC(10k) - GND, C1 100nF across the NTC
    D9  -> MCP6281 comparator (+IN, 1.65 V reference on -IN) -> R6 -> IRLB8748 gate
           D9 HIGH = heater ON, D9 LOW = heater OFF (pulled low by R5 at boot)
    Heater (3 ohm, 30 W) is on the +9 V bench supply. Bench PSU GND must be tied to Nano GND.

  Serial (USB-C, 9600 baud, line ending = Newline). Same commands as the repo:
    change-temperature        then send the value on the next line (or: change-temperature 30)
    temperature-check         -> prints the temperature in C
    start-heating             -> thermostat ON (heater regulates around the setpoint)
    stop-heating              -> heater OFF, thermostat paused
  Extra commands:
    status | raw | target-reached | reset-fault | stream-on | stream-off | help
  Calibration (saved in flash, survives power-off):
    calibrate <thermometer C>   thermistor and lab thermometer in the same water, heater off, reading
                                settled. 1st point = offset fix. 2nd point (>= 5 C away) = offset + gain fix.
    calibration                 show saved points
    calibrate-clear             remove calibration
*/

#include <Arduino.h>
#include <math.h>
#include <Preferences.h>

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
float setpointC = 29.25;                    // default: heater ON at <=28.0, OFF at >=30.5 (as in repo)
const float HYSTERESIS_C   = 1.25;
const float SETPOINT_MIN_C = 20.0;
const float SETPOINT_MAX_C = 38.0;
const float OVER_TEMP_C    = 42.0;          // hard cut-off, latches a fault

const unsigned long NO_RISE_TIMEOUT_MS = 5UL * 60UL * 1000UL;  // heater on this long...
const float         NO_RISE_DELTA_C    = 0.5;                  // ...with less rise than this -> fault

const unsigned long CONTROL_PERIOD_MS = 250;
const unsigned long STREAM_PERIOD_MS  = 1000;

// ============================ STATE =================================================
enum Fault { FAULT_NONE, FAULT_SENSOR, FAULT_OVERTEMP, FAULT_NO_RISE };

Fault fault              = FAULT_NONE;
bool  heaterOn           = false;
bool  thermostatEnabled  = true;
bool  streaming          = true;
bool  awaitingSetpoint   = false;
bool  sensorValid        = false;
float temperatureC       = NAN;     // calibrated
float rawTemperatureC    = NAN;     // straight from the thermistor maths
unsigned long heaterOnSince = 0;
float tempAtHeaterOn        = 0;
unsigned long lastControl = 0, lastStream = 0;
String rxLine;

const char CMD_CHANGE[] = "change-temperature";

// ---- calibration ----
const float CAL_MIN_SPAN_C = 5.0;   // 2nd point must be at least this far from the 1st
Preferences prefs;
int   calCount  = 0;                // 0 = none, 1 = offset only, 2 = offset + gain
float calRaw[2] = {0, 0};           // what the sensor said
float calRef[2] = {0, 0};           // what the lab thermometer said

// ============================ HELPERS ===============================================
const char *faultName() {
  switch (fault) {
    case FAULT_SENSOR:   return "SENSOR";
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

// Averaged, calibrated ADC reading -> temperature in C. valid=false on a bad reading.
float readTemperatureC(bool &valid) {
  uint32_t sum = 0;
  for (int i = 0; i < ADC_SAMPLES; i++) {
    sum += analogReadMilliVolts(THERMISTOR_PIN);
    delayMicroseconds(200);
  }
  float mv = (float)sum / ADC_SAMPLES;
  if (mv < ADC_MIN_MV || mv > ADC_MAX_MV) { valid = false; return NAN; }

  // NTC to GND:  V = Vref * Rt / (R1 + Rt)   ->   Rt = R1 * V / (Vref - V)
  float rt   = R_FIXED_OHMS * mv / (VREF_MV - mv);
  float lnR  = log(rt);
  float tK   = 1.0 / (SH_C1 + SH_C2 * lnR + SH_C3 * lnR * lnR * lnR);
  float tC   = tK - 273.15;
  valid = (tC > -10.0 && tC < 120.0);
  return tC;
}

float correctTemperature(float raw) {
  if (calCount == 1) return raw + (calRef[0] - calRaw[0]);
  if (calCount == 2) return calRef[0] + (raw - calRaw[0]) * (calRef[1] - calRef[0]) / (calRaw[1] - calRaw[0]);
  return raw;
}

void saveCalibration() {
  prefs.putInt("n", calCount);
  prefs.putFloat("r0", calRaw[0]); prefs.putFloat("f0", calRef[0]);
  prefs.putFloat("r1", calRaw[1]); prefs.putFloat("f1", calRef[1]);
}

void loadCalibration() {
  calCount = prefs.getInt("n", 0);
  if (calCount < 0 || calCount > 2) calCount = 0;
  calRaw[0] = prefs.getFloat("r0", 0); calRef[0] = prefs.getFloat("f0", 0);
  calRaw[1] = prefs.getFloat("r1", 0); calRef[1] = prefs.getFloat("f1", 0);
  if (calCount == 2 && fabs(calRaw[1] - calRaw[0]) < CAL_MIN_SPAN_C) calCount = 1;   // corrupt guard
}

// ============================ CONTROL LOOP ==========================================
void runControl() {
  rawTemperatureC = readTemperatureC(sensorValid);
  temperatureC    = sensorValid ? correctTemperature(rawTemperatureC) : NAN;

  if (sensorValid && temperatureC >= OVER_TEMP_C) fault = FAULT_OVERTEMP;

  // Latched faults: heater stays off until reset-fault
  if (fault == FAULT_OVERTEMP || fault == FAULT_NO_RISE) { setHeater(false, temperatureC); return; }

  // Bad sensor reading: heater off, recovers automatically when the reading is valid again
  if (!sensorValid) { fault = FAULT_SENSOR; setHeater(false, NAN); return; }
  if (fault == FAULT_SENSOR) fault = FAULT_NONE;

  if (!thermostatEnabled) { setHeater(false, temperatureC); return; }

  // Thermostat with hysteresis
  if (temperatureC <= setpointC - HYSTERESIS_C)      setHeater(true,  temperatureC);
  else if (temperatureC >= setpointC + HYSTERESIS_C) setHeater(false, temperatureC);

  // Heater on for a long time but temperature not rising -> thermistor not in the liquid / heater dead
  if (heaterOn && (millis() - heaterOnSince > NO_RISE_TIMEOUT_MS) &&
      (temperatureC - tempAtHeaterOn < NO_RISE_DELTA_C)) {
    fault = FAULT_NO_RISE;
    setHeater(false, temperatureC);
  }
}

// ============================ SERIAL COMMANDS =======================================
void printStatus() {
  Serial.printf("Temperature: %.2f C | Setpoint: %.2f C | Heater: %s | Thermostat: %s | Fault: %s\n",
                temperatureC, setpointC, heaterOn ? "ON" : "OFF",
                thermostatEnabled ? "ON" : "OFF", faultName());
}

void applySetpoint(const String &s) {
  char *end;
  float v = strtof(s.c_str(), &end);
  if (end == s.c_str() || isnan(v)) { Serial.println("ERR bad-value"); return; }
  if (v < SETPOINT_MIN_C || v > SETPOINT_MAX_C) {
    Serial.printf("ERR out-of-range (%.0f to %.0f C)\n", SETPOINT_MIN_C, SETPOINT_MAX_C);
    return;
  }
  setpointC = v;
  thermostatEnabled = true;
  Serial.printf("OK setpoint=%.2f\n", setpointC);
}

void applyCalibration(String arg) {
  arg.trim();
  char *end;
  float ref = strtof(arg.c_str(), &end);
  if (arg.length() == 0 || end == arg.c_str() || isnan(ref) || ref < 0 || ref > 100) {
    Serial.println("ERR usage: calibrate <lab thermometer temperature in C>");
    return;
  }
  if (!sensorValid) { Serial.println("ERR sensor"); return; }

  float raw = rawTemperatureC;
  if (calCount == 1 && fabs(raw - calRaw[0]) >= CAL_MIN_SPAN_C) {
    calRaw[1] = raw; calRef[1] = ref; calCount = 2;      // second point -> offset + gain
  } else {
    calRaw[0] = raw; calRef[0] = ref; calCount = 1;      // first point (or restart / replace point 1)
  }
  saveCalibration();
  Serial.printf("OK point saved: sensor %.2f C = thermometer %.2f C | mode: %s\n", raw, ref,
                calCount == 2 ? "2-point (offset+gain)" : "1-point (offset)");
}

void handleCommand(String cmd) {
  cmd.trim();
  cmd.toLowerCase();
  if (cmd.length() == 0) return;

  if (awaitingSetpoint) { awaitingSetpoint = false; applySetpoint(cmd); return; }

  if (cmd.startsWith(CMD_CHANGE)) {
    String arg = cmd.substring(strlen(CMD_CHANGE));
    arg.trim();
    if (arg.length() == 0) awaitingSetpoint = true;   // value comes on the next line
    else                   applySetpoint(arg);
  } else if (cmd == "temperature-check") {
    if (sensorValid) Serial.println(temperatureC, 2);
    else             Serial.println("ERR sensor");
  } else if (cmd == "start-heating") {
    thermostatEnabled = true;
    Serial.println("OK heating-enabled");
  } else if (cmd == "stop-heating") {
    thermostatEnabled = false;
    setHeater(false, temperatureC);
    Serial.println("OK heating-disabled");
  } else if (cmd == "target-reached") {
    bool inBand = sensorValid && fabs(temperatureC - setpointC) <= HYSTERESIS_C;
    Serial.println(inBand ? "TRUE" : "FALSE");
  } else if (cmd == "status") {
    printStatus();
  } else if (cmd == "calibrate-clear") {
    calCount = 0;
    saveCalibration();
    Serial.println("OK calibration-cleared");
  } else if (cmd == "calibration") {
    Serial.printf("Calibration points: %d\n", calCount);
    for (int i = 0; i < calCount; i++) Serial.printf("  sensor %.2f C = thermometer %.2f C\n", calRaw[i], calRef[i]);
  } else if (cmd.startsWith("calibrate")) {
    applyCalibration(cmd.substring(9));
  } else if (cmd == "raw") {                      // debug: raw A0 voltage and thermistor resistance
    uint32_t sum = 0;
    for (int i = 0; i < ADC_SAMPLES; i++) { sum += analogReadMilliVolts(THERMISTOR_PIN); delayMicroseconds(200); }
    float mv = (float)sum / ADC_SAMPLES;
    Serial.printf("A0 = %.0f mV | thermistor = %.0f ohm (expect ~10000 ohm and ~1650 mV at 25 C)\n",
                  mv, R_FIXED_OHMS * mv / (VREF_MV - mv));
    Serial.printf("Uncorrected: %.2f C | Calibrated: %.2f C\n", rawTemperatureC, temperatureC);
  } else if (cmd == "reset-fault") {
    fault = FAULT_NONE;
    Serial.println("OK fault-cleared");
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
  while (Serial.available() > 0) {
    char c = (char)Serial.read();
    if (c == '\n') { handleCommand(rxLine); rxLine = ""; }
    else if (c != '\r' && rxLine.length() < 64) rxLine += c;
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

  prefs.begin("heatcal", false);
  loadCalibration();

  runControl();
  lastControl = lastStream = millis();
  Serial.println("Heating controller ready. Type 'help' for commands.");
}

void loop() {
  readSerial();

  unsigned long now = millis();
  if (now - lastControl >= CONTROL_PERIOD_MS) { lastControl = now; runControl(); }
  if (streaming && now - lastStream >= STREAM_PERIOD_MS) { lastStream = now; printStatus(); }
}