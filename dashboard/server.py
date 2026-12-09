"""Local operator dashboard for the Challenge 2 water teaching rig."""

import argparse
from collections import deque
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import math
import os
from pathlib import Path
from threading import Event, Lock, Thread
import time
from uuid import uuid4


CHANNELS = ("temperature", "stirring", "ph")
DEMO_LIMITS = dict(zip(CHANNELS, ((25, 35), (500, 1000), (3, 7))))
STALE_AFTER = 5
HISTORY_LENGTH = 300


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


class ModeError(Exception):
    pass


class Dashboard:
    def __init__(self, log_path, mode="demo", clock=time.time):
        self.log_path = log_path
        self.mode = mode
        self.clock = clock
        self.lock = Lock()
        self.history = deque(maxlen=HISTORY_LENGTH)
        self.commands = {}
        self.sample_time = None
        self.targets = dict(zip(CHANNELS, (30, 600, 5)))
        self.readings = dict(self.targets)

    def _log(self, event, **fields):
        with self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"event": event, "recorded_at": timestamp(self.clock()),
                                     **fields}, allow_nan=False) + "\n")

    def _record(self, captured, readings, targets):
        if not isinstance(captured, str):
            raise ValueError("Provide a timezone-aware sampled_at timestamp.")
        if captured.endswith("Z"):
            captured = captured[:-1] + "+00:00"
        sample = datetime.fromisoformat(captured)
        if sample.tzinfo is None:
            raise ValueError("Provide a timezone-aware sampled_at timestamp.")
        seconds = sample.timestamp()
        if seconds > self.clock() + 1:
            raise ValueError("Sample timestamp is in the future.")
        if self.sample_time is not None and seconds <= self.sample_time:
            raise ValueError("Sample must be newer than the latest reading.")
        for values in (readings, targets):
            if not isinstance(values, dict) or set(values) != set(CHANNELS):
                raise ValueError("Include readings and applied targets for all three channels.")
            if not all(number(value) for value in values.values()):
                raise ValueError("Readings and applied targets must be finite numbers.")
        entry = {"sampled_at": timestamp(seconds), "readings": readings, "targets": targets}
        self._log("telemetry", **entry)
        self.sample_time = seconds
        self.history.append(entry)

    def ingest(self, payload):
        if self.mode != "live":
            raise ModeError("External telemetry is available in live mode.")
        with self.lock:
            self._record(payload.get("sampled_at"), payload.get("readings"), payload.get("targets"))

    def _stale(self):
        return self.sample_time is None or self.clock() - self.sample_time >= STALE_AFTER

    def snapshot(self):
        with self.lock:
            return {"mode": self.mode, "stale": self._stale(), "history": list(self.history),
                    "commands": dict(self.commands)}

    def request(self, payload):
        if self.mode != "demo":
            raise ModeError("Live mode accepts telemetry only.")
        channel, value = payload.get("channel"), payload.get("value")
        if not isinstance(channel, str) or channel not in CHANNELS or not number(value):
            raise ValueError("Choose a channel and enter a finite number.")
        with self.lock:
            if self._stale():
                raise ValueError("Wait for fresh telemetry before requesting a target.")
            if self.commands.get(channel, {}).get("status") == "pending":
                raise ValueError("A request for this channel is already pending.")
            command = {"id": uuid4().hex, "channel": channel, "requested": value,
                       "status": "pending", "requested_at": timestamp(self.clock())}
            self._log("command_requested", **command)
            self.commands[channel] = command
            return command

    def simulate(self):
        with self.lock:
            now = self.clock()
            for channel, command in self.commands.items():
                if command["status"] != "pending":
                    continue
                elapsed = now - datetime.fromisoformat(command["requested_at"]).timestamp()
                lower, upper = DEMO_LIMITS[channel]
                value = command["requested"]
                if elapsed >= STALE_AFTER:
                    result = {"status": "timed_out", "reason": "No response before timeout."}
                elif lower <= value <= upper:
                    result = {"status": "accepted", "applied": value}
                else:
                    result = {"status": "rejected", "reason": f"Demo range is {lower}–{upper}."}
                completed = {**command, **result, "resolved_at": timestamp(now)}
                self._log("command_result", **completed)
                self.commands[channel] = completed
                if result["status"] == "accepted":
                    self.targets[channel] = value

            for channel in CHANNELS:
                distance = self.targets[channel] - self.readings[channel]
                self.readings[channel] += distance * 0.18
            self._record(timestamp(now), dict(self.readings), dict(self.targets))


