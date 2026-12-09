from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from server import Dashboard, Handler, timestamp


class DashboardTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "run.jsonl"
        self.now = 1_800_000_000
        self.demo = Dashboard(self.log, clock=lambda: self.now)

    def events(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def sample(self):
        return {"sampled_at": timestamp(self.now),
                "readings": {"temperature": 29.8, "stirring": 580, "ph": 5.12},
                "targets": {"temperature": 30, "stirring": 600, "ph": 5}}

    def test_demo_round_trip_for_each_channel(self):
        self.demo.simulate()
        original = self.demo.snapshot()["history"][-1]["targets"]
        requested = {"temperature": 31, "stirring": 700, "ph": 5.5}
        pending = {key: self.demo.request({"channel": key, "value": val})
                   for key, val in requested.items()}
        self.assertEqual(self.demo.snapshot()["history"][-1]["targets"], original)
        self.assertTrue(all(command["status"] == "pending" for command in pending.values()))
        self.now += 1
        self.demo.simulate()
        state = self.demo.snapshot()
        self.assertEqual(state["history"][-1]["targets"], requested)
        for key, value in requested.items():
            command = state["commands"][key]
            self.assertEqual(command["applied"], value)
            self.assertEqual(command["status"], "accepted")
            self.assertEqual(command["id"], pending[key]["id"])
            self.assertNotEqual(state["history"][-1]["readings"][key], value)
        self.assertEqual([entry["event"] for entry in self.events()],
                         ["telemetry", *["command_requested"] * 3, *["command_result"] * 3,
                          "telemetry"])

    def test_rejected_duplicate_and_stale_requests(self):
        self.demo.simulate()
        command = {"channel": "stirring", "value": 1001}
        self.demo.request(command)
        with self.assertRaisesRegex(ValueError, "already pending"):
            self.demo.request(command)
        self.now += 1
        self.demo.simulate()
        state = self.demo.snapshot()
        self.assertEqual(state["commands"]["stirring"]["status"], "rejected")
        self.assertEqual(state["history"][-1]["targets"]["stirring"], 600)
        self.now += 5
        self.assertTrue(self.demo.snapshot()["stale"])
        with self.assertRaisesRegex(ValueError, "fresh telemetry"):
            self.demo.request(command)

    def test_expired_request_cannot_change_demo_target(self):
        self.demo.simulate()
        self.demo.request({"channel": "ph", "value": 6})
        self.now += 5
        self.demo.simulate()
        state = self.demo.snapshot()
        self.assertEqual(state["commands"]["ph"]["status"], "timed_out")
        self.assertEqual(state["history"][-1]["targets"]["ph"], 5)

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
        self.assertTrue(json.loads(send("GET", "/api/state")[1])["stale"])
        self.assertEqual(send("POST", "/api/telemetry", self.sample())[0], 200)
        self.assertEqual(send("POST", "/api/telemetry", self.sample())[0], 400)
        self.assertEqual(send("POST", "/api/targets", {"channel": "ph", "value": 6})[0], 403)
        self.assertEqual(send("GET", "/api/state", headers={"Host": "other.local"})[0], 403)
        state = json.loads(send("GET", "/api/state")[1])
        self.assertFalse(state["stale"])
        self.assertEqual(state["history"], [self.sample()])
        self.assertEqual(len(self.events()), 1)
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
        self.assertEqual(live.snapshot()["history"], [])
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
