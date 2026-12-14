#pragma once

// USB serial <-> I2C relay for the synthetic two-way demo (WATER_RIG_COMMAND_DEMO).
// Host-testable: no Arduino headers. The sketch supplies the bus and output.

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <WaterRigCommand.h>

namespace command_demo {
constexpr size_t kMaxLine = 96;
constexpr int kAckAttempts = 40;
constexpr uint32_t kAckWaitMs = 5;
constexpr char kHello[] = "HELLO water-rig-gateway command-demo synthetic v1";
constexpr const char* kChannelNames[water_rig::kChannels] = {"temperature", "stirring", "ph"};
constexpr unsigned kScale[water_rig::kChannels] = {100, 1, 100};

class Bus {
 public:
  virtual bool write(const uint8_t* bytes, size_t size) = 0;
  // Returns the number of bytes read, or 0 on failure.
  virtual size_t read(uint8_t* bytes, size_t size) = 0;
  virtual void wait(uint32_t ms) = 0;
};

class Sink {
 public:
  virtual void line(const char* text) = 0;
};

// Formats a wire value in display units without floating point.
inline void formatValue(size_t channel, uint16_t value, char* out, size_t capacity) {
  if (kScale[channel] == 1) {
    snprintf(out, capacity, "%u", unsigned(value));
  } else {
    snprintf(out, capacity, "%u.%02u", unsigned(value / 100), unsigned(value % 100));
  }
}

// Accepts -?digits(.digits)? with up to six digits on each side.
inline bool parseValue(const char* text, double& value) {
  const char* p = text + (text[0] == '-');
  size_t whole = 0;
  while (p[whole] >= '0' && p[whole] <= '9') ++whole;
  if (whole == 0 || whole > 6) return false;
  p += whole;
  if (*p == '.') {
    size_t fraction = 0;
    ++p;
    while (p[fraction] >= '0' && p[fraction] <= '9') ++fraction;
    if (fraction == 0 || fraction > 6) return false;
    p += fraction;
  }
  if (*p) return false;
  value = strtod(text, nullptr);
  return true;
}

class Gateway {
 public:
  Gateway(Bus& bus, Sink& sink) : bus_(bus), sink_(sink) {}

  void hello() { sink_.line(kHello); }

  void handleLine(const char* text) {
    if (strcmp(text, "HELLO?") == 0) {
      hello();
      return;
    }
    char copy[kMaxLine + 1];
    if (strlen(text) > kMaxLine) {
      sink_.line("ERR malformed");
      return;
    }
    strcpy(copy, text);
    char* tokens[5];
    size_t count = 0;
    char* save = nullptr;
    for (char* token = strtok_r(copy, " ", &save); token; token = strtok_r(nullptr, " ", &save)) {
      if (count == 5) break;
      tokens[count++] = token;
    }
    if (count != 4 || strcmp(tokens[0], "CMD") != 0 || !validId(tokens[1])) {
      sink_.line("ERR malformed");
      return;
    }
    const char* id = tokens[1];
    const char* name = tokens[2];
    size_t channel = 0;
    while (channel < water_rig::kChannels && strcmp(name, kChannelNames[channel]) != 0) ++channel;
    if (channel == water_rig::kChannels) {
      reply(id, 0, name, "rejected invalid_channel");
      return;
    }
    if (strcmp(id, lastId_) == 0) {
      reply(id, 0, name, "rejected duplicate_id");
      return;
    }
    strcpy(lastId_, id);
    double requested;
    if (!parseValue(tokens[3], requested)) {
      reply(id, 0, name, "rejected invalid_value");
      return;
    }
    const double scaled = requested * kScale[channel];
    const double rounded = scaled < 0 ? -floor(-scaled + 0.5) : floor(scaled + 0.5);
    if (rounded < 0 || rounded > 65535) {
      reply(id, 0, name, "rejected invalid_value");
      return;
    }
    if (!synced_ && !sync()) {
      reply(id, 0, name, "rejected controller_unavailable");
      return;
    }
    const uint32_t sequence = nextSequence_++;
    uint8_t frame[water_rig::kCommandSize];
    water_rig::encodeCommand({sequence, uint8_t(channel), uint16_t(rounded)}, frame);
    if (bus_.write(frame, sizeof(frame))) {
      for (int attempt = 0; attempt < kAckAttempts; ++attempt) {
        bus_.wait(kAckWaitMs);
        uint8_t bytes[water_rig::kAckSize];
        water_rig::Ack ack;
        if (readRegister(water_rig::kRegisterAck, bytes, sizeof(bytes)) &&
            water_rig::decodeAck(bytes, sizeof(bytes), ack) && ack.sequence == sequence &&
            ack.channel == channel && ack.status != water_rig::AckStatus::kNone) {
          // A matching sequence alone cannot confirm which target was applied.
          if (ack.status == water_rig::AckStatus::kAccepted &&
              (ack.applied != uint16_t(rounded) || ack.reason != water_rig::Reason::kNone)) {
            continue;
          }
          if (ack.status == water_rig::AckStatus::kAccepted) {
            char result[32];
            char value[12];
            formatValue(channel, ack.applied, value, sizeof(value));
            snprintf(result, sizeof(result), "accepted %s", value);
            reply(id, sequence, name, result);
          } else {
            static const char* const reasons[] = {"unknown", "out_of_range", "stale_sequence",
                                                  "invalid_channel"};
            char result[40];
            snprintf(result, sizeof(result), "rejected %s", reasons[uint8_t(ack.reason)]);
            reply(id, sequence, name, result);
          }
          return;
        }
      }
    }
    synced_ = false;
    reply(id, sequence, name, "unconfirmed no_ack");
  }