class Handler(BaseHTTPRequestHandler):
    def _reply(self, status, body, content_type="application/json"):
        if isinstance(body, dict):
            body = json.dumps(body, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _local_host(self):
        allowed = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") == allowed:
            return True
        self._reply(HTTPStatus.FORBIDDEN, {"error": f"Open http://{allowed}/."})
        return False

    def do_GET(self):
        if not self._local_host():
            return
        if self.path == "/":
            html = Path(__file__).with_name("index.html").read_bytes()
            self._reply(HTTPStatus.OK, html, "text/html; charset=utf-8")
        elif self.path == "/api/state":
            self._reply(HTTPStatus.OK, self.server.dashboard.snapshot())
        else:
            self._reply(HTTPStatus.NOT_FOUND, {"error": "Unknown path."})

    def do_POST(self):
        if not self._local_host():
            return
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{self.headers['Host']}":
            self._reply(HTTPStatus.FORBIDDEN, {"error": "Invalid origin."})
            return
        routes = {"/api/targets": self.server.dashboard.request,
                  "/api/telemetry": self.server.dashboard.ingest}
        if self.path not in routes:
            self._reply(HTTPStatus.NOT_FOUND, {"error": "Unknown path."})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384 or self.headers.get_content_type() != "application/json":
                raise ValueError("Send a JSON object of up to 16 KiB.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("Send a JSON object.")
            result = routes[self.path](payload) or {"recorded": True}
        except ModeError as error:
            self._reply(HTTPStatus.FORBIDDEN, {"error": str(error)})
        except (ValueError, OverflowError) as error:
            self._reply(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except OSError:
            self._reply(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "Unable to write the data log."})
        else:
            self._reply(HTTPStatus.OK, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("demo", "live"), default="demo")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--mqtt-host", help="TLS broker for live telemetry")
    parser.add_argument("--mqtt-topic", help="Exact topic carrying rig telemetry")
    parser.add_argument("--mqtt-port", type=int, default=8883)
    parser.add_argument("--mqtt-ca", help="Optional CA certificate for the broker")
    args = parser.parse_args()
    if args.mqtt_host or args.mqtt_topic or args.mqtt_ca:
        if args.mode != "live" or not (args.mqtt_host and args.mqtt_topic):
            parser.error("MQTT requires live mode, a broker host and an exact telemetry topic.")
    log_path = args.log or Path(f"dashboard-{args.mode}.jsonl")
    log_path.touch()
    dashboard = Dashboard(log_path, args.mode)
    stop = Event()

    def demo_loop():
        while not stop.wait(1):
            try:
                dashboard.simulate()
            except (OSError, ValueError) as error:
                print(f"Demo sample failed: {error}", flush=True)

    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.dashboard = dashboard
        mqtt_client = None
        if args.mqtt_host:
            from mqtt_telemetry import start_mqtt

            logging.basicConfig(level=logging.INFO)
            try:
                mqtt_client = start_mqtt(
                    dashboard, args.mqtt_host, args.mqtt_port, args.mqtt_topic, args.mqtt_ca,
                    os.environ.get("BIOREACTOR_MQTT_USERNAME"),
                    os.environ.get("BIOREACTOR_MQTT_PASSWORD"),
                )
            except ImportError:
                parser.error("Install the dependencies in dashboard/requirements-mqtt.txt.")
            except (OSError, ValueError) as error:
                parser.error(str(error))
        if args.mode == "demo":
            dashboard.simulate()
            worker = Thread(target=demo_loop, daemon=True)
            worker.start()
        print(f"Open http://127.0.0.1:{server.server_port}/ ({args.mode} mode)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            if mqtt_client is not None:
                mqtt_client.disconnect()
                mqtt_client.loop_stop()
            if args.mode == "demo":
                worker.join()


if __name__ == "__main__":
    main()
