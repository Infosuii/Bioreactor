# Connected Bioreactor

Group 17’s UCL ENGF0001 Engineering Challenges project designs and tests a controller for a water-based teaching rig. The controller measures and adjusts temperature, stirring speed and pH. The dashboard monitors the rig, changes setpoints during operation and records data. A separate course simulator supplies the anomaly-detection exercise.

**Start with the [Challenge 2 handover](docs/challenge-2/README.md).** It covers the UCL requirements, Group 17’s design, what’s in the repo, and the measurements and decisions still needed. Coding agents can start at [AGENTS.md](AGENTS.md).

| Reference | Contents |
| --- | --- |
| [Group 17 proposal](docs/Group-17-Proposal.pdf) | System architecture, five subsystem designs and the Uno R3 pH bench circuit. |
| [Build and test guide](docs/challenge-2/build.md) | Hardware, calibration, firmware, integration and test evidence. |
| [Simulator anomaly detection](docs/challenge-2/anomaly-detection.md) | Streams, proposed detector, evaluation and live demo. |
| [Assessment and demo](docs/challenge-2/assessment.md) | Deadlines, demo preparation and the final report. |
| [Course sources](docs/challenge-2/sources.md) | Moodle specification, kit guides, rubrics and supporting docs. |
| [Stirrer firmware](firmware/Stirrer/Stirrer.ino) | Serial-controlled Arduino Nano ESP32 starter. |

## Dashboard

The [dashboard setup guide](dashboard/README.md) covers the local telemetry viewer, simulated setpoint requests and timestamped logs.

## Proposed system architecture

In the proposal, a Nano ESP32 reads the sensors, runs the local control loops and applies validated setpoints. It communicates over 3.3 V I²C with an ESP32 DevKitC gateway, which exchanges readings and commands over Wi-Fi and MQTT. The dashboard presents readings and the values applied by the local controller. The logger keeps a record of measurements, targets and outputs.

![Proposal architecture showing the local controller, the MQTT gateway, dashboard and logger, and the separate simulator detector](docs/system-architecture.svg)
