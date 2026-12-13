#pragma once

#include <stddef.h>
#include <stdint.h>

namespace water_rig {
constexpr uint8_t kAddress = 0x42;
constexpr uint8_t kVersion = 1;
constexpr size_t kFrameSize = 18;
constexpr size_t kChannels = 3;

struct Snapshot {
  uint32_t sequence;
  // Temperature in centidegrees, stirring in RPM, pH in hundredths.
  uint16_t readings[kChannels];
  uint16_t targets[kChannels];
};

inline void putWord(uint8_t* bytes, uint16_t value) {
  bytes[0] = static_cast<uint8_t>(value);
  bytes[1] = static_cast<uint8_t>(value >> 8);
}

inline uint16_t getWord(const uint8_t* bytes) {
  return static_cast<uint16_t>(bytes[0] | (uint16_t(bytes[1]) << 8));
}

// CRC-8, polynomial 0x07, initial value 0, over the first `size` bytes.
inline uint8_t crc8(const uint8_t* bytes, size_t size) {
  uint8_t crc = 0;
  for (size_t i = 0; i < size; ++i) {
    crc ^= bytes[i];
    for (int bit = 0; bit < 8; ++bit) {
      crc = uint8_t((crc << 1) ^ ((crc & 0x80) ? 0x07 : 0));
    }
  }
  return crc;
}

inline uint8_t checksum(const uint8_t* bytes) {
  return crc8(bytes, kFrameSize - 1);
}

inline void encode(const Snapshot& sample, uint8_t* bytes) {
  bytes[0] = kVersion;
  putWord(bytes + 1, static_cast<uint16_t>(sample.sequence));
  putWord(bytes + 3, static_cast<uint16_t>(sample.sequence >> 16));
  for (size_t i = 0; i < kChannels; ++i) {
    putWord(bytes + 5 + 2 * i, sample.readings[i]);
    putWord(bytes + 11 + 2 * i, sample.targets[i]);
  }
  bytes[kFrameSize - 1] = checksum(bytes);
}

inline bool decode(const uint8_t* bytes, size_t size, Snapshot& sample) {
  if (size != kFrameSize || bytes[0] != kVersion ||
      bytes[kFrameSize - 1] != checksum(bytes)) {
    return false;
  }
  sample.sequence = getWord(bytes + 1) | (uint32_t(getWord(bytes + 3)) << 16);
  for (size_t i = 0; i < kChannels; ++i) {
    sample.readings[i] = getWord(bytes + 5 + 2 * i);
    sample.targets[i] = getWord(bytes + 11 + 2 * i);
  }
  return true;
}

inline Snapshot syntheticSample(uint32_t sequence) {
  const uint16_t phase = sequence % 12;
  const uint16_t step = phase <= 6 ? phase : 12 - phase;
  return {sequence,
          {uint16_t(2980 + 6 * step), uint16_t(580 + 5 * step), uint16_t(698 + step)},
          {3000, 600, 700}};
}
}
