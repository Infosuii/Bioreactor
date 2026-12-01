# Challenge 2 sources

Use the [ENGF0001 2026/27 Moodle course](https://moodle.ucl.ac.uk/course/view.php?id=60805). The links below target current-year activities. Source files found in Moodle are linked so the team can open the current versions.

## Project, design and build

| Source | What to look for |
| --- | --- |
| [Housekeeping](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105506) · [Updated schedule](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105507) · [Team roles](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105509) | Teaching arrangements, session schedule and team roles. |
| [Project introduction](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105519) · [Design approaches](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105521) · [Design example](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105534) | Work breakdown, project scenario, diagrams, wireframes and example test evidence. |
| [Design specification with notes](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105523) · [Key testbed elements](https://moodle.ucl.ac.uk/mod/page/view.php?id=9105524) | Page 4 gives system targets. Pages 5–8 describe the example rig, optical encoder, pumps, heater and thermistor. |
| [Task 5.3 roles](https://moodle.ucl.ac.uk/mod/page/view.php?id=9105545) · [Task 5.4 sketches and modelling](https://moodle.ucl.ac.uk/mod/page/view.php?id=9105546) · [Task 5.6 implementation plan](https://moodle.ucl.ac.uk/mod/page/view.php?id=9105548) · [Proposal guidelines](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105551) | Subsystem ownership, breadboard/circuit work, project plan and presentation format. |
| [Task 5.5 motor folder](https://moodle.ucl.ac.uk/mod/folder/view.php?id=9105547) · [Motor Hall guide and AVR starter](https://moodle.ucl.ac.uk/pluginfile.php/10869026/mod_folder/content/0/MotorHallSensorInstructions.pptx) | Hall encoder, power and motor circuit. The AVR example is embedded on slide 5. |
| [Bioreactor tips](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105559) · [Kit parts list](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105560) · [Course pH board link](https://moodle.ucl.ac.uk/mod/url/view.php?id=9105561) · [Motors and pumps note](https://moodle.ucl.ac.uk/mod/page/view.php?id=9105565) | Signals, component inventory, manufacturer guidance and bench hardware requirements. |
| [Calibration and testing](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105564) | Reference equipment, tachometer booking, handling of the heater and pH solutions, metrics and test expectations. |
| [Transistors](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105526) · [High-current loads lab](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105578) · [Feedback control](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105527) | Switching, protection, PWM, hysteresis, P/PI/PID and tuning. |
| [Connectivity](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105529) · [Eduroam starter](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105531) | Board options, serial interfaces, MQTT, dashboard and network examples. |
| [2026/27 anomaly brief](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201) · [Week 5 data analysis task](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105556) · [Analysis lecture slides](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105532) | Use the October 2026 brief for the broker, stream names, required evaluation and live detector demo. The lecture gives algorithm options and an example payload. |

## Group 17 sources

| Source | What it establishes |
| --- | --- |
| [Team proposal PDF in the repository](../Group-17-Proposal.pdf) | Slides 1–7 describe design intent across the five subsystems. Slide 8 adds the Uno R3 pH bench circuit. |
| [System architecture drawing](../system-architecture.svg) | Proposed division between the local controller, gateway, UI/logger and separate simulator detector. |
| [Stirrer firmware](../../firmware/Stirrer/Stirrer.ino) | Checked-in Nano ESP32 stirrer starter and its actual pin assignments, control loop and serial protocol. |
| [pH probe branch notes](https://github.com/Infosuii/Bioreactor/blob/851d3ad/docs/ph-probe-circuit.md) · [Schematic](https://github.com/Infosuii/Bioreactor/blob/851d3ad/docs/ph-probe-circuit.svg) | Uno/SEN0161 bench circuit and the electrical details that still need checking. |

## Integration, demo and report

- Work through [Week 6 bring-up](https://moodle.ucl.ac.uk/course/view.php?id=60805&section=42#tabs-tree-start), the [Week 7 team meeting](https://moodle.ucl.ac.uk/mod/page/view.php?id=9105577), [Week 8 integration and report preparation](https://moodle.ucl.ac.uk/course/view.php?id=60805&section=45#tabs-tree-start) and [Week 9](https://moodle.ucl.ac.uk/course/view.php?id=60805&section=46#tabs-tree-start). Week 5 was the team proposal and implementation-planning milestone.
- Use [Week 10](https://moodle.ucl.ac.uk/course/view.php?id=60805&section=47#tabs-tree-start) and [Assessment Submission](https://moodle.ucl.ac.uk/course/view.php?id=60805&section=48#tabs-tree-start) for the demo, report, rubrics, minutes and IPAC. Direct links are in the [assessment guide](assessment.md).

## Hardware and software references

- [Arduino Nano ESP32 datasheet](https://docs.arduino.cc/resources/datasheets/ABX00083-datasheet.pdf) · [Uno R3 pinout](https://docs.arduino.cc/resources/pinouts/A000066-full-pinout.pdf) · [Arduino ESP32 I²C](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/i2c.html) · [Arduino ESP32 LEDC PWM](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/ledc.html)
- [DFRobot SEN0161 guide](https://wiki.dfrobot.com/sen0161/docs/19898) · [Vishay IRF520 datasheet](https://www.vishay.com/docs/91017/irf520.pdf)
- [OASIS MQTT 3.1.1](https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/os/mqtt-v3.1.1-os.html) · [FlowFuse Dashboard](https://dashboard.flowfuse.com/) · [UCL VPN](https://www.ucl.ac.uk/isd/services/get-connected/ucl-virtual-private-network-vpn)

The Moodle MCP identified the current course and its project, build, simulator and assessment activities. Technical details were checked against current-course copies of the specification, testing and tips PDFs, Hall motor instructions and anomaly brief, and against the proposal and firmware in this repository. The design specification, Hall motor guide, demo instructions and schedule, final report template, and the two rubrics were downloaded directly through the MCP on 1 December. The [assessment guide](assessment.md) records the discrepancy between the current Week 10 date and the linked schedule.
