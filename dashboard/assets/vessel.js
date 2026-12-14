// The studio render and the overlay share a 460 x 420 orthographic view.
const WIDTH = 460;
const HEIGHT = 420;
const turn = Math.PI * 2;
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
  let activity;
  let frame;
  let lastFrame;
  let phase = 0;
  let scale = 1;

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
    scale = canvas.clientWidth / WIDTH * Math.min(window.devicePixelRatio || 1, 2);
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
    if (model.naturalWidth) bg.drawImage(model, 0, 0, WIDTH, HEIGHT);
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

  function drawWater() {
    ctx.save();
    ctx.lineWidth = 1;
    if (activity?.stirrer) {
      for (let i = 0; i < 45; i++) {
        const progress = (i * .381 + phase * (.07 + (i % 5) * .013)) % 1;
        const x = 230 + (24 + i * 19 % 67) * Math.sin(i * 7 + phase * .64);
        ctx.globalAlpha = .65 * Math.sin(progress * Math.PI);
        ellipse(x, 297 - progress * 106, .55 + i % 3 * .43, 1.1, "#d0ffff");
      }
      ctx.globalAlpha = .56;
      for (const [i, y] of [177, 185, 230, 256, 294].entries()) {
        const r = 91 - (i * 21) % 37;
        const start = phase * 1.6 + i * 2.2;
        ctx.beginPath();
        ctx.ellipse(230, y, r, r * .25, 0, start, start + 2.3);
        ctx.strokeStyle = "#affaff";
        ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
    drawRotor(activity?.stirrer ? phase * 2.6 : 0);
    if (activity?.heater) {
      ctx.globalAlpha = .7 + Math.sin(phase * 3) * .2;
      ctx.shadowBlur = 10;
      ctx.shadowColor = "#ff733b";
      ctx.strokeStyle = "#ffd497";
      ctx.lineWidth = 2;
      for (const y of [298, 303]) {
        ctx.beginPath();
        ctx.ellipse(230, y, 98, 22, 0, .35, Math.PI - .35);
        ctx.stroke();
      }
    }
    if (activity?.ph_control) {
      ctx.globalAlpha = 1 - phase % 1;
      ellipse(300, 270, 20 * (phase % 1), 7 * (phase % 1), null, probes.ph.ink);
    }
    ctx.restore();
  }

  function draw() {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(studio, 0, 0);
    ctx.scale(scale, scale);
    if (model.naturalWidth) drawWater();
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
      && Object.values(activity ?? {}).some(Boolean);
  }

  function tick(now) {
    if (lastFrame === undefined || now - lastFrame >= 32) {
      if (lastFrame !== undefined) phase += Math.min(now - lastFrame, 70) / 1000;
      lastFrame = now;
      draw();
    }
    frame = requestAnimationFrame(tick);
  }

  function refresh() {
    if (!canAnimate()) {
      cancelAnimationFrame(frame);
      frame = undefined;
      lastFrame = undefined;
    }
    draw();
    if (canAnimate() && frame === undefined) frame = requestAnimationFrame(tick);
  }

  model.onload = prepareStudio;
  model.src = "/assets/vessel.webp";
  new ResizeObserver(prepareStudio).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    refresh();
  }).observe(canvas);
  reducedMotion.addEventListener("change", refresh);
  document.addEventListener("visibilitychange", refresh);

  return (channel, flags, frozen) => {
    selected = channel;
    activity = flags;
    paused = frozen;
    refresh();
  };
}
