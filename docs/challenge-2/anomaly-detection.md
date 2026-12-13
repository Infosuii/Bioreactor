# Simulator anomaly detection

The simulator supplies a separate feed for the detector while the team builds the physical rig. Run the detector in Python on a laptop or on an ESP32 on campus. The current [2026/27 brief](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201), pp. 2–4, defines the exercise and takes precedence over example topics from older slides.

The [offline Python replay](../../anomaly/README.md) fits a detector on healthy JSON Lines captures and scores labelled or unlabelled runs. Its seeded fixtures let the team rehearse the analysis before collecting another course capture.

## Get the data

- Broker `engf0001.cs.ucl.ac.uk:1883` uses unencrypted MQTT on the UCL network. A laptop can use the UCL VPN off campus. Give each running subscriber its own client ID so it does not disconnect another instance. Use the simulator topics for subscriptions only. [UCL VPN](https://www.ucl.ac.uk/isd/services/get-connected/ucl-virtual-private-network-vpn)
- The course publishes about one JSON summary per second on `bioreactor_sim/<stream>/telemetry/summary`. Check arrival and payload fields before starting a capture. Store the stream name with the data, and record gaps or duplicates separately. Preserve the original labelled evaluation capture so metrics can be reproduced.

| Stream | Dataset purpose | Faults |
| --- | --- | --- |
| `nofaults` | Required healthy baseline | None |
| `single_fault` | Required labelled evaluation | `therm_voltage_bias` |
| `three_faults` | Optional robustness test | `therm_voltage_bias`, `ph_offset_bias`, `heater_power_loss`, with possible overlap |
| `variable_setpoints` | Stretch test | Same faults, with scheduled setpoint changes every hour UTC and no corresponding clean stream |

Useful payload keys from the course example are `window.start`, `window.end`, `window.seconds`, `window.samples`, `temperature_C`, `pH`, `rpm`, `actuators_avg`, `dosing_L`, `heater_energy_Wh`, `photoevents`, and `setpoints`. The three sensor objects each have `mean`, `min`, and `max`. The actuator object has `heater_pwm`, `motor_pwm`, `acid_pwm` and `base_pwm`. Check live data for types and optional fields. A fault count below `window.samples` can mark a partial-second event.

[2026/27 MQTT brief](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201) · [Data analysis lecture, example payload](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9105532)

## Run the detector

The [Python implementation and operator guide](../../anomaly/README.md) cover automatic collection, training, scoring and replay. The local MQTT software check used generated inputs. Om’s campus capture and the revised detector are available for [offline replay and comparison](../../anomaly/results/campus-replay.md).

## Original proposal and evaluation plan

1. Capture a representative healthy baseline from `nofaults`. Validate numeric fields and derive features such as temperature, pH and RPM errors against their own setpoints and corresponding actuator effort. Feedback can restore a sensor reading while higher actuator effort still reveals unusual behaviour.
2. Fit fixed healthy centres and spreads. The proposal uses medians and a robust spread, with the largest normalised feature deviation as the score. Document the handling of features with near-zero spread. Pick alarm thresholds on healthy validation data and record any separate alarm entry/exit thresholds used to avoid flicker.
3. Freeze the feature transforms, parameters and thresholds for evaluation. Pass only the permitted measurements to prediction. Keep `faults.last_active` and `faults.counts` for scoring after each prediction. Continue predicting if a live feed omits labels.
4. Log the time, score, highest-scoring feature and alarm state for each valid summary. Record invalid messages and gaps apart from scores. On `single_fault`, capture multiple start and clear events. The brief gives average clear periods of about 300 s and average active periods of about 60 s, with individual events sometimes much shorter.

[Proposal slide 6](../Group-17-Proposal.pdf#page=7) · [2026/27 task and fault definitions](https://moodle.ucl.ac.uk/mod/resource/view.php?id=9461201)

## Score and show the run

For binary scoring, document which label and overlap policy makes a window positive, including partial seconds. One policy is to mark a window positive when any relevant fault has a positive count. Treat a missing label as unknown. Count TP, TN, FP and FN for each scored second. Report totals, run length, precision `TP/(TP+FP)`, recall `TP/(TP+FN)` and false alarms, stating how any undefined rate was handled.

Plot fault onset and clear markers, detector score, alarm state, and relevant sensor or actuator traces against time. Explain misses just after onset and false alarms during recovery when the process takes time to return to baseline. Any alternative scoring method needs a justification and results alongside the required second-by-second score. For the live demo, show current data, score and alarm state. Bring a labelled replay to explain the evaluation if the live feed omits labels or a fault takes time to arrive.

The 18 November subscribe-only connectivity check observed seven valid summaries per stream. The [campus replay](../../anomaly/results/campus-replay.md) records the measured results and the change from a fixed deviation threshold to signed temperature steps.
