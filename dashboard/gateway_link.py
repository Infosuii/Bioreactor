"""Dashboard link to the gateway command-demo build, simulated or over USB serial.

The gateway relays synthetic target commands to the inert controller over I2C
and returns correlated acknowledgements and telemetry. The link sends nothing
until the gateway identifies itself as the synthetic command demo.
"""

import json
import os
from pathlib import Path
from queue import Empty, Queue
import select
import subprocess
import sys
from threading import Event, Thread
import time

from mock_controller import CHANNELS, DEMO_LIMITS

HELLO = "HELLO water-rig-gateway command-demo synthetic v1"
ACK_WAIT = 0.5
REASONS = {
    "out_of_range": None,
    "stale_sequence": "Duplicate or out-of-order command.",
    "invalid_channel": "Invalid channel or value.",
    "invalid_value": "Value cannot be encoded for the controller.",
    "duplicate_id": "Duplicate command ID.",
    "controller_unavailable": "The inert controller did not answer its command register. "
                              "Check both boards run the command-demo build.",
}


class SerialPort:
    """Raw 115200 baud serial line using only the standard library (POSIX)."""

    def __init__(self, path):
        import termios
        import tty

        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        try:
            attrs = termios.tcgetattr(self.fd)
            tty.cfmakeraw(attrs)
            attrs[2] |= termios.CLOCAL | termios.CREAD
            attrs[4] = attrs[5] = termios.B115200
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        except Exception:
            os.close(self.fd)
            raise
        self.buffer = b""
        self.closed = Event()

    def read_line(self):
        while b"\n" not in self.buffer:
            if self.closed.is_set():
                return None
            ready, _, _ = select.select([self.fd], [], [], 0.2)
            if not ready:
                continue
            try:
                chunk = os.read(self.fd, 512)
            except OSError:
                return None
            if not chunk:
                return None
            self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        return line.decode("utf-8", "replace")

    def write_line(self, text):
        os.write(self.fd, (text + "\n").encode("ascii"))

    def close(self):
        self.closed.set()

    def release(self):
        os.close(self.fd)


