# pH probe bench test

The proposed circuit uses an Arduino Uno R3 and a DFRobot SEN0161 conditioner: probe to BNC, conditioner A to A0, + to 5 V and - to GND. Confirm the fitted hardware and wiring before running. Disconnect dosing pumps for this test; this sketch does not control them.

Upload `ph_probe_test/ph_probe_test.ino` to the Uno and open its serial monitor at 115200 baud. It collects 20 ADC samples each second and reports the rolling ADC average and corresponding pH estimate to four decimal places. The rolling window fills after 20 readings. The estimate uses the ADC counts directly and applies the calibration for this Uno and conditioner setup.

The [2 December calibration](ph_probe_test/measurements/2026-12-02-buffer-run/README.md) fitted `PH_PER_ADC_COUNT` and `PH_OFFSET` from pH 4.00, 7.00, and 10.00 buffers. Preserve the same board, conditioner settings, and ADC reference when using these coefficients.

For calibration across the measurement range, follow the [manufacturer's instructions](https://wiki.dfrobot.com/sen0161/docs/19898), using labelled buffer solutions and rinsing between them. Check the result against a separate reference solution or pH meter, and record the reference values, temperature, hardware and test conditions. Put the storage bottle back on afterwards.

```sh
arduino-cli compile --fqbn arduino:avr:uno "ph probe/ph_probe_test"
arduino-cli upload -p /dev/ttyACM0 --fqbn arduino:avr:uno "ph probe/ph_probe_test"
arduino-cli monitor -p /dev/ttyACM0 -c baudrate=115200
```

Uploading replaces the Uno's current program. The Arduino AVR core and serial-port access are required.
