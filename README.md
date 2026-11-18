# Connected Bioreactor

This UCL ENGF0001 Engineering Challenges project brings Computer Science and Electronic and Electrical Engineering together to design, build and test a connected bioreactor controller. The water-based teaching rig is designed to measure and control temperature, stirring speed and pH. The dashboard will let an operator monitor readings, adjust setpoints during operation and review logged data. The anomaly-detection exercise uses telemetry from a separate course simulator.

## System architecture

In the proposed design, an Arduino Nano ESP32 reads the sensors, runs the local feedback loops and applies validated setpoints. A wired link connects it to an ESP32 DevKitC gateway, which exchanges messages with an MQTT broker over Wi-Fi. The dashboard displays readings and sends setpoint requests. The logger records measurements, setpoints and status. Confirmation comes from the local controller after it applies a request.

![Architecture diagram showing sensors and outputs on the local controller, an ESP32 gateway and MQTT broker linking it to the dashboard and logger](docs/system-architecture.svg)

| Direction | Data |
| --- | --- |
| Controller → gateway → broker → dashboard and logger | Measured temperature, pH and speed, active setpoints, and data freshness. |
| Dashboard → broker → gateway → controller | Requested setpoint and command ID. |
| Controller → gateway → broker → dashboard | Command ID and applied value, or the reason the request was rejected. |

The Group 17 proposal specifies a 3.3 V I²C link between the boards. Pin assignments, message format, update rate and controller behaviour during a gateway disconnect still need to be confirmed. Use separate MQTT topics for the physical rig and the course simulator. Use the simulator topics only for subscriptions.

## Requirements and acceptance evidence

| Requirement | Course target | Evidence to collect |
| --- | --- | --- |
| Heating | Maintain an adjustable setpoint in 25–35 °C within ±0.5 °C. Assumed inlet water temperature is 10–20 °C. The designer chooses the default. | Calibrate against a reference thermometer. Plot measured temperature against the requested target and tolerance band at several points. Record steady-state error, overshoot and settling time. |
| Stirring | Maintain an adjustable setpoint in 500–1,500 RPM within ±20 RPM. The designer chooses the default. | Validate the RPM estimate against a tachometer. Log setpoint steps, measure steady-state error and record the speed range the installed assembly actually reaches. |
| pH | Maintain an adjustable setpoint in the 3–7 sensing range, with a default of 5. The supplied specification gives no numerical tolerance. | Calibrate against lab-provided reference solutions or a reference pH meter. Report measured error and achieved stability. |
| Connectivity and UI | Remotely display and log all three measurements and adjust the setpoints during operation. | Demonstrate a command from the dashboard reaching the controller, the applied setpoint appearing in telemetry, and the measurements appearing in the history. |
| Data analysis | Train on `nofaults`, evaluate on `single_fault` and demonstrate the detector on a live stream. | Score every one-second summary and report TP, TN, FP and FN. Explain errors around fault onset and recovery. |