class GatewayLink:
    """Implements the Dashboard gateway interface: exchange() and close()."""

    def __init__(self, kind, read_line, write_line, close, release=None):
        self.kind = kind
        self._write_line = write_line
        self._close = close
        self._release = release
        self.lines = Queue()
        self.ready = False
        self.sent = {}
        self.applied_ids = {}
        self.sample = None
        self.reader = Thread(target=self._read, args=(read_line,), daemon=True)
        self.reader.start()
        try:
            self._send("HELLO?")
        except ConnectionError:
            pass  # exchange() reports the disconnect once the reader sees it.

    @classmethod
    def simulated(cls, scenario="normal"):
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("two_board_sim.py")),
             "--scenario", scenario],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
        )

        def write_line(text):
            process.stdin.write(text + "\n")
            process.stdin.flush()

        def close():
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            for stream in (process.stdin, process.stdout):
                try:
                    stream.close()
                except BrokenPipeError:
                    pass

        def read_line():
            line = process.stdout.readline()
            return line or None

        return cls("two-board-sim", read_line, write_line, close)

    @classmethod
    def serial(cls, path):
        port = SerialPort(path)
        return cls("serial", port.read_line, port.write_line, port.close, port.release)

    def _read(self, read_line):
        try:
            while (line := read_line()) is not None:
                self.lines.put(line.rstrip("\r\n"))
        except (OSError, ValueError):
            pass  # Stream closed during shutdown.
        self.lines.put(None)

    def _send(self, text):
        try:
            self._write_line(text)
        except (BrokenPipeError, OSError, ValueError) as error:
            raise ConnectionError("The gateway disconnected.") from error

    def _handle(self, line, acks, serial_lines, sampled_at):
        if line is None:
            raise ConnectionError("The gateway disconnected.")
        if not line:
            return
        serial_lines.append(line[:512])
        kind, _, rest = line.partition(" ")
        if line == HELLO:
            # A HELLO after startup means the gateway restarted: forget old mappings.
            self.ready = True
            self.applied_ids.clear()
        elif kind == "ACK" and self.ready:
            self._ack(rest.split(" "), acks)
        elif kind == "TEL" and self.ready:
            self._telemetry(rest, sampled_at)

    def _ack(self, fields, acks):
        if len(fields) < 4 or fields[0] not in self.sent:
            return
        command_id, sequence, _, status, *detail = fields
        command = self.sent.pop(command_id)
        channel = command["channel"]
        ack = {"id": command_id, "channel": channel}
        if sequence.isdigit() and int(sequence):
            ack["i2c_sequence"] = int(sequence)
            # Record the mapping even if unconfirmed: telemetry may later show it applied.
            self.applied_ids[(channel, int(sequence))] = command_id
        reason = detail[0] if detail else ""
        if status == "accepted" and detail:
            ack.update(status="accepted", applied=float(detail[0]))
            if channel == "stirring":
                ack["applied"] = int(ack["applied"])
        elif status == "unconfirmed":
            ack.update(status="timed_out",
                       reason="The inert controller did not acknowledge over I²C.")
        else:
            lower, upper = DEMO_LIMITS[channel]
            ack.update(status="rejected",
                       reason=REASONS.get(reason) or (f"Demo range is {lower}–{upper}."
                                                      if reason == "out_of_range"
                                                      else f"Gateway rejected: {reason}."))
        acks.append(ack)

    def _telemetry(self, text, sampled_at):
        try:
            data = json.loads(text)
            sample = {"sampled_at": sampled_at, "readings": data["readings"],
                      "targets": data["targets"], "sequence": data["sequence"],
                      "source": data["source"]}
        except (ValueError, KeyError, TypeError):
            return
        applied = data.get("applied")
        if isinstance(applied, dict):
            ids = {channel: self.applied_ids[(channel, sequence)]
                   for channel, sequence in applied.items()
                   if (channel, sequence) in self.applied_ids}
            if ids:
                sample["target_command_ids"] = ids
        self.sample = sample

    def exchange(self, sampled_at, commands):
        """Forward commands, then return acknowledgements and the newest sample."""
        acks, serial_lines = [], []
        self._drain(acks, serial_lines, sampled_at)
        if not self.ready:
            self._send("HELLO?")
        waiting = set()
        for command in commands:
            channel, value = command["channel"], command["requested"]
            if not self.ready:
                acks.append({"id": command["id"], "channel": channel, "status": "rejected",
                             "reason": "The gateway has not identified as the synthetic command demo."})
                continue
            if channel not in CHANNELS or not abs(value) < 1e6:
                acks.append({"id": command["id"], "channel": channel, "status": "rejected",
                             "reason": REASONS["invalid_value"]})
                continue
            line = f"CMD {command['id']} {channel} {value:.6f}"
            self.sent[command["id"]] = command
            waiting.add(command["id"])
            serial_lines.append(f"> {line}")
            self._send(line)
        deadline = time.monotonic() + ACK_WAIT
        while waiting & self.sent.keys() and (remaining := deadline - time.monotonic()) > 0:
            try:
                line = self.lines.get(timeout=remaining)
            except Empty:
                break
            self._handle(line, acks, serial_lines, sampled_at)
        sample, self.sample = self.sample, None
        return {"acks": acks, "sample": sample, "serial_lines": serial_lines,
                "connected": self.ready}

    def _drain(self, acks, serial_lines, sampled_at):
        while True:
            try:
                line = self.lines.get_nowait()
            except Empty:
                return
            self._handle(line, acks, serial_lines, sampled_at)

    def close(self):
        self._close()
        self.reader.join(timeout=2)
        if self._release is not None:
            self._release()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
