#include <Wire.h>
#include <WaterRigSnapshot.h>

namespace {
portMUX_TYPE sampleLock = portMUX_INITIALIZER_UNLOCKED;
uint8_t latest[water_rig::kFrameSize];
uint32_t sequence = 0;
uint32_t lastTick = 0;

void refresh() {
  uint8_t next[water_rig::kFrameSize];
  water_rig::encode(water_rig::syntheticSample(sequence++), next);
  portENTER_CRITICAL(&sampleLock);
  memcpy(latest, next, sizeof(latest));
  portEXIT_CRITICAL(&sampleLock);
}

void sendSnapshot() {
  uint8_t response[water_rig::kFrameSize];
  portENTER_CRITICAL(&sampleLock);
  memcpy(response, latest, sizeof(response));
  portEXIT_CRITICAL(&sampleLock);
  Wire.write(response, sizeof(response));
}
}

void setup() {
  refresh();
  Wire.onRequest(sendSnapshot);
  Wire.begin(water_rig::kAddress);
  lastTick = millis();
}

void loop() {
  const uint32_t now = millis();
  if (now - lastTick >= 1000) {
    lastTick = now;
    refresh();
  }
  delay(1);
}
