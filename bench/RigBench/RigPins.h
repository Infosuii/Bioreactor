#pragma once

#include <Arduino.h>

namespace RigPins {

// Nano ESP32 header labels for the pH and stirrer bench rig.
constexpr uint8_t phProbe = A0;
constexpr uint8_t acidPump = A1;
constexpr uint8_t alkaliPump = A2;
constexpr uint8_t hall = D2;
constexpr uint8_t stirrer = D10;

constexpr bool pinsAreDistinct() {
  const uint8_t pins[] = {phProbe, acidPump, alkaliPump, hall, stirrer};
  for (size_t i = 0; i < sizeof(pins); ++i) {
    for (size_t j = i + 1; j < sizeof(pins); ++j) {
      if (pins[i] == pins[j]) return false;
    }
  }
  return true;
}

static_assert(pinsAreDistinct(), "Assign a different Nano ESP32 pin to every rig connection.");

}  // namespace RigPins
