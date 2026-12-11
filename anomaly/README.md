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

## Replay Om's campus recording

From the repository root after installing the dependencies, run the following. It extracts the raw inputs into a new working directory and prints the path to the regenerated report. It works offline.

```sh
replay_dir=$(mktemp -d) &&
unzip -j anomaly/results/Group17-UCL-run.zip '*/nofaults.jsonl' '*/single_fault.jsonl' '*/source.json' -d "$replay_dir" &&
.venv/bin/python anomaly/detector.py replay "$replay_dir"
```

The [campus results](results/campus-replay.md) compare the original and revised detectors and link the figure and confusion counts.

## How the detector works

The first 300 healthy summaries establish the typical size of a temperature change. For each window, take the larger of its temperature range and the absolute change from the previous contiguous window's mean. The frozen step threshold is three times the 99th percentile of those observations, with a 0.1 °C minimum.

A large downward step starts a negative-bias alarm. A large upward step clears it. If both levels occur within one window, the endpoint further from the previous level estimates the new state, and that window counts as overlapping a fault. The alarm persists during gradual temperature changes. On startup or after a gap, the detector resets, so it can miss a bias already in progress.

The program predicts from temperature measurements before comparing the alarm with the reference. A positive `therm_voltage_bias` count means the fault occurred during that summary. Empty counts mean healthy and missing counts mean unknown. One-second summaries form the primary comparison. Two-second summaries update the detector state and are scored separately because their label gives no exact second of onset or clearance. Duplicate, overlapping and out-of-order summaries are excluded.

Collection normally ends after 1,200 labelled one-second windows and three complete episodes. A cap of 3,600 valid evaluation windows also ends collection. The collector checks the goal every 30 messages. Run `cd anomaly && ../.venv/bin/python -m unittest -v` to check the detector against regression cases and the archived capture.

[2026/27 simulator brief](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201)
