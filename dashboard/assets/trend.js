const GAP_MS = 5000;
const shortTime = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit", minute: "2-digit", second: "2-digit",
});
const axisNumber = new Intl.NumberFormat("en-GB", {maximumFractionDigits: 2});
const largeNumber = new Intl.NumberFormat("en-GB", {notation: "compact", maximumFractionDigits: 1});

export function createTrend(canvas, key, onInspect) {
  let samples = [];
  let end;
  let start;
  let inspectedAt;
  let geometry;

  function draw(announce = false) {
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
      onInspect(null, false);
      return;
    }

    const left = 47, right = width - 9, top = 11, bottom = height - 25;
    const values = samples.flatMap(sample => [sample.readings[key], sample.targets[key]]);
    // Normalise first to keep the chart finite for large numeric inputs.
    const magnitude = Math.max(1, ...values.map(Math.abs));
    const valuesScaled = values.map(value => value / magnitude);
    const low = Math.min(...valuesScaled), high = Math.max(...valuesScaled);
    const minPadding = {temperature: .25, stirring: 5, ph: .1}[key];
    const pad = Math.max((high - low) * .14, minPadding / magnitude, Number.EPSILON);
    const y = value => bottom - (value / magnitude - low + pad) / (high - low + 2 * pad) * (bottom - top);
    const x = sample => left + (Date.parse(sample.sampled_at) - start) / (end - start) * (right - left);
    geometry = {x, left, right};

    ctx.font = `11px ${token("--font-code")}`;
    ctx.textAlign = "right";
    ctx.fillStyle = token("--muted-foreground");
    ctx.strokeStyle = token("--plot-grid");
    const ticks = height >= 150 ? 4 : 2;
    for (let index = 0; index <= ticks; index++) {
      const lineY = top + (bottom - top) * index / ticks;
      const value = (high + pad - (high - low + 2 * pad) * index / ticks) * magnitude;
      ctx.beginPath();
      ctx.moveTo(left, lineY);
      ctx.lineTo(right, lineY);
      ctx.stroke();
      const formatter = Math.abs(value) > 9999 ? largeNumber : axisNumber;
      ctx.fillText(formatter.format(value), left - 9, lineY + 4, left - 10);
    }
    const timeIntervals = Math.max(1, Math.min(4, Math.floor((right - left) / 95)));
    for (let index = 0; index <= timeIntervals; index++) {
      const fraction = index / timeIntervals;
      const column = left + (right - left) * fraction;
      ctx.beginPath();
      ctx.moveTo(column, top);
      ctx.lineTo(column, bottom);
      ctx.stroke();
      ctx.textAlign = index === 0 ? "left" : index === timeIntervals ? "right" : "center";
      ctx.fillText(shortTime.format(start + (end - start) * fraction), column, height - 6);
    }

    ctx.save();
    ctx.beginPath();
    ctx.rect(left - 8, top - 8, right - left + 16, bottom - top + 16);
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
      const valueY = sample => y(sample[field][key]);
      ctx.beginPath();
      ctx.moveTo(x(group[0]), valueY(group[0]));
      group.slice(1).forEach((sample, index) => {
        if (step) ctx.lineTo(x(sample), valueY(group[index]));
        ctx.lineTo(x(sample), valueY(sample));
      });
    };
    const fill = ctx.createLinearGradient(0, top, 0, bottom);
    fill.addColorStop(0, token("--trace") + "54");
    fill.addColorStop(1, token("--trace") + "04");
    ctx.lineJoin = "round";
    for (const group of groups) {
      ctx.fillStyle = fill;
      drawGroup(group, "readings", false);
      ctx.lineTo(x(group.at(-1)), bottom);
      ctx.lineTo(x(group[0]), bottom);
      ctx.fill();
      ctx.strokeStyle = token("--plot-target");
      ctx.lineWidth = 1.8;
      ctx.setLineDash([6, 5]);
      drawGroup(group, "targets", true);
      ctx.stroke();
      ctx.strokeStyle = token("--trace");
      ctx.lineWidth = 2.3;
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
    ctx.strokeStyle = token("--plot-target");
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(x(inspected), y(inspected.targets[key]), 4.5, 0, 2 * Math.PI);
    ctx.stroke();
    ctx.fillStyle = token("--trace");
    ctx.beginPath();
    ctx.arc(x(inspected), y(inspected.readings[key]), 4.6, 0, 2 * Math.PI);
    ctx.fill();
    ctx.strokeStyle = token("--card");
    ctx.lineWidth = 1.8;
    ctx.stroke();
    ctx.restore();
    onInspect(inspected, announce, inspectedAt ? (x(inspected) - left) / (right - left) : null);
  }

  function inspect(index, announce = false) {
    inspectedAt = samples[index]?.sampled_at;
    draw(announce);
  }

  function inspectPointer(event) {
    if (!geometry) return;
    const at = event.clientX - canvas.getBoundingClientRect().left;
    if (at < geometry.left || at > geometry.right) return;
    const nearest = samples.reduce((best, sample, index) =>
      Math.abs(geometry.x(sample) - at) < Math.abs(geometry.x(samples[best]) - at) ? index : best, 0);
    if (samples[nearest].sampled_at !== inspectedAt) inspect(nearest);
  }
  canvas.addEventListener("pointermove", inspectPointer);
  canvas.addEventListener("pointerdown", inspectPointer);
  canvas.addEventListener("pointerleave", event => {
    if (inspectedAt && event.pointerType !== "touch") inspect(-1);
  });
  canvas.addEventListener("blur", () => { if (inspectedAt) inspect(-1); });
  canvas.addEventListener("keydown", event => {
    if (!samples.length || !["ArrowLeft", "ArrowRight", "Home", "End", "Escape"].includes(event.key)) return;
    event.preventDefault();
    const existing = samples.findIndex(sample => sample.sampled_at === inspectedAt);
    const current = existing < 0 ? samples.length - 1 : existing;
    const index = {Home: 0, End: samples.length - 1, Escape: -1,
                   ArrowLeft: Math.max(0, current - 1), ArrowRight: Math.min(samples.length - 1, current + 1)};
    inspect(index[event.key], true);
  });

  new ResizeObserver(() => draw()).observe(canvas);
  return function updateTrend(history, duration) {
    end = Date.parse(history.at(-1)?.sampled_at);
    start = end - duration;
    samples = history.filter(sample => Date.parse(sample.sampled_at) >= start);
    if (!samples.some(sample => sample.sampled_at === inspectedAt)) inspectedAt = undefined;
    draw();
  };
}