The physical targets and testing criteria come from *Connected Bioreactor Design Specification*, p. 4, and *Calibration and Testing*, pp. 2 and 6–8. The specification asks teams to justify their choice of operating setpoints.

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
| Task 5.5 motor exercise | Geared Hall encoder with **70 pulses per output-shaft revolution**. The handout describes a maximum output speed of about **1,000 RPM** for its assembly and a controller exercise around **300–1,000 RPM**. | Group 17 proposed **500–1,000 RPM**. Measure the range of the fitted assembly under load and confirm with the teaching team how to assess the course target of **1,500 RPM** if the Hall assembly is used. |
| Design spec, connectivity notes and motor starter | The design spec describes an Uno plus ESP32. The connectivity notes show an **Arduino Nano ESP32** and **ESP32 DevKitC V4**. The motor starter uses AVR Uno/classic Nano Timer1 registers. | Identify the exact board and encoder before porting the starter, assigning pins, or assuming compatible logic levels and PWM settings. |
| Task 5.5 and Arduino Nano ESP32 datasheet | The Hall exercise describes a 5 V motor and sensor supply. The Nano ESP32 has 3.3 V GPIO. | Confirm the motor supply, sensor signal levels and protection for the fitted hardware before applying power. [Nano ESP32 datasheet](https://docs.arduino.cc/resources/datasheets/ABX00083-datasheet.pdf) |

## Simulator anomaly detection

The 2026–27 handout specifies one JSON summary per second on `bioreactor_sim/<stream>/telemetry/summary`. Use the broker details from Moodle and connect from the UCL network or via the UCL VPN on a laptop. The JSON includes the measurement window, temperature, pH and RPM summaries, actuator values and setpoints. On labelled streams, `faults.last_active` and `faults.counts` describe fault activity within the window.

| Stream | Use |
| --- | --- |
| `nofaults` | Required baseline training on clean data. |
| `single_fault` | Required evaluation against temperature sensor bias. |
| `three_faults` | Optional evaluation with temperature sensor bias, pH sensor offset and reduced heater power. Faults may overlap. |
| `variable_setpoints` | Stretch goal for distinguishing scheduled setpoint transitions from faults. |

A simple baseline is to score deviations in measured variables and actuator duty from their normal ranges, using z-scores or robust median/MAD estimates. Hysteresis can reduce alarm flicker near the threshold. Use fault labels only to evaluate predictions. Record TP, TN, FP and FN second by second on labelled runs, and explain when false alarms and missed detections occur relative to the start and end of each fault. If using an alternative scoring method, justify it and report results under both methods. The final live stream may omit labels.

A read-only check on 18 November 2026 received seven valid JSON summaries on each of the four topics, at roughly one message per second per topic. This verified live delivery and the observed payload fields. Detector performance remains to be measured.

## Project roadmap

| Stage | Work | Deliverable or evidence |
| --- | --- | --- |
| Requirements and design, term Week 4 | Define the requirements, split the system into five subsystems and describe their interfaces and operator workflow. | Requirements, system block diagram, subsystem diagrams, flowcharts and dashboard wireframes. |
| Team proposal, term Week 5 | Explain the project context, proposed design and team roles. | Proposal presentation with an overall block diagram, diagrams for four subsystems and a flowchart for the fifth. The rubric weights problem understanding, proposal, communication and technical content equally. |
| Implementation and integration, term Weeks 6–9 | Build and calibrate the local control loops, integrate the gateway, dashboard and logging, and evaluate the simulator detector. | Calibration records, repeatable subsystem tests, end-to-end logs and detector results. |
| Demonstration and reporting, term Week 10 | Demonstrate the integrated rig and the live anomaly detector. Explain measured performance against the specification and document limitations. | Team demonstration and final report work. The course also lists individual social-impact and teamwork assessments. |

The supplied slides use different dates and week numbering. Check the current Moodle assessment page for submission dates. The workshop guide asks one team member to submit a weekly record of progress, blockers and next actions within 48 hours of the meeting.

## Testing and demonstration

1. Confirm the boards, encoder type, wiring and subsystem owners. Record the agreed interfaces before connecting the subsystems.
2. Calibrate sensors against a thermometer, tachometer and lab pH references. The testing handout asks teams to book a 15-minute tachometer slot. Save the raw readings, reference values, calibration fits and residuals.
3. Test the local loops across their supported ranges. For each run, log the setpoint, measured value and actuator output. Report accuracy, repeatability, resolution, steady-state error, overshoot and settling time where applicable.
4. Prove one end-to-end dashboard setpoint change first. Then exercise all three setpoints, history logging, invalid requests, loss of telemetry and reconnects.
5. Evaluate the simulator detector on `single_fault` and prepare the live demonstration. Keep dated test records with the software revision, test conditions and measured results for the final report.

If the rig misses a target, record the achieved range and the conditions under which it was measured.

## Project status

As of 18 November 2026, the team is in term Week 6, at the start of implementation, calibration and integration. This repository currently contains the project overview and its architecture diagram. Team firmware, dashboard code, and measured results are pending publication.

## Source index

The source documents are course materials. [UCL Moodle course](https://moodle.ucl.ac.uk/course/view.php?id=60805)

| Folder item | What it establishes |
| --- | --- |
| `0_Challenge 2-CSEEE_Housekeeping.pptx` | Teaching arrangements and term-week schedule. |
| `1_Introduction to the CSEEE Challenge 2 Project.pptx` | Project scope, monitoring and control objectives, team roles and assessment overview. |
| `2_Design Approaches and Tools_v2_notes.pdf` | Requirements, diagrams, wireframes and bottom-up testing. |
| `3_Bioreactor Design Specification v4_notes.pdf` | System targets and physical testbed overview. |
| `AnomalyDetection_2627.pdf` | 2026–27 simulator streams, required evaluation and live demonstration expectations. |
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
