# Pump bench test

This sketch tests Group 17’s two pumps using water and manual serial commands. It runs on an Arduino Uno R3 or Arduino Nano ESP32.

## Wiring

| Board label | Connect to |
| --- | --- |
| D5 | Acid pump driver’s PWM input |
| D6 | Alkali pump driver’s PWM input |
| GND | Common return shared with both drivers and the pump supply negative |

Use the two active-high MOSFET channels in the [Group 17 circuit drawing](https://github.com/Infosuii/Bioreactor/blob/851d3ad/docs/ph-probe-circuit.svg). For that low-side circuit, each pump’s positive lead goes to the rated external pump supply and its negative lead goes to its MOSFET drain. Each channel needs a gate pull-down to keep it off during Arduino reset and a flyback diode across the motor with the banded end at supply positive. The Arduino pins carry PWM control signals only.

D5 and D6 are the proposed bench assignments. Check the fitted pump and driver labels with EEE before applying pump power. UCL’s example pumps are 6 V, 1 A each. Use the actual labels and a current-limited supply sized for the pumps’ startup current. The inputs must accept active-high PWM at 5 V on the Uno or 3.3 V on the Nano ESP32. Confirm that both driver outputs are off at reset with the pumps disconnected. [UCL design specification, p. 5](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105523) · [Uno R3 pinout](https://docs.arduino.cc/resources/pinouts/A000066-full-pinout.pdf) · [Nano ESP32 user manual](https://docs.arduino.cc/tutorials/nano-esp32/cheat-sheet/)

## Run the test

1. Open `Pumps.ino` in Arduino IDE, select the board and USB port, and upload. Uploading replaces the sketch currently on that board.
2. Open Serial Monitor at **115200 baud** with **Newline** selected. With the motor supply disconnected, check D5 and D6 with a scope, logic analyser or two LEDs with series resistors. Both should be off after reset.
3. Send `ACID`. D5 ramps up over one second and turns off two seconds after the command. D6 stays off. Send `ALKALI` during the run to check it is rejected. A new command is accepted after both outputs have been off for half a second.
4. Send `ALKALI` and check D6 runs on its own. Send `STOP` during a run to turn both outputs off immediately. Then repeat with water to confirm the actual pumps and tubing match the commands. Keep the pump supply switch accessible while testing.

The pulse and ramp durations are initial bench settings. Automatic pH dosing requires a calibrated probe, measured dose volumes and mixing time, and a stirring interlock. [UCL motor and pump guidance](https://moodle.ucl.ac.uk/mod/page/view.php?id=9105565)

## Verification

The sketch built for the Uno R3 (AVR core 1.8.8) and the Nano ESP32 (Espressif core 4.0.0, both pin numbering modes). Simulated serial and GPIO checks covered startup, the ramp, the two-second cutoff, rejected overlapping commands and `STOP`. The fitted driver and water flow still need a bench test.
