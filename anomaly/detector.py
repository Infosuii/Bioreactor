"""Read-only detector for the ENGF0001 single_fault telemetry exercise."""

import argparse
import csv
import errno
import hashlib
import html
import json
import math
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from typing import NamedTuple

HOST = "engf0001.cs.ucl.ac.uk"
TOPICS = {
    f"bioreactor_sim/{s}/telemetry/summary": s for s in ("nofaults", "single_fault")
}
ACTIVE_FAULT = "therm_voltage_bias"
NAMES = ("temperature_error_C", "heater_pwm")
# Resolution floors keep a constant or rounded healthy feature from dividing by zero.
FLOORS = (0.01, 0.001)
TRAIN = 300
MIN_EVAL = 1200
MAX_EVAL = 3600
EVENT_GOAL = 3
FIELDS = (
    "window_start",
    "seconds",
    *NAMES,
    "temperature_min_C",
    "temperature_max_C",
    "score",
    "transition",
    "alarm",
    "label",
    "outcome",
)


class Window(NamedTuple):
    seconds: int
    mean: float
    low: float
    high: float
    error: float
    heater: float


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("missing or nonfinite number")
    return value


def sample(payload):
    window = payload["window"]
    start = number(window["start"])
    seconds = number(window["seconds"])
    if (
        seconds not in (1, 2)
        or number(window["end"]) != start + seconds
        or int(start) != start
        or type(window["samples"]) is not int
        or window["samples"] <= 0
    ):
        raise ValueError("expected a populated one- or two-second summary")
    temp = payload["temperature_C"]
    mean, low, high = (number(temp[k]) for k in ("mean", "min", "max"))
    if low > high or mean < low - 1e-8 or mean > high + 1e-8:
        raise ValueError("invalid temperature range")
    return int(start), Window(
        int(seconds),
        mean,
        low,
        high,
        mean - number(payload["setpoints"]["temperature_C"]),
        number(payload["actuators_avg"]["heater_pwm"]),
    )


def label(payload):
    faults = payload.get("faults")
    counts = faults.get("counts") if isinstance(faults, dict) else None
    if not isinstance(counts, dict):
        return None
    count = counts.get(ACTIVE_FAULT, 0)
    if type(count) is not int or not 0 <= count <= payload["window"].get("samples", 1):
        return None
    return int(count > 0)


def fit(rows):
    ordered = sorted(rows.items())[:TRAIN]
    if len(ordered) < TRAIN:
        raise ValueError(f"Need {TRAIN} healthy windows")
    # A normal window has sensor noise and small changes between consecutive means.
    magnitudes = []
    previous = None
    for t, w in ordered:
        magnitude = w.high - w.low
        if previous and previous[0] == t:
            magnitude = max(magnitude, abs(w.mean - previous[1]))
        magnitudes.append(magnitude)
        previous = t + w.seconds, w.mean
    noise = sorted(magnitudes)[math.ceil(0.99 * len(magnitudes)) - 1]
    return {
        "method": "signed temperature steps",
        "healthy_windows": TRAIN,
        "healthy_p99_C": noise,
        "threshold": max(0.1, 3 * noise),
    }


class StepDetector:
    """Track a negative sensor bias using only the current and earlier temperatures."""

    def __init__(self, model):
        self.threshold = model["threshold"]
        self.end = None
        self.level = None
        self.active = False

    def predict(self, t, w):
        contiguous = self.end == t
        if not contiguous:
            self.active = False
        previous = self.level if contiguous else w.mean
        span = w.high - w.low
        change = w.mean - previous
        value = max(span, abs(change))
        edge = "none" if contiguous else "start or gap"
        level = w.mean
        mixed = span > self.threshold
        if mixed and contiguous:
            # Both levels occur in this window. The endpoint furthest from the prior
            # level estimates the new level; either transition overlaps the fault.
            self.active = abs(w.low - previous) > abs(w.high - previous)
            level = w.low if self.active else w.high
            edge = "drop within window" if self.active else "rise within window"
        elif contiguous and abs(change) > self.threshold:
            self.active = change < 0
            edge = "drop between windows" if self.active else "rise between windows"
        self.end, self.level = t + w.seconds, level
        return {
            "window_start": t,
            "seconds": w.seconds,
            "temperature_error_C": w.error,
            "heater_pwm": w.heater,
            "temperature_min_C": w.low,
            "temperature_max_C": w.high,
            "score": value,
            "transition": edge,
            "alarm": int(mixed or self.active),
        }


