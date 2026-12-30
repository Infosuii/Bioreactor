import {createVessel} from "./vessel.js";
import {createSerialMonitor} from "./serial-monitor.js";
import {showConnection} from "@/registry/feedback/connection-status.js";
import {showFeedback} from "@/registry/motion/presence-transition.js";
import {showReportedNumber} from "@/registry/motion/number-flow.js";
import {createTrend} from "./trend.js";

const channels = {
  temperature: {label: "Temperature", unit: "°C", digits: 2, range: "25–35 °C"},
  stirring: {label: "Stirring speed", unit: "RPM", digits: 1, range: "500–1,000 RPM"},
  ph: {label: "pH", unit: "", digits: 2, range: "pH 3–7"},
};
const failureLabels = {rejected: "Rejected", timed_out: "Timed out", disconnected: "Disconnected"};
const demoLinks = {
  mock: {source: "Simulated readings", peer: "Mock controller"},
  "two-board-sim": {source: "Synthetic I²C · simulated gateway", peer: "Simulated gateway"},
  serial: {source: "Synthetic I²C · USB gateway", peer: "USB gateway"},
};

const byId = id => document.getElementById(id);
const samplesTime = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit", minute: "2-digit", second: "2-digit",
});
const formatter = Object.fromEntries(Object.entries(channels).map(([key, channel]) =>
  [key, new Intl.NumberFormat("en-GB", {
    minimumFractionDigits: channel.digits, maximumFractionDigits: channel.digits,
    trailingZeroDisplay: key === "stirring" ? "stripIfInteger" : "auto",
  })]));
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const darkPreference = matchMedia("(prefers-color-scheme: dark)");
const form = byId("target-form");
const input = byId("target-value");
const requestButton = byId("request-target");
const exportButton = byId("export");
const ranges = document.querySelector(".chart-range");
const drafts = new Map();
const errors = new Map();
const sending = new Set();
const responses = new Map();
const announced = new Map();
const metricNodes = [...document.querySelectorAll(".metric[data-channel]")].map(item => ({
  key: item.dataset.channel,
  reading: item.querySelector(".metric-value"),
  target: item.querySelector(".metric-target"),
}));

let state;
let online = false;
let polled = false;
let selected = "temperature";
let flashKey;
let flashTimer;
let manualTheme;
try { manualTheme = localStorage.getItem("bioreactor-theme"); } catch { /* Private browser storage can be disabled. */ }

function formatted(value, key, units = true) {
  if (!Number.isFinite(value)) return "—";
  const number = formatter[key].format(value);
  return units && channels[key].unit ? `${number} ${channels[key].unit}` : number;
}

function showTime(node, stamp) {
  if (!stamp) {
    node.removeAttribute("datetime");
    node.removeAttribute("title");
    node.textContent = "—";
    return;
  }
  node.dateTime = stamp;
  node.title = new Date(stamp).toLocaleString();
  node.textContent = samplesTime.format(new Date(stamp));
}

