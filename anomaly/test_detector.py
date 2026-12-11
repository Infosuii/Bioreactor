import json
from pathlib import Path
import tempfile
import unittest
import detector as d


def payload(t, error=0, duty=0.5, counts=None):
    p = {
        "window": {"start": t, "end": t + 1, "samples": 10, "seconds": 1},
        "temperature_C": {"mean": 30 + error},
        "setpoints": {"temperature_C": 30},
        "actuators_avg": {"heater_pwm": duty},
    }
    if counts is not None:
        p["faults"] = {"counts": counts}
    return p


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        (self.folder / "source.json").write_text(
            '{"source":"Synthetic regression test"}'
        )
        self.run_data = d.Run(self.folder)
        for i in range(d.TRAIN):
            self.run_data.accept("nofaults", payload(i, counts={d.ACTIVE_FAULT: 5}))

    def test_frozen_model_independent_of_labels(self):
        model = dict(self.run_data.model)
        for i, counts in enumerate(({}, {d.ACTIVE_FAULT: 1}, None)):
            self.run_data.accept("single_fault", payload(i, error=1, counts=counts))
        rows = d.evaluate(self.run_data.rows["single_fault"], model)
        self.assertEqual([r["outcome"] for r in rows], ["FP", "TP", ""])
        self.assertEqual(len({r["score"] for r in rows}), 1)
        self.run_data.accept("nofaults", payload(301, error=50))
        self.assertEqual(model, self.run_data.model)

    def test_gap_duplicates_malformed_and_partial(self):
        for i in [0, 1, 1, 3, 2, 4]:
            self.run_data.accept(
                "single_fault", payload(i, counts={d.ACTIVE_FAULT: 1} if i == 1 else {})
            )
        self.run_data.accept("single_fault", {})
        self.assertFalse(self.run_data.report())
        s = json.loads((self.folder / "metrics.json").read_text())
        self.assertEqual(
            (
                s["unique_seconds"],
                s["missing_seconds"],
                s["FN"],
                s["complete_episodes"],
            ),
            (4, 1, 1, 0),
        )
        self.assertEqual(sum(s["diagnostics"].values()), 3)

    def test_stop_and_unlabelled_cap(self):
        for i in range(1200):
            fault = i % 400 in (10, 11)
            self.run_data.accept(
                "single_fault",
                payload(i, error=int(fault), counts={d.ACTIVE_FAULT: int(fault)}),
            )
        self.assertTrue(self.run_data.report())
        stats = json.loads((self.folder / "metrics.json").read_text())
        self.assertEqual(
            (stats["TP"], stats["TN"], stats["complete_episodes"]), (6, 1194, 3)
        )
        self.run_data.rows["single_fault"].clear()
        for i in range(3600):
            self.run_data.accept("single_fault", payload(i))
        self.assertTrue(self.run_data.report())
        stats = json.loads((self.folder / "metrics.json").read_text())
        self.assertEqual(
            (stats["scored_seconds"], stats["unlabelled_seconds"]), (0, 3600)
        )
        self.assertIn("Limited", stats["status"])
