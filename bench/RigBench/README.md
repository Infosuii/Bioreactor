# Group 17 pH and stirrer bench test

`RigBench.ino` reads the pH conditioner and controls the two pumps and the stirrer on an Arduino Nano ESP32. The heater runs on its own board with [Heating.ino](../Heating/Heating.ino).

## Wiring

| Nano pin | Signal |
| --- | --- |
| A0 | Conditioned pH probe output |
| A1 | Acid pump driver PWM |
| A2 | Alkali pump driver PWM |
| D2 | Stirrer Hall feedback, 70 pulses per output turn |
| D10 | Stirrer driver PWM |
| GND | Common signal return for the Nano and non-isolated drivers |

The pump and stirrer outputs go to active-high drivers. Follow the [Task 5.5 guide](https://moodle.ucl.ac.uk/mod/folder/view.php?id=9105547) for the kit Hall motor assembly. It specifies Arduino 5 V only and prohibits an external motor supply. Confirm the fitted board and supply arrangement with the demonstrator. The pumps use their separate rated supply. Keep those supplies off while connecting USB or uploading. The Nano expects 3.3 V-compatible signals on A0 and D2. [Nano ESP32 pinout](https://docs.arduino.cc/resources/pinouts/ABX00083-full-pinout.pdf) · [Group 17 pump circuit](https://github.com/Infosuii/Bioreactor/blob/851d3ad/docs/ph-probe-circuit.svg)

## Run the water test

1. Select **Arduino Nano ESP32**, upload `RigBench.ino`, and open Serial Monitor at **115200 baud** with **New Line**. Send `STATUS` to check that the pumps and stirrer are off. Use `STREAM-ON` for one update per second. The raw pH input is shown in millivolts. [Display pH on this Nano](#display-ph-on-this-nano) explains how to enable the estimate.
2. With water in the pump lines, send `ACID` and confirm that only the A1 channel runs. Then send `ALKALI` and confirm that only the A2 channel runs. Each pulse ramps over one second and stops after two seconds. There is a half-second pause between pulses. `STOP-PUMPS` stops either pump immediately.
3. Send `RPM 600`, check the measured RPM and send `STOP-MOTOR` to stop. `HALL` shows the D2 logic level and edge count if the stirrer does not detect feedback.
4. `STOP` stops both pumps and the stirrer. Disconnecting Serial Monitor also stops these outputs when the sketch detects the disconnect.

## Display pH on this Nano

This sketch keeps the existing raw millivolt status line and adds a separate
pH estimate for USB Serial Monitor. It uses the same type of three-buffer
least-squares fit as the Uno probe test, but with **mV measured on this
particular Nano**, using the same probe, conditioner and ADC settings. Do not
enter the Uno's ADC counts or reuse its slope and offset.

- If you already recorded settled Nano voltages for pH 4, 7 and 10, enter
  `PH-SET <mV at 4> <mV at 7> <mV at 10>` at **115200 baud, New Line**.
  Replace all three placeholders with your measured mV numbers, in that order.
- Otherwise gather the references outside the integrated demo with staff-supplied
  buffers and actuator power disconnected. In each labelled buffer, once the
  signal is stable, enter `PH-CAL 4`, `PH-CAL 7` or `PH-CAL 10` as appropriate.
  Rinse between buffers. The third valid reference saves a fit. The firmware
  checks for a stable signal and distinct, monotonic voltages.
- `PH-CAL` shows the saved values. `PH-CAL RESET` discards pending captures
  without deleting the saved fit. `STATUS` and `STREAM-ON` show the estimate
  alongside the raw mV. A missing fit or reading outside the reference span
  shows `pH=unavailable`.
- Ordinary restarts retain the fit in Nano Preferences. An erase clears it;
  changing the measurement chain requires checking calibration again.

This is **display only**. It does not change how pumps or stirring are
controlled and does not send readings into the existing gateway/dashboard.
Independent accuracy requires a separate reference or calibrated meter.

Laptop-only check of the calibration math (from the repository root):
```sh
c++ -std=c++11 -Wall -Wextra -Werror bench/tests/test_rigbench_ph.cpp -o /tmp/rigbench-ph-test
/tmp/rigbench-ph-test
```
