# Group 17 water teaching rig

UCL ENGF0001 Challenge 2, 2026/27. For the software demo, start at [Quickstart](#quickstart). For the report, go straight to the [campus replay results](anomaly/results/campus-replay.md). This repository holds Group 17's work toward a connected controller for the water-based teaching rig. It contains a laptop dashboard and logger, inert two-board firmware (Nano ESP32 controller and ESP32 gateway), standalone bench sketches, pH calibration evidence and course-simulator capture and replay results.

None of the firmware in [firmware/](firmware/README.md) reads a sensor or drives an output. The fitted rig, its control loops and the external broker path have not been tested from this repository. See [Status](#status).

## Quickstart

You need Python 3.10 or newer and a browser. Nothing needs installing. Run from the repository root:

```sh
python3 dashboard/server.py --mode demo --log /tmp/bioreactor-demo.jsonl
```

Open <http://127.0.0.1:8080/>. Select **Temperature**, enter 31.5 °C and press **Request target**. The request is confirmed once the mock controller's telemetry reports the same command ID. You can follow that ID through the request, acknowledgement and telemetry lines in the JSON Lines log.

To send the same request through a simulated gateway and the inert I²C controller, stop the server with Ctrl-C and start the [two-board demo](dashboard/README.md#two-board-gateway-demo):

```sh
python3 dashboard/server.py --mode demo --demo-link two-board-sim --log /tmp/bioreactor-two-board.jsonl
```

## How the parts connect

```mermaid
flowchart LR
  subgraph SIM["1 · Laptop simulation, no hardware"]
    D1["Dashboard<br/>--mode demo"] <-->|"targets · ack + telemetry<br/>private pipes"| M["mock_controller.py<br/>or two_board_sim.py"]
  end
  subgraph USB["2 · USB command demo, opt-in builds"]
    D2["Dashboard<br/>--demo-link serial"] <-->|"CMD · ACK, TEL<br/>USB serial"| G2["Gateway"]
    G2 <-->|"I²C command,<br/>ack, state"| C2["Nano controller<br/>integer model"]
  end
  subgraph LIVE["3 · Live telemetry, read-only"]
    C3["Nano controller<br/>synthetic snapshots"] -->|"I²C poll"| G3["Gateway"]
    G3 -->|"MQTT over TLS"| B[("Broker")]
    B --> D3["Dashboard<br/>--mode live"]
  end
```

1. **Simulation** runs everything on the laptop. Both links accept, reject and time out targets.
2. **USB command demo** is the only path that writes to a board. It needs the `WATER_RIG_COMMAND_DEMO` builds of both sketches, and the gateway refuses networking in that build. The values are still synthetic.
3. **Live telemetry** is read-only. The gateway's default build publishes the controller's synthetic snapshots. The dashboard rejects target requests in live mode.

With `--log`, every mode writes the same JSON Lines format. The [proposal](docs/Group-17-Proposal.pdf#page=3) and the [system diagram](docs/system-architecture.svg) show the intended integrated rig, where setpoints also travel over the network. That path has not been built.

## Where to look

| Area | Start here |
| --- | --- |
| Demo | [Dashboard guide](dashboard/README.md): demo scenarios, two-board link, live telemetry and MQTT. The [FlowFuse view](flowfuse/README.md) runs on the same Python backend. |
| Firmware | [Firmware guide](firmware/README.md): I²C and MQTT contracts, compile targets, Wi-Fi options, the [synthetic command demo](firmware/README.md#synthetic-command-demo) and the [next bench check](firmware/README.md#next-bench-check). |
| Bench sketches | [bench/](bench/README.md): standalone heating, stirrer, pump, combined RigBench and Uno pH sketches. See the [Uno pH circuit](docs/ph-probe-circuit.md). |
| Evidence | [pH buffer calibration, 2 December 2026](evidence/ph-probe/2026-12-02-buffer-run/README.md): raw CSVs, fit and plot. |
| Handover | [Challenge 2 handover](docs/challenge-2/README.md): requirements, evidence and open items, plus the [build guide](docs/challenge-2/build.md), [assessment and demo notes](docs/challenge-2/assessment.md) and [course sources](docs/challenge-2/sources.md). |
| Anomaly detection | [Simulator analysis](anomaly/README.md): campus capture, report results and separate synthetic tests. |
| Tests | [Run the tests](#tests) below. |

## Status

Checked on 13 December 2026 against the working tree. Hardware results come from the dated records linked here.

| Verified | How |
| --- | --- |
| Laptop demo, mock and two-board simulation | Dashboard unit tests, plus an HTTP request to the running server that was acknowledged and then confirmed by telemetry in each link. |
| I²C snapshot and command wire formats | C++ host tests for both, plus the Python simulation checked against the same golden frames and serial transcripts. |
| USB link handling | Tested through a pseudo-terminal standing in for the gateway port. No real board. |
| Anomaly replay | Unit tests and synthetic fixtures. [Synthetic replay guide](anomaly/synthetic-replay.md#run-the-synthetic-replays) |
| Uno pH probe calibration | pH 4, 7 and 10 buffers on 2 December. [Evidence](evidence/ph-probe/2026-12-02-buffer-run/README.md) |
| Stirrer start and stop | Team report on 2 December, with no saved log. [Handover](docs/challenge-2/README.md#evidence-available-on-2-december) |

| Not yet tested | Notes |
| --- | --- |
| Hardware upload and startup | The [physical bench sketches](bench/README.md#physical-demo-on-14-december) and [synthetic firmware](firmware/README.md) compiled on 14 December. No board was connected during review. |
| Two boards over I²C, and the USB command demo on hardware | The ESP32-S3 register-select behaviour is assumed by the simulation. [Bench check](firmware/README.md#next-bench-check) |
| Gateway Wi-Fi, eduroam and MQTT broker path | Needs an approved network, broker, CA and topic. |
| FlowFuse view | No recorded run. |
| Fitted sensors, actuators and control loops | Heating, stirring under load, pH dosing and the integrated rig. [Open items](docs/challenge-2/README.md#evidence-available-on-2-december) |
| Independent course-feed validation | The [11 December campus replay](anomaly/results/campus-replay.md) used the same capture to revise and evaluate the detector. A fresh validation run is still needed. |

## Tests

From the repository root, with Python 3.10 or newer:

```sh
python3 -m unittest discover -s dashboard -v
python3 -m unittest discover -s anomaly -v
```

The dashboard suite also compiles and runs `firmware/test_command.cpp` when `c++` is available, and skips that test otherwise. The two firmware host tests can also be run directly without the Arduino core:

```sh
c++ -std=c++11 -Wall -Wextra -Werror -I firmware/libraries/WaterRigSnapshot/src \
  firmware/test_snapshot.cpp -o /tmp/water-rig-snapshot-test && /tmp/water-rig-snapshot-test
c++ -std=c++11 -Wall -Wextra -Werror -I firmware/libraries/WaterRigSnapshot/src \
  firmware/test_command.cpp -o /tmp/water-rig-command-test && /tmp/water-rig-command-test
```

The [board compile commands](firmware/README.md#compile) need the Espressif Arduino core and PubSubClient.
