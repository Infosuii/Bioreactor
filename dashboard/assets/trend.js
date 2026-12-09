const GAP_MS = 5000;
const shortTime = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit", minute: "2-digit", second: "2-digit",
});
const axisNumber = new Intl.NumberFormat("en-GB", {maximumFractionDigits: 2});
const largeNumber = new Intl.NumberFormat("en-GB", {notation: "compact", maximumFractionDigits: 1});

export function createTrend(canvas, onInspect) {
  let samples = [];
  let selectedKey;
  let inspectedAt;
  let geometry;

  function draw() {
    const {width, height} = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const style = getComputedStyle(canvas);
    const token = name => style.getPropertyValue(name).trim();
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio, ratio);
    if (!samples.length) {
      geometry = null;
      onInspect(null, 0);
      return;
    }

    const left = 44, right = width - 12, top = 12, bottom = height - 28;
    const values = samples.flatMap(sample => [sample.readings[selectedKey], sample.targets[selectedKey]]);
    // Normalise first to keep the chart finite for large numeric inputs.
    const magnitude = Math.max(1, ...values.map(Math.abs));
    const valuesScaled = values.map(value => value / magnitude);
    const low = Math.min(...valuesScaled), high = Math.max(...valuesScaled);
    const minPadding = {temperature: .25, stirring: 5, ph: .1}[selectedKey];
    const pad = Math.max((high - low) * .14, minPadding / magnitude, Number.EPSILON);
    const y = value => bottom - (value / magnitude - low + pad) / (high - low + 2 * pad) * (bottom - top);
    const end = Date.parse(samples.at(-1).sampled_at);
    const start = Math.min(end - 5000, Date.parse(samples[0].sampled_at));
    const x = sample => left + (Date.parse(sample.sampled_at) - start) / (end - start) * (right - left);
    geometry = {x, left, right};

    ctx.font = `11px ${token("--font-code")}`;
    ctx.fillStyle = token("--muted-foreground");
    ctx.strokeStyle = token("--plot-grid");
    for (let index = 0; index <= 4; index++) {
      const lineY = top + (bottom - top) * index / 4;
      const value = (high + pad - (high - low + 2 * pad) * index / 4) * magnitude;
      ctx.beginPath();
      ctx.moveTo(left, lineY);
      ctx.lineTo(right, lineY);
      ctx.stroke();
      const formatter = Math.abs(value) > 9999 ? largeNumber : axisNumber;
      ctx.fillText(formatter.format(value), 0, lineY + 4, left - 5);
    }
    for (let index = 0; index <= 3; index++) {
      const fraction = index / 3;
      const column = left + (right - left) * fraction;
      ctx.textAlign = index === 0 ? "left" : index === 3 ? "right" : "center";
      ctx.fillText(shortTime.format(start + (end - start) * fraction), column, height - 6);
    }

    ctx.save();
    ctx.beginPath();
    ctx.rect(left - 4, top - 4, right - left + 8, bottom - top + 8);
    ctx.clip();
    const groups = [[]];
    for (const sample of samples) {
      let group = groups.at(-1);
      if (group.length && Date.parse(sample.sampled_at) - Date.parse(group.at(-1).sampled_at) >= GAP_MS) {
        group = [];
        groups.push(group);
      }
      group.push(sample);
    }

    const drawGroup = (group, field, step) => {
      const valueY = sample => y(sample[field][selectedKey]);
      ctx.beginPath();
      ctx.moveTo(x(group[0]), valueY(group[0]));
      group.slice(1).forEach((sample, index) => {
        if (step) ctx.lineTo(x(sample), valueY(group[index]));
        ctx.lineTo(x(sample), valueY(sample));
      });
    };
    for (const group of groups) {
      ctx.fillStyle = token("--plot-fill");
      drawGroup(group, "readings", false);
      ctx.lineTo(x(group.at(-1)), bottom);
      ctx.lineTo(x(group[0]), bottom);
      ctx.fill();
      ctx.strokeStyle = token("--plot-target");
      ctx.lineWidth = 3;
      ctx.setLineDash([6, 5]);
      drawGroup(group, "targets", true);
      ctx.stroke();
      ctx.strokeStyle = token("--primary");
      ctx.lineWidth = 1.7;
      ctx.setLineDash([]);
      drawGroup(group, "readings", false);
      ctx.stroke();
    }
    const inspected = samples.find(sample => sample.sampled_at === inspectedAt) ?? samples.at(-1);
    if (inspectedAt) {
      ctx.strokeStyle = token("--muted-foreground");
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x(inspected), top);
      ctx.lineTo(x(inspected), bottom);
      ctx.stroke();
    }
    ctx.fillStyle = token("--primary");
    ctx.beginPath();
    ctx.arc(x(inspected), y(inspected.readings[selectedKey]), 3.5, 0, 2 * Math.PI);
    ctx.fill();
    ctx.restore();
    onInspect(inspected, samples.length);
  }

  function inspect(index) {
    inspectedAt = samples[index]?.sampled_at;
    draw();
  }

  canvas.addEventListener("pointermove", event => {
    if (!geometry || event.pointerType === "touch") return;
    const at = event.clientX - canvas.getBoundingClientRect().left;
    if (at < geometry.left || at > geometry.right) return;
    const nearest = samples.reduce((best, sample, index) =>
      Math.abs(geometry.x(sample) - at) < Math.abs(geometry.x(samples[best]) - at) ? index : best, 0);
    if (samples[nearest].sampled_at !== inspectedAt) inspect(nearest);
  });
  canvas.addEventListener("pointerleave", () => { if (inspectedAt) inspect(-1); });
  canvas.addEventListener("blur", () => { if (inspectedAt) inspect(-1); });
  canvas.addEventListener("keydown", event => {
    if (!samples.length || !["ArrowLeft", "ArrowRight", "Home", "End", "Escape"].includes(event.key)) return;
    event.preventDefault();
    const existing = samples.findIndex(sample => sample.sampled_at === inspectedAt);
    const current = existing < 0 ? samples.length - 1 : existing;
    const index = {Home: 0, End: samples.length - 1, Escape: -1,
                   ArrowLeft: Math.max(0, current - 1), ArrowRight: Math.min(samples.length - 1, current + 1)};
    inspect(index[event.key]);
  });

  new ResizeObserver(draw).observe(canvas);
  return function updateTrend(history, key, duration) {
    if (selectedKey !== key) inspectedAt = undefined;
    selectedKey = key;
    const cutoff = Date.parse(history.at(-1)?.sampled_at) - duration;
    samples = history.filter(sample => Date.parse(sample.sampled_at) >= cutoff);
    if (!samples.some(sample => sample.sampled_at === inspectedAt)) inspectedAt = undefined;
    draw();
  };
}
