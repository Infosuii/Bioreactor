"""Simulate the inert controller and gateway command-demo builds on the laptop.

This mirrors firmware/libraries/WaterRigSnapshot/src/WaterRigCommand.h and
firmware/WaterRigGateway/CommandDemo.h byte for byte. dashboard/test_two_board.py
checks both against the same golden frames and, when a C++ compiler is present,
against the C++ code itself. Run as a process it speaks the gateway's USB serial
protocol on stdin and stdout. Every value is synthetic.
"""

import argparse
import math
from queue import Empty, Queue
import sys
from threading import Thread
import time

CHANNELS = ("temperature", "stirring", "ph")
SCALE = (100, 1, 100)
LIMITS = ((2500, 3500), (500, 1000), (300, 700))
SCENARIOS = ("normal", "read-only-controller", "controller-absent", "no-ack", "disconnect")
HELLO = "HELLO water-rig-gateway command-demo synthetic v1"

ADDRESS = 0x42
REGISTER_SNAPSHOT, REGISTER_ACK, REGISTER_STATE = 0, 1, 2
COMMAND_KIND, ACK_KIND, STATE_VERSION = 0xC1, 0xA1, 2
FRAME_SIZE, COMMAND_SIZE, ACK_SIZE, STATE_SIZE = 18, 9, 11, 30
ACCEPTED, REJECTED = 1, 2
REASONS = ("unknown", "out_of_range", "stale_sequence", "invalid_channel")
MAX_LINE = 96
ACK_ATTEMPTS = 40


def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (0x07 if crc & 0x80 else 0)) & 0xFF
    return crc


def _words(values):
    return b"".join(value.to_bytes(2, "little") for value in values)


def _longs(values):
    return b"".join(value.to_bytes(4, "little") for value in values)


def _seal(body):
    return body + bytes([crc8(body)])


def encode_snapshot(sequence, readings, targets, version=1):
    return _seal(bytes([version]) + _longs([sequence]) + _words(readings) + _words(targets))


def decode_snapshot(frame):
    if len(frame) != FRAME_SIZE or frame[0] != 1 or frame[-1] != crc8(frame[:-1]):
        return None
    return _unpack_sample(frame)


def _unpack_sample(frame):
    words = [int.from_bytes(frame[i:i + 2], "little") for i in range(5, 17, 2)]
    return int.from_bytes(frame[1:5], "little"), words[:3], words[3:]


def encode_state(sequence, readings, targets, applied):
    body = encode_snapshot(sequence, readings, targets, STATE_VERSION)[:-1] + _longs(applied)
    return _seal(body)


def decode_state(frame):
    if len(frame) != STATE_SIZE or frame[0] != STATE_VERSION or frame[-1] != crc8(frame[:-1]):
        return None
    applied = [int.from_bytes(frame[i:i + 4], "little") for i in range(17, 29, 4)]
    return (*_unpack_sample(frame), applied)


def encode_command(sequence, channel, value):
    return _seal(bytes([COMMAND_KIND]) + _longs([sequence]) + bytes([channel]) + _words([value]))


def decode_command(frame):
    if len(frame) != COMMAND_SIZE or frame[0] != COMMAND_KIND or frame[-1] != crc8(frame[:-1]):
        return None
    return int.from_bytes(frame[1:5], "little"), frame[5], int.from_bytes(frame[6:8], "little")


def encode_ack(sequence, channel, status, reason, applied):
    return _seal(bytes([ACK_KIND]) + _longs([sequence]) + bytes([channel, status, reason])
                 + _words([applied]))


def decode_ack(frame):
    if (len(frame) != ACK_SIZE or frame[0] != ACK_KIND or frame[-1] != crc8(frame[:-1])
            or frame[6] > 2 or frame[7] > 3):
        return None
    return (int.from_bytes(frame[1:5], "little"), frame[5], frame[6], frame[7],
            int.from_bytes(frame[8:10], "little"))


def synthetic_sample(sequence):
    """The default (read-only) controller build's waveform."""
    phase = sequence % 12
    step = phase if phase <= 6 else 12 - phase
    return [2980 + 6 * step, 580 + 5 * step, 698 + step], [3000, 600, 700]


