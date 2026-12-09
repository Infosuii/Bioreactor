# Group 17 pH and stirrer bench test

`RigBench.ino` reads the pH conditioner and controls the two pumps and the stirrer on an Arduino Nano ESP32. The heater runs on its own board with [heating.ino](../../heating/heating.ino).

## Wiring

| Nano pin | Signal |
| --- | --- |
| A0 | Conditioned pH probe output |
| A1 | Acid pump driver PWM |
| A2 | Alkali pump driver PWM |
| D2 | Stirrer Hall feedback, 70 pulses per output turn |
| D10 | Stirrer driver PWM |
| GND | Common signal return for the Nano and non-isolated drivers |

The pump and stirrer outputs go to active-high drivers. The motor and pumps use their rated external supplies. Keep those supplies off while connecting USB or uploading. The Nano expects 3.3 V-compatible signals on A0 and D2. [Nano ESP32 pinout](https://docs.arduino.cc/resources/pinouts/ABX00083-full-pinout.pdf) · [Group 17 pump circuit](https://github.com/Infosuii/Bioreactor/blob/851d3ad/docs/ph-probe-circuit.svg)

## Run the water test

1. Select **Arduino Nano ESP32**, upload `RigBench.ino`, and open Serial Monitor at **115200 baud** with **New Line**. Send `STATUS` to check that the pumps and stirrer are off. Use `STREAM-ON` for one update per second. The pH input is shown in millivolts. It needs its own calibration on this rig to convert to pH.
2. With water in the pump lines, send `ACID` and confirm that only the A1 channel runs. Then send `ALKALI` and confirm that only the A2 channel runs. Each pulse ramps over one second and stops after two seconds. There is a half-second pause between pulses. `STOP-PUMPS` stops either pump immediately.
3. Send `RPM 600`, check the measured RPM and send `STOP-MOTOR` to stop. `HALL` shows the D2 logic level and edge count if the stirrer does not detect feedback.
4. `STOP` stops both pumps and the stirrer. Disconnecting Serial Monitor also stops these outputs when the sketch detects the disconnect.
