# Water rig dashboard

[Two-board demo](#two-board-gateway-demo) · [Real boards over USB](#real-boards-over-usb) · [Live telemetry](#live-telemetry) · [MQTT](#connect-an-mqtt-broker) · [Verification](#verification) · [Project overview](../README.md)

Python 3.10 or newer and a current browser are sufficient. Run from the repository root.

```sh
python3 dashboard/server.py --mode demo --log /tmp/bioreactor-demo.jsonl
```

Open [the dashboard](http://127.0.0.1:8080/). Demo mode launches a separate mock controller process and exchanges JSON Lines over private stdin and stdout pipes. The controller provides a sample about once a second.

Select Temperature under **Measurements**. In Target control, enter 31.5 °C and press **Request target**. The acknowledgement and reported target should both reach 31.5 °C. Request 36 °C to see a rejection while the reported target stays at 31.5 °C.

Select 30s, 2m or 5m to compare all three plots over the same period. The solid line shows the reading and the dashed line shows the applied target. Hover over a plot, tap it or focus it and use the arrow keys to inspect samples. Press Escape to return to the latest sample. Controller status shows the data source, connection, age of the last sample and the latest demo request.

**Export CSV** downloads the buffered history (up to 300 samples), regardless of the time window on screen. Each row includes the UTC time, mode, source, readings, applied targets and any matching command IDs. Keep the server's JSON Lines log for the complete run, including rejected requests and serial messages.

**Model effects** switches change the illustration only. The browser remembers each switch. The On/Off labels beside the vessel still show what the controller reports.

The rotor and water follow measured RPM, not the target. The drawing slows the rotor to 1/15 speed and caps it at two turns per second to keep the blades visible. The glow at the base follows measured temperature, and the probe colour follows measured pH. Lit heater bands and pulsing probe rings indicate reported activity. Pause motion and the system's reduced-motion setting stop the moving effects.

The serial monitor at the bottom shows the mock controller's startup, sample and acknowledgement lines. Pause output to read a line while new messages arrive. The server keeps the latest 180 lines on screen and appends the full stream to the run log.

The charts share the latest 300 samples. The JSON Lines log records `command_requested`, `command_result` and `telemetry` events with UTC timestamps. A command ID links the requested value to its result. On acceptance, `command_result.applied` is the value in the acknowledgement. The first telemetry sample containing that ID in `target_command_ids` confirms the reported target.

Stop the dashboard with Ctrl-C before restarting it with a different scenario. Add `--demo-scenario` and one of the values below to the same command.

| Scenario | Controller behaviour and dashboard result |
| --- | --- |
| `normal` (default) | Accepts valid demo targets and rejects values outside the demo range. |
| `timeout` | Leaves the target unchanged and keeps sending telemetry. The request times out after five seconds without an acknowledgement. |
| `disconnect` | The controller process exits on the first command. The dashboard shows the disconnect, keeps the last sample and disables requests. Restart the demo to reconnect. |
| `stale` | The controller acknowledges a valid command and stops sending samples. The previous reported target stays visible. The dashboard shows stale data and disables requests once the last sample is five seconds old. |

## Two-board gateway demo

This mode sends the same requests through a gateway to the inert controller instead of the single mock process. Every value is synthetic, and neither board has a sensor or output.

```sh
python3 dashboard/server.py --mode demo --demo-link two-board-sim --log /tmp/bioreactor-two-board.jsonl
```

The dashboard launches [two_board_sim.py](two_board_sim.py). This Python simulation mirrors the gateway and controller [command-demo builds](../firmware/README.md#synthetic-command-demo), including the I²C frames, and exchanges the gateway's USB serial lines over private pipes. Request 31.5 °C as before. The serial monitor shows the outgoing `> CMD` line, the gateway's `ACK` with the I²C command sequence, and `TEL` lines whose `applied` sequence confirms the target. **Data source** reads *Synthetic I²C · simulated gateway*, and the vessel outputs show **No signal** because the inert controller has no outputs.

The JSON Lines log ties each step to the dashboard's command ID:

| Event | Two-board fields |
| --- | --- |
| `command_requested` | `id`, `channel`, `requested` |
| `command_result` | Same `id`, `status`, `applied` or `reason`, and `i2c_sequence` from the gateway |
| `telemetry` | `source: "synthetic-i2c"`, the controller `sequence`, and `target_command_ids` once the controller reports the command's sequence as the applied target |

`sampled_at` is the laptop time of the poll that received the sample. The offline command-demo gateway has no clock.

| `--demo-scenario` | Result |
| --- | --- |
| `normal` (default) | The controller accepts targets within the demo range and rejects others with the range in the reason. |
| `read-only-controller` | The controller runs the default build. Telemetry continues and commands are rejected because the command register does not answer. |
| `no-ack` | The controller receives commands but never acknowledges them. The request shows **Timed out** and the target is unchanged. |
| `controller-absent` | No I²C reply. Commands are rejected and telemetry goes stale. |
| `disconnect` | The gateway process exits on the first command. The dashboard shows the disconnect. |

### Real boards over USB

Use this only after flashing both boards with the command-demo builds. This path has been tested only through a pseudo-terminal, not with real boards. Connect the gateway's USB port and close any serial monitor that holds it.

```sh
python3 dashboard/server.py --mode demo --demo-link serial --gateway-port /dev/ttyACM0 \
  --log /tmp/bioreactor-two-board-usb.jsonl
```

The link opens the port at 115200 baud using the Python standard library on Linux or macOS. It sends `HELLO?` and forwards no command until the gateway answers with the synthetic command-demo identity. This is the only mode that writes to a board's serial port. It requires both `--demo-link serial` and an explicit `--gateway-port`. Live mode stays read-only.

## Live telemetry

```sh
python3 dashboard/server.py --mode live --log /tmp/bioreactor-live.jsonl
```

Live mode can subscribe to one exact MQTT topic or accept telemetry from a local adapter. An adapter can POST to `http://127.0.0.1:8080/api/telemetry` with `Content-Type: application/json`. The dashboard shows the sample timestamp and flags readings as stale when the newest sample reaches five seconds old. The server binds to loopback in both modes.

MQTT and HTTP accept the same input. The [inert gateway](../firmware/README.md) publishes this schema with a sequence number and the source `synthetic-i2c`. Translate other formats in the local adapter. Send one object per sample with an ISO 8601 timestamp including a timezone and all three finite numeric readings and controller-reported targets. Use °C for temperature, RPM for stirring, and pH units for pH. Duplicate, out-of-order and future-dated samples are rejected. Preserve the capture timestamp when forwarding upstream samples.

```json
{
  "sampled_at": "2026-12-09T12:00:00+00:00",
  "readings": {"temperature": 29.8, "stirring": 580, "ph": 5.12},
  "targets": {"temperature": 30, "stirring": 600, "ph": 5}
}
```

For a local smoke test, replace the example timestamp with the current UTC time immediately before posting. A successful sample is logged before it appears in the dashboard. Live mode is read-only. The course anomaly-detection stream stays separate from this dashboard.

### Arduino output

An adapter can include reported output flags in a telemetry sample, for example `"activity": {"heater": false, "stirrer": true}`. The accepted keys are `heater`, `stirrer` and `ph_control`. Omitted outputs show **No signal**. Stale samples stop driving the animation.

Post Arduino text from the local adapter to `/api/serial` as `{"lines":["TEMP 29.8","STIR 580"]}`. Each batch accepts up to 12 lines of 512 characters. The monitor labels the time each line reached the dashboard. The forwarding script reads text from standard input and sends it to the loopback dashboard:

```sh
python3 dashboard/forward_serial.py --port 8080 < /tmp/arduino-capture.txt
```

Use a saved capture or pipe in the output of the serial reader already connected to the board. The dashboard and forwarder never open or write to the Arduino's port. The one exception is the explicit [two-board USB demo](#real-boards-over-usb).

## Connect an MQTT broker

Install the optional MQTT client and supply the team's TLS broker host and telemetry topic.

```sh
python3 -m pip install -r dashboard/requirements-mqtt.txt
python3 dashboard/server.py --mode live --log /tmp/bioreactor-live.jsonl \
  --mqtt-host "${RIG_BROKER_HOST}" --mqtt-topic "${RIG_TELEMETRY_TOPIC}"
```

Set `RIG_BROKER_HOST` and `RIG_TELEMETRY_TOPIC` to the values agreed by the team. The port defaults to 8883. Use `--mqtt-ca` for a broker signed by a local CA. If the broker requires credentials, pass them through `BIOREACTOR_MQTT_USERNAME` and `BIOREACTOR_MQTT_PASSWORD`. Use an account with read access to the rig's telemetry topic. The subscriber reconnects and resubscribes when the connection returns. MQTT status and sample freshness are tracked independently. The log keeps the optional source and sequence fields so gaps remain visible.

## Verification

```sh
python3 -m unittest discover -s dashboard -v
```

The tests cover all three simulated target round trips, replay rejection, timeout, disconnect, stale feedback, live HTTP telemetry and mocked MQTT resubscription.

`test_two_board.py` covers the gateway path. It checks golden I²C frames shared with the firmware test. If `c++` is installed, it compiles [test_command.cpp](../firmware/test_command.cpp) and checks that the C++ gateway and controller produce the same serial transcript as the Python simulation for each scenario. It also runs the link through a pseudo-terminal as a stand-in for the USB port. It starts `server.py` with `--demo-link two-board-sim` and completes a request, acknowledgement and confirmation over HTTP.

## FlowFuse and the bench

[FlowFuse setup](../flowfuse/README.md) uses the same Python backend. The firmware guide covers the next [read-only bench check](../firmware/README.md#next-bench-check).
