import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from mqtt_telemetry import TelemetrySubscriber
from server import Dashboard, timestamp


class TelemetrySubscriberTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "rig.jsonl"
        self.now = 1_800_000_000
        self.dashboard = Dashboard(self.log, "live", clock=lambda: self.now)
        self.topic = "test/rig/telemetry"
        self.subscriber = TelemetrySubscriber(self.dashboard, self.topic)
        self.client = Mock()
        self.client.subscribe.return_value = (0, 1)

    def receive(self, sample, topic=None):
        message = SimpleNamespace(topic=topic or self.topic, payload=json.dumps(sample).encode())
        self.subscriber.on_message(self.client, None, message)

    def test_subscribes_on_each_successful_connection(self):
        success = SimpleNamespace(is_failure=False)
        self.subscriber.on_connect(self.client, None, None, success, None)
        self.subscriber.on_connect(self.client, None, None, success, None)
        self.assertEqual(self.client.subscribe.call_count, 2)
        self.client.subscribe.assert_called_with(self.topic, qos=1)
        self.client.publish.assert_not_called()

    def test_rejected_connection_and_wildcard_topic(self):
        failure = SimpleNamespace(is_failure=True)
        with self.assertLogs("mqtt_telemetry", "ERROR"):
            self.subscriber.on_connect(self.client, None, None, failure, None)
        self.client.subscribe.assert_not_called()
        with self.assertRaisesRegex(ValueError, "exact MQTT telemetry topic"):
            TelemetrySubscriber(self.dashboard, "test/#")

    def test_receives_valid_telemetry_and_discards_other_messages(self):
        sample = {"sampled_at": timestamp(self.now),
                  "readings": {"temperature": 29.8, "stirring": 580, "ph": 5.12},
                  "targets": {"temperature": 30, "stirring": 600, "ph": 5}}
        self.receive(sample, "test/other")
        self.assertTrue(self.dashboard.snapshot()["stale"])
        self.receive(sample)
        with self.assertLogs("mqtt_telemetry", "WARNING"):
            self.receive(sample)
            self.receive([])
        self.assertEqual(self.dashboard.snapshot()["history"], [sample])
        self.assertEqual(len(self.log.read_text().splitlines()), 1)
        self.now += 5
        self.assertTrue(self.dashboard.snapshot()["stale"])

    def test_disconnect_stale_and_resume_with_a_gap(self):
        success = SimpleNamespace(is_failure=False)
        self.subscriber.on_connect(self.client, None, None, success, None)
        self.subscriber.on_subscribe(self.client, None, 1, [success], None)
        sample = {"sampled_at": timestamp(self.now), "sequence": 10, "source": "synthetic-i2c",
                  "readings": {"temperature": 29.8, "stirring": 580, "ph": 6.98},
                  "targets": {"temperature": 30, "stirring": 600, "ph": 7}}
        self.receive(sample)
        self.assertEqual(self.dashboard.snapshot()["mqtt"], "subscribed")
        self.subscriber.on_disconnect(self.client, None, None, None, None)
        self.now += 6
        state = self.dashboard.snapshot()
        self.assertEqual(state["mqtt"], "disconnected")
        self.assertTrue(state["stale"])
        self.assertEqual(state["history"], [sample])
        self.subscriber.on_connect(self.client, None, None, success, None)
        self.subscriber.on_subscribe(self.client, None, 2, [success], None)
        self.receive({**sample, "sampled_at": timestamp(self.now), "sequence": 16})
        state = self.dashboard.snapshot()
        self.assertFalse(state["stale"])
        self.assertEqual(state["mqtt"], "subscribed")
        self.assertEqual([row["sequence"] for row in state["history"]], [10, 16])
        self.assertEqual([json.loads(line)["sequence"] for line in self.log.read_text().splitlines()],
                         [10, 16])
        self.assertEqual(self.client.subscribe.call_count, 2)
        self.client.publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
