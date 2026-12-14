// The studio render and the overlay share a 460 x 420 orthographic view.
const WIDTH = 460;
const HEIGHT = 420;
const turn = Math.PI * 2;
// Slow down the three identical blades so they don't appear to reverse at 30 fps.
const SPIN_SCALE = 1 / 15;
const clamp = value => Math.min(1, Math.max(0, value));
const probes = {
  stirring: {ink: "#5cffe0", points: [[23, 67], [82, 67], [119, 30], [189, 30], [208, 49]]},
  ph: {ink: "#d4acff", points: [[441, 232], [363, 232], [337, 258], [300, 258]]},
  temperature: {ink: "#69b8ff", points: [[23, 291], [88, 291], [108, 271], [161, 271]]},
};

export function createVessel(canvas, reducedMotion) {
  const ctx = canvas.getContext("2d");
  const model = new Image();
  const studio = document.createElement("canvas");
  let visible = false;
  let paused = false;
  let selected = "temperature";
  let rpm = 0;
  let warmth;
  let probeHue;
  let heating = false;
  let phActive = false;
  let frame;
  let lastFrame;
  let rotorAngle = 0;
  let pulseTime = 0;
  let scale;

  function ellipse(x, y, rx, ry, fill, stroke) {
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, 0, turn);
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fill();
    }
    if (stroke) {
      ctx.strokeStyle = stroke;
      ctx.stroke();
    }
  }

  // Cache the lighting, perspective grid and glass when the panel is resized.
  function prepareStudio() {
    if (!canvas.clientWidth) return;
    const nextScale = canvas.clientWidth / WIDTH * Math.min(window.devicePixelRatio || 1, 2);
    if (nextScale === scale) return;
    scale = nextScale;
    studio.width = canvas.width = Math.round(WIDTH * scale);
    studio.height = canvas.height = Math.round(HEIGHT * scale);
    const bg = studio.getContext("2d");
    bg.scale(scale, scale);
    bg.save();
    bg.translate(230, 368);
    bg.scale(1, .3);
    const glow = bg.createRadialGradient(0, 0, 0, 0, 0, 229);
    glow.addColorStop(0, "#030e27");
    glow.addColorStop(.42, "#071939");
    glow.addColorStop(.64, "#267ade66");
    glow.addColorStop(1, "#267ade00");
    bg.fillStyle = glow;
    bg.fillRect(-230, -230, 460, 460);
    for (const radius of [142, 150, 182]) {
      bg.beginPath();
      bg.arc(0, 0, radius, 0, turn);
      bg.strokeStyle = radius === 150 ? "#6fbbff85" : "#63a7ff52";
      bg.lineWidth = 1.5;
      bg.stroke();
    }
    bg.rotate(Math.PI / 4);
    bg.strokeStyle = "#89beff2a";
    for (let x = -185; x <= 185; x += 28) {
      const half = Math.sqrt(200 ** 2 - x ** 2);
      bg.beginPath();
      bg.moveTo(x, -half);
      bg.lineTo(x, half);
      bg.moveTo(-half, x);
      bg.lineTo(half, x);
      bg.stroke();
    }
    bg.restore();
    bg.drawImage(model, 0, 0, WIDTH, HEIGHT);
    refresh();
  }

  function drawRotor(angle) {
    ctx.save();
    ctx.translate(230, 287);
    ctx.scale(1, .265);
    ctx.rotate(angle);
    for (let i = 0; i < 3; i++) {
      ctx.rotate(turn / 3);
      const blade = ctx.createLinearGradient(0, -9, 0, 11);
      blade.addColorStop(0, "#c2f5ff");
      blade.addColorStop(.42, "#7cc7ff");
      blade.addColorStop(.5, "#2771be");
      blade.addColorStop(1, "#10347e");
      ctx.fillStyle = blade;
      ctx.beginPath();
      ctx.moveTo(3, -4);
      ctx.quadraticCurveTo(58, -23, 56, 1);
      ctx.quadraticCurveTo(50, 20, 3, 5);
      ctx.fill();
    }
    ctx.restore();
    ellipse(230, 287, 8, 3.5, "#4699da", "#afeaff");
  }

  function drawTemperature() {
    ctx.save();
    ctx.translate(230, 303);
    ctx.scale(1, .29);
    ctx.globalCompositeOperation = "screen";
    const glow = ctx.createRadialGradient(0, 0, 15, 0, 0, 104);
    const hue = 42 - warmth * 30;
    glow.addColorStop(0, `hsl(${hue} 100% 60% / 0)`);
    glow.addColorStop(.76, `hsl(${hue} 100% 60% / ${.08 + warmth * .47})`);
    glow.addColorStop(1, `hsl(${hue} 100% 60% / 0)`);
    ctx.fillStyle = glow;
    ctx.fillRect(-104, -104, 208, 208);
    ctx.restore();
    if (!heating) return;
    ctx.save();
    ctx.globalAlpha = .78 + Math.sin(pulseTime * 3) * .2;
    ctx.shadowBlur = 8 + warmth * 10;
    ctx.shadowColor = "#ff733b";
    ctx.strokeStyle = "#ffd497";
    ctx.lineWidth = 2;
    for (const y of [298, 303]) {
      ctx.beginPath();
      ctx.ellipse(230, y, 98, 22, 0, .35, Math.PI - .35);
      ctx.stroke();
    }
    ctx.restore();
  }

  function drawProbe() {
    ctx.save();
    const ink = `hsl(${probeHue} 100% 76%)`;
    const glow = ctx.createRadialGradient(300, 265, 2, 300, 265, 26);
    glow.addColorStop(0, ink);
    glow.addColorStop(1, `hsl(${probeHue} 100% 65% / 0)`);
    ctx.globalAlpha = .75;
    ellipse(300, 265, 26, 26, glow);
    ellipse(300, 267, 3, 4, "#fff");
    if (phActive) {
      for (const offset of [0, .5]) {
        const pulse = (pulseTime + offset) % 1;
        ctx.globalAlpha = 1 - pulse;
        ellipse(300, 270, 26 * pulse, 10 * pulse, null, ink);
      }
    }
    ctx.restore();
  }

  function drawWater() {
    ctx.save();
    ctx.lineWidth = 1;
    if (warmth != null) drawTemperature();
    if (probeHue != null) drawProbe();
    if (rpm > 0) {
      const flow = rotorAngle / 3;
      for (let i = 0; i < 45; i++) {
        const progress = (i * .381 + flow * (.07 + (i % 5) * .013)) % 1;
        const x = 230 + (24 + i * 19 % 67) * Math.sin(i * 7 + flow * .64);
        ctx.globalAlpha = .65 * Math.sin(progress * Math.PI);
        ellipse(x, 297 - progress * 106, .55 + i % 3 * .43, 1.1, "#d0ffff");
      }
      ctx.globalAlpha = .56;
      for (const [i, y] of [177, 185, 230, 256, 294].entries()) {
        const r = 91 - (i * 21) % 37;
        const start = flow * 1.6 + i * 2.2;
        ctx.beginPath();
        ctx.ellipse(230, y, r, r * .25, 0, start, start + 2.3);
        ctx.strokeStyle = "#affaff";
        ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
    drawRotor(rotorAngle);
    ctx.restore();
  }

  function draw() {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(studio, 0, 0);
    ctx.scale(scale, scale);
    drawWater();
    for (const [key, {ink, points}] of Object.entries(probes)) {
      const focus = key === selected;
      ctx.beginPath();
      for (const point of points) ctx.lineTo(...point);
      ctx.lineWidth = focus ? 1.6 : 1;
      ctx.strokeStyle = focus ? ink : "#bed9ffb0";
      ctx.stroke();
      const [x, y] = points.at(-1);
      if (focus) ellipse(x, y, 10, 10, "#0a1f4388", ink);
      ellipse(x, y, 4.3, 4.3, ink, "#0a244c");
    }
  }

  function canAnimate() {
    return visible && !paused && !document.hidden && !reducedMotion.matches
      && (rpm > 0 || heating || phActive);
  }

  function tick(now) {
    if (lastFrame === undefined || now - lastFrame >= 32) {
      if (lastFrame !== undefined) {
        const dt = Math.min(now - lastFrame, 70) / 1000;
        // Integrate speed rather than multiplying elapsed time by the latest RPM.
        rotorAngle += dt * turn * rpm * SPIN_SCALE / 60;
        pulseTime += dt;
      }
      lastFrame = now;
      draw();
    }
    frame = requestAnimationFrame(tick);
  }

  function refresh() {
    if (!scale) return;
    if (!canAnimate()) {
      cancelAnimationFrame(frame);
      frame = undefined;
      lastFrame = undefined;
    }
    draw();
    if (canAnimate() && frame === undefined) frame = requestAnimationFrame(tick);
  }

  model.src = "/assets/vessel.webp";
  // Decode off the first layout pass, before copying the image to the canvas.
  model.decode().then(() => {
    new ResizeObserver(prepareStudio).observe(canvas);
  }, () => {
    const note = document.createElement("p");
    note.className = "vessel-error";
    note.textContent = "Vessel illustration unavailable";
    canvas.replaceWith(note);
  });
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    refresh();
  }).observe(canvas);
  reducedMotion.addEventListener("change", refresh);
  document.addEventListener("visibilitychange", refresh);

  return (channel, sample, effects, frozen) => {
    selected = channel;
    const readings = sample?.readings;
    // These ranges map measurements to colours only. Output labels come from activity flags.
    rpm = effects.stirring && Number.isFinite(readings?.stirring)
      ? Math.min(1800, Math.max(0, readings.stirring)) : 0;
    warmth = effects.temperature && Number.isFinite(readings?.temperature)
      ? clamp((readings.temperature - 25) / 10) : null;
    probeHue = effects.ph && Number.isFinite(readings?.ph)
      ? 335 - 145 * clamp((readings.ph - 3) / 4) : null;
    heating = warmth != null && sample.activity?.heater === true;
    phActive = probeHue != null && sample.activity?.ph_control === true;
    paused = frozen;
    refresh();
  };
}
