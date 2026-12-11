# Collect the Group 17 anomaly data on campus

**On your Linux laptop, connect to eduroam at UCL and open a terminal.** You need Git and Python 3.9 or newer. The collector reads the course simulator over Wi-Fi. The physical rig can stay unplugged.

**1. Get the code and start recording.** On the first run, paste this block:

```sh
git clone --branch anomaly/campus-capture --single-branch https://github.com/Infosuii/Bioreactor.git Group17-capture &&
cd Group17-capture &&
python3 -m venv .venv &&
.venv/bin/python -m pip install -r anomaly/requirements.txt &&
.venv/bin/python anomaly/detector.py collect "$HOME/Group17-UCL-run"
```

If you already downloaded the branch, open a terminal in the folder containing `anomaly/` and start at the `python3 -m venv` line. If Linux reports that `venv` or `ensurepip` is unavailable, send the exact error to Tamim.

**2. Check it’s receiving data.** Look for **Collecting** and check that both **healthy** and **evaluation** counts increase. Leave the laptop awake and connected for about **20–60 minutes**. If it still says **Waiting** after two minutes, check the campus Wi-Fi and send the terminal message to the group. To resume an interrupted run, reopen the repo folder and repeat just the last command.

**3. Send the results.** When the terminal says **Finished**, run:

```sh
(cd "$HOME" && python3 -m zipfile -c Group17-UCL-run.zip Group17-UCL-run)
```

Send **`Group17-UCL-run.zip`** from your home folder to Tamim in the team chat. It includes both original streams, their source, the scores and the report. If the report says **Limited coverage**, send it anyway and mention that. The team report is due **Friday 18 December at 14:00 London time**. [Moodle submission](https://moodle.ucl.ac.uk/mod/assign/view.php?id=9105625)

To regenerate outputs offline, rerun the final command with `replay` in place of `collect`.

## Method and stopping rule

Subscribe only to the course simulator's two required topics. Use the first 200 valid healthy seconds to estimate a median and a robust spread for temperature deviation from its own setpoint and heater duty. Set a threshold on the next 100 healthy seconds, then freeze the model. Apply it to every valid evaluation sample, including the early buffered seconds. The scorer reads the simulator's positive therm_voltage_bias count after prediction. Empty counts indicate a healthy window. Missing counts mean unknown. Duplicate and out-of-order seconds are excluded and counted. Gaps are left unscored.

An ordinary run ends once it has at least 1,200 labelled evaluation seconds and three complete fault episodes. The 3,600-valid-second cap produces a report labelled limited coverage if labels or episodes were insufficient. The checks run every 30 messages, so the final count can exceed the target. These are project choices. The brief requires second-by-second scoring and interpreting errors around onset and clearance. Event detection and delay supplement the required confusion counts.

[2026/27 simulator brief](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201)
