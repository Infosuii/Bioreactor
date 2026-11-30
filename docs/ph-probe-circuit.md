# pH probe and dosing pump circuit

This is the proposed Arduino Uno R3 bench circuit for Group 17’s water-based teaching rig. The DFRobot SEN0161 probe interface follows the manufacturer’s wiring guide and matches the local pH sketch’s `A0` input. The pump driver circuit applies to two-wire brushed DC dosing pumps. The actual pump type and electrical ratings still need to be confirmed.

![Schematic showing the pH probe and signal conditioner, the Arduino Uno, and two protected low-side pump drivers](ph-probe-circuit.svg)

## Wiring

| Connection | Wiring |
| --- | --- |
| pH probe | Plug the probe’s BNC cable into the SEN0161 signal conditioner. |
| SEN0161 to Uno | Connect analog output `A` to `A0`, `+` to the Uno’s `5V`, and `-` to the Uno’s `GND`. Power the Uno via USB. |
| Acid pump gate | The Uno’s `ACID` PWM output connects through R1 to Q1 gate. R2 connects Q1 gate to its source. |
| Alkali pump gate | The Uno’s `ALKALI` PWM output connects through R3 to Q2 gate. R4 connects Q2 gate to its source. |
| Pump power | Connect both pump positive leads to the current-limited external supply positive. Connect the acid pump negative lead to Q1 drain and the alkali pump negative lead to Q2 drain. |
| Flyback protection | Wire D1 across the acid pump and D2 across the alkali pump. Each diode’s banded cathode connects to supply positive. Each anode connects to its pump negative lead at the corresponding MOSFET drain. |
| Common return | Run separate leads from Q1 source, Q2 source, and Uno GND to the negative terminal of the pump supply. |

## Details to confirm against the lab kit

- R1 and R3 limit the gate charging current. R2 and R4 hold the MOSFETs off while the Uno pins are high impedance. The resistor values, MOSFET and diode part numbers, and pump ratings are unspecified in the proposal.
- Confirm the actual pumps’ rated voltage and startup or stall current against the lab kit. Record the Uno pin numbers assigned to `ACID` and `ALKALI` in the pump firmware.
- With the pumps disconnected, confirm that each gate is low at reset and that the sensor board’s output stays within the Uno’s analog input range. Test which pump responds to each pin using water before connecting dosing lines.
- This pin map is for the Uno R3 bench setup. The proposal’s integrated architecture uses a Nano ESP32. Verify the sensor output voltage and choose a gate drive suitable for 3.3 V GPIO before integrating with that board.

## Manufacturer references

- [Arduino Uno R3 pinout](https://docs.arduino.cc/resources/pinouts/A000066-full-pinout.pdf)
- [DFRobot SEN0161 wiring guide](https://wiki.dfrobot.com/sen0161/docs/19898)
- [Group 17 proposal and circuit slide](Group-17-Proposal.pdf)
