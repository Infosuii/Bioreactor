import json
import tempfile
import unittest
from pathlib import Path

import detector as d


def payload(t, error=0, duty=0.5, counts=None):
    p = {
        "window": {"start": t, "end": t + 1, "samples": 10, "seconds": 1},
        "temperature_C": {
            "mean": 30 + error,
            "min": 30 + error - 0.02,
            "max": 30 + error + 0.02,
        },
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
        for i, error in enumerate([0, -5, -5, 0, 0]):
            self.run_data.accept("single_fault", payload(i, error=error, counts={}))
        rows = d.evaluate(self.run_data.rows["single_fault"], model)
        self.assertEqual([r["alarm"] for r in rows], [0, 1, 1, 0, 0])
        self.assertEqual(self.run_data.latest["alarm"], rows[-1]["alarm"])
        for label in [None, 0, 1]:
            relabelled = {
                t: (w, label)
                for t, (w, _) in self.run_data.rows["single_fault"].items()
            }
            fresh = d.evaluate(relabelled, model)
            self.assertEqual(
                [(r["score"], r["alarm"]) for r in rows],
                [(r["score"], r["alarm"]) for r in fresh],
            )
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
                payload(i, error=-int(fault), counts={d.ACTIVE_FAULT: int(fault)}),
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

    def test_mixed_windows_recovery_and_gap(self):
        inputs = [
            payload(t, error=e, counts={})
            for t, e in [(0, 0), (1, -3), (3, -6), (4, -3), (5, 0.2), (9, -5)]
        ]
        inputs[1]["window"].update(seconds=2, end=3)
        for i in (1, 3):
            inputs[i]["temperature_C"].update(min=24, max=30)
        alarms = []
        for p in inputs:
            self.run_data.accept("single_fault", p)
            alarms.append(self.run_data.latest["alarm"])
        self.assertEqual(alarms, [0, 1, 1, 1, 0, 0])
        self.run_data.accept("single_fault", payload(10, error=-5))
        self.assertIsNone(self.run_data.rows["single_fault"][10][1])

    def test_buffered_live_matches_replay_after_restart(self):
        run = d.Run(self.folder)
        for stream, data in [
            ("single_fault", [payload(0), payload(1, -5)]),
            ("nofaults", [payload(i) for i in range(d.TRAIN)]),
        ]:
            for p in data:
                run.accept(stream, p)
            (self.folder / (stream + ".jsonl")).write_text(
                "".join(json.dumps(p) + "\n" for p in data)
            )
        replay = d.Run(self.folder)
        replay.load()
        self.assertEqual(run.latest, replay.latest)
        self.assertEqual(run.latest["alarm"], 1)
        self.assertEqual(run.model, replay.model)

    def test_archived_campus_capture_with_labels_hidden(self):
        from zipfile import ZipFile

        capture = Path(__file__).parent / "results" / "Group17-UCL-run.zip"
        run = d.Run(self.folder)
        actuals = []
        with ZipFile(capture) as archive:
            for stream in ("nofaults", "single_fault"):
                with archive.open("Group17-UCL-run/" + stream + ".jsonl") as raw:
                    for line in raw:
                        p = json.loads(line)
                        if stream == "single_fault":
                            actuals.append(d.label(p))
                        p.pop("faults", None)
                        run.accept(stream, p)
        rows = d.evaluate(run.rows["single_fault"], run.model)
        self.assertEqual(len(actuals), len(rows))
        self.assertTrue(all(r["label"] is None for r in rows))
        self.assertEqual([r["alarm"] for r in rows], actuals)
        scored = [d.score_label(r, truth) for r, truth in zip(rows, actuals)]
        primary = [r for r in scored if r["seconds"] == 1]
        self.assertEqual(
            (len(rows), len(primary), len(d.episodes(scored))), (3815, 3600, 8)
        )
        self.assertEqual(d.baseline_metrics(run.rows["nofaults"], primary)["FP"], 2597)
