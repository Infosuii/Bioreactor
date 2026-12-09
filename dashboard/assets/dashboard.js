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
let range = 120000;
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

const updateVessel = createVessel(byId("vessel-art"), reducedMotion);
const monitorSerial = createSerialMonitor(byId("serial-output"), byId("serial-source"),
                                         byId("serial-empty"), byId("serial-toggle"));
const motionButton = byId("vessel-motion");
let motionPaused = false;

motionButton.addEventListener("click", () => {
  motionPaused = !motionPaused;
  render();
});
reducedMotion.addEventListener("change", render);
const updateTrend = createTrend(byId("chart"), (sample, count) => {
  byId("chart-empty").hidden = Boolean(sample);
  showTime(byId("plot-time"), sample?.sampled_at);
  byId("plot-reading").textContent = formatted(sample?.readings[selected], selected);
  byId("plot-target").textContent = formatted(sample?.targets[selected], selected);
  byId("chart-count").textContent = count === 1 ? "1 sample" : `${count} samples`;
});

function applyTheme() {
  const dark = manualTheme ? manualTheme === "dark" : darkPreference.matches;
  document.documentElement.classList.toggle("dark", dark);
  const toggle = byId("theme-toggle");
  toggle.setAttribute("aria-pressed", String(dark));
  toggle.title = dark ? "Switch to light theme" : "Switch to dark theme";
  updateTrend(state?.history ?? [], selected, range);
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
  announced.set(selected, confirmed ? command.id : null);

  showConnection(byId("connection"), ...connection());
  byId("mode").textContent = demo ? "Demo mode" :
    latest?.source === "synthetic-i2c" ? "Synthetic I²C telemetry · Read-only" :
    state ? "Live telemetry · Read-only" : "Connecting";
  byId("mode").dataset.demo = demo;
  showTime(byId("sample-time"), latest?.sampled_at);

  for (const {key, reading, target} of metricNodes) {
    reading.textContent = formatted(latest?.readings[key], key, false);
    target.textContent = formatted(latest?.targets[key], key);
  }

  byId("chart-title").textContent = `${channel.label} trend`;
  const activity = !stale && !disconnected ? latest?.activity : undefined;
  for (const key of ["heater", "stirrer", "ph_control"]) {
    const output = byId(`${key}-state`);
    const active = activity?.[key];
    output.dataset.active = String(active === true);
    output.textContent = active === true ? "On" : active === false ? "Off" :
      latest?.activity && (stale || disconnected) ? "Stale" : "No signal";
  }
  motionButton.disabled = reducedMotion.matches;
  motionButton.textContent = reducedMotion.matches ? "Reduced motion" : motionPaused ? "Resume motion" : "Pause motion";
  motionButton.setAttribute("aria-pressed", String(motionPaused));
  updateVessel(selected, activity, motionPaused);
  monitorSerial(state);
  byId("chart").setAttribute("aria-label", `${channel.label} history`);
  const empty = !online && polled ? "The dashboard will retry automatically." : "Waiting for the first sample.";
  byId("chart-empty").textContent = empty;
  updateTrend(history, selected, range);

  form.hidden = !demo;
  byId("command-receipt").hidden = !demo;
  byId("read-only").hidden = demo;
  byId("read-only").textContent = polled
    ? (state ? "This view receives readings and targets from the rig." : "The dashboard will retry automatically.")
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
  byId("requested").textContent = formatted(command?.requested, selected);
  byId("acknowledged").textContent = formatted(command?.applied, selected);
  showReportedNumber(byId("reported"), formatted(latest?.targets[selected], selected),
    latest?.targets[selected], newConfirmation && command.id, !reducedMotion.matches);
}

byId("channels").addEventListener("change", event => {
  if (!channels[event.target.value]) return;
  drafts.set(selected, input.value);
  selected = event.target.value;
  input.value = drafts.get(selected) ?? "";
  render();
});

byId("chart-range").addEventListener("change", event => {
  range = Number(event.target.value);
  updateTrend(state?.history ?? [], selected, range);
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
