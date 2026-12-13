# Group 17 temperature-bias evaluation

Om recorded the UCL simulator on campus on 11 December 2026. The evaluation stream covers 4,030 consecutive seconds. Both versions below use the same raw input and the same reference labels. The revised method was developed after inspecting this capture. Its accuracy on a fresh fault recording remains untested.

| Detector and evaluation unit | True positives | True negatives | False positives | False negatives | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original, 3,600 one-second windows | 543 | 460 | 2,597 | 0 | 17.3% | 100% |
| Revised, same 3,600 one-second windows | 543 | 3,057 | 0 | 0 | 100% | 100% |
| Revised, additional 215 two-second windows | 30 | 185 | 0 | 0 | 100% | 100% |

Two-second summaries contain one aggregate label each. Scoring them separately preserves the resolution of the primary one-second result. Across both window lengths, the revised detector raised its first alarm in the first labelled window of all eight complete episodes. The shortest episode lasted five seconds. No healthy window triggered an alarm in the five seconds following any clearance.

## Why the result changed

The original detector treated unusual temperature error or heater duty as evidence of an active sensor fault. For example, the first fault cleared 621 seconds into the run. The measured temperature in the first fully healthy window was still 35.95 °C against a 30 °C setpoint. A large temperature error persisted even though the bias had cleared.

The revised detector uses the abrupt downward step in the sensor reading to open an alarm and the upward step to clear it. The sensor can stay biased while the controller gradually warms the water, so the alarm persists between those steps. The within-window minimum and maximum can reveal a transition even when the mean averages the two levels together. Positive simulator fault counts supply the reference after prediction.

The first 300 healthy-stream windows gave a 99th-percentile temperature change of 0.207 °C and a frozen step threshold of 0.621 °C. The remaining 3,512 healthy-stream windows raised no alarms. Halving or doubling that threshold produced the same confusion counts on this recording. Sensor bias already present at startup, gradual bias and sudden unrelated temperature changes are useful cases for a further test.

[Full timeline (PDF)](campus-timeline.pdf) · [Run metrics and detector SHA-256](campus-metrics.json) · [Original capture, raw telemetry and baseline output](Group17-UCL-run.zip) · [Offline replay instructions](../campus-capture.md#replay-oms-campus-recording)