def score_label(row, actual):
    row["label"] = actual
    row["outcome"] = (
        ""
        if actual is None
        else (("TN", "FP") if actual == 0 else ("FN", "TP"))[row["alarm"]]
    )
    return row


def evaluate(rows, model):
    detector = StepDetector(model)
    return [
        score_label(detector.predict(t, w), actual)
        for t, (w, actual) in sorted(rows.items())
    ]


def metrics(rows):
    tally = Counter(r["outcome"] for r in rows)
    return {
        **{key: tally[key] for key in ("TP", "TN", "FP", "FN")},
        "labelled": len(rows) - tally[""],
        "unknown": tally[""],
    }


def baseline_metrics(healthy, primary):
    # Reproduce the archived baseline using only one-second windows in both streams.
    ordered = [
        (w.error, w.heater) for _, w in sorted(healthy.items()) if w.seconds == 1
    ]
    if len(ordered) < TRAIN:
        return None
    columns = list(zip(*ordered[:200]))
    centres = [median(col) for col in columns]
    scales = [
        max(floor, 1.4826 * median(abs(x - centre) for x in col))
        for col, centre, floor in zip(columns, centres, FLOORS)
    ]

    def deviation(features):
        return max(abs(x - c) / scale for x, c, scale in zip(features, centres, scales))

    threshold = sorted(deviation(w) for w in ordered[200:300])[98]
    return metrics(
        [
            score_label(
                {"alarm": int(deviation([r[k] for k in NAMES]) > threshold)}, r["label"]
            )
            for r in primary
        ]
    )


def episodes(rows):
    """Only count episodes with observed healthy seconds on both boundaries."""
    found, run, previous = [], None, None
    for row in rows:
        t, actual = row["window_start"], row["label"]
        adjacent = (
            previous is not None and previous["window_start"] + previous["seconds"] == t
        )
        if not adjacent or actual is None:
            run = None
        if adjacent and actual == 1 and previous["label"] == 0:
            run = []
        if actual == 1 and run is not None:
            run.append(row)
        if actual == 0 and run:
            found.append(run)
            run = None
        previous = row
    return found


def atomic(path, content):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def ratio(a, b):
    return f"{100 * a / b:.1f}%" if b else "undefined (zero denominator)"


def timeline(folder, rows, threshold):
    from matplotlib.figure import Figure

    start = rows[0]["window_start"]
    figure = Figure(figsize=(10, 7), layout="constrained")
    axes = figure.subplots(4, 1, sharex=True)
    for index, (key, title) in enumerate(
        (
            ("temperature_error_C", "Temp. error (°C)"),
            ("heater_pwm", "Heater duty"),
            ("score", "Temp. step (°C)"),
            ("alarm", "Binary flag"),
        )
    ):
        axis = axes[index]
        series = (
            [(key, "#216457")]
            if key != "alarm"
            else [("label", "#b87135"), ("alarm", "#216457")]
        )
        for name, color in series:
            times, values = [], []
            previous = None
            for row in rows:
                t = row["window_start"] - start
                if previous is not None and t != previous:
                    times.append(previous)
                    values.append(math.nan)
                times.append(t)
                values.append(row[name] if row[name] is not None else math.nan)
                previous = t + row["seconds"]
            axis.plot(
                times,
                values,
                color=color,
                lw=1.1,
                label=name,
                linestyle="--" if name == "alarm" else "-",
                drawstyle="steps-post" if key == "alarm" else "default",
            )
        axis.set_ylabel(title)
        axis.grid(alpha=0.18)
        if key == "score":
            axis.axhline(threshold, color="#b87135", ls=":", label="Threshold")
            axis.legend(loc="upper right")
        if key == "alarm":
            axis.set_yticks([0, 1])
            axis.legend(loc="upper right", ncol=2)
    axes[-1].set_xlabel("Seconds since first evaluation window")
    provenance = json.loads((folder / "source.json").read_text(encoding="utf-8"))[
        "source"
    ]
    figure.suptitle("Temperature fault evaluation\n" + provenance, fontsize=12)
    for ext in ("svg", "pdf"):
        tmp = folder / ("timeline.tmp." + ext)
        figure.savefig(tmp)
        tmp.replace(folder / ("timeline." + ext))


