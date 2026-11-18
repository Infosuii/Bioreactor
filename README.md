# Connected Bioreactor | Week 6

UCL ENGF0001 Engineering Challenges, Challenge 2 (CS/EEE). The project is to build a connected control system for a small water-based laboratory testbed. It measures temperature, stirring speed and pH, maintains operator-selected setpoints, and makes readings and history available remotely. The course also asks for a live anomaly detector on a separate simulated telemetry stream.

**Status as of 18 November 2026.** The team is in term Week 6, the start of the post-reading-week implementation, calibration and integration phase. The reviewed folder contains 18 course resources, including a ZIP with a motor starter sketch shown inside a slide deck. The team's proposal slides, firmware, dashboard, wiring, calibration data and test results are still unverified in this repository. The connectivity path and test sequence below are a working plan.

## Requirements and acceptance evidence

| Requirement | Course target | Evidence to collect |
| --- | --- | --- |
| Heating | Maintain an adjustable setpoint in 25–35 °C within ±0.5 °C. Assumed inlet water temperature is 10–20 °C. The designer chooses the default. | Calibrate against a reference thermometer. Plot measured temperature against the requested target and tolerance band at several points. Record steady-state error, overshoot and settling time. |
| Stirring | Maintain an adjustable setpoint in 500–1,500 RPM within ±20 RPM. The designer chooses the default. | Validate the RPM estimate against a tachometer. Log setpoint steps, measure steady-state error and record the speed range the installed assembly actually reaches. |
| pH | Maintain an adjustable setpoint in the 3–7 sensing range, with a default of 5. The supplied specification gives no numerical tolerance. | Calibrate against lab-provided reference solutions or a reference pH meter. Report measured error and achieved stability. |
| Connectivity and UI | Remotely display and log all three measurements and adjust the setpoints during operation. | Demonstrate a command from the dashboard reaching the controller, the applied setpoint appearing in telemetry, and the measurements appearing in the history. |
| Data analysis | Score each simulator summary for anomalies and demonstrate the detector on a live stream. | Record TP, TN, FP and FN on labelled streams. Include the run conditions and summary counts in the final report. |

The physical targets and testing criteria come from *Connected Bioreactor Design Specification*, p. 4, and *Calibration and Testing*, pp. 2 and 6–8.

## Subsystem responsibilities

- **Heating** pairs a thermistor with a controlled heater. Convert the raw sensor reading to °C with a measured calibration. Compare the result with the setpoint and record the effect of each controller setting. The feedback lecture covers hysteresis, P, PI and PID.
- **Stirring** combines a geared motor, an encoder and speed feedback. Use the pulse count for the fitted encoder and validate the conversion against an independent tachometer before tuning the controller.
- **pH** pairs a probe and breakout board with two dosing pumps on the teaching rig. Keep the raw signal and calibrated pH in the test log so probe error can be distinguished from controller behaviour. Follow the lab's handling instructions for the probe and test solutions.
- **Connectivity and UI** move measurements, setpoints and status between the local controller and the operator. The dashboard needs current values, identifiable measurement units and an indication of whether a requested change has taken effect.
- **Data analysis** scores the course simulator stream independently of the physical testbed. The detector can run in Python on a laptop or on an ESP32.

### Hardware details to confirm first

| Material | Hardware described | Why it matters |
| --- | --- | --- |
| Design specification and Bioreactor Tips | Reflective optical encoder with **2 pulses per output-shaft revolution**. | This count applies to the optical testbed. |
| Task 5.5 motor exercise | Geared Hall encoder with **70 pulses per output-shaft revolution**. The handout describes a maximum output speed of about **1,000 RPM** for its assembly and a controller exercise around **300–1,000 RPM**. | The encoder conversion and achievable speed depend on the assembly. Confirm with the teaching team how to evaluate the **1,500 RPM** specification if this is the fitted unit. |
| Design spec, connectivity notes and motor starter | The design spec describes an Uno plus ESP32. The connectivity notes show an **Arduino Nano ESP32** and **ESP32 DevKitC V4**. The motor starter uses AVR Uno/classic Nano Timer1 registers. | Identify the exact board and encoder before porting the starter, assigning pins, or assuming compatible logic levels and PWM settings. |
| Generic transistor lab and Task 5.5 | The two examples describe different motor supply arrangements. The generic lab deck also has conflicting diode wording and figure captions. | Use the diagram and guidance for the actual lab assembly. Ask the lab staff to confirm power and protection before applying power. |

## Working connectivity design

The Arduino Nano ESP32 is the candidate local controller. It reads sensors, executes feedback loops and owns the applied setpoints. A wired board-to-board link connects to the ESP32 DevKitC, which bridges to an MQTT broker over Wi-Fi. The dashboard and logger subscribe to telemetry. Commands travel back through the same path, with confirmation from the local controller.

```mermaid
flowchart TD
    S["Temperature, pH and speed sensors"] --> C["Local controller"]
    C --> A["Heater, stirrer and pump outputs"]
    C <-->|"Wired messages"| G["ESP32 gateway"]
    G <-->|"MQTT over Wi-Fi"| B["MQTT broker"]
    B <-->|"Readings and setpoints"| U["Dashboard"]
    B --> L["Logger"]
```

