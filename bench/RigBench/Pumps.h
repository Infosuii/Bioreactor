#pragma once

#include <Arduino.h>

#include "RigPins.h"

// Timed, mutually exclusive water-test pulses from firmware/Pumps/Pumps.ino.
namespace Pumps {

constexpr uint32_t rampMs = 1000;
constexpr uint32_t runMs = 2000;
constexpr uint32_t restMs = 500;
constexpr uint16_t maxDuty = 256;
constexpr uint16_t pwmHz = 1000;
constexpr uint8_t pwmBits = 8;

enum class Pump { Off, Acid, Alkali };

Pump activePump = Pump::Off;
uint32_t startedAt = 0;
uint32_t stoppedAt = 0;
uint16_t appliedDuty = 0;
bool resting = false;
bool acidReady = false;
bool alkaliReady = false;

void stopPumps(uint32_t now) {
  if (acidReady) ledcWrite(RigPins::acidPump, 0);
  if (alkaliReady) ledcWrite(RigPins::alkaliPump, 0);
  if (activePump != Pump::Off) {
    stoppedAt = now;
    resting = true;
  }
  activePump = Pump::Off;
  appliedDuty = 0;
}

void updatePumps(uint32_t now) {
  if (resting && now - stoppedAt >= restMs) resting = false;
  if (activePump == Pump::Off) return;

  const uint32_t elapsed = now - startedAt;
  if (elapsed >= runMs) {
    stopPumps(now);
    Serial.println("Pump pulse finished.");
    return;
  }

  const uint16_t duty = elapsed < rampMs ? maxDuty * elapsed / rampMs : maxDuty;
  if (duty != appliedDuty) {
    const uint8_t pin = activePump == Pump::Acid ? RigPins::acidPump : RigPins::alkaliPump;
    ledcWrite(pin, duty);
    appliedDuty = duty;
  }
}

bool startPump(Pump pump, uint32_t now) {
  if (!acidReady || !alkaliReady || activePump != Pump::Off || resting) return false;
  startedAt = now;
  activePump = pump;
  return true;
}

void begin() {
  pinMode(RigPins::acidPump, OUTPUT);
  digitalWrite(RigPins::acidPump, LOW);
  pinMode(RigPins::alkaliPump, OUTPUT);
  digitalWrite(RigPins::alkaliPump, LOW);
  acidReady = ledcAttach(RigPins::acidPump, pwmHz, pwmBits);
  alkaliReady = ledcAttach(RigPins::alkaliPump, pwmHz, pwmBits);
  if (acidReady) ledcWrite(RigPins::acidPump, 0);
  if (alkaliReady) ledcWrite(RigPins::alkaliPump, 0);
}

const char *activeName() {
  if (activePump == Pump::Acid) return "acid";
  if (activePump == Pump::Alkali) return "alkali";
  return "off";
}

}  // namespace Pumps
