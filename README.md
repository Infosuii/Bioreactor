# Group 17 water teaching rig

Run the laptop demo from the repository root with Python 3.10 or newer. It generates temperature, stirring and pH readings using a separate mock controller process.

```sh
python3 dashboard/server.py --mode demo --log /tmp/bioreactor-demo.jsonl
```

Open [the Python dashboard](http://127.0.0.1:8080/). Select Temperature, enter 31.5 °C and request the target. Confirmation appears when the mock controller's telemetry reports the same command ID. You can trace that ID from the request to the acknowledgement and telemetry in the JSON Lines log.

| Location | Use |
| --- | --- |
| [dashboard/](dashboard/README.md) | Python demo, read-only MQTT subscriber, serial capture view and JSON Lines logger. |
| [flowfuse/](flowfuse/README.md) | Node-RED dashboard using the Python backend, with simulated targets and read-only MQTT telemetry. |
| [firmware/](firmware/README.md) | Standalone Nano ESP32 synthetic signal source and DevKitC read-only gateway. |
| [bench/](bench/README.md) | Earlier standalone hardware sketches and links to dated evidence. |
| [evidence/](evidence/ph-probe/2026-12-02-buffer-run/README.md) | Uno pH calibration captures and plot from 2 December. |
| [anomaly/](anomaly/README.md) | Offline replay for the separate ENGF0001 course simulator. |
| [docs/challenge-2/](docs/challenge-2/README.md) | Course requirements, proposal, build notes and assessment handover. |

The Nano sketch generates snapshots without a laptop, gateway or broker. A DevKitC polls it over 3.3 V I²C and relays synthetic readings with MQTT 3.1.1 over TLS. Both dashboards use the Python subscriber, which listens to one telemetry topic and logs accepted samples. Simulated commands travel through the private mock-controller pipes.

The [proposal](docs/Group-17-Proposal.pdf#page=3) shows the intended integrated system. The fitted-board wiring, physical control loops and external broker path still need lab verification. The [firmware guide](firmware/README.md#next-bench-check) gives the next check.

```sh
python3 -m unittest discover -s dashboard -v
python3 -m unittest discover -s anomaly -v
```
