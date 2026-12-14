# Bench sketches

Each sketch belongs to a specific teaching-lab setup. See the [handover](../docs/challenge-2/README.md#evidence-available-on-2-december) for the recorded status and the [build guide](../docs/challenge-2/build.md) for board and circuit assumptions.

| Sketch | Board and purpose |
| --- | --- |
| [Heating](Heating/Heating.ino) | Nano ESP32 heater bench sketch. |
| [Stirrer](Stirrer/Stirrer.ino) | Nano ESP32 stand-alone stirrer and Hall feedback. |
| [Pumps](Pumps/README.md) | Nano ESP32 timed pump output bench test. |
| [RigBench](RigBench/README.md) | Nano ESP32 combined stirrer and pH pump bench sketch. |
| [pH](pH/README.md) | Uno R3 probe and conditioner bench test. [Calibration evidence](../evidence/ph-probe/2026-12-02-buffer-run/README.md). |

The Python demo and the synthetic I²C sketches use their own signal sources. See [firmware/](../firmware/README.md) for the two-board telemetry path.

## Physical demo on 14 December

For the documented two-Nano rig, use **RigBench** and **Heating** on separate Arduino Nano ESP32 boards. Both sketches use A0 for different sensors. The stand-alone Pumps sketch uses D5/D6, which differ from A1/A2 on RigBench. The sketches under `firmware/` generate synthetic data.

1. Check the board labels, sensor and driver wiring with the lab demonstrator. Isolate actuator power before upload. Close any program using the port and connect one Nano at a time. Use Espressif ESP32 core 4.0.0, Arduino Nano ESP32, Normal (TinyUSB) and default partitioning.
2. On the stirrer and probe Nano, upload [RigBench](RigBench/RigBench.ino). At 115200 baud with Newline, send `STOP`, `STATUS`, `PH-CAL` and `STREAM-ON`. Check zero target and pumps off. Confirm the saved calibration belongs to this Nano. [Calibration and water checks](RigBench/README.md)
3. On the thermistor Nano, upload [Heating](Heating/Heating.ino). At 9600 baud with Newline, send `STOP`, `STATUS` and `CALIBRATION`. Check heater and thermostat off, fault NONE, and the measurement against a thermometer. Confirm the hardware cutoff with the demonstrator.
4. Check actual output states before enabling any driver. Each board has its own `STOP`. A detected USB monitor disconnect disables that board's outputs. A frozen host may keep USB open, so stop explicitly before changing clients. Allow only one client per port and assert DTR and RTS for Nano USB serial.

### Evidence and limits

Arduino CLI 1.6.0 compiled the four Nano sketches and the two Uno builds (Pumps and ph_probe_test, AVR 1.8.8). From the repository root run `bench/tests/run.sh` for the mock pin and serial tests, calibration maths and synthetic wire tests. Mock inputs exercise the firmware logic only. Physical tests remain outstanding.

| Moodle requirement | What this checkout can demonstrate |
| --- | --- |
| Temperature 25–35 °C, ±0.5 °C | Adjustable thermostat. Tracking accuracy needs a reference thermometer and a recorded hold. |
| Stirring 500–1,500 RPM, ±20 RPM | Commands limited to 500–1,000 RPM for the kit Hall motor. Verify loaded speed independently. |
| Adjustable pH 3–7, default 5 | Calibrated display within the reference span and manual water pulses. No automatic setpoint control. The 4/7/10 fit cannot establish accuracy at pH 3. |
| Monitoring, adjustment and logging | Two USB serial streams. Check recording and applied values with the team client. No persistent measurement log on these boards. |

[Design specification](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105523) · [Motor guide](https://moodle.ucl.ac.uk/mod/folder/view.php?id=9105547) · [Testing guide](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105564)
