#include <Arduino.h>
#include <string.h>

// Group 17 pump bench test. D5 and D6 go to active-HIGH PWM drivers.
#if defined(ARDUINO_ARCH_ESP32)

#if !defined(ARDUINO_NANO_ESP32) || !ARDUINO_USB_CDC_ON_BOOT || ARDUINO_USB_MODE
#error "Select Arduino Nano ESP32 with the default Normal (TinyUSB) USB mode."
#endif
constexpr uint8_t acidPin = D5;
constexpr uint8_t alkaliPin = D6;
#else
constexpr uint8_t acidPin = 5;
constexpr uint8_t alkaliPin = 6;
#endif

constexpr uint32_t rampMs = 1000;
constexpr uint32_t runMs = 2000;
constexpr uint32_t restMs = 500;
constexpr uint8_t maxDuty = 255;

enum class Pump { Off, Acid, Alkali };

Pump activePump = Pump::Off;
uint32_t startedAt = 0;
uint32_t stoppedAt = 0;
uint8_t appliedDuty = 0;
bool resting = false;

void reply(const char *message) {
  // Keep the pump timing independent of a full serial transmit buffer.
  if (Serial.availableForWrite() >= static_cast<int>(strlen(message) + 2)) {
    Serial.println(message);
  }
}

void stopPumps(uint32_t now) {
  analogWrite(acidPin, 0);
  analogWrite(alkaliPin, 0);
  if (activePump != Pump::Off) {
    stoppedAt = now;
    resting = true;
  }
  activePump = Pump::Off;
  appliedDuty = 0;
  reply("Both outputs off.");
}

void updatePumps(uint32_t now) {
  if (resting && now - stoppedAt >= restMs) resting = false;
  if (activePump == Pump::Off) return;

  const uint32_t elapsed = now - startedAt;
  if (elapsed >= runMs) {
    stopPumps(now);
    return;
  }

  const uint8_t duty = elapsed < rampMs ? maxDuty * elapsed / rampMs : maxDuty;
  if (duty != appliedDuty) {
    const uint8_t pin = activePump == Pump::Acid ? acidPin : alkaliPin;
    analogWrite(pin, duty);
    appliedDuty = duty;
  }
}

void startPump(Pump pump, uint32_t now) {
  if (activePump != Pump::Off || resting) {
    reply("Busy. Command discarded.");
    return;
  }

  startedAt = now;
  activePump = pump;
  reply(pump == Pump::Acid ? "ACID started." : "ALKALI started.");
}

void readCommand(uint32_t now) {
  static char line[sizeof("ALKALI")];
  static size_t length = 0;
  static bool invalid = false;

#if defined(ARDUINO_ARCH_ESP32)
  if (!Serial) {
    if (activePump != Pump::Off) stopPumps(now);
    length = 0;
    invalid = false;
    for (int i = 0; i < 32 && Serial.available(); ++i) Serial.read();
    return;
  }
#endif

  if (Serial.available() == 0) return;
  const char ch = Serial.read();
  if (ch != '\n' && ch != '\r') {
    if (!invalid && length < sizeof(line) - 1 && ch >= 'A' && ch <= 'Z') {
      line[length++] = ch;
    } else {
      invalid = true;
    }
    return;
  }

  line[length] = '\0';
  if (invalid) reply("Use ACID, ALKALI or STOP.");
  else if (strcmp(line, "STOP") == 0) stopPumps(now);
  else if (strcmp(line, "ACID") == 0) startPump(Pump::Acid, now);
  else if (strcmp(line, "ALKALI") == 0) startPump(Pump::Alkali, now);
  else if (length > 0) reply("Use ACID, ALKALI or STOP.");

  length = 0;
  invalid = false;
}

void setup() {
  pinMode(acidPin, OUTPUT);
  digitalWrite(acidPin, LOW);
  pinMode(alkaliPin, OUTPUT);
  digitalWrite(alkaliPin, LOW);
  Serial.begin(115200);
  reply("Ready: ACID, ALKALI or STOP.");
}

void loop() {
  const uint32_t now = millis();
  updatePumps(now);
  readCommand(now);
}
