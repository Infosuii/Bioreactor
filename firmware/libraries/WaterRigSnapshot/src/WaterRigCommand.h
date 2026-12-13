#pragma once

// Synthetic two-way demo between the gateway and the inert controller.
// Used only by builds compiled with WATER_RIG_COMMAND_DEMO. Targets change
// numbers in a model; nothing here reads a sensor or drives an output.

#include <string.h>

#include "WaterRigSnapshot.h"

namespace water_rig {
// A one-byte write selects the register returned by the next read. Every read
// resets the selection to the v1 snapshot, so read-only gateways keep working.
constexpr uint8_t kRegisterSnapshot = 0x00;
constexpr uint8_t kRegisterAck = 0x01;
constexpr uint8_t kRegisterState = 0x02;

constexpr uint8_t kCommandKind = 0xC1;
constexpr uint8_t kAckKind = 0xA1;
constexpr uint8_t kStateVersion = 2;
constexpr size_t kCommandSize = 9;
constexpr size_t kAckSize = 11;
constexpr size_t kStateSize = 30;
constexpr size_t kMaxRegisterSize = kStateSize;

// Demo ranges in wire units: centidegrees, RPM and hundredths of pH.
constexpr uint16_t kLimits[kChannels][2] = {{2500, 3500}, {500, 1000}, {300, 700}};

enum class AckStatus : uint8_t { kNone = 0, kAccepted = 1, kRejected = 2 };
enum class Reason : uint8_t { kNone = 0, kOutOfRange = 1, kStaleSequence = 2, kInvalidChannel = 3 };

struct Command {
  uint32_t sequence;
  uint8_t channel;
  uint16_t value;
};

struct Ack {
  uint32_t sequence;
  uint8_t channel;
  AckStatus status;
  Reason reason;
  uint16_t applied;
};

struct State {
  Snapshot snapshot;
  // Command sequence that set each reported target, or 0 for the boot default.
  uint32_t applied[kChannels];
};

inline void putLong(uint8_t* bytes, uint32_t value) {
  putWord(bytes, static_cast<uint16_t>(value));
  putWord(bytes + 2, static_cast<uint16_t>(value >> 16));
}

inline uint32_t getLong(const uint8_t* bytes) {
  return getWord(bytes) | (uint32_t(getWord(bytes + 2)) << 16);
}

inline void encodeCommand(const Command& command, uint8_t* bytes) {
  bytes[0] = kCommandKind;
  putLong(bytes + 1, command.sequence);
  bytes[5] = command.channel;
  putWord(bytes + 6, command.value);
  bytes[kCommandSize - 1] = crc8(bytes, kCommandSize - 1);
}

inline bool decodeCommand(const uint8_t* bytes, size_t size, Command& command) {
  if (size != kCommandSize || bytes[0] != kCommandKind ||
      bytes[kCommandSize - 1] != crc8(bytes, kCommandSize - 1)) {
    return false;
  }
  command.sequence = getLong(bytes + 1);
  command.channel = bytes[5];
  command.value = getWord(bytes + 6);
  return true;
}

inline void encodeAck(const Ack& ack, uint8_t* bytes) {
  bytes[0] = kAckKind;
  putLong(bytes + 1, ack.sequence);
  bytes[5] = ack.channel;
  bytes[6] = static_cast<uint8_t>(ack.status);
  bytes[7] = static_cast<uint8_t>(ack.reason);
  putWord(bytes + 8, ack.applied);
  bytes[kAckSize - 1] = crc8(bytes, kAckSize - 1);
}

inline bool decodeAck(const uint8_t* bytes, size_t size, Ack& ack) {
  if (size != kAckSize || bytes[0] != kAckKind ||
      bytes[kAckSize - 1] != crc8(bytes, kAckSize - 1) || bytes[6] > 2 || bytes[7] > 3) {
    return false;
  }
  ack.sequence = getLong(bytes + 1);
  ack.channel = bytes[5];
  ack.status = static_cast<AckStatus>(bytes[6]);
  ack.reason = static_cast<Reason>(bytes[7]);
  ack.applied = getWord(bytes + 8);
  return true;
}

inline void encodeState(const State& state, uint8_t* bytes) {
  encode(state.snapshot, bytes);
  bytes[0] = kStateVersion;
  for (size_t i = 0; i < kChannels; ++i) {
    putLong(bytes + 17 + 4 * i, state.applied[i]);
  }
  bytes[kStateSize - 1] = crc8(bytes, kStateSize - 1);
}

inline bool decodeState(const uint8_t* bytes, size_t size, State& state) {
  if (size != kStateSize || bytes[0] != kStateVersion ||
      bytes[kStateSize - 1] != crc8(bytes, kStateSize - 1)) {
    return false;
  }
  state.snapshot.sequence = getLong(bytes + 1);
  for (size_t i = 0; i < kChannels; ++i) {
    state.snapshot.readings[i] = getWord(bytes + 5 + 2 * i);
    state.snapshot.targets[i] = getWord(bytes + 11 + 2 * i);
    state.applied[i] = getLong(bytes + 17 + 4 * i);
  }
  return true;
}

// First-order synthetic model. Readings move 18% of the way to the target on
// each one-second tick, with integer arithmetic so every platform agrees.
class InertModel {
 public:
  Ack apply(const Command& command) {
    Ack ack{command.sequence, command.channel, AckStatus::kRejected, Reason::kNone, 0};
    if (command.sequence <= lastSequence_) {
      ack.reason = Reason::kStaleSequence;
      return ack;
    }
    lastSequence_ = command.sequence;
    if (command.channel >= kChannels) {
      ack.reason = Reason::kInvalidChannel;
      return ack;
    }
    if (command.value < kLimits[command.channel][0] ||
        command.value > kLimits[command.channel][1]) {
      ack.reason = Reason::kOutOfRange;
      return ack;
    }
    targets_[command.channel] = command.value;
    applied_[command.channel] = command.sequence;
    ack.status = AckStatus::kAccepted;
    ack.applied = command.value;
    return ack;
  }

