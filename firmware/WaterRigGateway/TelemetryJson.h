#pragma once

#include <stdio.h>
#include <WaterRigSnapshot.h>

inline bool formatTelemetry(const water_rig::Snapshot& sample, const char* timestamp,
                            char* payload, size_t capacity) {
  const int length = snprintf(
      payload, capacity,
      "{\"sampled_at\":\"%s\",\"sequence\":%lu,\"source\":\"synthetic-i2c\","
      "\"readings\":{\"temperature\":%.2f,\"stirring\":%u,\"ph\":%.2f},"
      "\"targets\":{\"temperature\":%.2f,\"stirring\":%u,\"ph\":%.2f}}",
      timestamp, static_cast<unsigned long>(sample.sequence),
      sample.readings[0] / 100.0, unsigned(sample.readings[1]), sample.readings[2] / 100.0,
      sample.targets[0] / 100.0, unsigned(sample.targets[1]), sample.targets[2] / 100.0);
  return length > 0 && size_t(length) < capacity;
}