class InertModel:
    def __init__(self):
        self.sequence = 0
        self.last_sequence = 0
        self.readings = [2980, 580, 698]
        self.targets = [3000, 600, 700]
        self.applied = [0, 0, 0]

    def apply(self, sequence, channel, value):
        if sequence <= self.last_sequence:
            return sequence, channel, REJECTED, 2, 0
        self.last_sequence = sequence
        if channel >= len(CHANNELS):
            return sequence, channel, REJECTED, 3, 0
        lower, upper = LIMITS[channel]
        if not lower <= value <= upper:
            return sequence, channel, REJECTED, 1, 0
        self.targets[channel] = value
        self.applied[channel] = sequence
        return sequence, channel, ACCEPTED, 0, value

    def step(self):
        self.sequence = (self.sequence + 1) & 0xFFFFFFFF
        for i, (target, reading) in enumerate(zip(self.targets, self.readings)):
            delta = target - reading
            move = abs(delta) * 18 // 100 or (1 if delta else 0)
            self.readings[i] = reading + (move if delta > 0 else -move)


class CommandRegisters:
    """I2C target register file of the command-demo controller."""

    def __init__(self):
        self.model = InertModel()
        self.pointer = REGISTER_SNAPSHOT
        self.pending = None
        self.ack = encode_ack(0, 0, 0, 0, 0)
        self._refresh()

    def receive(self, data):
        if len(data) == 1 and data[0] <= REGISTER_STATE:
            self.pointer = data[0]
        elif len(data) == COMMAND_SIZE:
            if self.pending is None:
                self.pending = bytes(data)
            self.pointer = REGISTER_ACK

    def respond(self):
        selected, self.pointer = self.pointer, REGISTER_SNAPSHOT
        return {REGISTER_ACK: self.ack, REGISTER_STATE: self.state}.get(selected, self.snapshot)

    def service(self):
        if self.pending is None:
            return
        command, self.pending = decode_command(self.pending), None
        if command is not None:
            self.ack = encode_ack(*self.model.apply(*command))

    def tick(self):
        self.model.step()
        self._refresh()

    def _refresh(self):
        model = self.model
        self.snapshot = encode_snapshot(model.sequence, model.readings, model.targets)
        self.state = encode_state(model.sequence, model.readings, model.targets, model.applied)


class ReadOnlyController:
    """The default controller build: v1 snapshots only, writes ignored."""

    def __init__(self):
        self.sequence = 0

    def respond(self):
        return encode_snapshot(self.sequence, *synthetic_sample(self.sequence))

    def tick(self):
        self.sequence += 1


class SimBus:
    """Simulated I2C link. Reads shorter than requested are padded with 0xFF."""

    def __init__(self, scenario="normal"):
        self.scenario = scenario
        self.registers = CommandRegisters()
        self.read_only = ReadOnlyController()

    def write(self, data):
        if self.scenario == "controller-absent":
            return False
        if self.scenario != "read-only-controller":
            self.registers.receive(data)
        return True

    def read(self, size):
        if self.scenario == "controller-absent":
            return b""
        frame = (self.read_only if self.scenario == "read-only-controller"
                 else self.registers).respond()
        return frame[:size] + b"\xff" * (size - len(frame))

    def wait(self, ms):
        if self.scenario in ("normal", "disconnect"):
            self.registers.service()

    def tick(self):
        self.registers.tick()
        self.read_only.tick()


def format_value(channel, value):
    return str(value) if SCALE[channel] == 1 else f"{value // 100}.{value % 100:02d}"


def parse_value(text):
    digits = text[1:] if text.startswith("-") else text
    whole, dot, fraction = digits.partition(".")
    if (not whole or len(whole) > 6 or not whole.isascii() or not whole.isdigit()
            or (dot and (not fraction or len(fraction) > 6 or not fraction.isascii()
                         or not fraction.isdigit()))):
        return None
    return float(text)


def valid_id(text):
    return len(text) == 32 and all(c in "0123456789abcdef" for c in text)


