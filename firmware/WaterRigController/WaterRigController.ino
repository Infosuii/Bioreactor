#include <Wire.h>
#include <WaterRigSnapshot.h>
#ifdef WATER_RIG_COMMAND_DEMO
#include <WaterRigCommand.h>
#endif

// Inert controller: synthetic numbers only. No sensor is read and no pin drives
// an output. WATER_RIG_COMMAND_DEMO adds synthetic target commands over I2C.

namespace {
portMUX_TYPE sampleLock = portMUX_INITIALIZER_UNLOCKED;
uint32_t lastTick = 0;

#ifdef WATER_RIG_COMMAND_DEMO
water_rig::CommandRegisters registers;

void receiveBytes(int) {
  // One spare byte so an oversized write is seen as the wrong size and ignored.
  uint8_t bytes[water_rig::kCommandSize + 1];
  size_t received = 0;
  while (Wire.available()) {
    const int value = Wire.read();
    if (received < sizeof(bytes)) {
      bytes[received++] = static_cast<uint8_t>(value);
    }
  }
  portENTER_CRITICAL(&sampleLock);
  registers.receive(bytes, received);
  portEXIT_CRITICAL(&sampleLock);
}

void sendRegister() {
  uint8_t response[water_rig::kMaxRegisterSize];
  portENTER_CRITICAL(&sampleLock);
  const size_t size = registers.respond(response);
  portEXIT_CRITICAL(&sampleLock);
  Wire.write(response, size);
}

void refresh() {
  portENTER_CRITICAL(&sampleLock);
  registers.tick();
  portEXIT_CRITICAL(&sampleLock);
}
#else
uint8_t latest[water_rig::kFrameSize];
uint32_t sequence = 0;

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
#endif
}

void setup() {
#ifdef WATER_RIG_COMMAND_DEMO
  Wire.onReceive(receiveBytes);
  Wire.onRequest(sendRegister);
#else
  refresh();
  Wire.onRequest(sendSnapshot);
#endif
  Wire.begin(water_rig::kAddress);
  lastTick = millis();
}

void loop() {
  const uint32_t now = millis();
  if (now - lastTick >= 1000) {
    lastTick = now;
    refresh();
  }
#ifdef WATER_RIG_COMMAND_DEMO
  portENTER_CRITICAL(&sampleLock);
  registers.service();
  portEXIT_CRITICAL(&sampleLock);
#endif
  delay(1);
}
