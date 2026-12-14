// Host test for the synthetic command demo. Runs the gateway relay against the
// controller register file through a fake I2C bus.
//
//   test_command                      run assertions
//   test_command --transcript SCENARIO < script
//       Script lines: "#tick" advances the controller one second, "#poll"
//       polls it, anything else is a USB serial line for the gateway. Prints
//       the gateway's serial output so dashboard/test_two_board.py can compare
//       it with the Python simulator.

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include <string>
#include <vector>

#include <WaterRigCommand.h>
#include "WaterRigGateway/CommandDemo.h"

namespace {
enum class Scenario { kNormal, kReadOnly, kAbsent, kNoAck, kWrongChannel, kWrongValue };

// The default controller build: v1 snapshot only, I2C writes ignored.
class ReadOnlyController {
 public:
  size_t respond(uint8_t* bytes) {
    water_rig::encode(water_rig::syntheticSample(sequence_), bytes);
    return water_rig::kFrameSize;
  }
  void tick() { ++sequence_; }

 private:
  uint32_t sequence_ = 0;
};

class FakeBus : public command_demo::Bus {
 public:
  explicit FakeBus(Scenario scenario) : scenario_(scenario) {}

  bool write(const uint8_t* bytes, size_t size) override {
    if (scenario_ == Scenario::kAbsent) return false;
    if (scenario_ != Scenario::kReadOnly) registers.receive(bytes, size);
    return true;
  }

  size_t read(uint8_t* bytes, size_t size) override {
    if (scenario_ == Scenario::kAbsent) return 0;
    uint8_t frame[water_rig::kMaxRegisterSize];
    const size_t available =
        scenario_ == Scenario::kReadOnly ? readOnly.respond(frame) : registers.respond(frame);
    if (available == water_rig::kAckSize && (scenario_ == Scenario::kWrongChannel ||
                                             scenario_ == Scenario::kWrongValue)) {
      water_rig::Ack ack{};
      assert(water_rig::decodeAck(frame, available, ack));
      if (ack.sequence != 0) {
        if (scenario_ == Scenario::kWrongChannel) ++ack.channel;
        else ++ack.applied;
        water_rig::encodeAck(ack, frame);
      }
    }
    // A target that sends fewer bytes than requested leaves the bus idle-high.
    for (size_t i = 0; i < size; ++i) bytes[i] = i < available ? frame[i] : 0xFF;
    return size;
  }

  void wait(uint32_t) override {
    if (scenario_ != Scenario::kNoAck) registers.service();
  }

  void tick() {
    registers.tick();
    readOnly.tick();
  }

  water_rig::CommandRegisters registers;
  ReadOnlyController readOnly;

