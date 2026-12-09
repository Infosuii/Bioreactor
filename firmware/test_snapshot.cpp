#include <assert.h>
#include <string.h>

#include <WaterRigSnapshot.h>
#include "WaterRigGateway/TelemetryJson.h"

int main() {
  const auto original = water_rig::syntheticSample(0x12345678);
  uint8_t frame[water_rig::kFrameSize];
  water_rig::encode(original, frame);

  const uint8_t header[] = {1, 0x78, 0x56, 0x34, 0x12};
  assert(memcmp(frame, header, sizeof(header)) == 0);

  water_rig::Snapshot result{};
  assert(water_rig::decode(frame, sizeof(frame), result));
  assert(result.sequence == original.sequence);
  for (size_t i = 0; i < water_rig::kChannels; ++i) {
    assert(result.readings[i] == original.readings[i]);
    assert(result.targets[i] == original.targets[i]);
  }
  assert(!water_rig::decode(frame, sizeof(frame) - 1, result));
  for (size_t i = 0; i < sizeof(frame); ++i) {
    frame[i] ^= 1;
    assert(!water_rig::decode(frame, sizeof(frame), result));
    frame[i] ^= 1;
  }
  frame[0]++;
  frame[sizeof(frame) - 1] = water_rig::checksum(frame);
  assert(!water_rig::decode(frame, sizeof(frame), result));
  assert(water_rig::syntheticSample(1).readings[0] != water_rig::syntheticSample(2).readings[0]);

  char json[320];
  const char* sampledAt = "2026-12-09T12:00:00Z";
  assert(formatTelemetry(water_rig::syntheticSample(0), sampledAt, json, sizeof(json)));
  assert(strcmp(json,
                "{\"sampled_at\":\"2026-12-09T12:00:00Z\",\"sequence\":0,\"source\":\"synthetic-i2c\","
                "\"readings\":{\"temperature\":29.80,\"stirring\":580,\"ph\":6.98},"
                "\"targets\":{\"temperature\":30.00,\"stirring\":600,\"ph\":7.00}}") == 0);
  assert(!formatTelemetry(original, sampledAt, json, 10));
}