  // Reads the controller and emits one TEL line per new controller sample.
  void poll() {
    uint8_t bytes[water_rig::kStateSize];
    water_rig::State state;
    if (readRegister(water_rig::kRegisterState, bytes, water_rig::kStateSize) &&
        water_rig::decodeState(bytes, water_rig::kStateSize, state)) {
      health("LOG controller ok command-demo");
      emit(state.snapshot, state.applied);
      return;
    }
    if (bus_.read(bytes, water_rig::kFrameSize) == water_rig::kFrameSize &&
        water_rig::decode(bytes, water_rig::kFrameSize, state.snapshot)) {
      health("LOG controller read-only snapshot only");
      emit(state.snapshot, nullptr);
      return;
    }
    health("LOG controller not responding");
  }

 private:
  static bool validId(const char* id) {
    size_t length = 0;
    for (; id[length]; ++length) {
      const char c = id[length];
      if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false;
    }
    return length == 32;
  }

  bool readRegister(uint8_t reg, uint8_t* bytes, size_t size) {
    return bus_.write(&reg, 1) && bus_.read(bytes, size) == size;
  }

  // Continue the controller's command sequence so a gateway restart cannot
  // reuse a number the controller has already seen.
  bool sync() {
    uint8_t bytes[water_rig::kAckSize];
    water_rig::Ack ack;
    if (!readRegister(water_rig::kRegisterAck, bytes, sizeof(bytes)) ||
        !water_rig::decodeAck(bytes, sizeof(bytes), ack)) {
      return false;
    }
    nextSequence_ = ack.sequence + 1;
    synced_ = true;
    return true;
  }

  void reply(const char* id, uint32_t sequence, const char* channel, const char* result) {
    char text[kMaxLine + 64];
    snprintf(text, sizeof(text), "ACK %s %lu %s %s", id, static_cast<unsigned long>(sequence),
             channel, result);
    sink_.line(text);
  }

  void health(const char* text) {
    if (text != health_) {
      health_ = text;
      sink_.line(text);
    }
  }

  void emit(const water_rig::Snapshot& sample, const uint32_t* applied) {
    if (emitted_ && sample.sequence == lastSample_) {
      return;
    }
    emitted_ = true;
    lastSample_ = sample.sequence;
    char readings[3][12];
    char targets[3][12];
    for (size_t i = 0; i < water_rig::kChannels; ++i) {
      formatValue(i, sample.readings[i], readings[i], sizeof(readings[i]));
      formatValue(i, sample.targets[i], targets[i], sizeof(targets[i]));
    }
    char text[320];
    int length = snprintf(
        text, sizeof(text),
        "TEL {\"sequence\":%lu,\"source\":\"synthetic-i2c\","
        "\"readings\":{\"temperature\":%s,\"stirring\":%s,\"ph\":%s},"
        "\"targets\":{\"temperature\":%s,\"stirring\":%s,\"ph\":%s}",
        static_cast<unsigned long>(sample.sequence), readings[0], readings[1], readings[2],
        targets[0], targets[1], targets[2]);
    if (applied) {
      length += snprintf(text + length, sizeof(text) - length,
                         ",\"applied\":{\"temperature\":%lu,\"stirring\":%lu,\"ph\":%lu}",
                         static_cast<unsigned long>(applied[0]),
                         static_cast<unsigned long>(applied[1]),
                         static_cast<unsigned long>(applied[2]));
    }
    snprintf(text + length, sizeof(text) - length, "}");
    sink_.line(text);
  }

  Bus& bus_;
  Sink& sink_;
  bool synced_ = false;
  uint32_t nextSequence_ = 1;
  char lastId_[33] = "";
  const char* health_ = nullptr;
  bool emitted_ = false;
  uint32_t lastSample_ = 0;
};
}
