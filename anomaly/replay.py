"""Fit and evaluate an offline detector on ENGF0001 summary JSON Lines."""

import argparse
from contextlib import nullcontext
from dataclasses import dataclass
import json
import math
from pathlib import Path
from statistics import median


SENSORS = ("temperature_C", "pH", "rpm")
DUTIES = ("heater_pwm", "motor_pwm", "acid_pwm", "base_pwm")
SCALE_FLOORS = {
    "temperature_C_error": 0.05,
    "pH_error": 0.02,
    "rpm_error": 2.0,
    "heater_pwm": 0.02,
    "motor_pwm": 0.02,
    "acid_pwm": 0.002,
    "base_pwm": 0.002,
}
OUTCOMES = {
    (True, True): "tp", (False, False): "tn",
    (True, False): "fp", (False, True): "fn",
}


@dataclass(frozen=True)
class Window:
    start: float
    end: float
    features: dict[str, float]
    labels: tuple[str, ...] | None


def numeric(payload, *path):
    field = ".".join(path)
    for key in path:
        if not isinstance(payload, dict) or key not in payload:
            raise ValueError(f"Missing {field}.")
        payload = payload[key]
    if type(payload) not in (int, float) or not math.isfinite(payload):
        raise ValueError(f"{field} must be a finite number.")
    return float(payload)


def fault_labels(faults):
    if not isinstance(faults, dict) or not ({"counts", "last_active"} & faults.keys()):
        return None
    active = faults.get("last_active", [])
    counts = faults.get("counts", {})
    if not isinstance(active, list) or not all(isinstance(name, str) and name for name in active):
        return None
    if not isinstance(counts, dict) or not all(
        isinstance(name, str) and name and type(count) is int and count >= 0
        for name, count in counts.items()
    ):
        return None
    return tuple(sorted(set(active) | {name for name, count in counts.items() if count}))


def parse_window(payload):
    start = numeric(payload, "window", "start")
    end = numeric(payload, "window", "end")
    if not 0 <= start < end:
        raise ValueError("Expected a positive-duration Unix time window.")
    features = {
        f"{key}_error": numeric(payload, key, "mean") - numeric(payload, "setpoints", key)
        for key in SENSORS
    }
    for key in DUTIES:
        value = numeric(payload, "actuators_avg", key)
        if not 0 <= value <= 1:
            raise ValueError(f"actuators_avg.{key} must be a fraction from 0 to 1.")
        features[key] = value
    if not all(math.isfinite(value) for value in features.values()):
        raise ValueError("Feature values must be finite.")
    return Window(start, end, features, fault_labels(payload.get("faults")))


def read_windows(path):
    previous_end = None
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, 1):
            try:
                window = parse_window(json.loads(line))
                if previous_end is not None and window.start < previous_end:
                    raise ValueError("Overlapping, duplicate or out-of-order window.")
            except (ValueError, OverflowError) as error:
                yield line_number, None, str(error)
            else:
                previous_end = window.end
                yield line_number, window, None


def healthy_windows(path):
    windows = []
    for line_number, window, error in read_windows(path):
        if error:
            raise ValueError(f"{path}:{line_number}: {error}")
        if window.labels:
            raise ValueError(f"{path}:{line_number}: healthy data contains a fault label.")
        windows.append(window)
    if len(windows) < 20:
        raise ValueError(f"{path} needs at least 20 healthy windows.")
    return windows


@dataclass(frozen=True)
class Detector:
    centres: dict
    scales: dict

    @classmethod
    def fit(cls, windows):
        centres, scales = {}, {}
        for name, floor in SCALE_FLOORS.items():
            values = [window.features[name] for window in windows]
            centre = median(values)
            spread = 1.4826 * median(abs(value - centre) for value in values)
            if not math.isfinite(spread):
                raise ValueError(f"Non-finite healthy spread for {name}.")
            centres[name], scales[name] = centre, max(spread, floor)
        return cls(centres, scales)

    def score(self, features):
        deviations = {key: abs(value - self.centres[key]) / self.scales[key]
                      for key, value in features.items()}
        top = max(deviations, key=deviations.get)
        if not math.isfinite(deviations[top]):
            raise ValueError("Normalised feature deviation is too large.")
        return deviations[top], top


def calibrate(detector, windows):
    scores = sorted(detector.score(window.features)[0] for window in windows)
    return max(4.0, scores[math.ceil(0.99 * len(scores)) - 1])


def rate(numerator, denominator):
    return numerator / denominator if denominator else None


def replay(detector, threshold, path, output=None):
    counts = dict.fromkeys(("tp", "tn", "fp", "fn"), 0)
    report = dict.fromkeys(("valid_windows", "invalid_windows", "unlabelled_windows", "alarms",
                            "gaps", "uncovered_seconds"), 0)
    first_start = previous_end = None
    for line_number, window, error in read_windows(path):
        if not error:
            try:
                score, top = detector.score(window.features)
            except ValueError as exc:
                error = str(exc)
        if error:
            report["invalid_windows"] += 1
            record = {"line": line_number, "error": error}
        else:
            alarm = score > threshold
            if first_start is None:
                first_start = window.start
            if previous_end is not None and window.start > previous_end:
                report["gaps"] += 1
                report["uncovered_seconds"] += window.start - previous_end
            previous_end = window.end
            report["valid_windows"] += 1
            report["alarms"] += alarm
            if window.labels is None:
                report["unlabelled_windows"] += 1
            else:
                counts[OUTCOMES[alarm, bool(window.labels)]] += 1
            record = {
                "line": line_number, "window_start": window.start, "window_end": window.end,
                "score": score, "top_feature": top, "alarm": alarm, "fault_labels": window.labels,
                "features": window.features,
            }
        if output is not None:
            output.write(json.dumps(record, allow_nan=False) + "\n")

    tp, tn, fp, fn = (counts[key] for key in ("tp", "tn", "fp", "fn"))
    return {
        **report, "labelled_windows": tp + tn + fp + fn, "confusion": counts,
        "span_seconds": previous_end - first_start if first_start is not None else 0,
        "precision": rate(tp, tp + fp), "recall": rate(tp, tp + fn),
        "false_positive_rate": rate(fp, tn + fp),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path, help="Healthy fit capture (JSONL)")
    parser.add_argument("--validation", required=True, type=Path, help="Separate healthy capture (JSONL)")
    parser.add_argument("--input", required=True, type=Path, help="Replay capture (JSONL)")
    parser.add_argument("--predictions", type=Path, help="New JSONL file for per-window results")
    args = parser.parse_args()
    try:
        if (args.baseline.samefile(args.validation) or args.baseline.samefile(args.input)
                or args.validation.samefile(args.input)):
            raise ValueError("Choose separate fit, validation and replay files.")
        baseline = healthy_windows(args.baseline)
        validation = healthy_windows(args.validation)
        detector = Detector.fit(baseline)
        threshold = calibrate(detector, validation)
        with (args.predictions.open("x", encoding="utf-8") if args.predictions else nullcontext()) as out:
            report = replay(detector, threshold, args.input, out)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps({
        "baseline": str(args.baseline), "validation": str(args.validation), "replay": str(args.input),
        "fit_windows": len(baseline), "validation_windows": len(validation), "threshold": threshold,
        "centres": detector.centres, "scales": detector.scales, **report,
    }, allow_nan=False, indent=2))
    return 0 if report["valid_windows"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