 private:
  Scenario scenario_;
};

class Lines : public command_demo::Sink {
 public:
  void line(const char* text) override { lines.push_back(text); }
  std::vector<std::string> lines;
};

int transcript(Scenario scenario) {
  FakeBus bus(scenario);
  Lines out;
  command_demo::Gateway gateway(bus, out);
  gateway.hello();
  char input[256];
  while (fgets(input, sizeof(input), stdin)) {
    input[strcspn(input, "\r\n")] = '\0';
    if (strcmp(input, "#tick") == 0) {
      bus.tick();
    } else if (strcmp(input, "#poll") == 0) {
      gateway.poll();
    } else {
      gateway.handleLine(input);
    }
  }
  for (const auto& line : out.lines) puts(line.c_str());
  return 0;
}

void checkFrames() {
  uint8_t command[water_rig::kCommandSize];
  water_rig::encodeCommand({0x01020304, 0, 3150}, command);
  const uint8_t expectedCommand[] = {0xC1, 0x04, 0x03, 0x02, 0x01, 0x00, 0x4E, 0x0C, 0x05};
  assert(memcmp(command, expectedCommand, sizeof(command)) == 0);
  water_rig::Command decoded{};
  assert(water_rig::decodeCommand(command, sizeof(command), decoded));
  assert(decoded.sequence == 0x01020304 && decoded.channel == 0 && decoded.value == 3150);
  for (size_t i = 0; i < sizeof(command); ++i) {
    command[i] ^= 0x10;
    assert(!water_rig::decodeCommand(command, sizeof(command), decoded));
    command[i] ^= 0x10;
  }

  uint8_t ack[water_rig::kAckSize];
  water_rig::encodeAck({7, 1, water_rig::AckStatus::kRejected, water_rig::Reason::kOutOfRange, 0},
                       ack);
  const uint8_t expectedAck[] = {0xA1, 0x07, 0x00, 0x00, 0x00, 0x01, 0x02, 0x01, 0x00, 0x00, 0x8A};
  assert(memcmp(ack, expectedAck, sizeof(ack)) == 0);

  water_rig::InertModel model;
  assert(model.apply({1, 2, 650}).status == water_rig::AckStatus::kAccepted);
  model.step();
  uint8_t state[water_rig::kStateSize];
  water_rig::encodeState(model.state(), state);
  const uint8_t expectedState[] = {0x02, 0x01, 0x00, 0x00, 0x00, 0xA7, 0x0B, 0x47, 0x02,
                                   0xB2, 0x02, 0xB8, 0x0B, 0x58, 0x02, 0x8A, 0x02, 0x00,
                                   0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x01, 0x00,
                                   0x00, 0x00, 0xD4};
  assert(memcmp(state, expectedState, sizeof(state)) == 0);
  water_rig::State roundTrip{};
  assert(water_rig::decodeState(state, sizeof(state), roundTrip));
  assert(roundTrip.applied[2] == 1 && roundTrip.snapshot.targets[2] == 650);
  // A v1 snapshot is never mistaken for v2 state, and vice versa.
  water_rig::Snapshot snapshot{};
  assert(!water_rig::decode(state, water_rig::kFrameSize, snapshot));
}

void checkModel() {
  water_rig::InertModel model;
  assert(model.apply({5, 0, 3100}).status == water_rig::AckStatus::kAccepted);
  assert(model.apply({5, 0, 3200}).reason == water_rig::Reason::kStaleSequence);
  assert(model.apply({4, 0, 3200}).reason == water_rig::Reason::kStaleSequence);
  assert(model.apply({6, 0, 3600}).reason == water_rig::Reason::kOutOfRange);
  assert(model.apply({7, 3, 600}).reason == water_rig::Reason::kInvalidChannel);
  assert(model.state().snapshot.targets[0] == 3100 && model.state().applied[0] == 5);
  for (int i = 0; i < 60; ++i) model.step();
  assert(model.state().snapshot.readings[0] == 3100);
  assert(model.state().snapshot.readings[1] == 600);
}

void checkGateway() {
  FakeBus bus(Scenario::kNormal);
  Lines out;
  command_demo::Gateway gateway(bus, out);
  const char* id = "0123456789abcdef0123456789abcdef";
  gateway.handleLine((std::string("CMD ") + id + " temperature 31.5").c_str());
  assert(out.lines.back() == std::string("ACK ") + id + " 1 temperature accepted 31.50");
  gateway.handleLine((std::string("CMD ") + id + " temperature 32").c_str());
  assert(out.lines.back() == std::string("ACK ") + id + " 0 temperature rejected duplicate_id");
  gateway.handleLine("CMD 1123456789abcdef0123456789abcdef stirring 1001");
  assert(out.lines.back() ==
         "ACK 1123456789abcdef0123456789abcdef 2 stirring rejected out_of_range");
  gateway.handleLine("CMD 2123456789abcdef0123456789abcdef ph 1e3");
  assert(out.lines.back() == "ACK 2123456789abcdef0123456789abcdef 0 ph rejected invalid_value");
  gateway.handleLine("CMD 3123456789abcdef0123456789abcdef ph -1");
  assert(out.lines.back() == "ACK 3123456789abcdef0123456789abcdef 0 ph rejected invalid_value");
  gateway.handleLine("CMD ABC temperature 31");
  assert(out.lines.back() == "ERR malformed");
  bus.tick();
  gateway.poll();
  assert(out.lines.back().find("\"targets\":{\"temperature\":31.50,") != std::string::npos);
  assert(out.lines.back().find("\"applied\":{\"temperature\":1,\"stirring\":0,\"ph\":0}") !=
         std::string::npos);
  const size_t count = out.lines.size();
  gateway.poll();
  assert(out.lines.size() == count);  // Same controller sample is not repeated.

  // A gateway restart continues the controller's command sequence.
  Lines restartedOut;
  command_demo::Gateway restarted(bus, restartedOut);
  restarted.handleLine("CMD 4123456789abcdef0123456789abcdef ph 6.5");
  assert(restartedOut.lines.back() == "ACK 4123456789abcdef0123456789abcdef 3 ph accepted 6.50");

  for (auto scenario : {Scenario::kWrongChannel, Scenario::kWrongValue}) {
    FakeBus mismatch(scenario);
    Lines responses;
    command_demo::Gateway checked(mismatch, responses);
    checked.handleLine((std::string("CMD ") + id + " temperature 30").c_str());
    assert(responses.lines.back() == std::string("ACK ") + id + " 1 temperature unconfirmed no_ack");
  }

  FakeBus readOnly(Scenario::kReadOnly);
  Lines readOnlyOut;
  command_demo::Gateway readOnlyGateway(readOnly, readOnlyOut);
  readOnlyGateway.handleLine((std::string("CMD ") + id + " ph 6").c_str());
  assert(readOnlyOut.lines.back() ==
         std::string("ACK ") + id + " 0 ph rejected controller_unavailable");
  readOnlyGateway.poll();
  assert(readOnlyOut.lines[1] == "LOG controller read-only snapshot only");
  assert(readOnlyOut.lines[2].find("applied") == std::string::npos);
}
}

int main(int argc, char** argv) {
  if (argc == 3 && strcmp(argv[1], "--transcript") == 0) {
    const std::string name = argv[2];
    if (name == "normal") return transcript(Scenario::kNormal);
    if (name == "read-only-controller") return transcript(Scenario::kReadOnly);
    if (name == "controller-absent") return transcript(Scenario::kAbsent);
    if (name == "no-ack") return transcript(Scenario::kNoAck);
    return 2;
  }
  checkFrames();
  checkModel();
  checkGateway();
  puts("command demo checks passed");
  return 0;
}
