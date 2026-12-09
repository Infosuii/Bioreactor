"""Run the demo controller over private JSON Lines pipes."""

import argparse
import json
from pathlib import Path
from queue import Empty, Queue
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

    def apply(self, command):
        channel, value = command["channel"], command["requested"]
        result = {"id": command["id"], "channel": channel}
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
        if commands and self.scenario == "stale":
            self.feedback_available = False
        sample = None
        if self.feedback_available:
            for channel in CHANNELS:
                self.readings[channel] += (self.targets[channel] - self.readings[channel]) * 0.18
            sample = {
                "sampled_at": request["sampled_at"],
                "readings": self.readings,
                "targets": self.targets,
                "target_command_ids": self.target_command_ids,
            }
        return {"acks": acks, "sample": sample}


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
