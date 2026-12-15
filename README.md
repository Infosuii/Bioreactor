<p align="center">
  <a name="bioreactor"></a>
  <img src="docs/images/bioreactor.svg" width="100%" alt="Bioreactor · UCL ENGF0001 · Group 17 — Temperature, stirring and pH">
</p>

<p align="center">
  <a href="#quickstart"><strong>Quickstart</strong></a> ·
  <a href="#demo-day">Demo day</a> ·
  <a href="#simulator-replay">Results</a> ·
  <a href="#tests">Tests</a>
</p>

We built **Bioreactor** for [UCL’s ENGF0001 Challenge 2](docs/challenge-2/README.md) (2026/27). Try the dashboard with simulated readings or explore the [Arduino sketches](bench/README.md) for the water rig.

## Quickstart

Run the demo from the repository root with **Python 3.10+**. No extra packages or hardware needed.

```sh
python3 dashboard/server.py \
  --mode demo \
  --log /tmp/rig-demo.jsonl
```

Open [the dashboard](http://127.0.0.1:8080/), select **Temperature**, enter **31.5 °C** and click **Request target**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png">
  <img src="docs/images/dashboard-light.png" width="100%" alt="Demo dashboard with a vessel schematic, three two-minute plots and a confirmed temperature target of 31.5 °C">
</picture>

The dashed line jumps to **31.5 °C** while the solid line catches up. **Confirmed in telemetry** means the mock controller reported the new target with the matching command ID.

<details>
<summary><strong>Try the two-board simulation</strong></summary>

Stop the server with **Ctrl+C**, then restart it with a [simulated ESP32 gateway and Nano controller](dashboard/README.md#two-board-gateway-demo).

```sh
python3 dashboard/server.py \
  --mode demo \
  --demo-link two-board-sim \
  --log /tmp/two-board.jsonl
```

Repeat the request and look for `CMD`, `ACK` and `TEL` in the serial monitor. The JSON Lines log links the request, acknowledgement and reported target by command ID. **Export CSV** saves up to 300 recent samples.

</details>

## Demo day

> it was genuinely la fairs during the actual demo though

The [14 December checklist](bench/README.md#physical-demo-on-14-december) covers the two Nano ESP32 boards on the water rig. For the earlier Uno pH test, see the [raw readings and repeat check](evidence/ph-probe/2026-12-02-buffer-run/README.md) or the [calibration plot](evidence/ph-probe/2026-12-02-buffer-run/calibration.png).

## Simulator replay

The fault detector uses a separate, read-only UCL simulator feed. The purple bands mark the eight temperature sensor faults in the [11 December recording](anomaly/results/campus-replay.md).

[![Temperature over 4,030 seconds of simulator data, with eight labelled periods of sensor bias and a 30 °C target](docs/images/simulator.svg)](anomaly/results/campus-timeline.pdf)

When the first fault cleared, the sensor read **35.95 °C** against a **30 °C** target. That gap kept the original alarm on. The revised detector looks for sudden changes in the reading to tell when a fault starts and ends.

The revised detector caught all 543 fault windows in the 3,600 one-second samples. False positives fell from **2,597 to zero**. We used the same recording to develop and score the revision. We still need to test it on a fresh capture.

[Replay the recording](anomaly/campus-capture.md#replay-oms-campus-recording) · [Full timeline](anomaly/results/campus-timeline.pdf) · [Metrics](anomaly/results/campus-metrics.json) · [Synthetic tests](anomaly/synthetic-replay.md)

## How the parts connect

The [dashboard](dashboard/README.md) and [FlowFuse view](flowfuse/README.md) share a Python backend. The [two-board firmware](firmware/README.md) generates synthetic readings and never drives the physical rig.

| Mode | Data path |
| --- | --- |
| [Laptop](#quickstart) | The dashboard exchanges requests and readings with a mock controller or a simulation of both boards. |
| [USB](dashboard/README.md#real-boards-over-usb) | The ESP32 gateway passes commands to the Nano over I²C. Only the [command demo builds](firmware/README.md#synthetic-command-demo) accept requests. Networking stays off. |
| [Live](dashboard/README.md#live-telemetry) | The dashboard receives readings from [MQTT](dashboard/README.md#connect-an-mqtt-broker) or a local adapter. It rejects target requests. |

The [proposal](docs/Group-17-Proposal.pdf#page=3) and [system diagram](docs/system-architecture.svg) show a planned network control path. The dashboard cannot control the physical rig remotely.

## Status

Both laptop demos passed the request and confirmation checks. The [handover](docs/challenge-2/README.md) tracks the remaining hardware and network checks against the [course requirements](docs/challenge-2/sources.md).

<details>
<summary><strong>Software checks and bench evidence</strong></summary>

| Area | Evidence |
| --- | --- |
| Dashboard | HTTP tests followed each request through acknowledgement and confirmation in telemetry. |
| Firmware | C++ host tests cover the snapshot and command formats. The Python simulation uses the same reference frames and serial transcripts. The USB test uses a pseudo-terminal. |
| Bench | The [Uno test](docs/ph-probe-circuit.md) used pH 4, 7 and 10 buffers on 2 December 2026. The team [reported the stirrer starting and stopping](docs/challenge-2/README.md#evidence-available-on-2-december) that day without a saved log. |
| Builds | The physical bench sketches and synthetic firmware compiled on 14 December. See the [build guide](docs/challenge-2/build.md) and [board commands](firmware/README.md#compile). |

The records here do not verify the integrated control loops, board startup, [physical I²C and USB links](firmware/README.md#next-bench-check), gateway Wi-Fi and broker connection, or the FlowFuse view.

</details>

## Tests

```sh
python3 -m unittest discover \
  -s dashboard -v
python3 -m unittest discover \
  -s anomaly -v
```

The dashboard suite runs the C++ command test when a compiler is available. Run [`bench/tests/run.sh`](bench/tests/run.sh) for both wire formats and the mock hardware tests.

<details>
<summary><strong>Run just the two C++ protocol tests</strong></summary>

```sh
c++ -std=c++11 -Wall -Wextra -Werror -I firmware/libraries/WaterRigSnapshot/src \
  firmware/test_snapshot.cpp -o /tmp/water-rig-snapshot-test && /tmp/water-rig-snapshot-test
c++ -std=c++11 -Wall -Wextra -Werror -I firmware/libraries/WaterRigSnapshot/src \
  firmware/test_command.cpp -o /tmp/water-rig-command-test && /tmp/water-rig-command-test
```

</details>

---

[Challenge 2 handover](docs/challenge-2/README.md) · [Assessment and demo](docs/challenge-2/assessment.md) · [Anomaly detection](anomaly/README.md) · [Back to top](#bioreactor)
