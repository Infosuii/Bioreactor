# Node-RED and FlowFuse Dashboard

FlowFuse is the dashboard named on [proposal page 6](../docs/Group-17-Proposal.pdf#page=6). The local connectivity lecture presents it as an option. The [Python backend](../dashboard/README.md) still subscribes to MQTT and logs validated telemetry. In demo mode it also handles simulated target requests.

Start Python from the repository root.

```sh
python3 dashboard/server.py --mode demo --log /tmp/bioreactor-demo.jsonl
```

In a second terminal, install and run Node-RED in a separate user directory. The supplied settings bind it to loopback and disable the editor.

```sh
flow_dir=$(mktemp -d /tmp/water-rig-flowfuse.XXXXXX)
npm install --prefix "$flow_dir" node-red@4.1.18 @flowfuse/node-red-dashboard@1.39.0
cp flowfuse/flows.json flowfuse/settings.js "$flow_dir/"
"$flow_dir/node_modules/.bin/node-red" --userDir "$flow_dir"
```

Open [the FlowFuse water rig](http://127.0.0.1:1880/dashboard/rig). It polls the Python backend once a second and shows all three readings, reported targets, recent trends and freshness. Select a channel and request a demo target. A confirmed request has both an accepted result and a matching ID in the latest telemetry. Python writes the run log.

If Python uses a different loopback port, set `WATER_RIG_PORT` when starting Node-RED. For example, `WATER_RIG_PORT=8187 "$flow_dir/node_modules/.bin/node-red" --userDir "$flow_dir"`. To use an existing local Node-RED editor, install `@flowfuse/node-red-dashboard` and import [flows.json](flows.json). The flow assumes the two processes run on the same laptop.

For telemetry, start Python in [live mode with MQTT](../dashboard/README.md#connect-an-mqtt-broker). FlowFuse will show the broker status and readings from the same backend. Python rejects target requests in this mode and the FlowFuse view hides the form.