class Run:
    def __init__(self, folder):
        self.folder = folder
        self.rows = {"nofaults": {}, "single_fault": {}}
        self.diagnostics = Counter()
        self.model = None
        self.live_detector = None
        self.latest = None

    def accept(self, stream, payload):
        try:
            t, features = sample(payload)
            actual = label(payload) if stream == "single_fault" else None
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError):
            self.diagnostics[stream + "_invalid"] += 1
            return
        data = self.rows[stream]
        if t in data:
            self.diagnostics[stream + "_duplicate"] += 1
            return
        if data:
            last = next(reversed(data))
            last_window = data[last] if stream == "nofaults" else data[last][0]
        if data and t < last + last_window.seconds:
            self.diagnostics[stream + "_out_of_order"] += 1
            return
        data[t] = features if stream == "nofaults" else (features, actual)
        if self.model is None and len(self.rows["nofaults"]) >= TRAIN:
            self.model = fit(self.rows["nofaults"])
            self.live_detector = StepDetector(self.model)
            for stamp, (w, _) in self.rows["single_fault"].items():
                self.latest = self.live_detector.predict(stamp, w)
        elif stream == "single_fault" and self.model is not None:
            self.latest = self.live_detector.predict(t, features)
        return t

    def load(self):
        for stream in self.rows:
            path = self.folder / (stream + ".jsonl")
            if path.exists():
                with path.open(encoding="utf8") as source:
                    for line in source:
                        try:
                            self.accept(stream, json.loads(line))
                        except ValueError:
                            self.diagnostics[stream + "_invalid_json"] += 1

    def report(self, final=False):
        if self.model is None or not self.rows["single_fault"]:
            return False
        rows = evaluate(self.rows["single_fault"], self.model)
        primary = [r for r in rows if r["seconds"] == 1]
        events = episodes(rows)
        counts = metrics(primary)
        adequate = counts["labelled"] >= MIN_EVAL and len(events) >= EVENT_GOAL
        capped = len(rows) >= MAX_EVAL
        status = (
            "Capture target reached"
            if adequate
            else "Limited coverage at capture limit"
            if capped
            else "Partial capture"
        )
        source = json.loads((self.folder / "source.json").read_text())["source"]
        start = rows[0]["window_start"]
        elapsed = rows[-1]["window_start"] + rows[-1]["seconds"] - start
        covered = sum(r["seconds"] for r in rows)
        event_results = []
        for event in events:
            onset = event[0]["window_start"]
            end = event[-1]["window_start"] + event[-1]["seconds"]
            first = next((r for r in event if r["alarm"]), None)
            event_results.append(
                {
                    "onset_s": onset - start,
                    "duration_s": end - onset,
                    "first_alarm_window_offset_s": first["window_start"] - onset
                    if first is not None
                    else None,
                }
            )
        clear_times = {
            e[-1]["window_start"] + e[-1]["seconds"] + i
            for e in events
            for i in range(5)
        }
        healthy_detector = StepDetector(self.model)
        healthy_holdout = [
            healthy_detector.predict(t, w)
            for t, w in sorted(self.rows["nofaults"].items())[TRAIN:]
        ]
        stats = dict(
            detector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            source=source,
            status=status,
            **counts,
            scored_seconds=counts["labelled"],
            unlabelled_seconds=counts["unknown"],
            unique_seconds=covered,
            elapsed_seconds=elapsed,
            missing_seconds=elapsed - covered,
            one_second=counts,
            two_second=metrics([r for r in rows if r["seconds"] == 2]),
            all_windows=metrics(rows),
            second_half=metrics(rows[len(rows) // 2 :]),
            healthy_holdout_windows=len(healthy_holdout),
            healthy_holdout_alarms=sum(r["alarm"] for r in healthy_holdout),
            events=event_results,
            complete_episodes=len(events),
            detected_episodes=sum(
                e["first_alarm_window_offset_s"] is not None for e in event_results
            ),
            recovery_false_positive_windows=sum(
                r["outcome"] == "FP" and r["window_start"] in clear_times for r in rows
            ),
            diagnostics=dict(self.diagnostics),
        )
        baseline = baseline_metrics(self.rows["nofaults"], primary)
        stats["original_one_second"] = baseline
        for name, obj in (("model", self.model), ("metrics", stats)):
            atomic(self.folder / (name + ".json"), json.dumps(obj, indent=2) + "\n")
        tmp = self.folder / "predictions.tmp"
        with tmp.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(self.folder / "predictions.csv")
        if final:
            atomic(self.folder / "live.json", json.dumps(self.latest) + "\n")
            timeline(self.folder, rows, self.model["threshold"])
        result_sets = [
            ("Original detector, 1 s", baseline),
            ("Revised detector, 1 s", counts),
            ("Revised detector, 2 s", stats["two_second"]),
            ("Revised detector, all windows", stats["all_windows"]),
        ]
        table = []
        for name, item in result_sets:
            if item is not None:
                values = [item[k] for k in ("TP", "TN", "FP", "FN")]
                values.extend(
                    ratio(a, b)
                    for a, b in [
                        (item["TP"], item["TP"] + item["FP"]),
                        (item["TP"], item["TP"] + item["FN"]),
                        (item["FP"], item["FP"] + item["TN"]),
                    ]
                )
                table.append(
                    "<tr><th>"
                    + name
                    + "</th>"
                    + "".join(f"<td>{v}</td>" for v in values)
                    + "</tr>"
                )
        event_list = "".join(
            f"<li>+{e['onset_s']} s, duration {e['duration_s']} s, first alarm "
            + (
                "missed"
                if e["first_alarm_window_offset_s"] is None
                else f"+{e['first_alarm_window_offset_s']} s from the first positive window"
            )
            + ".</li>"
            for e in event_results
        )
        plot = (
            '<img src="timeline.svg" width="100%" alt="Temperature error, heater duty, '
            'temperature step magnitude, and observed and predicted fault state over time">'
            '<p><a href="timeline.pdf">Download figure (PDF)</a></p>'
            if final
            else ""
        )
        utc = datetime.fromtimestamp(start, timezone.utc).isoformat()
        document = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Temperature fault evaluation</title>
<style>body{{max-width:900px;margin:3rem auto;padding:0 1rem;font:16px/1.5 system-ui;color:#192824}}th,td{{text-align:left;padding:.3rem .6rem}}table{{border-collapse:collapse}}tr{{border-bottom:1px solid #ddd}}</style>
<h1>Temperature fault detection</h1><p>{html.escape(source)} · {status} · {utc}</p>
<p>{len(rows)} windows cover {covered} of {elapsed} elapsed seconds. {stats["missing_seconds"]} seconds missing.
The main comparison scores the {len(primary)} one-second windows. Each two-second summary has one aggregate label and contributes one observation to the separate two-second result.</p>
<table><tr><th>Evaluation</th><th>TP</th><th>TN</th><th>FP</th><th>FN</th><th>Precision</th><th>Recall</th><th>False-positive rate</th></tr>{"".join(table)}</table>
<h2>How the alarm works</h2><p>The sensor bias in this recording produces a sudden downward step in measured temperature. A downward step opens an alarm and an upward step clears it. A window spanning either transition includes faulty samples and raises an alarm for that window. Between steps the detector retains its state while the tank warms or cools. The chart shows step magnitude in degrees Celsius. The alarm can stay active with a small step.</p>
<p>The first {TRAIN} healthy summaries set the threshold at {self.model["threshold"]:.3f} °C (three times the healthy 99th percentile of within-window temperature range or adjacent mean change, whichever is larger, with a 0.1 °C floor). Only current and past sensor readings enter prediction. A positive therm_voltage_bias count marks a faulty window during scoring. Missing counts remain unknown. The original comparison uses the archived median/MAD method on the same one-second windows.</p>
<h2>Onset and recovery</h2><p>{stats["detected_episodes"]} of {len(events)} complete episodes detected. {stats["recovery_false_positive_windows"]} false-positive windows began in the five seconds after clearance. Timing is resolved only to the summary window.</p><ul>{event_list}</ul>
<p>The remaining {len(healthy_holdout)} healthy-stream windows raised {stats["healthy_holdout_alarms"]} alarms. The labelled campus recording informed the design. An independent capture is needed to test repeatability. A fault already active at startup or across a gap can be missed. A sudden unrelated temperature jump can mimic a bias.</p>
{plot}</html>"""
        atomic(self.folder / "report.html", document)
        return adequate or capped


def collect(run, host=HOST, port=1883):
    from threading import Event

    import paho.mqtt.client as mqtt

    done = Event()
    errors = []
    status_path = run.folder / "status.txt"

    def status(msg):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        atomic(status_path, now + "  " + msg + "\n")
        print(now, msg, flush=True)

    def connected(client, userdata, flags, reason, properties):
        if reason.is_failure:
            status("Broker rejected the connection: " + str(reason))
            return
        client.subscribe([(topic, 0) for topic in TOPICS])
        status("Connected. Waiting for simulator summaries.")

    def disconnected(client, userdata, flags, reason, properties):
        if not done.is_set():
            status("Disconnected. Waiting for the UCL network; capture will resume.")

    def message(client, userdata, msg):
        try:
            stream = TOPICS[msg.topic]
            try:
                payload = json.loads(msg.payload)
            except (UnicodeError, ValueError):
                with (run.folder / "invalid-messages.jsonl").open("a") as f:
                    f.write(
                        json.dumps({"stream": stream, "payload_hex": msg.payload.hex()})
                        + "\n"
                    )
                return
            # Each committed raw line is enough to reconstruct the model, predictions and report.
            with (run.folder / (stream + ".jsonl")).open("a", encoding="utf8") as f:
                f.write(json.dumps(payload, separators=(",", ":")) + "\n")
            t = run.accept(stream, payload)
            if t is None:
                return
            if run.model and stream == "single_fault":
                live = run.latest
                atomic(run.folder / "live.json", json.dumps(live) + "\n")
                print(
                    f"{t}  score={live['score']:.3f}  alarm={live['alarm']}", flush=True
                )
            n = len(run.rows[stream])
            if n == 1 or n % 30 == 0:
                status(
                    f"Collecting: {len(run.rows['nofaults'])} healthy / {len(run.rows['single_fault'])} evaluation windows."
                )
                if run.report():
                    done.set()
        except Exception as exc:
            errors.append(exc)
            done.set()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect_timeout = 5
    client.on_connect = connected
    client.on_disconnect = disconnected
    client.on_message = message
    client.reconnect_delay_set(2, 60)
    status("Waiting for UCL Wi-Fi or VPN. Automatic reconnect is active.")
    client.connect_async(host, port, keepalive=30)
    client.loop_start()
    try:
        while not done.wait(1):
            pass
    except KeyboardInterrupt:
        status("Stopped by operator. Restart to resume.")
    finally:
        client.disconnect()
        client.loop_stop()
        completed = run.report(final=True)
    if errors:
        raise errors[0]
    if completed:
        status("Finished. Open report.html and metrics.json for results and coverage.")


def lock_run(lock):
    try:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            sys.exit("This folder already has an active run.")
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "replay"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    with (args.folder / ".lock").open("a+b") as lock:
        lock_run(lock)
        origin = args.folder / "source.json"
        source = f"UCL simulator · {HOST}:1883"
        if not origin.exists():
            if args.action == "replay" or any(args.folder.glob("*.jsonl")):
                sys.exit(
                    "Existing datasets need source.json with the capture provenance."
                )
            atomic(
                origin,
                json.dumps({"source": source, "topics": TOPICS}, indent=2) + "\n",
            )
        if (
            args.action == "collect"
            and json.loads(origin.read_text(encoding="utf-8"))["source"] != source
        ):
            sys.exit("Choose a new folder to collect the UCL streams.")
        run = Run(args.folder)
        # Terminate interrupted lines separately so the next valid message remains readable.
        if args.action == "collect":
            for stream in run.rows:
                path = args.folder / (stream + ".jsonl")
                if path.exists() and path.stat().st_size:
                    with path.open("rb+") as raw:
                        raw.seek(-1, 2)
                        if raw.read(1) != b"\n":
                            raw.write(b"\n")
        run.load()
        completed = run.report(final=args.action == "replay")
        if args.action == "replay":
            if run.model is None or not run.rows["single_fault"]:
                sys.exit(
                    "Need 300 healthy windows and valid evaluation data before replay."
                )
            print(args.folder / "report.html")
        elif not completed:
            collect(run)
        elif not (args.folder / "timeline.pdf").exists():
            run.report(final=True)


if __name__ == "__main__":
    main()
