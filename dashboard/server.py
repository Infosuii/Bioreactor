"""Local operator dashboard for the Challenge 2 water teaching rig."""

import argparse
from collections import deque
from contextlib import nullcontext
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

from gateway_link import GatewayLink
from mock_controller import CHANNELS, SCENARIOS, MockControllerGateway
import two_board_sim

STALE_AFTER = 5
COMMAND_TIMEOUT = 5
HISTORY_LENGTH = 300
SERIAL_HISTORY_LENGTH = 180
ACTIVITY_CHANNELS = {"heater", "stirrer", "ph_control"}
ASSETS = {
    "dashboard.css",
    "dashboard.js",
    "trend.js",
    "fonts/geist.woff2",
    "fonts/geist-mono.woff2",
    "registry/feedback/connection-status.js",
    "vessel.js",
    "vessel.webp",
    "serial-monitor.js",
    "registry/motion/number-flow.js",
    "registry/motion/presence-transition.js",
    "themes/water-rig.css",
}
ASSET_TYPES = {
    ".webp": "image/webp",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".woff2": "font/woff2",
}


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


class ModeError(Exception):
    pass


class Dashboard:
    def __init__(self, log_path, mode="demo", clock=time.time, gateway=None):
        if mode == "demo" and gateway is None:
            raise ValueError("Demo mode requires a mock controller gateway.")
        self.log_path = log_path
        self.mode = mode
        self.clock = clock
        self.gateway = gateway
        self.lock = Lock()
        self.history = deque(maxlen=HISTORY_LENGTH)
        self.serial = deque(maxlen=SERIAL_HISTORY_LENGTH)
        self.serial_sequence = 0
        self.commands = {}
        self.outbox = []
        self.controller_status = "starting"
        self.mqtt_status = None
        self.command_sequence = 0
        self.sample_time = None

    def _log(self, event, **fields):
        with self.log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"event": event, "recorded_at": timestamp(self.clock()),
                                     **fields}, allow_nan=False) + "\n")

    def _record(self, sampled_at, readings, targets, target_command_ids=None, activity=None,
                sequence=None, source=None):
        if not isinstance(sampled_at, str):
            raise ValueError("Provide a timezone-aware sampled_at timestamp.")
        if sampled_at.endswith("Z"):
            sampled_at = sampled_at[:-1] + "+00:00"
        sample = datetime.fromisoformat(sampled_at)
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
        if sequence is not None:
            if type(sequence) is not int or not 0 <= sequence < 2**32:
                raise ValueError("Sequence must be an unsigned 32-bit integer.")
            entry["sequence"] = sequence
        if source is not None:
            if source != "synthetic-i2c":
                raise ValueError("Unknown telemetry source.")
            entry["source"] = source
        if activity is not None:
            if (not isinstance(activity, dict) or not activity.keys() <= ACTIVITY_CHANNELS
                    or any(type(active) is not bool for active in activity.values())):
                raise ValueError("Activity flags must be booleans for heater, stirrer or ph_control.")
            entry["activity"] = activity
        if target_command_ids:
            entry["target_command_ids"] = target_command_ids
        self._log("telemetry", **entry)
        self.sample_time = seconds
        self.history.append(entry)

    def ingest(self, payload):
        if self.mode != "live":
            raise ModeError("External telemetry is available in live mode.")
        with self.lock:
            self._record(payload.get("sampled_at"), payload.get("readings"), payload.get("targets"),
                         activity=payload.get("activity"), sequence=payload.get("sequence"),
                         source=payload.get("source"))

    def set_mqtt_status(self, status):
        with self.lock:
            self.mqtt_status = status

    def _record_serial(self, lines, source):
        if not lines:
            return
        self._log("serial", source=source, lines=lines)
        received_at = timestamp(self.clock())
        for line in lines:
            self.serial_sequence += 1
            self.serial.append({"id": self.serial_sequence, "received_at": received_at, "text": line})

    def ingest_serial(self, payload):
        if self.mode != "live":
            raise ModeError("External serial output is available in live mode.")
        lines = payload.get("lines")
        if not isinstance(lines, list) or not 1 <= len(lines) <= 12 or any(
            not isinstance(line, str) or not 1 <= len(line) <= 512 or "\n" in line or "\r" in line
            for line in lines
        ):
            raise ValueError("Send 1–12 serial lines of up to 512 characters each.")
        with self.lock:
            self._record_serial(lines, "arduino")

    def _stale(self):
        return self.sample_time is None or self.clock() - self.sample_time >= STALE_AFTER

    def snapshot(self):
        with self.lock:
            state = {"mode": self.mode, "stale": self._stale(), "history": list(self.history),
                     "commands": dict(self.commands), "serial": list(self.serial)}
            if self.mode == "demo":
                state["controller"] = self.controller_status
                state["link"] = getattr(self.gateway, "kind", "mock")
            if self.mqtt_status is not None:
                state["mqtt"] = self.mqtt_status
            return state

    def request(self, payload):
        if self.mode != "demo":
            raise ModeError("Live mode accepts telemetry only.")
        channel, value = payload.get("channel"), payload.get("value")
        if not isinstance(channel, str) or channel not in CHANNELS or not number(value):
            raise ValueError("Choose a channel and enter a finite number.")
        with self.lock:
            if self.controller_status == "disconnected":
                raise ValueError("The demo controller is disconnected.")
            if self._stale():
                raise ValueError("Wait for fresh telemetry before requesting a target.")
            if self.commands.get(channel, {}).get("status") == "pending":
                raise ValueError("A request for this channel is already pending.")
            command = {"id": uuid4().hex, "channel": channel, "requested": value,
                       "sequence": self.command_sequence + 1,
                       "status": "pending", "requested_at": timestamp(self.clock())}
            self._log("command_requested", **command)
            self.command_sequence = command["sequence"]
            self.commands[channel] = command
            self.outbox.append(command)
            return command

    def _finish(self, command, **result):
        completed = {**command, **result, "resolved_at": timestamp(self.clock())}
        self._log("command_result", **completed)
        self.commands[command["channel"]] = completed

    def _expire_commands(self, now):
        for command in self.commands.values():
            if command["status"] != "pending":
                continue
            deadline = datetime.fromisoformat(command["requested_at"]).timestamp() + COMMAND_TIMEOUT
            if now >= deadline:
                self._finish(command, status="timed_out", reason="No acknowledgement before timeout.")

    def simulate(self):
        with self.lock:
            now = self.clock()
            self._expire_commands(now)
            if self.controller_status == "disconnected":
                return
            outgoing = [command for command in self.outbox
                        if self.commands[command["channel"]] is command]
            self.outbox.clear()
        try:
            reply = self.gateway.exchange(timestamp(now), outgoing)
        except (ConnectionError, TimeoutError) as error:
            status = "timed_out" if isinstance(error, TimeoutError) else "disconnected"
            with self.lock:
                self.controller_status = "disconnected"
                self.outbox.clear()
                for command in self.commands.values():
                    if command["status"] == "pending":
                        self._finish(command, status=status, reason=str(error))
            return

        with self.lock:
            self.controller_status = "connected" if reply.get("connected", True) else "starting"
            self._expire_commands(self.clock())
            for ack in reply["acks"]:
                command = self.commands.get(ack["channel"])
                if command and command["status"] == "pending" and command["id"] == ack["id"]:
                    self._finish(command, **ack)
            if reply["sample"] is not None:
                self._record(**reply["sample"])
            self._record_serial(reply["serial_lines"], "mock")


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
        elif self.path.startswith("/assets/") and (asset := self.path.removeprefix("/assets/")) in ASSETS:
            path = Path(__file__).with_name("assets") / asset
            self._reply(HTTPStatus.OK, path.read_bytes(), ASSET_TYPES[path.suffix])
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
                  "/api/telemetry": self.server.dashboard.ingest,
                  "/api/serial": self.server.dashboard.ingest_serial}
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
    parser.add_argument("--demo-link", choices=("mock", "two-board-sim", "serial"), default="mock",
                        help="Demo command path: one mock process, a simulated gateway and inert "
                             "controller, or a gateway running the command-demo build over USB")
    parser.add_argument("--gateway-port", help="USB serial device for --demo-link serial")
    parser.add_argument("--demo-scenario", choices=sorted({*SCENARIOS, *two_board_sim.SCENARIOS}),
                        help="Demo controller behaviour")
    parser.add_argument("--mqtt-host", help="TLS broker for live telemetry")
    parser.add_argument("--mqtt-topic", help="Exact topic carrying rig telemetry")
    parser.add_argument("--mqtt-port", type=int, default=8883)
    parser.add_argument("--mqtt-ca", help="Optional CA certificate for the broker")
    args = parser.parse_args()
    if args.mode != "demo" and (args.demo_scenario or args.demo_link != "mock" or args.gateway_port):
        parser.error("--demo-link, --demo-scenario and --gateway-port require demo mode.")
    if (args.demo_link == "serial") != bool(args.gateway_port):
        parser.error("--demo-link serial and --gateway-port go together.")
    scenarios = {"mock": SCENARIOS, "two-board-sim": two_board_sim.SCENARIOS, "serial": ()}
    if args.demo_scenario and args.demo_scenario not in scenarios[args.demo_link]:
        parser.error(f"--demo-scenario {args.demo_scenario} is not available for "
                     f"--demo-link {args.demo_link}.")
    if args.mqtt_host or args.mqtt_topic or args.mqtt_ca:
        if args.mode != "live" or not (args.mqtt_host and args.mqtt_topic):
            parser.error("MQTT requires live mode, a broker host and an exact telemetry topic.")
    log_path = args.log or Path(f"dashboard-{args.mode}.jsonl")
    log_path.touch()
    stop = Event()

    def demo_loop(dashboard):
        while not stop.wait(1):
            try:
                dashboard.simulate()
            except (OSError, ValueError) as error:
                print(f"Demo sample failed: {error}", flush=True)

    def open_link():
        if args.mode != "demo":
            return nullcontext()
        if args.demo_link == "two-board-sim":
            return GatewayLink.simulated(args.demo_scenario or "normal")
        if args.demo_link == "serial":
            try:
                return GatewayLink.serial(args.gateway_port)
            except OSError as error:
                parser.error(f"Cannot open {args.gateway_port}: {error.strerror or error}")
        return MockControllerGateway(args.demo_scenario or "normal")

    with (
        ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server,
        open_link() as gateway,
    ):
        dashboard = Dashboard(log_path, args.mode, gateway=gateway)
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
            worker = Thread(target=demo_loop, args=(dashboard,), daemon=True)
            worker.start()
        link = f", {args.demo_link} link" if args.mode == "demo" else ""
        print(f"Open http://127.0.0.1:{server.server_port}/ ({args.mode} mode{link})", flush=True)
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
