#include <Arduino.h>
void loop();
void send(const std::string& input) {
  Serial.rx += input;
  while (Serial.available()) loop();
}
void advance(uint32_t ms) {
  clockMs += ms;
  loop();
}
void disconnect() {
  Serial.connected = false;
  loop();
}
void reconnect() {
  Serial.connected = true;
  loop();
}

#if defined(TEST_HEATING)
#include "../Heating/Heating.ino"
int main() {
  setup();
  assert(!pins[D9] && !thermostatEnabled);
  send("change-temperature 35\r\nstart-heating\n");
  advance(250);
  assert(pins[D9] && setpointC == 35);
  send("change-temperature\nSTOP\r");
  assert(!pins[D9] && !awaitingSetpoint && !thermostatEnabled);
  send("start-heating\n");
  advance(250);
  assert(pins[D9]);
  send("start-");
  disconnect();
  assert(!pins[D9] && !thermostatEnabled);
  reconnect();
  send("heating\n");
  assert(!thermostatEnabled);
  send("start-heating\n");
  advance(250);
  inputMv = 1580;
  advance(NO_RISE_TIMEOUT_MS);
  assert(pins[D9] && fault == FAULT_NONE);
  advance(NO_RISE_TIMEOUT_MS);
  assert(!pins[D9] && fault == FAULT_NO_RISE);
  send("reset-fault\nstart-heating\n");
  advance(250);
  assert(pins[D9]);
  inputMv = 0;
  advance(250);
  assert(!pins[D9] && fault == FAULT_SENSOR);
  inputMv = 1650;
  send("start-heating\n");
  assert(!thermostatEnabled);
  send("reset-fault\nstart-heating\n");
  advance(250);
  inputMv = 800;
  advance(250);
  assert(!pins[D9] && fault == FAULT_OVERTEMP);
}
#elif defined(TEST_RIG)
#include "../RigBench/RigBench.ino"
int main() {
  setup();
  assert(!pins[A1] && !pins[A2] && !pins[D10]);
  send("RPM 1001\n");
  assert(!Stirrer::targetRpm);
  send("ACID\nALKALI\nRPM 600\nPH-SET 1000 1300 1600\n");
  advance(500);
  assert(pins[A1] && !pins[A2] && pins[D10] && !hasPhFit);
  disconnect();
  assert(!pins[A1] && !pins[A2] && !pins[D10]);
  reconnect();
  send("ALKALI\n");
  assert(Pumps::activePump == Pumps::Pump::Off);
  advance(500);
  send("PH-SET 1000 1300 1600\nALKALI\nRPM 600\n");
  advance(1000);
  assert(hasPhFit && !pins[A1] && pins[A2] && pins[D10]);
  advance(1000);
  assert(!pins[A2] && !pins[D10] && !Stirrer::targetRpm);
  advance(500);
  send("ACID\nRPM 600\n");
  advance(100);
  send("STOP\n");
  assert(!pins[A1] && !pins[A2] && !pins[D10]);
}
#elif defined(TEST_STIRRER)
#include "../Stirrer/Stirrer.ino"
int main() {
  setup();
  send("RPM 600\r");
  advance(100);
  assert(pins[D10]);
  disconnect();
  assert(!pins[D10] && !targetRpm);
  reconnect();
  send(std::string("RPM 600\0x\n", 10));
  assert(!targetRpm);
  send("RPM 600\n");
  advance(100);
  countPulse();
  advance(100);
  assert(pins[D10]);
  advance(100);
  assert(!pins[D10] && !targetRpm);
}
#elif defined(TEST_PUMPS)
#include "../Pumps/Pumps.ino"
int main() {
  setup();
  send("ACID\nALKALI\n");
  advance(500);
  assert(pins[D5] && !pins[D6]);
  disconnect();
  assert(!pins[D5] && !pins[D6]);
  reconnect();
  advance(500);
  send("ALKALI\n");
  advance(1000);
  assert(pins[D6] && !pins[D5]);
  advance(1000);
  assert(!pins[D6]);
}
#endif
