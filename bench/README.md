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
