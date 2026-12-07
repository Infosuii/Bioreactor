# Build and test guide

The [proposal PDF](../Group-17-Proposal.pdf) gives the intended circuits and control flow. Confirm the actual kit against the [parts list](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105560) and [motors and pumps note](https://moodle.ucl.ac.uk/mod/page/view.php?id=9105565) before wiring. Record the fitted part numbers, voltages, driver ratings, connector pinouts and GPIO labels. The course specification illustrates an Uno plus ESP32 and a two-pulse optical encoder. Group 17 proposes a Nano ESP32 plus DevKitC and a 70-pulse Hall assembly. Slide 8 is a separate Uno R3 pH bench circuit.

## Heating

- **Course testbed.** The illustrated assembly has a 10 kΩ thermistor and a 3 Ω heater rated at 30 W. Group 17 proposes a 3.3 V thermistor divider, a MOSFET stage and a separate heater supply. Its nominal 6 V across 3 Ω calculation gives 2 A and 12 W. Verify the installed parts, supply current capacity, switch drive and thermal performance with the demonstrator before energising. The proposal's IRF520 has its specified on-resistance at a 10 V gate drive. Choose the gate driver or switch using the actual gate voltage and current requirements.
- **Sensing and control.** Record simultaneous ADC and reference-thermometer values over the operating range. Fit the conversion to °C, then check it against the reference at additional points. The proposal starts at 30 °C and uses PI with bounded duty, anti-windup and cutoffs for bad sensing or high temperatures. Agree the pins, ADC settings and cutoff values once the hardware is known. The course handout warns that the element can cause severe burns. Measure the liquid using a thermometer and keep clear of the element.
- **Bench firmware.** The [Nano sketch](../../heating/heating.ino) starts with the output off. In Serial Monitor (9600 baud, Newline), enter `change-temperature 30` and `start-heating`. Use `stop-heating` to switch the output off. After a fault, `reset-fault` checks the current reading and leaves heating off. Calibrate with heating stopped. The initial switching band is ±0.25 °C. Confirm the revised sensor circuit, driver off level and independent cutoff with the demonstrator before energising.
- **Evidence.** Plot target, measured temperature, reference temperature and heater duty during warm-up and hold tests at several setpoints. Mark ±0.5 °C and note starting temperature, volume, overshoot, settling time and steady-state error. State the conditions and range actually achieved. A nominal power calculation does not establish heat-up time or the effect of heat loss.

[Proposal slide 3](../Group-17-Proposal.pdf#page=4) · [Design specification, pp. 4 and 8](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105523) · [Calibration and testing, pp. 3–8](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105564) · [Vishay IRF520 datasheet](https://www.vishay.com/docs/91017/irf520.pdf)

## Stirring

- **Encoder.** The lab Hall assembly uses a 10:1 gearbox and 70 pulses per output-shaft turn. The optical assembly in the design spec and tips uses two. Calculate RPM as `60 × pulses / (pulses_per_turn × elapsed_seconds)`, or `60 × pulse_frequency / pulses_per_turn` when measuring pulse spacing. At 70 pulses/turn, one count per 10 ms is about 85.7 RPM. The checked-in starter counts over about 100 ms, giving roughly 8.6 RPM per count, before other sources of measurement error. Confirm the encoder and measured resolution against the tachometer.
- **Hardware.** Task 5.5 specifies the Arduino 5 V supply for its particular motor/sensor assembly. Confirm the approved 5 V connection for the actual board and demonstrate a 3.3 V-compatible Hall signal at the Nano ESP32 input. Keep the short lead, supply decoupling and flyback protection specified in the motor guide. Verify the MOSFET, its gate drive, pull-down and diode polarity before attaching the motor. The 5 V motor exercise and the pH pump circuit use distinct power arrangements.
- **Repository starter.** [Stirrer.ino](../../firmware/Stirrer/Stirrer.ino) uses Nano ESP32 board labels D2 for the Hall input and D10 for the driver PWM (7.8 kHz, 10 bits via LEDC). It starts with the output off. Use the Serial Monitor at 115200 baud with Newline. The starter accepts `RPM 500` through `RPM 1000` and `STOP`, prints requested and measured RPM and duty, and stops on lost Hall pulses after its startup grace period. The sketch targets the newer ESP32 Arduino LEDC API. The course starter's AVR Timer1 registers are specific to the Uno/classic Nano. Read the checked-in sketch for current gains and timing.
- **Evidence.** Book the shared tachometer for 15 minutes. Run the impeller in the actual load, compare firmware RPM with tachometer readings, then do several setpoint steps starting around the proposed 600 RPM. Record start-up, settling, steady-state error, output saturation and the maximum repeatable loaded speed. The handout describes up to about 1,000 RPM for the Hall assembly at 5 V. Confirm how the course's 1,500 RPM target will be assessed if this kit reaches a lower ceiling.

Compile the starter from the repo root with the Espressif Arduino core installed.

```sh
arduino-cli compile --fqbn esp32:esp32:nano_nora firmware/Stirrer
```

[Proposal slide 4](../Group-17-Proposal.pdf#page=5) · [Task 5.5 motor guide, slides 2–5](https://moodle.ucl.ac.uk/mod/folder/view.php?id=9105547) · [Nano ESP32 datasheet](https://docs.arduino.cc/resources/datasheets/ABX00083-datasheet.pdf) · [Calibration and testing](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105564)

## pH

- **Bench circuit.** The Uno R3 drawing connects the glass probe to the SEN0161 conditioner via BNC and the conditioner analog output to Uno A0. It shows two low-side drivers with separate PWM gates, pull-downs, flyback diodes and a shared return to the rated, current-limited pump supply. The fitted driver parts, ratings and final pin assignments remain to be confirmed. The course example labels its two peristaltic pumps 6 V, 1 A. Read the actual pump labels and course motors/pumps note before using that figure. Recheck conditioner output range and driver compatibility before moving to the 3.3 V Nano ESP32.
- **Pump bench firmware.** [Pump test and wiring](../../firmware/Pumps/README.md) assigns D5 to the acid driver and D6 to the alkali driver for the bench setup. The serial commands run one timed, ramped water-test pulse at a time and accept `STOP` during a pulse. Confirm the pin assignments and driver on the fitted rig.
- **Calibrate first.** With dosing disabled, record stable raw ADC readings and reference pH for each labelled lab solution, along with the board, ADC setup and liquid temperature if available. Use enough reference points to estimate slope and offset and check residuals. Validate against another reference or the lab pH meter. The course asks you to use the solutions prepared by staff, rinse the probe between samples with the supplied distilled water and put the storage bottle back on at the end.
- **Dosing flow in the proposal.** Check that the pH reading is valid, stirring is available and the dose budget remains. With a reading inside the deadband, keep both pumps off. With a reading below target, use the alkali pump. Above target, use acid. Apply a bounded dose with one pump active, stop both for mixing, then sample again. Keep both off and flag a fault when checks fail. Agree the deadband, dose and mixing limits with the team based on bench tests using the lab-provided materials.
- **Evidence.** Verify which output runs each pump using water before connecting dosing lines. Save the calibration fit and validation error, then record pH, target, dose direction and duration, stirring and settling for a control test. Report the measured pH stability and any overshoot as team results.

[Proposal slides 7–8](../Group-17-Proposal.pdf#page=8) · [Group 17 Uno wiring notes](https://github.com/Infosuii/Bioreactor/blob/851d3ad/docs/ph-probe-circuit.md) · [DFRobot SEN0161 wiring and calibration](https://wiki.dfrobot.com/sen0161/docs/19898) · [Calibration and testing, pp. 3–4](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105564)

## Connectivity, dashboard and logging

Proposal path for readings is Nano ESP32 → 3.3 V I²C → DevKitC → Wi-Fi/MQTT broker → Node-RED + FlowFuse Dashboard and persistent logger. Setpoint requests take the reverse path. Confirm the applied value from the local controller so the operator can tell a pending request from a completed change. The local controller owns the control loops and interlocks.

| Interface | Agree or verify |
| --- | --- |
| Nano ↔ DevKitC | SDA, SCL, common ground, 3.3 V pull-ups, controller/target roles, address, bus speed, frame size/format, update interval and timeout. Check for pin clashes with sensor and actuator drivers. |
| Telemetry | Timestamp or sample age, sequence number, units, each reading and active target, actuator outputs and status. Agree the rig's topics, field names and frequency before either board or the dashboard depends on them. |
| Setpoint command | Unique command ID, target field and value. Validate order, type and range at the local controller. Define responses for duplicate, rejected and expired commands and what the operator sees on a timeout. |
| Acknowledgement | Matching command ID, actual applied value or rejection reason. Show the latest applied setpoint in telemetry. |
| Dashboard and logs | Show current measured and applied values with units, trends, connection and data freshness. Persist measurements, targets, outputs and the command result so a test can be replayed from the log. |
| Disconnect and recovery | Agree local behaviour on loss of the gateway or a sensor, and test reconnect. Check that an old command cannot unexpectedly change a target on recovery. |

Start with one valid command and capture the request, local acknowledgement, changed target and historical record with the same ID or timestamps. Repeat for all three subsystems, then test out-of-range input, stale data, duplicate commands and an interrupted connection. These checks describe the proposed interface and test work. The team still needs to ratify the wire format and topic names.

[Proposal slides 2 and 5](../Group-17-Proposal.pdf#page=3) · [Connectivity slides](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105529) · [Espressif I²C API](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/i2c.html) · [FlowFuse Dashboard](https://dashboard.flowfuse.com/)

## Test records

For each bench or integration run, record date, owner, branch/commit, board and part numbers, wiring revision, calibration, references used, test conditions, targets and acceptance criteria. Save a raw time series with units and status alongside the plot or result. Include accuracy against an independent reference, repeatability, resolution, settling time and steady-state error where applicable. If a test misses the spec, record the achieved range and the conditions under which it was measured.

[Calibration and testing, pp. 6–8](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105564)