  void step() {
    ++sequence_;
    for (size_t i = 0; i < kChannels; ++i) {
      const int32_t delta = int32_t(targets_[i]) - int32_t(readings_[i]);
      int32_t move = (delta < 0 ? -delta : delta) * 18 / 100;
      if (move == 0 && delta != 0) {
        move = 1;
      }
      readings_[i] = uint16_t(int32_t(readings_[i]) + (delta < 0 ? -move : move));
    }
  }

  State state() const {
    State result{};
    result.snapshot.sequence = sequence_;
    for (size_t i = 0; i < kChannels; ++i) {
      result.snapshot.readings[i] = readings_[i];
      result.snapshot.targets[i] = targets_[i];
      result.applied[i] = applied_[i];
    }
    return result;
  }

 private:
  uint32_t sequence_ = 0;
  uint32_t lastSequence_ = 0;
  uint16_t readings_[kChannels] = {2980, 580, 698};
  uint16_t targets_[kChannels] = {3000, 600, 700};
  uint32_t applied_[kChannels] = {0, 0, 0};
};

// Register file for the I2C target. Not thread-safe: the sketch serialises
// receive(), respond(), service() and tick() with its own lock.
class CommandRegisters {
 public:
  CommandRegisters() {
    encodeAck(Ack{0, 0, AckStatus::kNone, Reason::kNone, 0}, ack_);
    refresh();
  }

  // Called with the bytes of one I2C write.
  void receive(const uint8_t* bytes, size_t size) {
    if (size == 1 && bytes[0] <= kRegisterState) {
      pointer_ = bytes[0];
    } else if (size == kCommandSize) {
      if (!pending_) {
        memcpy(command_, bytes, kCommandSize);
        pending_ = true;
      }
      pointer_ = kRegisterAck;
    }
  }

  // Fills `bytes` (at least kMaxRegisterSize) for one I2C read.
  size_t respond(uint8_t* bytes) {
    const uint8_t selected = pointer_;
    pointer_ = kRegisterSnapshot;
    if (selected == kRegisterAck) {
      memcpy(bytes, ack_, kAckSize);
      return kAckSize;
    }
    if (selected == kRegisterState) {
      memcpy(bytes, state_, kStateSize);
      return kStateSize;
    }
    memcpy(bytes, snapshot_, kFrameSize);
    return kFrameSize;
  }

  // Applies at most one received command outside the I2C callback.
  void service() {
    if (!pending_) {
      return;
    }
    pending_ = false;
    Command command;
    if (decodeCommand(command_, kCommandSize, command)) {
      encodeAck(model_.apply(command), ack_);
    }
  }

  void tick() {
    model_.step();
    refresh();
  }

 private:
  void refresh() {
    const State state = model_.state();
    encode(state.snapshot, snapshot_);
    encodeState(state, state_);
  }

  InertModel model_;
  uint8_t pointer_ = kRegisterSnapshot;
  bool pending_ = false;
  uint8_t command_[kCommandSize] = {};
  uint8_t ack_[kAckSize] = {};
  uint8_t snapshot_[kFrameSize] = {};
  uint8_t state_[kStateSize] = {};
};
}
