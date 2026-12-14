NANO pH READOUT — Group 17 bench helper
This is a laptop readout for the existing GitHub main RigBench sketch on the
water teaching rig. It does not flash boards, control dosing, change targets, or
add pH values to the existing gateway/dashboard. Use only for the measurement
demonstration; leave external actuator power off.

LIVE (Linux, Python 3; no dependencies)
1. Use the controller Nano that already runs bench/RigBench/RigBench.ino.
2. Close Arduino Serial Monitor. Use 'arduino-cli board list' to identify it.
3. In this folder run the following, replacing the port if needed:
   python3 nano_ph_readout.py --port /dev/ttyACM0
4. Enter each staff-provided buffer's label. Once the reading has settled in
   the first buffer press Enter, rinse, then repeat for the second buffer.
   The software captures five readings each time. It then prints estimated
   pH and underlying mV side by side. Ctrl+C closes it.

MANUAL FALLBACK (if serial access is unavailable to the tool)
Keep Arduino Serial Monitor open at 115200, New Line, with STATUS and STREAM-ON
on the RigBench sketch. Run 'python3 nano_ph_readout.py --manual' and type the
two buffer labels and their stable mV readings, then type new mV readings.
This mode does not access the board.

No Uno data, example voltages, or assumed coefficients are built in. Use fresh
references on the same Nano, conditioner and probe without changing settings.
The tool shows no pH outside the two reference voltages. If possible, check an
independent labelled sample within that span before claiming accuracy.
If the board is running the synthetic controller or has no sketch, this does
not turn it into a real pH input. Ask the team about its planned firmware.
