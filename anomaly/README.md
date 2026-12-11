# Collect the Group 17 anomaly data on campus

Om: use your laptop on **eduroam at UCL**, or a UCL lab machine with Python 3.9 or later. The program reads the course simulator. No rig, Arduino or VPN setup is needed on campus.

1. [Download this branch as a ZIP](https://github.com/Infosuii/Bioreactor/archive/refs/heads/anomaly/campus-capture.zip), extract it, then open Terminal or PowerShell **inside the extracted folder that contains `anomaly`**.
2. Run the three commands for your operating system, one at a time. Leave the laptop awake and connected.

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r anomaly/requirements.txt
.\.venv\Scripts\python.exe anomaly/detector.py collect "$HOME/Group17-UCL-run"
```

**macOS or Linux**

```sh
python3 -m venv .venv
./.venv/bin/python -m pip install -r anomaly/requirements.txt
./.venv/bin/python anomaly/detector.py collect "$HOME/Group17-UCL-run"
```

3. Look for **Collecting** with increasing **healthy** and **evaluation** counts. A message saying **Waiting** means capture has not yet been confirmed. If both counts stay at zero for two minutes, check you are on UCL’s campus network and send Tamim the terminal message. If interrupted, rerun the last command on the same computer with the same folder to resume.
4. Allow about **20–60 minutes of incoming samples**. Wait for **Finished**. Open `Group17-UCL-run` inside your user home folder and check `report.html`. Send Tamim a ZIP of **that whole run folder** in the team chat. On a shared lab computer, copy it to your own storage before signing out.

The important files are `nofaults.jsonl`, `single_fault.jsonl` and `source.json` for offline replay. The folder also includes `predictions.csv`, `metrics.json`, `model.json` and the timeline figure. If the report says **Limited coverage**, still send it and flag the message. Team final report deadline: **Friday 18 December 2026 at 14:00 London time**. [Moodle submission](https://moodle.ucl.ac.uk/mod/assign/view.php?id=9105625)

To regenerate outputs offline, rerun the final command with `replay` in place of `collect`.

## Method and stopping rule

Subscribe only to the course simulator's two required topics. Use the first 200 valid healthy seconds to estimate a median and a robust spread for temperature deviation from its own setpoint and heater duty. Set a threshold on the next 100 healthy seconds, then freeze the model. Apply it to every valid evaluation sample, including the early buffered seconds. The scorer reads the simulator's positive therm_voltage_bias count after prediction. Empty counts indicate a healthy window. Missing counts mean unknown. Duplicate and out-of-order seconds are excluded and counted. Gaps are left unscored.

An ordinary run ends once it has at least 1,200 labelled evaluation seconds and three complete fault episodes. The 3,600-valid-second cap produces a report labelled limited coverage if labels or episodes were insufficient. The checks run every 30 messages, so the final count can exceed the target. These are project choices. The brief requires second-by-second scoring and interpreting errors around onset and clearance. Event detection and delay supplement the required confusion counts.

[2026/27 simulator brief](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201)
