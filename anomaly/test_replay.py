from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from make_fixtures import samples, write_fixtures
from replay import Detector, calibrate, fault_labels, healthy_windows, parse_window, replay


class ReplayTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.fixture_dir = self.path / "fixtures"
        write_fixtures(self.fixture_dir)
        fit = healthy_windows(self.fixture_dir / "synthetic_nofaults_fit.jsonl")
        validation = healthy_windows(self.fixture_dir / "synthetic_nofaults_validation.jsonl")
        self.detector = Detector.fit(fit)
        self.threshold = calibrate(self.detector, validation)

    def test_fixture_generation_and_separate_fault_evaluation(self):
        second_dir = self.path / "second"
        write_fixtures(second_dir)
        for fixture in self.fixture_dir.iterdir():
            self.assertEqual(fixture.read_bytes(), (second_dir / fixture.name).read_bytes())
        report = replay(self.detector, self.threshold, self.fixture_dir / "synthetic_three_faults.jsonl")
        self.assertEqual(report["labelled_windows"], 240)
        self.assertEqual(report["valid_windows"], 240)
        for outcome in ("tp", "tn", "fp", "fn"):
            self.assertGreater(report["confusion"][outcome], 0)

    def test_replay_without_labels_keeps_predictions(self):
        labelled = self.fixture_dir / "synthetic_single_fault.jsonl"
        unlabelled = self.path / "unlabelled.jsonl"
        capture = [json.loads(line) for line in labelled.read_text().splitlines()]
        for window in capture:
            del window["faults"]
        unlabelled.write_text("".join(json.dumps(window) + "\n" for window in capture))

        labelled_output, unlabelled_output = StringIO(), StringIO()
        replay(self.detector, self.threshold, labelled, labelled_output)
        report = replay(self.detector, self.threshold, unlabelled, unlabelled_output)
        self.assertEqual(report["unlabelled_windows"], 240)
        self.assertEqual(report["labelled_windows"], 0)
        self.assertIsNone(report["precision"])
        self.assertIsNone(report["recall"])
        self.assertIsNone(report["false_positive_rate"])
        labelled_records = [json.loads(line) for line in labelled_output.getvalue().splitlines()]
        unlabelled_records = [json.loads(line) for line in unlabelled_output.getvalue().splitlines()]
        for record in labelled_records:
            record["fault_labels"] = None
        self.assertEqual(labelled_records, unlabelled_records)

    def test_labels_include_partial_windows_and_overlap(self):
        self.assertEqual(fault_labels({"last_active": ["therm"], "counts": {"ph": 3, "heat": 0}}),
                         ("ph", "therm"))
        self.assertEqual(fault_labels({"last_active": [], "counts": {"ph": 3}}), ("ph",))
        self.assertEqual(fault_labels({"counts": {}}), ())
        self.assertIsNone(fault_labels({}))
        self.assertIsNone(fault_labels({"counts": {"ph": True}}))

    def test_replay_records_missing_duplicate_and_invalid_samples(self):
        first, invalid, last = samples(10, 1_800_000_000, 3)
        invalid["temperature_C"]["mean"] = True
        capture = self.path / "invalid.jsonl"
        capture.write_text("\n".join(map(json.dumps, (first, first, invalid, last))) + "\n")
        output = StringIO()
        report = replay(self.detector, self.threshold, capture, output)
        self.assertEqual(report["valid_windows"], 2)
        self.assertEqual(report["invalid_windows"], 2)
        self.assertEqual(report["gaps"], 1)
        self.assertEqual(report["uncovered_seconds"], 1)
        records = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertIn("duplicate", records[1]["error"])
        self.assertIn("temperature_C.mean", records[2]["error"])
        self.assertIn("score", records[3])

    def test_errors_follow_setpoints_and_constant_features_have_floors(self):
        sample = next(samples(10, 1_800_000_000, 1))
        original = parse_window(sample)
        sample["setpoints"]["rpm"] += 20
        sample["rpm"]["mean"] += 20
        shifted = parse_window(sample)
        self.assertAlmostEqual(original.features["rpm_error"], shifted.features["rpm_error"])
        model = Detector.fit([original] * 20)
        self.assertEqual(model.score(shifted.features)[0], 0)
        self.assertTrue(all(scale > 0 for scale in model.scales.values()))


if __name__ == "__main__":
    unittest.main()