class Gateway:
    """USB serial to I2C relay of the gateway command-demo build."""

    def __init__(self, bus, emit):
        self.bus = bus
        self.emit = emit
        self.synced = False
        self.next_sequence = 1
        self.last_id = ""
        self.health = None
        self.last_sample = None

    def hello(self):
        self.emit(HELLO)

    def handle_line(self, text):
        if text == "HELLO?":
            self.hello()
            return
        if len(text) > MAX_LINE:
            self.emit("ERR malformed")
            return
        tokens = [token for token in text.split(" ") if token]
        if len(tokens) != 4 or tokens[0] != "CMD" or not valid_id(tokens[1]):
            self.emit("ERR malformed")
            return
        _, command_id, name, value_text = tokens
        if name not in CHANNELS:
            self._reply(command_id, 0, name, "rejected invalid_channel")
            return
        channel = CHANNELS.index(name)
        if command_id == self.last_id:
            self._reply(command_id, 0, name, "rejected duplicate_id")
            return
        self.last_id = command_id
        requested = parse_value(value_text)
        if requested is None:
            self._reply(command_id, 0, name, "rejected invalid_value")
            return
        scaled = requested * SCALE[channel]
        rounded = -math.floor(-scaled + 0.5) if scaled < 0 else math.floor(scaled + 0.5)
        if not 0 <= rounded <= 65535:
            self._reply(command_id, 0, name, "rejected invalid_value")
            return
        if not self.synced and not self._sync():
            self._reply(command_id, 0, name, "rejected controller_unavailable")
            return
        sequence = self.next_sequence
        self.next_sequence = (sequence + 1) & 0xFFFFFFFF
        if self.bus.write(encode_command(sequence, channel, int(rounded))):
            for _ in range(ACK_ATTEMPTS):
                self.bus.wait(5)
                ack = self._read_ack()
                if ack is not None and ack[0] == sequence:
                    if ack[2] == ACCEPTED:
                        result = f"accepted {format_value(channel, ack[4])}"
                    else:
                        result = f"rejected {REASONS[ack[3]]}"
                    self._reply(command_id, sequence, name, result)
                    return
        self.synced = False
        self._reply(command_id, sequence, name, "unconfirmed no_ack")

    def poll(self):
        state = None
        if self.bus.write(bytes([REGISTER_STATE])):
            data = self.bus.read(STATE_SIZE)
            state = decode_state(data) if len(data) == STATE_SIZE else None
        if state is not None:
            self._health("LOG controller ok command-demo")
            self._emit_sample(*state)
            return
        data = self.bus.read(FRAME_SIZE)
        sample = decode_snapshot(data) if len(data) == FRAME_SIZE else None
        if sample is not None:
            self._health("LOG controller read-only snapshot only")
            self._emit_sample(*sample)
            return
        self._health("LOG controller not responding")

    def _read_ack(self):
        if not self.bus.write(bytes([REGISTER_ACK])):
            return None
        data = self.bus.read(ACK_SIZE)
        return decode_ack(data) if len(data) == ACK_SIZE else None

    def _sync(self):
        ack = self._read_ack()
        if ack is None:
            return False
        self.next_sequence = (ack[0] + 1) & 0xFFFFFFFF
        self.synced = True
        return True

    def _reply(self, command_id, sequence, channel, result):
        self.emit(f"ACK {command_id} {sequence} {channel} {result}")

    def _health(self, text):
        if text != self.health:
            self.health = text
            self.emit(text)

    def _emit_sample(self, sequence, readings, targets, applied=None):
        if sequence == self.last_sample:
            return
        self.last_sample = sequence

        def values(raw):
            return ",".join(f'"{name}":{format_value(i, value)}'
                            for i, (name, value) in enumerate(zip(CHANNELS, raw)))

        text = (f'TEL {{"sequence":{sequence},"source":"synthetic-i2c",'
                f'"readings":{{{values(readings)}}},"targets":{{{values(targets)}}}')
        if applied is not None:
            text += ',"applied":{' + ",".join(
                f'"{name}":{value}' for name, value in zip(CHANNELS, applied)) + "}"
        self.emit(text + "}")


def run_transcript(script, scenario="normal"):
    """Run the same script format as firmware/test_command.cpp --transcript."""
    bus = SimBus(scenario)
    lines = []
    gateway = Gateway(bus, lines.append)
    gateway.hello()
    for line in script:
        if line == "#tick":
            bus.tick()
        elif line == "#poll":
            gateway.poll()
        else:
            gateway.handle_line(line)
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scenario", choices=SCENARIOS, default="normal")
    scenario = parser.parse_args().scenario

    def emit(text):
        print(text, flush=True)

    bus = SimBus(scenario)
    gateway = Gateway(bus, emit)
    lines = Queue()

    def read_stdin():
        for line in sys.stdin:
            lines.put(line.rstrip("\r\n"))
        lines.put(None)

    Thread(target=read_stdin, daemon=True).start()
    gateway.hello()
    start = time.monotonic()
    ticks = polls = 0
    while True:
        now = time.monotonic() - start
        while ticks < int(now):
            ticks += 1
            bus.tick()
        if polls <= now * 4:
            polls += 1
            gateway.poll()
        try:
            line = lines.get(timeout=0.05)
        except Empty:
            continue
        if line is None:
            return
        if scenario == "disconnect" and line.startswith("CMD "):
            return
        if line:
            gateway.handle_line(line)


if __name__ == "__main__":
    try:
        main()
    except (BrokenPipeError, KeyboardInterrupt):
        pass
