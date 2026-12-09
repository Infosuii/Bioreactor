# Water rig dashboard

Python 3.10 or newer and a current browser are sufficient. Run from the repository root.

```sh
python3 dashboard/server.py --mode demo --log /tmp/bioreactor-demo.jsonl
```

Open [the dashboard](http://127.0.0.1:8080/). Demo mode generates sample readings once a second. Request a target on each card and watch the pending status, the simulated controller response and the applied target. A value outside the demo range exercises rejection. The graph plots both series and retains the latest 300 samples in memory. The JSON Lines log appends every sample, target request and result with UTC timestamps. A command ID pairs each request with its simulated result.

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

The tests exercise all three simulated target round trips and the live HTTP telemetry endpoint. No physical run was performed. The team needs a wired gateway and controller interface before it can collect one real target-change response per channel.
