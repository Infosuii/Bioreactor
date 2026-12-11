# Group 17 simulator detector

On Tamim's Mac, the one-shot collector runs in the current login session and waits for the UCL network. Results appear in `~/Documents/Group17-anomaly/UCL-run`. Leave the Mac awake on UCL Wi-Fi or VPN. Temporary loss of the connection triggers a retry. Modern macOS requires any user authentication for campus VPN to be completed by its owner.

## Outputs

Open `status.txt` for collection progress. `nofaults.jsonl` and `single_fault.jsonl` retain the received payloads in arrival order. `source.json` identifies the source. After training, `live.json` shows the latest prediction. Once the run finishes, open `report.html` with its accompanying `timeline.svg`, or use `timeline.pdf` in the final report. `predictions.csv`, `model.json` and `metrics.json` support reproducing or inspecting every reported count. Simulator results belong in the final report. Review the plotted fault boundaries before attributing individual errors to controller recovery or sensor lag.

## Start or resume manually

From the repository root on macOS or Linux, use a Python 3.10+ virtual environment with `matplotlib==3.10.8` installed. The repository’s bundled Paho 2.1.0 wheel is loaded automatically. Set the output folder to a new directory for a new experiment, or the same directory to resume.

```sh
python anomaly/detector.py collect ~/Documents/Group17-anomaly/UCL-run
python anomaly/detector.py replay ~/Documents/Group17-anomaly/UCL-run
python -m unittest discover -s anomaly
```

Replay after stopping the collector. A directory lock prevents concurrent writes. Output files are replaced atomically. Completed runs exit immediately on restart. A second invocation with a different folder starts an independent run.

## Method and stopping rule

Subscribe only to the course simulator's two required topics. Use the first 200 valid healthy seconds to estimate a median and a robust spread for temperature deviation from its own setpoint and heater duty. Set a threshold on the next 100 healthy seconds, then freeze the model. Apply it to every valid evaluation sample, including the early buffered seconds. The scorer reads the simulator's positive therm_voltage_bias count after prediction. Empty counts indicate a healthy window. Missing counts mean unknown. Duplicate and out-of-order seconds are excluded and counted. Gaps are left unscored.

An ordinary run ends once it has at least 1,200 labelled evaluation seconds and three complete fault episodes. The 3,600-valid-second cap produces a report labelled limited coverage if labels or episodes were insufficient. The checks run every 30 messages, so the final count can exceed the target. These are project choices. The brief requires second-by-second scoring and interpreting errors around onset and clearance. Event detection and delay supplement the required confusion counts.

[2026/27 simulator brief](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201)
