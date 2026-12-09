"""Run the demo controller over private JSON Lines pipes."""

import argparse
import json
import math
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from threading import Thread


CHANNELS = ("temperature", "stirring", "ph")
DEMO_LIMITS = dict(zip(CHANNELS, ((25, 35), (500, 1000), (3, 7))))
SCENARIOS = ("normal", "timeout", "disconnect", "stale")


class MockControllerGateway:
    def __init__(self, scenario="normal"):
        self.process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--scenario", scenario],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
        )
        self.replies = Queue()
        self.reader = Thread(target=self._read_replies, daemon=True)
        self.reader.start()

    def _read_replies(self):
        for line in self.process.stdout:
            self.replies.put(line)
        self.replies.put(None)

    def exchange(self, sampled_at, commands):
        """Send one tick and return its acknowledgements and optional telemetry."""
        try:
            self.process.stdin.write(json.dumps({"sampled_at": sampled_at, "commands": commands}) + "\n")
            self.process.stdin.flush()
        except BrokenPipeError as error:
            raise ConnectionError("The mock controller disconnected.") from error
        try:
            reply = self.replies.get(timeout=1)
        except Empty as error:
            raise TimeoutError("The mock controller stopped responding.") from error
        if reply is None:
            raise ConnectionError("The mock controller disconnected.")
        return json.loads(reply)

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.reader.join()
        self.process.stdout.close()
        try:
            self.process.stdin.close()
        except BrokenPipeError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class MockController:
    def __init__(self, scenario):
        self.scenario = scenario
        self.targets = dict(zip(CHANNELS, (30, 600, 5)))
        self.readings = dict(self.targets)
        self.target_command_ids = {}
        self.feedback_available = True
        self.started = False
        self.last_command_sequence = 0

    def apply(self, command):
        channel, value = command["channel"], command["requested"]
        result = {"id": command["id"], "channel": channel}
        if not isinstance(command["id"], str) or not re.fullmatch(r"[0-9a-f]{32}", command["id"]):
            return {**result, "status": "rejected", "reason": "Invalid command ID."}
        sequence = command.get("sequence")
        if type(sequence) is not int or sequence <= self.last_command_sequence:
            return {**result, "status": "rejected", "reason": "Duplicate or out-of-order command."}
        self.last_command_sequence = sequence
        if channel not in CHANNELS or type(value) not in (int, float) or not math.isfinite(value):
            return {**result, "status": "rejected", "reason": "Invalid channel or value."}
        lower, upper = DEMO_LIMITS[channel]
        if not lower <= value <= upper:
            return {**result, "status": "rejected", "reason": f"Demo range is {lower}–{upper}."}
        self.targets[channel] = value
        self.target_command_ids[channel] = command["id"]
        return {**result, "status": "accepted", "applied": value}

    def tick(self, request):
        commands = request["commands"]
        if commands and self.scenario == "disconnect":
            return None
        acks = [] if self.scenario == "timeout" else [self.apply(command) for command in commands]
        lines = []
        if not self.started:
            lines.append("BOOT Mock controller ready")
            self.started = True
        for ack in acks:
            if ack["status"] == "accepted":
                lines.append(f"ACK  {ack['channel']} target={ack['applied']:g} id={ack['id'][:8]}")
            else:
                lines.append(f"REJ  {ack['channel']} {ack['reason']} id={ack['id'][:8]}")
        if commands and self.scenario == "stale":
            self.feedback_available = False
            lines.append("WARN Telemetry paused")
        sample = None
        if self.feedback_available:
            for channel in CHANNELS:
                self.readings[channel] += (self.targets[channel] - self.readings[channel]) * 0.18
            activity = {
                "heater": self.targets["temperature"] - self.readings["temperature"] > 0.05,
                "stirrer": self.readings["stirring"] > 0,
                "ph_control": abs(self.targets["ph"] - self.readings["ph"]) > 0.02,
            }
            outputs = "  ".join(f"{key}={'ON' if active else 'OFF'}" for key, active in activity.items())
            lines.append(
                f"DATA {self.readings['temperature']:.2f} °C  {self.readings['stirring']:.1f} RPM  "
                f"pH {self.readings['ph']:.2f}  |  {outputs}"
            )
            sample = {
                "sampled_at": request["sampled_at"],
                "readings": self.readings,
                "targets": self.targets,
                "target_command_ids": self.target_command_ids,
                "activity": activity,
            }
        return {"acks": acks, "sample": sample, "serial_lines": lines}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS, default="normal")
    controller = MockController(parser.parse_args().scenario)
    for line in sys.stdin:
        reply = controller.tick(json.loads(line))
        if reply is None:
            break
        print(json.dumps(reply, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
