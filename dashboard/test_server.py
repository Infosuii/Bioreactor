from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from mock_controller import MockController, MockControllerGateway
from server import Dashboard, Handler, timestamp


class DashboardTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "run.jsonl"
        self.now = 1_800_000_000

    def demo(self, scenario="normal"):
        gateway = MockControllerGateway(scenario)
        self.addCleanup(gateway.close)
        return Dashboard(self.log, clock=lambda: self.now, gateway=gateway)

    def events(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def sample(self):
        return {"sampled_at": timestamp(self.now),
                "readings": {"temperature": 29.8, "stirring": 580, "ph": 5.12},
                "targets": {"temperature": 30, "stirring": 600, "ph": 5}}

    def test_demo_round_trip_for_each_channel(self):
        demo = self.demo()
        demo.simulate()
        original = demo.snapshot()["history"][-1]["targets"]
        requested = {"temperature": 31, "stirring": 700, "ph": 5.5}
        pending = {key: demo.request({"channel": key, "value": val})
                   for key, val in requested.items()}
        self.assertEqual(demo.snapshot()["history"][-1]["targets"], original)
        self.assertTrue(all(command["status"] == "pending" for command in pending.values()))
        self.now += 1
        demo.simulate()
        state = demo.snapshot()
        self.assertEqual(state["history"][-1]["targets"], requested)
        ids = {key: command["id"] for key, command in pending.items()}
        self.assertEqual(state["history"][-1]["target_command_ids"], ids)
        telemetry = [entry for entry in self.events() if entry["event"] == "telemetry"]
        self.assertEqual(telemetry[-1]["target_command_ids"], ids)
        for key, value in requested.items():
            command = state["commands"][key]
            self.assertEqual(command["applied"], value)
            self.assertEqual(command["status"], "accepted")
            self.assertEqual(command["id"], pending[key]["id"])
            self.assertNotEqual(state["history"][-1]["readings"][key], value)
        self.assertEqual([entry["event"] for entry in self.events()],
                         ["telemetry", "serial", *["command_requested"] * 3,
                          *["command_result"] * 3, "telemetry", "serial"])
        self.assertEqual(state["history"][-1]["activity"],
                         {"heater": True, "stirrer": True, "ph_control": True})
        self.assertTrue(any("ACK  temperature target=31" in line["text"] for line in state["serial"]))

    def test_rejected_duplicate_and_stale_requests(self):
        demo = self.demo()
        demo.simulate()
        command = {"channel": "stirring", "value": 1001}
        demo.request(command)
        with self.assertRaisesRegex(ValueError, "already pending"):
            demo.request(command)
        self.now += 1
        demo.simulate()
        state = demo.snapshot()
        self.assertEqual(state["commands"]["stirring"]["status"], "rejected")
        self.assertEqual(state["history"][-1]["targets"]["stirring"], 600)
        self.now += 5
        self.assertTrue(demo.snapshot()["stale"])
        with self.assertRaisesRegex(ValueError, "fresh telemetry"):
            demo.request(command)

    def test_expired_request_cannot_change_demo_target(self):
        demo = self.demo()
        demo.simulate()
        demo.request({"channel": "ph", "value": 6})
        self.now += 5
        demo.simulate()
        state = demo.snapshot()
        self.assertEqual(state["commands"]["ph"]["status"], "timed_out")
        self.assertEqual(state["history"][-1]["targets"]["ph"], 5)

    def test_mock_rejects_bad_id_and_replayed_commands(self):
        mock = MockController("normal")
        command = {"id": "a" * 32, "channel": "temperature", "requested": 31, "sequence": 4}
        self.assertEqual(mock.apply({**command, "id": "invalid"})["status"], "rejected")
        self.assertEqual(mock.apply(command)["status"], "accepted")
        self.assertEqual(mock.apply({**command, "requested": 33})["status"], "rejected")
        self.assertEqual(mock.apply({**command, "id": "b" * 32, "sequence": 3})["status"], "rejected")
        self.assertEqual(mock.targets["temperature"], 31)

    def test_silent_controller_times_out_with_fresh_telemetry(self):
        demo = self.demo("timeout")
        demo.simulate()
        requested = demo.request({"channel": "ph", "value": 6})
        self.now += 1
        demo.simulate()
        self.assertEqual(demo.snapshot()["commands"]["ph"]["status"], "pending")
        self.now += 4
        demo.simulate()
        state = demo.snapshot()
        self.assertEqual(state["controller"], "connected")
        self.assertFalse(state["stale"])
        self.assertEqual(state["commands"]["ph"]["status"], "timed_out")
        self.assertEqual(state["commands"]["ph"]["id"], requested["id"])
        self.assertNotIn("applied", state["commands"]["ph"])
        self.assertEqual(state["history"][-1]["targets"]["ph"], 5)

    def test_controller_disconnect_resolves_pending_and_blocks_new_requests(self):
        demo = self.demo("disconnect")
        demo.simulate()
        requested = demo.request({"channel": "ph", "value": 6})
        self.now += 1
        demo.simulate()
        state = demo.snapshot()
        self.assertEqual(state["controller"], "disconnected")
        self.assertEqual(state["commands"]["ph"]["status"], "disconnected")
        self.assertEqual(self.events()[-1]["id"], requested["id"])
        self.assertEqual(state["history"][-1]["targets"]["ph"], 5)
        self.assertFalse(state["stale"])
        with self.assertRaisesRegex(ValueError, "controller is disconnected"):
            demo.request({"channel": "temperature", "value": 32})
        self.now += 4
        demo.simulate()
        self.assertTrue(demo.snapshot()["stale"])
        self.assertEqual(len(demo.snapshot()["history"]), 1)

    def test_acknowledgement_does_not_manufacture_fresh_feedback(self):
        demo = self.demo("stale")
        demo.simulate()
        command = demo.request({"channel": "ph", "value": 6})
        self.now += 1
        demo.simulate()
        self.now += 4
        demo.simulate()
        state = demo.snapshot()
        self.assertEqual(state["controller"], "connected")
        self.assertTrue(state["stale"])
        self.assertEqual(state["commands"]["ph"]["id"], command["id"])
        self.assertEqual(state["commands"]["ph"]["applied"], 6)
        self.assertEqual(state["history"][-1]["targets"]["ph"], 5)
        self.assertNotIn("target_command_ids", state["history"][-1])
        with self.assertRaisesRegex(ValueError, "fresh telemetry"):
            demo.request({"channel": "ph", "value": 7})

    def test_live_http_telemetry_and_read_only_behavior(self):
        live = Dashboard(self.log, "live", clock=lambda: self.now)
        server = SimpleNamespace(server_port=8080, dashboard=live)

        def send(method, path, payload=None, headers=None):
            body = json.dumps(payload).encode() if payload is not None else b""
            request_headers = {"Host": "127.0.0.1:8080", "Content-Length": len(body),
                               "Content-Type": "application/json", **(headers or {})}
            lines = [f"{method} {path} HTTP/1.0"]
            lines.extend(f"{key}: {value}" for key, value in request_headers.items())
            request = BytesIO(("\r\n".join(lines) + "\r\n\r\n").encode() + body)
            response = BytesIO()

            class TestHandler(Handler):
                def setup(self):
                    self.rfile = request
                    self.wfile = response

                def finish(self):
                    pass

                def log_message(self, *args):
                    pass

            TestHandler(None, ("127.0.0.1", 0), server)
            headers, content = response.getvalue().split(b"\r\n\r\n", 1)
            return int(headers.split()[1]), content

        status, html = send("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Bioreactor dashboard", html)
        self.assertIn(b"/assets/dashboard.js", html)
        self.assertEqual(send("GET", "/assets/dashboard.js")[0], 200)
        self.assertEqual(send("GET", "/assets/vessel.js")[0], 200)
        self.assertEqual(send("GET", "/assets/serial-monitor.js")[0], 200)
        self.assertEqual(send("GET", "/assets/fonts/geist.woff2")[0], 200)
        self.assertEqual(send("GET", "/assets/../server.py")[0], 404)
        self.assertTrue(json.loads(send("GET", "/api/state")[1])["stale"])
        self.assertEqual(send("POST", "/api/telemetry", self.sample())[0], 200)
        self.assertEqual(send("POST", "/api/telemetry", self.sample())[0], 400)
        self.assertEqual(send("POST", "/api/targets", {"channel": "ph", "value": 6})[0], 403)
        self.assertEqual(send("GET", "/api/state", headers={"Host": "other.local"})[0], 403)
        state = json.loads(send("GET", "/api/state")[1])
        self.assertFalse(state["stale"])
        self.assertEqual(state["history"], [self.sample()])
        self.assertEqual(len(self.events()), 1)
        self.assertEqual(send("POST", "/api/serial", {"lines": ["STARTUP", "TEMP 29.80"]})[0], 200)
        self.assertEqual(send("POST", "/api/serial", {"lines": ["ok", "broken\nline"]})[0], 400)
        serial = json.loads(send("GET", "/api/state")[1])["serial"]
        self.assertEqual([line["text"] for line in serial], ["STARTUP", "TEMP 29.80"])
        self.assertEqual([line["id"] for line in serial], [1, 2])
        self.assertEqual(self.events()[-1]["source"], "arduino")
        self.now += 5
        self.assertTrue(json.loads(send("GET", "/api/state")[1])["stale"])

    def test_bad_telemetry_is_not_logged(self):
        live = Dashboard(self.log, "live", clock=lambda: self.now)
        for invalid in (float("nan"), float("inf"), True, "500"):
            sample = self.sample()
            sample["readings"]["stirring"] = invalid
            with self.assertRaises(ValueError):
                live.ingest(sample)
        with self.assertRaisesRegex(ValueError, "future"):
            live.ingest({**self.sample(), "sampled_at": timestamp(self.now + 10)})
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            live.ingest({**self.sample(), "sampled_at": "2026-12-01T00:00:00"})
        with self.assertRaisesRegex(ValueError, "Activity flags"):
            live.ingest({**self.sample(), "activity": {"heater": 1}})
        self.assertEqual(live.snapshot()["history"], [])
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
