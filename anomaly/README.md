# Offline simulator anomaly detector

Run from the repository root with Python 3.10 or newer. The replay reads one ENGF0001 summary JSON object per line. Use separate healthy `nofaults` captures for fitting and threshold selection, with at least 20 valid windows in each. Keep the labelled evaluation capture separate. The [course handover](../docs/challenge-2/anomaly-detection.md) lists the stream names and payload fields.

## Run the synthetic replays

```sh
fixture_dir=$(mktemp -d /tmp/bioreactor-anomaly.XXXXXX)
python3 anomaly/make_fixtures.py "$fixture_dir"

for case_name in single_fault three_faults; do
  python3 anomaly/replay.py \
    --baseline "$fixture_dir/synthetic_nofaults_fit.jsonl" \
    --validation "$fixture_dir/synthetic_nofaults_validation.jsonl" \
    --input "$fixture_dir/synthetic_${case_name}.jsonl" \
    --predictions "$fixture_dir/predictions_${case_name}.jsonl"
done
```

The generator uses fixed seeds. It produces 240 fit windows, 160 validation windows and two 240-window evaluation captures. The table gives the results for those generated files at a threshold of 4.0. The staged clean excursion and the gradual fault onset and recovery give examples of false alarms and missed windows. Course-feed performance still needs a separate evaluation.

| Synthetic replay | TP | TN | FP | FN | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single fault | 34 | 176 | 6 | 24 | 85.0% | 58.6% |
| Three faults | 108 | 115 | 9 | 8 | 92.3% | 93.1% |

## Replay a course capture

Pass the three capture paths using the same flags. Use the summary payload as published, in capture order, with Unix seconds in `window.start` and `window.end`. Replay reads the means in `temperature_C`, `pH` and `rpm`, their `setpoints`, and the four PWM fractions in `actuators_avg`.

The detector centres each sensor error and PWM feature on its healthy median. It scales deviations by 1.4826 times the median absolute deviation, with a per-feature minimum in `SCALE_FLOORS`. The alarm score is the largest absolute scaled deviation. Replay raises an alarm above the larger of 4.0 and the healthy validation set's 99th percentile. The fitted values and threshold stay fixed throughout replay. Legitimate setpoint changes and process transients can still raise alarms. Check them separately before interpreting the variable-setpoint stream.

When evaluation labels are present, a window counts as positive if `faults.last_active` lists a fault or `faults.counts` reports a positive count. This includes partial windows and counts overlapping faults once. Missing or malformed labels leave the score and alarm intact, with the window excluded from the confusion matrix. The terminal JSON reports TP, TN, FP, FN, precision, recall, false-positive rate, gaps and invalid windows. An undefined rate is `null`.

`--predictions` writes a new JSON Lines file with timestamps, feature values, score, the feature with the highest deviation, alarm and evaluation labels. Invalid, duplicate and out-of-order rows get a line number and error. Use the prediction file to examine onset, recovery and missed windows. Near the start of a gradual fault, the deviation can stay below the threshold.

Verify the schema against a fresh course capture and run the detector on labelled windows spanning several fault onsets and clears before reporting course results. The replay command works offline and takes no broker settings.

```sh
python3 -m unittest discover -s anomaly -v
```
