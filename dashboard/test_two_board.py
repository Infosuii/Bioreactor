"""Tests for the synthetic two-board command demo (gateway + inert controller)."""

import json
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from gateway_link import HELLO, GatewayLink
from server import Dashboard
import two_board_sim as sim

ROOT = Path(__file__).resolve().parent.parent
IDS = [f"{n:x}" * 32 for n in range(1, 7)]
SCRIPT = [
    "HELLO?", "#poll",
    f"CMD {IDS[0]} temperature 31.5",
    f"CMD {IDS[1]} stirring 1001",
    f"CMD {IDS[2]} ph 6.25",
    f"CMD {IDS[2]} ph 6.3",
    "CMD nothex temperature 30",
    f"CMD {IDS[3]} oxygen 5",
    "#tick", "#poll", "#poll", "#tick", "#poll",
    f"CMD {IDS[4]} stirring 612.5",
    f"CMD {IDS[5]} ph 6.555",
    "#tick", "#poll",
]


def pump(dashboard, until, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        dashboard.simulate()
        state = dashboard.snapshot()
        if until(state):
            return state
        time.sleep(0.1)
    raise AssertionError(f"Condition not met: {dashboard.snapshot()}")


def fresh(state):
    return bool(state["history"]) and not state["stale"]


class FramesTest(unittest.TestCase):
    """Same golden vectors as firmware/test_command.cpp."""

    def test_golden_frames(self):
        self.assertEqual(sim.encode_command(0x01020304, 0, 3150),
                         bytes([0xC1, 4, 3, 2, 1, 0, 0x4E, 0x0C, 0x05]))
        self.assertEqual(sim.encode_ack(7, 1, 2, 1, 0),
                         bytes([0xA1, 7, 0, 0, 0, 1, 2, 1, 0, 0, 0x8A]))
        model = sim.InertModel()
        self.assertEqual(model.apply(1, 2, 650), (1, 2, sim.ACCEPTED, 0, 650))
        model.step()
        state = sim.encode_state(model.sequence, model.readings, model.targets, model.applied)
        self.assertEqual(state.hex(), "0201000000" "a70b4702b202" "b80b58028a02"
                                      "00000000" "00000000" "01000000" "d4")
        self.assertEqual(sim.decode_state(state)[3], [0, 0, 1])
        self.assertIsNone(sim.decode_snapshot(state[:sim.FRAME_SIZE]))

    def test_snapshot_matches_existing_wire_format(self):
        frame = sim.encode_snapshot(0x12345678, *sim.synthetic_sample(0x12345678))
        self.assertEqual(frame[:5], bytes([1, 0x78, 0x56, 0x34, 0x12]))
        self.assertIsNotNone(sim.decode_snapshot(frame))
        for i in range(len(frame)):
            corrupt = bytearray(frame)
            corrupt[i] ^= 1
            self.assertIsNone(sim.decode_snapshot(bytes(corrupt)))

    def test_model_rejects_replay_range_and_channel(self):
        model = sim.InertModel()
        self.assertEqual(model.apply(5, 0, 3100)[2], sim.ACCEPTED)
        self.assertEqual(model.apply(5, 0, 3200)[3], 2)
        self.assertEqual(model.apply(6, 0, 3600)[3], 1)
        self.assertEqual(model.apply(7, 3, 600)[3], 3)
        for _ in range(60):
            model.step()
        self.assertEqual(model.readings, [3100, 600, 700])


class TranscriptTest(unittest.TestCase):
    def test_python_transcript(self):
        lines = sim.run_transcript(SCRIPT)
        self.assertEqual(lines[:2], [HELLO, HELLO])
        self.assertEqual(lines[2], "LOG controller ok command-demo")
        acks = [line for line in lines if line.startswith(("ACK", "ERR"))]
        self.assertEqual(acks, [
            f"ACK {IDS[0]} 1 temperature accepted 31.50",
            f"ACK {IDS[1]} 2 stirring rejected out_of_range",
            f"ACK {IDS[2]} 3 ph accepted 6.25",
            f"ACK {IDS[2]} 0 ph rejected duplicate_id",
            "ERR malformed",
            f"ACK {IDS[3]} 0 oxygen rejected invalid_channel",
            f"ACK {IDS[4]} 4 stirring accepted 613",
            f"ACK {IDS[5]} 5 ph accepted 6.56",
        ])
        telemetry = [json.loads(line[4:]) for line in lines if line.startswith("TEL ")]
        self.assertEqual([sample["sequence"] for sample in telemetry], [0, 1, 2, 3])
        self.assertEqual(telemetry[1]["targets"], {"temperature": 31.5, "stirring": 600, "ph": 6.25})
        self.assertEqual(telemetry[1]["applied"], {"temperature": 1, "stirring": 0, "ph": 3})
        self.assertEqual(telemetry[3]["applied"]["stirring"], 4)

    def test_fault_transcripts(self):
        read_only = sim.run_transcript(SCRIPT, "read-only-controller")
        self.assertIn("LOG controller read-only snapshot only", read_only)
        self.assertIn(f"ACK {IDS[0]} 0 temperature rejected controller_unavailable", read_only)
        self.assertFalse(any('"applied"' in line for line in read_only))
        absent = sim.run_transcript(SCRIPT, "controller-absent")
        self.assertIn("LOG controller not responding", absent)
        self.assertFalse(any(line.startswith("TEL") for line in absent))
        no_ack = sim.run_transcript(SCRIPT, "no-ack")
        self.assertIn(f"ACK {IDS[0]} 1 temperature unconfirmed no_ack", no_ack)

    @unittest.skipUnless(shutil.which("c++"), "C++ compiler not available")
    def test_python_matches_firmware_cpp(self):
        with TemporaryDirectory() as directory:
            binary = Path(directory) / "test_command"
            subprocess.run(
                ["c++", "-std=c++11", "-Wall", "-Wextra", "-Werror",
                 "-I", str(ROOT / "firmware/libraries/WaterRigSnapshot/src"),
                 str(ROOT / "firmware/test_command.cpp"), "-o", str(binary)],
                check=True, capture_output=True)
            subprocess.run([str(binary)], check=True, capture_output=True)
            for scenario in ("normal", "read-only-controller", "controller-absent", "no-ack"):
                with self.subTest(scenario=scenario):
                    result = subprocess.run(
                        [str(binary), "--transcript", scenario], input="\n".join(SCRIPT) + "\n",
                        capture_output=True, text=True, check=True)
                    self.assertEqual(result.stdout.splitlines(), sim.run_transcript(SCRIPT, scenario))


class LinkTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "run.jsonl"

    def demo(self, link):
        self.addCleanup(link.close)
        return Dashboard(self.log, gateway=link)

    def events(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_round_trip_through_simulated_gateway(self):
        demo = self.demo(GatewayLink.simulated())
        state = pump(demo, fresh)
        self.assertEqual(state["controller"], "connected")
        self.assertEqual(state["link"], "two-board-sim")
        self.assertEqual(state["history"][-1]["source"], "synthetic-i2c")
        requested = {"temperature": 31.5, "stirring": 700, "ph": 6.25}
        sent = {key: demo.request({"channel": key, "value": value})
                for key, value in requested.items()}
        state = pump(demo, lambda s: all(s["commands"][k]["status"] != "pending" for k in requested))
        for key, value in requested.items():
            self.assertEqual(state["commands"][key]["status"], "accepted")
            self.assertEqual(state["commands"][key]["applied"], value)
        ids = {key: command["id"] for key, command in sent.items()}
        state = pump(demo, lambda s: s["history"][-1].get("target_command_ids") == ids)
        self.assertEqual(state["history"][-1]["targets"], requested)

        rejected = demo.request({"channel": "temperature", "value": 36})
        state = pump(demo, lambda s: s["commands"]["temperature"]["status"] != "pending")
        self.assertEqual(state["commands"]["temperature"]["status"], "rejected")
        self.assertEqual(state["commands"]["temperature"]["reason"], "Demo range is 25–35.")
        self.assertEqual(state["history"][-1]["targets"]["temperature"], 31.5)

        events = self.events()
        result = next(e for e in events if e["event"] == "command_result" and e["id"] == ids["ph"])
        self.assertEqual(result["status"], "accepted")
        self.assertIsInstance(result["i2c_sequence"], int)
        self.assertTrue(any(e["event"] == "telemetry" and
                            e.get("target_command_ids", {}).get("ph") == ids["ph"] for e in events))
        self.assertTrue(any(e["event"] == "command_result" and e["id"] == rejected["id"]
                            for e in events))
        serial = [line["text"] for line in state["serial"]]
        self.assertIn(f"> CMD {ids['ph']} ph 6.250000", serial)
        self.assertIn(f"ACK {ids['ph']} 3 ph accepted 6.25", serial)

    def test_read_only_controller_rejects_without_changing_targets(self):
        demo = self.demo(GatewayLink.simulated("read-only-controller"))
        pump(demo, fresh)
        demo.request({"channel": "ph", "value": 6})
        state = pump(demo, lambda s: s["commands"]["ph"]["status"] != "pending")
        self.assertEqual(state["commands"]["ph"]["status"], "rejected")
        self.assertIn("command-demo build", state["commands"]["ph"]["reason"])
        self.assertNotIn("target_command_ids", state["history"][-1])
        self.assertEqual(state["history"][-1]["targets"]["ph"], 7)

    def test_unacknowledged_command_is_reported_as_timed_out(self):
        demo = self.demo(GatewayLink.simulated("no-ack"))
        pump(demo, fresh)
        demo.request({"channel": "ph", "value": 6})
        state = pump(demo, lambda s: s["commands"]["ph"]["status"] != "pending")
        self.assertEqual(state["commands"]["ph"]["status"], "timed_out")
        self.assertEqual(state["history"][-1]["targets"]["ph"], 7)

    def test_gateway_disconnect(self):
        demo = self.demo(GatewayLink.simulated("disconnect"))
        pump(demo, fresh)
        demo.request({"channel": "ph", "value": 6})
        state = pump(demo, lambda s: s["controller"] == "disconnected")
        self.assertEqual(state["commands"]["ph"]["status"], "disconnected")
        with self.assertRaisesRegex(ValueError, "disconnected"):
            demo.request({"channel": "temperature", "value": 31})

    def test_no_commands_before_synthetic_handshake(self):
        written = []
        stop = Event()

        def read_line():
            stop.wait()
            return None

        link = GatewayLink("serial", read_line, written.append, stop.set)
        self.addCleanup(link.close)
        reply = link.exchange("2026-12-13T12:00:00+00:00",
                              [{"id": IDS[0], "channel": "ph", "requested": 6, "sequence": 1}])
        self.assertEqual(reply["acks"][0]["status"], "rejected")
        self.assertFalse(reply["connected"])
        self.assertFalse(any(line.startswith("CMD") for line in written))
        link.lines.put("HELLO some-other-device v9")
        link.lines.put('TEL {"sequence":1}')
        reply = link.exchange("2026-12-13T12:00:01+00:00", [])
        self.assertFalse(reply["connected"])
        self.assertIsNone(reply["sample"])

    def test_serial_transport_over_pseudo_terminal(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, slave)
        self.addCleanup(os.close, master)
        stop = Event()
        bus = sim.SimBus()
        gateway = sim.Gateway(bus, lambda text: os.write(master, (text + "\r\n").encode()))

        def device():
            # Stands in for the gateway board: Serial.println ends lines with CRLF.
            buffer, polls = b"", 0
            while not stop.is_set():
                if select.select([master], [], [], 0.05)[0]:
                    buffer += os.read(master, 512)
                    while b"\n" in buffer:
                        line, buffer = buffer.split(b"\n", 1)
                        gateway.handle_line(line.decode().rstrip("\r"))
                polls += 1
                if polls % 5 == 0:
                    bus.tick()
                    gateway.poll()

        link = GatewayLink.serial(os.ttyname(slave))
        worker = Thread(target=device, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(stop.set)
        demo = self.demo(link)
        pump(demo, fresh)
        command = demo.request({"channel": "stirring", "value": 750})
        state = pump(demo, lambda s: s["history"][-1].get("target_command_ids", {}).get("stirring")
                     == command["id"])
        self.assertEqual(state["commands"]["stirring"]["applied"], 750)
        self.assertEqual(state["link"], "serial")


class EntryPointTest(unittest.TestCase):
    """Drive the real dashboard entry point over HTTP."""

    def start(self, *args):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "run.jsonl"
        stderr = (Path(directory.name) / "stderr.txt").open("w")
        self.addCleanup(stderr.close)
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "dashboard/server.py"), "--port", "0",
             "--log", str(self.log), *args],
            stdout=subprocess.PIPE, stderr=stderr, text=True, cwd=directory.name)
        self.addCleanup(process.stdout.close)
        self.addCleanup(lambda: process.poll() is None and (process.kill(), process.wait()))
        return process

    def call(self, path, payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(self.base + path, data=data,
                          headers={"Content-Type": "application/json"} if data else {})
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()

    def state(self):
        return json.loads(self.call("/api/state")[1])

    def wait(self, until, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = self.state()
            if until(state):
                return state
            time.sleep(0.2)
        raise AssertionError(f"Condition not met: {self.state()}")

    def test_dashboard_round_trip_via_two_board_simulation(self):
        process = self.start("--mode", "demo", "--demo-link", "two-board-sim")
        banner = process.stdout.readline()
        self.assertIn("two-board-sim link", banner)
        self.base = re.search(r"http://127\.0\.0\.1:\d+", banner).group(0)
        status, html = self.call("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Target control", html)
        self.assertEqual(self.call("/assets/dashboard.js")[0], 200)
        self.wait(fresh)
        status, body = self.call("/api/targets", {"channel": "temperature", "value": 31.5})
        self.assertEqual(status, 200)
        command = json.loads(body)
        state = self.wait(lambda s: s["history"][-1].get("target_command_ids", {})
                          .get("temperature") == command["id"])
        self.assertEqual(state["commands"]["temperature"]["status"], "accepted")
        self.assertEqual(state["commands"]["temperature"]["applied"], 31.5)
        self.assertEqual(state["history"][-1]["targets"]["temperature"], 31.5)
        status, body = self.call("/api/targets", {"channel": "temperature", "value": 36})
        rejected = json.loads(body)
        state = self.wait(lambda s: s["commands"]["temperature"]["id"] == rejected["id"]
                          and s["commands"]["temperature"]["status"] == "rejected")
        self.assertEqual(state["history"][-1]["targets"]["temperature"], 31.5)

        process.send_signal(signal.SIGINT)
        self.assertEqual(process.wait(timeout=5), 0)
        events = [json.loads(line) for line in self.log.read_text().splitlines()]
        trace = [e["event"] for e in events if e.get("id") == command["id"]
                 or command["id"] in e.get("target_command_ids", {}).values()]
        self.assertEqual(trace[:3], ["command_requested", "command_result", "telemetry"])

    def test_cli_keeps_command_paths_opt_in(self):
        for args in (["--mode", "live", "--demo-link", "two-board-sim"],
                     ["--mode", "demo", "--demo-link", "serial"],
                     ["--mode", "demo", "--gateway-port", "/dev/null"],
                     ["--mode", "demo", "--demo-link", "two-board-sim", "--demo-scenario", "stale"],
                     ["--mode", "demo", "--demo-link", "serial", "--gateway-port",
                      "/nonexistent/water-rig-gateway"]):
            with self.subTest(args=args):
                process = self.start(*args)
                self.assertEqual(process.wait(timeout=5), 2)


if __name__ == "__main__":
    unittest.main()
