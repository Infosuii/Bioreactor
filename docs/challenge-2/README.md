# Challenge 2 handover

UCL ENGF0001 Engineering Challenges 2026/27, CS–EEE, Group 17. Checked 1 December 2026 (term Week 8). The course scenario is BCG vaccine manufacturing in Uganda. The deliverables here are the connected controller for the water-based teaching rig and a detector that analyses the course's separate simulator stream.

| Start with | What it covers |
| --- | --- |
| [Group 17 proposal PDF](../Group-17-Proposal.pdf) | Team design and subsystem diagrams, plus the Uno pH circuit added to the repo on 30 November. |
| [Build and test guide](build.md) | Hardware assumptions, bring-up, calibration, software interfaces, tests, and evidence for all physical subsystems. |
| [Simulator anomaly detection](anomaly-detection.md) | MQTT access and payload, training and evaluation, metrics and live demo. |
| [Assessment and demo](assessment.md) | Deadlines, what the team needs to show, report structure, and coursework links. |
| [Course sources](sources.md) | Moodle links to specifications, workshop tasks, handouts, rubrics and supporting references. |

## Requirements and proposed defaults

| Subsystem | UCL requirement | Group 17 proposal |
| --- | --- | --- |
| Heating | Adjustable 25–35 °C, held within ±0.5 °C. Inlet-water assumption 10–20 °C. | Start at 30 °C. Thermistor divider, PI control with anti-windup and a bounded heater output. |
| Stirring | Adjustable 500–1,500 RPM, held within ±20 RPM. | Hall gearmotor, start at 600 RPM, proposed range 500–1,000 RPM. Compare the measured loaded range with the full course requirement. |
| pH | Adjustable pH 3–7, default 5. The course specification gives no numeric tolerance. | Conditioned analog probe and separate acid/alkali pumps. Dose once, wait for mixing and measure again. |
| Connectivity and UI | Monitor and log all three measurements and change all three setpoints during operation. | Nano ESP32 controls the rig locally. ESP32 DevKitC relays over Wi-Fi/MQTT. Node-RED and FlowFuse Dashboard show readings, trends, applied setpoints and status. |
| Anomaly detection | Train on `nofaults`, evaluate on `single_fault` second by second, and demonstrate live. | Laptop detector uses fixed healthy medians/spreads, measures deviations and actuator effort, and raises an alarm from the largest feature score. |

[Design specification, p. 4](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105523) · [Calibration and testing, pp. 2, 6–8](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105564) · [Simulator brief, pp. 2–4](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201) · [Proposal PDF, slides 1–8](../Group-17-Proposal.pdf)

The course asks the team to justify its chosen operating setpoints. The proposal's 30 °C and 600 RPM are initial test settings.

## Evidence available on 2 December

| Area | Evidence available | Still to confirm or collect |
| --- | --- | --- |
| Team design | [Proposal and circuit slide](../Group-17-Proposal.pdf) and [system diagram](../system-architecture.svg). The repo PDF includes a later Uno circuit slide. | Exact as-built board allocation, integrated pin map, final component values and current subsystem owners. The revision of the deck attached to the Moodle submission was not verified. |
| Stirrer | [Nano ESP32 serial-controlled starter](../../bench/Stirrer/Stirrer.ino). The checked-in sketch compiled for `esp32:esp32:nano_nora` using core 4.0.0. On 2 December, Tamim reported that the motor started on `RPM 600` and stopped on `STOP`. | Record the tested revision and load. Check Hall signal levels, tachometer readings, the loaded speed range and the response to setpoint changes. |
| pH | Uno R3 bench schematic in the proposal and [Uno pH probe wiring notes](../ph-probe-circuit.md). On 2 December, the [Uno bench sketch](../../bench/pH/ph_probe_test/ph_probe_test.ino) was calibrated with pH 4, 7 and 10 buffers. The [raw readings and calibration plot](../../evidence/ph-probe/2026-12-02-buffer-run/README.md) include a repeat check in the pH 10 buffer that averaged 10.0078 over 60 readings. | Fitted pump ratings, drive circuit and pin numbers, independent pH validation and checks on the integrated controller board. |
| Heating | [Nano ESP32 bench sketch](../../bench/Heating/Heating.ino) with an explicit start command, latched faults and calibration checks. | Revised circuit and hardware cutoff, thermometer calibration, temperature tracking plots and a powered bench test. |
| Gateway and dashboard | [Inert firmware](../../firmware/README.md), [Python dashboard and logger](../../dashboard/README.md) and [FlowFuse view](../../flowfuse/README.md). The opt-in [synthetic command demo](../../firmware/README.md#synthetic-command-demo) carries a dashboard request through the gateway to the inert controller over I²C and returns the correlated acknowledgement and telemetry. This has been checked in host tests and a laptop simulation only. | The default and command-demo builds compiled on 14 December. Bench verification of both boards and the read-only broker path remains open. Physical command integration with real actuators remains outside this checkout. |
| Simulator detector | [Campus capture replay](../../anomaly/results/campus-replay.md), alongside separate [synthetic fixtures](../../anomaly/synthetic-replay.md). | Independent evaluation on a fresh capture remains open. |

Open items describe evidence available for the handover. Work done elsewhere can be recorded here with a link to the actual code, circuit, or test log.

## Bench wiring update on 9 December

The combined Nano ESP32 bench sketch uses A0 for the pH conditioner, A1 and A2 for the two pump driver signals, and D2 for stirrer Hall feedback. The pump command labels map A1 to acid and A2 to alkali pending a water test. Heating uses its own board. [RigBench wiring and commands](../../bench/RigBench/README.md)

## Simulator results on 11 December

The [campus replay](../../anomaly/results/campus-replay.md) covers eight complete temperature-bias episodes. On the 3,600 one-second windows, the revised detector recovered all 543 positive labels and reduced false positives from 2,597 to zero. Performance on a fresh fault capture remains unverified.

## Physical demo on 14 December

Use the [two-Nano checklist and current limits](../../bench/README.md#physical-demo-on-14-december). The physical sketches and the inert two-board demo have separate interfaces.

## Integration order

1. Compare the kits and each teammate's current work. Write down the exact boards and parts, who owns each subsystem, and which firmware revision goes with each circuit.
2. Bring up one sensor or actuator at a time and save calibration data. Run local loop tests with independent references before combining loops.
3. Agree the Nano–gateway interface and prove one dashboard setpoint round trip. Then connect all three controls and capture an integrated run. Keep the detector work moving in parallel using the simulator.
4. Give each demo and report owner a repeatable run, a plot or trace and the raw data behind it. Record the gap if a fitted component cannot meet a target.