// The in-memory window is distinct from the full JSON Lines log on the server.
exportButton.addEventListener("click", () => {
  if (!state?.history.length) return;
  const rows = [["sampled_at_utc", "mode", "link", "source", "temperature_c", "temperature_target_c",
    "stirring_rpm", "stirring_target_rpm", "ph", "ph_target",
    "temperature_command_id", "stirring_command_id", "ph_command_id"]];
  const keys = Object.keys(channels);
  const linkType = state.link ?? (state.mqtt ? "mqtt" : "local");
  for (const sample of state.history) {
    rows.push([sample.sampled_at, state.mode, linkType, sample.source ?? (state.mode === "demo" ? "simulated" : "telemetry"),
      ...keys.flatMap(key => [sample.readings[key], sample.targets[key]]),
      ...keys.map(key => sample.target_command_ids?.[key])]);
  }
  const csv = rows.map(row => row.join(",")).join("\r\n");
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([csv], {type: "text/csv;charset=utf-8"}));
  link.download = `water-rig-${state.mode}-${state.history.at(-1).sampled_at.slice(0, 19).replaceAll(":", "-")}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
});

const updateVessel = createVessel(byId("vessel-art"), reducedMotion);
const monitorSerial = createSerialMonitor(byId("serial-output"), byId("serial-source"),
                                         byId("serial-empty"), byId("serial-toggle"));
const motionButton = byId("vessel-motion");
const effectControls = byId("model-effects");
const effects = {};
let motionPaused = false;

for (const control of effectControls.elements) {
  try {
    control.checked = localStorage.getItem(`bioreactor-effect-${control.name}`) !== "off";
  } catch { /* Use the default when storage is unavailable. */ }
  effects[control.name] = control.checked;
}
effectControls.addEventListener("change", ({target}) => {
  effects[target.name] = target.checked;
  try {
    localStorage.setItem(`bioreactor-effect-${target.name}`, target.checked ? "on" : "off");
  } catch { /* The preference still applies to this tab. */ }
  render();
});

motionButton.addEventListener("click", () => {
  motionPaused = !motionPaused;
  render();
});
reducedMotion.addEventListener("change", render);
const metricCharts = [...document.querySelectorAll(".metric-chart")].map(chart => {
  const key = chart.closest(".metric").dataset.channel;
  const empty = chart.querySelector(".chart-empty");
  const time = chart.querySelector("time");
  const reading = chart.querySelector(".plot-reading");
  const target = chart.querySelector(".plot-target");
  const announcement = chart.querySelector(".chart-announcement");
  const update = createTrend(chart.querySelector("canvas"), key, (sample, announce, position) => {
    empty.hidden = Boolean(sample);
    chart.dataset.inspect = position == null ? "" : position > .5 ? "left" : "right";
    showTime(time, sample?.sampled_at);
    reading.textContent = formatted(sample?.readings[key], key);
    target.textContent = formatted(sample?.targets[key], key);
    if (announce) {
      announcement.textContent = `${time.textContent}. Reading ${reading.textContent}. Target ${target.textContent}.`;
    }
  });
  function refresh() {
    empty.textContent = !online && polled ? "Dashboard offline" : "Waiting for the first sample.";
    update(state?.history ?? [], Number(ranges.querySelector("input:checked").value));
  }
  return refresh;
});
ranges.addEventListener("change", () => metricCharts.forEach(refresh => refresh()));

function applyTheme() {
  const dark = manualTheme ? manualTheme === "dark" : darkPreference.matches;
  document.documentElement.classList.toggle("dark", dark);
  const toggle = byId("theme-toggle");
  toggle.setAttribute("aria-pressed", String(dark));
  toggle.title = dark ? "Switch to light theme" : "Switch to dark theme";
  if (state) metricCharts.forEach(refresh => refresh());
}

byId("theme-toggle").addEventListener("click", () => {
  manualTheme = document.documentElement.classList.contains("dark") ? "light" : "dark";
  try { localStorage.setItem("bioreactor-theme", manualTheme); } catch { /* This tab can still change theme. */ }
  applyTheme();
});
darkPreference.addEventListener("change", applyTheme);

function commandFor(key) {
  const synced = state?.commands[key];
  const response = responses.get(key);
  if (!response) return synced;
  if (!synced || Date.parse(response.requested_at) > Date.parse(synced.requested_at)) return response;
  responses.delete(key);
  return synced;
}

function connection() {
  if (!polled) return ["connecting", "Connecting"];
  if (!online) return ["offline", "Dashboard offline"];
  if (state.controller === "disconnected") return ["offline", "Controller disconnected"];
  if (state.mqtt === "disconnected") return ["offline", "MQTT disconnected"];
  if (state.mqtt === "subscription failed") return ["offline", "MQTT subscription failed"];
  if (state.mqtt && state.mqtt !== "subscribed") return ["connecting", "Connecting to MQTT"];
  if (state.stale) return ["degraded", state.history.length ? "Data stale" : "Waiting for telemetry"];
  return ["online", "Receiving readings"];
}

function renderRigStatus(latest, stale) {
  const demo = state?.mode === "demo";
  const link = demoLinks[state?.link] ?? demoLinks.mock;
  const mqttStatus = {
    subscribed: "MQTT subscribed", disconnected: "MQTT disconnected",
    "subscription failed": "MQTT subscription failed", subscribing: "Subscribing to MQTT",
    connecting: "Connecting to MQTT",
  };
  byId("data-source").textContent = demo ? link.source :
    latest?.source === "synthetic-i2c" ? "Synthetic I²C" :
    state?.mqtt ? "MQTT telemetry" : state ? "Local telemetry adapter" : "—";
  byId("source-connection").textContent = !online ? connection()[1] :
    demo ? `${link.peer} ${state.controller === "connected" ? "connected" :
      state.controller === "disconnected" ? "disconnected" : "starting"}` :
    mqttStatus[state.mqtt] ?? "Local dashboard connected";

  const freshness = byId("sample-freshness");
  const age = latest ? Math.max(0, Math.floor((Date.now() - Date.parse(latest.sampled_at)) / 1000)) : null;
  const ageText = age >= 60 ? `${Math.floor(age / 60)}m ${age % 60}s ago` : `${age}s ago`;
  freshness.dataset.state = !latest ? "waiting" : stale ? "stale" : "fresh";
  freshness.textContent = latest ? `${stale ? "Stale" : "Fresh"} · ${ageText}` : "Waiting for telemetry";
  showTime(byId("sample-time"), latest?.sampled_at);

  byId("latest-request").hidden = !demo;
  if (demo) {
    const last = Object.keys(channels).map(commandFor).filter(Boolean)
      .reduce((newest, command) => !newest || command.sequence > newest.sequence ? command : newest, null);
    if (last) {
      const confirmed = latest?.target_command_ids?.[last.channel] === last.id;
      const outcome = failureLabels[last.status] ??
        (last.status === "pending" ? "Pending" : confirmed ? "Confirmed" : "Acknowledged");
      byId("latest-outcome").textContent = `${channels[last.channel].label} · ${outcome}`;
    } else {
      byId("latest-outcome").textContent = "No target requested";
    }
  }
}

function showFlash(key) {
  clearTimeout(flashTimer);
  flashKey = key;
  flashTimer = setTimeout(() => {
    flashKey = undefined;
    render();
  }, 950);
}

function render() {
  const history = state?.history ?? [];
  const latest = history.at(-1);
  const demo = state?.mode === "demo";
  const stale = !online || state.stale;
  const disconnected = state?.controller === "disconnected";
  const channel = channels[selected];
  const command = commandFor(selected);
  const status = command?.status;
  const pending = sending.has(selected) || status === "pending";
  const confirmed = status === "accepted" && latest?.target_command_ids?.[selected] === command.id;
  const newConfirmation = confirmed && announced.has(selected) && announced.get(selected) !== command.id;
  if (newConfirmation && !stale) showFlash(selected);
  if (state) announced.set(selected, confirmed ? command.id : null);

  const link = connection();
  showConnection(byId("connection"), ...link);
  byId("mode").textContent = demo ? (state.link && state.link !== "mock" ? "Demo mode · Two-board gateway" : "Demo mode") :
    latest?.source === "synthetic-i2c" ? "Synthetic I²C telemetry · Read-only" :
    state ? "Live telemetry · Read-only" : polled ? "Retrying" : "Connecting";
  byId("mode").dataset.demo = demo;
  renderRigStatus(latest, stale);
  exportButton.disabled = !latest;
  exportButton.title = latest ? `Export ${history.length} buffered samples, including all three channels` : "No samples to export";
  byId("log-summary").hidden = demo || !state;
  byId("sample-count").textContent = history.length;
  showTime(byId("first-sample"), history[0]?.sampled_at);

  for (const {key, reading, target} of metricNodes) {
    reading.textContent = formatted(latest?.readings[key], key, false);
    target.textContent = formatted(latest?.targets[key], key);
  }

  const freshSample = link[0] === "online" ? latest : undefined;
  for (const key of ["heater", "stirrer", "ph_control"]) {
    const output = byId(`${key}-state`);
    const active = freshSample?.activity?.[key];
    output.dataset.active = String(active === true);
    output.textContent = active === true ? "On" : active === false ? "Off" :
      latest?.activity && !freshSample ? "Stale" : "No signal";
  }
  motionButton.disabled = reducedMotion.matches;
  motionButton.title = reducedMotion.matches ? "Reduced motion" : motionPaused ? "Resume motion" : "Pause motion";
  motionButton.setAttribute("aria-label", motionButton.title);
  motionButton.setAttribute("aria-pressed", String(motionPaused));
  updateVessel(selected, freshSample, effects, motionPaused);
  monitorSerial(state);
  metricCharts.forEach(refresh => refresh());

  form.hidden = !demo;
  byId("command-receipt").hidden = !demo;
  byId("read-only").hidden = demo;
  byId("target-heading").textContent = !demo && state ? "Read-only telemetry" : "Target control";
  byId("read-only").textContent = polled
    ? (state ? "Readings and applied targets come from the telemetry feed. Requests are disabled in this view." : "The dashboard will retry automatically.")
    : "Waiting for the dashboard to connect.";
  byId("target-label").textContent = `${channel.label} target`;
  byId("target-unit").textContent = channel.unit;
  byId("target-range").textContent = `Demo range ${channel.range}`;
  input.setAttribute("aria-invalid", String(status === "rejected" && input.valueAsNumber === command.requested));
  const flashing = flashKey === selected && confirmed && !pending && !stale;
  requestButton.disabled = stale || disconnected || pending || flashing;
  requestButton.dataset.state = pending ? "pending" : flashing ? "confirmed" : "idle";
  requestButton.setAttribute("aria-busy", String(pending));
  byId("request-label").textContent = pending ? "Awaiting controller" : flashing ? "Target confirmed" : "Request target";

  const cause = errors.get(selected);
  let message = "No target requested for this channel";
  let feedback = "neutral";
  if (cause) {
    message = cause;
    feedback = "error";
  } else if (pending) {
    message = "Waiting for controller acknowledgement";
    feedback = "pending";
  } else if (failureLabels[status]) {
    message = `${failureLabels[status]}. ${command.reason}`;
    feedback = "error";
  } else if (confirmed) {
    message = "Confirmed in telemetry";
    feedback = "success";
  } else if (status === "accepted") {
    message = "Acknowledged. Waiting for matching telemetry";
    feedback = "pending";
  }
  if (demo && !pending && (stale || disconnected) && !cause && !failureLabels[status]) {
    if (disconnected) message = "Restart the demo to reconnect the controller";
    else if (confirmed) message = "Last target confirmed. Waiting for fresh telemetry";
    else if (status === "accepted") message = "Acknowledged. Telemetry is stale";
    else message = "Requests resume when telemetry is fresh";
    feedback = "error";
  }
  showFeedback(byId("command-feedback"), message, feedback, reducedMotion.matches);
  byId("request-id").textContent = command ? `#${command.sequence} · ${samplesTime.format(new Date(command.requested_at))}` : "";
  byId("request-id").title = command?.id ?? "";
  // The current reported target can predate this request. Only a matching ID completes the trace.
  byId("requested").parentElement.classList.toggle("complete", Boolean(command));
  byId("acknowledged").parentElement.classList.toggle("complete", status === "accepted");
  byId("reported").parentElement.classList.toggle("complete", confirmed);
  byId("requested").textContent = formatted(command?.requested, selected);
  byId("acknowledged").textContent = formatted(command?.applied, selected);
  showReportedNumber(byId("reported"), formatted(latest?.targets[selected], selected),
    latest?.targets[selected], newConfirmation && command.id, !reducedMotion.matches);
}

