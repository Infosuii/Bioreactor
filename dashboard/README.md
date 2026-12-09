# Water rig dashboard

Python 3.10 or newer and a current browser are sufficient. Run from the repository root.

```sh
python3 dashboard/server.py --mode demo --log /tmp/bioreactor-demo.jsonl
```

Open [the dashboard](http://127.0.0.1:8080/). Demo mode launches a separate mock controller process and exchanges JSON Lines over private stdin and stdout pipes. The controller provides a sample about once a second. Request 31.5 °C on the Temperature card. The acknowledgement and the last reported target should both reach 31.5 °C. A subsequent request of 36 °C should be rejected while the last reported target stays at 31.5 °C.

The graph retains the latest 300 samples. The JSON Lines log records `command_requested`, `command_result` and `telemetry` events with UTC timestamps. A command ID links the requested value to its result. On acceptance, `command_result.applied` is the value in the acknowledgement. The first telemetry sample containing that ID in `target_command_ids` confirms the reported target.

Stop the dashboard with Ctrl-C before restarting it with a different scenario. Add `--demo-scenario` and one of the values below to the same command.

| Scenario | Controller behaviour and dashboard result |
| --- | --- |
| `normal` (default) | Accepts valid demo targets and rejects values outside the demo range. |
| `timeout` | Leaves the target unchanged and keeps sending telemetry. The request times out after five seconds without an acknowledgement. |
| `disconnect` | The controller process exits on the first command. The dashboard shows the disconnect, keeps the last sample and disables requests. Restart the demo to reconnect. |
| `stale` | The controller acknowledges a valid command and stops sending samples. The previous reported target stays visible. The dashboard shows stale data and disables requests once the last sample is five seconds old. |

## Live telemetry

```sh
python3 dashboard/server.py --mode live --log /tmp/bioreactor-live.jsonl
```

Live mode can subscribe to one exact MQTT topic or accept telemetry from a local adapter. An adapter can POST to `http://127.0.0.1:8080/api/telemetry` with `Content-Type: application/json`. The dashboard shows the sample timestamp and flags readings as stale when the newest sample reaches five seconds old. The server binds to loopback in both modes.

MQTT and HTTP accept the same input. The team still needs to agree on the gateway wire format and MQTT topics. If the gateway publishes a different format, the local adapter must translate it. Send one object per sample with an ISO 8601 timestamp including a timezone and all three finite numeric readings and controller-reported targets. Use °C for temperature, RPM for stirring, and pH units for pH. Duplicate, out-of-order and future-dated samples are rejected. Preserve the capture timestamp when forwarding upstream samples.

```json
{
  "sampled_at": "2026-12-09T12:00:00+00:00",
  "readings": {"temperature": 29.8, "stirring": 580, "ph": 5.12},
  "targets": {"temperature": 30, "stirring": 600, "ph": 5}
}
```

For a local smoke test, replace the example timestamp with the current UTC time immediately before posting. A successful sample is logged before it appears in the dashboard. Live mode is read-only. The course anomaly-detection stream stays separate from this dashboard.

## Connect an MQTT broker

Install the optional MQTT client and supply the team's TLS broker host and telemetry topic.

```sh
python3 -m pip install -r dashboard/requirements-mqtt.txt
python3 dashboard/server.py --mode live --log /tmp/bioreactor-live.jsonl \
  --mqtt-host "${RIG_BROKER_HOST}" --mqtt-topic "${RIG_TELEMETRY_TOPIC}"
```

Set `RIG_BROKER_HOST` and `RIG_TELEMETRY_TOPIC` to the values agreed by the team. The port defaults to 8883. Use `--mqtt-ca` for a broker signed by a local CA. If the broker requires credentials, pass them through `BIOREACTOR_MQTT_USERNAME` and `BIOREACTOR_MQTT_PASSWORD`. Use an account with read access to the rig's telemetry topic. The subscriber reconnects and resubscribes when the connection returns. The dashboard still determines freshness from each sample's capture time.

## Verification

```sh
python3 -m unittest discover -s dashboard -v
```

The tests exercise all three simulated target round trips, rejection, timeout, disconnect, stale feedback and live HTTP telemetry.

## Physical rig checks

- Verify the wiring and transport on the fitted controller and gateway. Capture real telemetry to check the topic, units, timestamps and applied-target fields against the controller.
- For each water-rig channel, capture one real request, acknowledgement and later telemetry sample. Match the command ID and verify the applied target and measured response using the appropriate reference instrument. Confirm the operating limits and interlocks on the fitted hardware.
- Interrupt the gateway and sensor feedback during a supervised water-only run. Verify what the controller does during the interruption and on recovery, including how it handles rejected, duplicate and expired commands. Record the results as described in the [build and test guide](../docs/challenge-2/build.md).
