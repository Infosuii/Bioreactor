"""Read-only detector for the ENGF0001 single_fault telemetry exercise."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import errno
import os
import hashlib
import html
import json
import math
from pathlib import Path
from statistics import median
import sys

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
    *NAMES,
    "score",
    "largest_deviation",
    "alarm",
    "label",
    "outcome",
)


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("missing or nonfinite number")
    return value


def sample(payload):
    window = payload["window"]
    start = number(window["start"])
    if (
        window.get("seconds", 1) != 1
        or window.get("samples", 1) <= 0
        or int(start) != start
    ):
        raise ValueError("expected a populated one-second window")
    return int(start), (
        number(payload["temperature_C"]["mean"])
        - number(payload["setpoints"]["temperature_C"]),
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


def score(features, model):
    deviations = [
        abs(x - m) / s for x, m, s in zip(features, model["centres"], model["scales"])
    ]
    biggest = max(range(len(deviations)), key=deviations.__getitem__)
    return deviations[biggest], NAMES[biggest]


def fit(rows):
    ordered = [x for _, x in sorted(rows.items())[:TRAIN]]
    if len(ordered) < TRAIN:
        raise ValueError(f"Need {TRAIN} valid healthy seconds")
    training, validation = ordered[:200], ordered[200:]
    columns = list(zip(*training))
    centres = [median(col) for col in columns]
    scales = [
        max(floor, 1.4826 * median(abs(x - m) for x in col))
        for m, col, floor in zip(centres, columns, FLOORS)
    ]
    model = dict(
        features=NAMES,
        centres=centres,
        scales=scales,
        scale_floors=FLOORS,
        training_seconds=len(training),
        validation_seconds=len(validation),
    )
    ranked = sorted(score(x, model)[0] for x in validation)
    model["threshold"] = ranked[math.ceil(0.99 * len(ranked)) - 1]
    return model


def predict(t, features, model):
    value, biggest = score(features, model)
    return dict(
        window_start=t,
        **dict(zip(NAMES, features)),
        score=value,
        largest_deviation=biggest,
        alarm=int(value > model["threshold"]),
    )


def evaluate(rows, model):
    results = []
    for t, (features, actual) in sorted(rows.items()):
        row = predict(t, features, model)
        row["label"] = actual
        row["outcome"] = (
            ""
            if actual is None
            else (("TN", "FP") if actual == 0 else ("FN", "TP"))[row["alarm"]]
        )
        results.append(row)
    return results


def episodes(rows):
    """Only count episodes with observed healthy seconds on both boundaries."""
    found, run, previous = [], None, None
    for row in rows:
        t, actual = row["window_start"], row["label"]
        adjacent = previous is not None and previous["window_start"] + 1 == t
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
            ("score", "Anomaly score"),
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
                if previous is not None and t != previous + 1:
                    times.append(previous + 0.5)
                    values.append(math.nan)
                times.append(t)
                values.append(row[name] if row[name] is not None else math.nan)
                previous = t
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
    provenance = json.loads((folder / "source.json").read_text(encoding="utf-8"))["source"]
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
        if data and t <= next(reversed(data)):
            self.diagnostics[stream + "_out_of_order"] += 1
            return
        data[t] = features if stream == "nofaults" else (features, actual)
        if self.model is None and len(self.rows["nofaults"]) >= TRAIN:
            self.model = fit(self.rows["nofaults"])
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
        if self.model is None:
            return False
        rows = evaluate(self.rows["single_fault"], self.model)
        if not rows:
            return False
        events = episodes(rows)
        tally = Counter(r["outcome"] for r in rows)
        tp, tn, fp, fn = (tally[k] for k in ("TP", "TN", "FP", "FN"))
        scored = tp + tn + fp + fn
        adequate = scored >= MIN_EVAL and len(events) >= EVENT_GOAL
        capped = len(rows) >= MAX_EVAL
        status = (
            "Capture target reached"
            if adequate
            else "Limited coverage at capture limit"
            if capped
            else "Partial capture"
        )
        meta = json.loads((self.folder / "source.json").read_text(encoding="utf-8"))
        origin = html.escape(meta["source"])
        start = rows[0]["window_start"]
        utc = datetime.fromtimestamp(start, timezone.utc).isoformat()
        elapsed = rows[-1]["window_start"] - start + 1
        model = self.model
        detected_events = sum(any(r["alarm"] for r in e) for e in events)
        stats = dict(
            detector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            detected_episodes=detected_events,
            status=status,
            source=meta["source"],
            unique_seconds=len(rows),
            elapsed_seconds=elapsed,
            missing_seconds=elapsed - len(rows),
            unlabelled_seconds=tally[""],
            scored_seconds=scored,
            TP=tp,
            TN=tn,
            FP=fp,
            FN=fn,
            complete_episodes=len(events),
            diagnostics=dict(self.diagnostics),
        )
        for name, obj in (("model", model), ("metrics", stats)):
            atomic(self.folder / (name + ".json"), json.dumps(obj, indent=2) + "\n")
        tmp = self.folder / "predictions.tmp"
        with tmp.open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        tmp.replace(self.folder / "predictions.csv")
        event_items = []
        for event in events:
            onset = event[0]["window_start"]
            hits = [r for r in event if r["alarm"]]
            delay = (
                str(hits[0]["window_start"] - onset) + " s"
                if hits
                else "missed throughout"
            )
            event_items.append(
                f"<li>Onset +{onset - start} s; duration {len(event)} s; first alarm: {delay}.</li>"
            )
        onset_misses = sum(r["outcome"] == "FN" for e in events for r in e[:5])
        recovery = {e[-1]["window_start"] + i for e in events for i in range(1, 6)}
        recovery_fp = sum(
            r["outcome"] == "FP" and r["window_start"] in recovery for r in rows
        )
        if final:
            timeline(self.folder, rows, model["threshold"])
        plot = (
            '<img src="timeline.svg" style="width:100%" alt="Temperature error, heater duty, anomaly score, alarm and reference label by second"><p><a href="timeline.pdf">Download figure as PDF</a></p>'
            if (self.folder / "timeline.svg").exists()
            else "<p>The full figure is generated at completion.</p>"
        )
        document = f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Simulator fault evaluation</title>
<style>body{{max-width:900px;margin:3rem auto;padding:0 1rem;font:16px/1.5 system-ui;color:#192824}}svg{{width:100%;background:#f2f6f4}}h1,h2{{line-height:1.15}}</style>
<h1>Temperature fault detection</h1><p>{origin} · {status} · {utc}</p>
<p>{scored} labelled seconds, {tally[""]} unknown, {elapsed - len(rows)} missing. First valid sample to last: {elapsed} s.</p>
<h2>Second-by-second results</h2><p>TP {tp} · TN {tn} · FP {fp} · FN {fn}. Precision {ratio(tp, tp + fp)}. Recall {ratio(tp, tp + fn)}. Healthy seconds flagged {ratio(fp, fp + tn)}.</p>
<h2>Method</h2><p>The first 200 valid healthy seconds establish the median temperature error and heater duty and their scaled median absolute deviations. Minimum spreads are 0.01 °C and 0.001 duty units. The next 100 healthy seconds set the nearest-rank 99th percentile threshold ({model["threshold"]:.4g}). The larger absolute standardized deviation must exceed this fixed threshold to raise an alarm. Every accepted evaluation second uses the same model.</p>
<p>A positive therm_voltage_bias count labels the second faulty, including partial windows. Empty counts mark healthy seconds; absent counts are unknown. Each measured second contributes once. Seconds on either side of a gap cannot establish a complete episode.</p>
<h2>Fault timing</h2><p>{len(events)} complete episodes. {onset_misses} missed seconds in their first five seconds and {recovery_fp} false-positive seconds within five seconds after clearance. Inspect temperature error and heater effort below to distinguish delayed response, recovery or baseline noise; the timing alone cannot establish the cause.</p>
<p>Second-by-second scoring weights long faults more heavily. As a supplementary event measure, an episode is detected if at least one alarm falls inside its known boundaries. This caught {detected_events} of {len(events)} complete episodes ({ratio(detected_events, len(events))}). Delays below show whether the first alarm was prompt.</p>
<ul>{"".join(event_items)}</ul><h2>Timeline</h2><p>The dashed line is the fixed score threshold. Alarm is the prediction and label is the simulator reference.</p>{plot}</html>"""
        atomic(self.folder / "report.html", document)
        return adequate or capped


def collect(run, host=HOST, port=1883):
    import paho.mqtt.client as mqtt
    from threading import Event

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
                features, _ = run.rows[stream][t]
                live = predict(t, features, run.model)
                atomic(run.folder / "live.json", json.dumps(live) + "\n")
                print(
                    f"{t}  score={live['score']:.3f}  alarm={live['alarm']}", flush=True
                )
            n = len(run.rows[stream])
            if n == 1 or n % 30 == 0:
                status(
                    f"Collecting: {len(run.rows['nofaults'])} healthy / {len(run.rows['single_fault'])} evaluation seconds."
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
                    "Need 300 healthy seconds and valid evaluation data before replay."
                )
            print(args.folder / "report.html")
        elif not completed:
            collect(run)
        elif not (args.folder / "timeline.pdf").exists():
            run.report(final=True)


if __name__ == "__main__":
    main()