byId("channels").addEventListener("change", event => {
  if (event.target.name !== "channel") return;
  drafts.set(selected, input.value);
  selected = event.target.value;
  input.value = drafts.get(selected) ?? "";
  render();
});

input.addEventListener("input", () => {
  errors.delete(selected);
  flashKey = undefined;
  render();
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (requestButton.disabled) return;
  const key = selected;
  const value = input.valueAsNumber;
  sending.add(key);
  errors.delete(key);
  render();
  try {
    const response = await fetch("/api/targets", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({channel: key, value}),
      signal: AbortSignal.timeout(4000),
    });
    const command = await response.json();
    if (!response.ok) throw new Error(command.error);
    responses.set(key, command);
  } catch (error) {
    errors.set(key, error.name === "TimeoutError" ? "The dashboard did not confirm receipt. Check the request status before retrying" :
               error instanceof TypeError ? "Could not reach the dashboard. It will retry the connection" : error.message);
  } finally {
    sending.delete(key);
    render();
  }
});

async function poll() {
  try {
    const response = await fetch("/api/state", {signal: AbortSignal.timeout(3000)});
    if (!response.ok) throw new Error("Dashboard unavailable");
    state = await response.json();
    online = true;
  } catch {
    online = false;
  }
  polled = true;
  render();
  setTimeout(poll, 1000);
}

applyTheme();
render();
poll();