The course notes compare UART, SPI and I²C for the board link. Agree on the transport, pin mapping, framing and message rates before integration. For a first end-to-end test, send one timestamped or sequenced measurement with its units, a setpoint command with an ID, and a response identifying the applied value or the reason for rejection. Agree how the dashboard signals stale data and what the controller does when the gateway disconnects. Run simulator telemetry and team-device telemetry under different topic namespaces.

## Simulator anomaly detection

The lab handout specifies one JSON summary per second on `bioreactor_sim/<stream>/telemetry/summary` and describes UCL network or VPN access. Use the broker details from the current Moodle handout. The JSON includes a window timestamp, temperature, pH and RPM summaries, actuator values, setpoints and optional fault labels.

| Stream | Use |
| --- | --- |
| `nofaults` | Establish the statistical baseline on clean data. |
| `single_fault` | Evaluate against temperature sensor bias. |
| `three_faults` | Evaluate temperature sensor bias, pH sensor offset and reduced heater power, including overlapping faults. |
| `variable_setpoints` | Optional stress test for distinguishing legitimate setpoint transitions from faults. |

A simple baseline is to score deviations in measured variables and actuator duty from their normal ranges, using z-scores or robust median/MAD estimates. Use hysteresis or a short window if brief fluctuations cause frequent alarm changes. Fault labels serve as ground truth for evaluation only. Collect per-sample confusion counts, precision, recall and F1 on labelled evaluation runs, and preserve timestamps to inspect delayed alarms or recovery. The final live stream may omit labels.

## Week 6 integration and test sequence

1. Confirm the team's proposal decisions, subsystem owners, boards, encoder type and wiring with the lab kit in front of you. Record open decisions and the owner of each interface.
2. Calibrate sensors independently against the thermometer, tachometer and lab pH references. The testing handout calls for booking a 15-minute tachometer slot. Save reference values, raw readings, calibration fits and residuals.
3. Test each local loop with its own logged setpoint, measured value and output. Record the tested range, accuracy, repeatability, resolution and settling time. If a target is missed, report the achieved range and conditions.
4. Bring up the controller-to-gateway link and prove a full dashboard command and telemetry response for one measurement. Expand to all three subsystems and exercise reconnects, invalid setpoints and telemetry gaps.
5. Evaluate the simulator detector in parallel. Keep one record per run with date, firmware or software revision, setup, target, observed values, and result. Use the records as evidence for the demonstration and report.

The challenge schedule places implementation and integration in term Weeks 6–9 and the team demonstration and final report work in Week 10. The supplied slides use different dates and week numbering. Use the current Moodle assessment page for deadlines. The supplied proposal format covers the context, overall block diagram, four subsystem diagrams and a flowchart for the fifth subsystem. Its rubric weights problem understanding, design proposal, communication and technical content equally. The workshop guide calls for a weekly record of progress, blockers and next actions and asks one team member to submit it within 48 hours.

## Source index

The source documents are course materials. [UCL Moodle course](https://moodle.ucl.ac.uk/course/view.php?id=60805)

| Folder item | What it establishes |
| --- | --- |
| `0_Challenge 2-CSEEE_Housekeeping.pptx` | Teaching arrangements and term-week schedule. |
| `1_Introduction to the CSEEE Challenge 2 Project.pptx` | Project scope, monitoring and control objectives, team roles and assessment overview. |
| `2_Design Approaches and Tools_v2_notes.pdf` | Requirements, diagrams, wireframes and bottom-up testing. |
| `3_Bioreactor Design Specification v4_notes.pdf` | System targets and physical testbed overview. |
| `AnomalyDetection.pdf` | Simulator streams, evaluation task and live demonstration expectations. |
| `Anomaly_detection_slides.pdf` | Detector methods, metrics and example message layout. |
| `Bioreactor Tips.pdf` | Sensor signal types, calibration and control overview. |
| `Connectivity.pdf` | Candidate boards, wired protocols, MQTT and dashboard options. |
| `Design Example.pdf` | Worked example of calibration and test evidence using a separate robot project. |
| `ENGF0001 EECS Sessions 6-8_Testing your system.pdf` | Lab references, real-time setpoints and performance evidence. |
| `ENGF0001 Team Meeting Slides for Workshops.pdf` | Weekly meeting prompts, records and team roles. |
| `ENGF0001 Team Proposal Presentation Rubric.docx` | Proposal assessment criteria. |
| `IEP Challenge.docx` | Lab component tray inventory. |
| `Introduction_to_Feedback_Control_Systems.pptx` | Hysteresis, P/PI/PID, PWM and tuning concepts. |
| `Introduction_to_Transistors.pdf` | Switching devices and inductive-load protection concepts. |
| `Task 5.5 (Monday amp Wednesday) Motor subsystem instructions and starter code [1 hour]-20261118.zip` | Contains `MotorHallSensorInstructions.pptx`, with Hall assembly details and an AVR example embedded on slide 5. |
| `Using a Transistor to Control High Current Loads with an Arduino.pptx` | Generic switching and PWM lab exercise. |
| `proposal_presentation_guidelines.pdf` | Proposal format and five-subsystem scope. |
