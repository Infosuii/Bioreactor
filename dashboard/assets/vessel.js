const WIDTH = 340;
const HEIGHT = 246;
const turn = Math.PI * 2;

export function createVessel(canvas, reducedMotion) {
  const ctx = canvas.getContext("2d");
  let visible = false;
  let paused = false;
  let selected = "temperature";
  let activity;
  let frame;
  let lastFrame;
  let phase = 0;
  let scale = 1;

  function box(x, y, width, height, radius, fill, border) {
    ctx.beginPath();
    ctx.roundRect(x, y, width, height, radius);
    ctx.fillStyle = fill;
    ctx.fill();
    if (border) {
      ctx.strokeStyle = border;
      ctx.stroke();
    }
  }

  function line(colour, width, ...points) {
    ctx.beginPath();
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
    ctx.strokeStyle = colour;
    ctx.lineWidth = width;
    ctx.stroke();
  }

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

  function envelope() {
    ctx.beginPath();
    ctx.moveTo(86, 72);
    ctx.quadraticCurveTo(170, 96, 254, 72);
    ctx.lineTo(254, 181);
    ctx.bezierCurveTo(254, 210, 86, 210, 86, 181);
    ctx.closePath();
  }

  function drawImpeller(angle, colour) {
    const rear = Math.sin(angle) > 0 ? angle + Math.PI : angle;
    const paddle = [[4, -2], [22, -5], [31, -3], [30, 5], [20, 6], [4, 2]];
    for (const [direction, opacity] of [[rear, .62], [rear + Math.PI, 1]]) {
      const cosine = Math.cos(direction);
      const sine = Math.sin(direction);
      ctx.beginPath();
      paddle.forEach(([radius, tangent], index) => {
        const x = 170 + radius * cosine - tangent * sine;
        const y = 168 + (radius * sine + tangent * cosine) * .28;
        if (index === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.closePath();
      ctx.save();
      ctx.globalAlpha = opacity;
      ctx.fillStyle = colour;
      ctx.fill();
      ctx.restore();
    }
    ellipse(170, 168, 4, 3.5, colour);
  }

  function draw() {
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    ctx.clearRect(0, 0, WIDTH, HEIGHT);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    const metal = "#668983";
    const edge = "#a6cbc6";
    const heat = activity?.heater ? "#ffc179" : metal;
    const motor = activity?.stirrer ? "#a8f2dd" : metal;
    const ph = activity?.ph_control ? "#d6c1ff" : metal;
    const shell = ctx.createLinearGradient(86, 0, 254, 0);
    shell.addColorStop(0, "#345b54");
    shell.addColorStop(.2, "#203f3b");
    shell.addColorStop(.77, "#1b3833");
    shell.addColorStop(1, "#3b6059");

    ctx.save();
    ctx.globalAlpha = .24;
    for (let x = 12; x <= 328; x += 16) line("#538177", 1, [x, 8], [x, 230]);
    for (let y = 8; y <= 232; y += 16) line("#538177", 1, [12, y], [328, y]);
    ctx.restore();

    ellipse(170, 225, 111, 10, "#112825");
    for (const x of [107, 217]) box(x, 183, 16, 37, 4, "#33534e", metal);
    for (const x of [98, 208]) box(x, 216, 34, 7, 3, "#527a70", metal);
    envelope();
    ctx.fillStyle = shell;
    ctx.fill();

    ctx.save();
    envelope();
    ctx.clip();
    const water = ctx.createLinearGradient(0, 110, 0, 205);
    water.addColorStop(0, "#337f71");
    water.addColorStop(1, "#163e39");
    const stirAngle = activity?.stirrer ? phase * turn * .68 : 0;
    const surfaceRipple = activity?.stirrer ? 3 * Math.sin(stirAngle) : 0;
    ctx.beginPath();
    ctx.moveTo(86, 111);
    ctx.bezierCurveTo(119, 122 + surfaceRipple, 203, 120 - surfaceRipple, 254, 110);
    ctx.lineTo(254, 208);
    ctx.lineTo(86, 208);
    ctx.closePath();
    ctx.fillStyle = water;
    ctx.fill();
    ellipse(170, 111, 82, 10, "#3d8a79", "#6bb7a4");

    if (activity?.stirrer) {
      ctx.save();
      ctx.globalAlpha = .56;
      ctx.setLineDash([18, 10, 6, 11]);
      ctx.lineDashOffset = -phase * 25;
      for (const [y, rx] of [[129, 57], [147, 59], [165, 54]]) {
        ellipse(170, y, rx, 7, null, "#83cdb8");
      }
      ctx.restore();
    }

    if (activity?.heater) {
      for (let i = 0; i < 3; i++) {
        ctx.save();
        ctx.globalAlpha = .32 + .22 * Math.sin(phase * 3 + i);
        const x = 114 + i * 11;
        ctx.beginPath();
        ctx.moveTo(x, 175);
        ctx.bezierCurveTo(x - 9, 166, x + 9, 155, x, 145);
        ctx.strokeStyle = heat;
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.restore();
      }
    }

    line(edge, 4, [170, 58], [170, 168]);
    drawImpeller(stirAngle, motor);
    ctx.restore();

    envelope();
    ctx.strokeStyle = edge;
    ctx.lineWidth = 1.35;
    ctx.stroke();
    ellipse(170, 71, 84, 13, "#3c6159", edge);
    ellipse(170, 69, 75, 8, "#294d46", metal);
    for (const x of [105, 235]) ellipse(x, 71, 4, 2, edge);
    box(144, 35, 52, 29, 6, "#274b46", edge);
    box(150, 23, 40, 16, 4, "#4b716a", metal);
    for (const x of [152, 161, 170, 179, 188]) line(metal, 1.5, [x, 42], [x, 54]);
    ellipse(185, 30, 3, 3, motor);
    if (selected === "stirring") ellipse(170, 43, 34, 25, null, "#a8f2dd");

    line(ph, 4, [226, 57], [226, 138]);
    box(220, 49, 12, 16, 3, "#385d55", ph);
    ellipse(226, 139, 4, 5, ph);
    line(heat, 3, [47, 184], [103, 184], [111, 176], [122, 184], [133, 176], [144, 184]);
    const probes = [
      {x: 47, y: 184, colour: heat, key: "temperature"},
      {x: 226, y: 139, colour: ph, key: "ph"},
    ];
    line(ph, 1.5, [227, 105], [265, 105], [285, 91], [307, 91]);
    ellipse(307, 91, 3, 3, ph);
    for (const {x, y, colour, key} of probes) {
      ellipse(x, y, 4, 4, colour);
      if (selected === key) ellipse(x, y, 8, 8, null, "#e0ffef");
    }
    if (activity?.ph_control) {
      const pulse = phase % 1;
      ctx.save();
      ctx.globalAlpha = .85 * (1 - pulse);
      ellipse(226, 141, 7 + 14 * pulse, 4 + 8 * pulse, null, ph);
      ctx.restore();
    }
  }

  function canAnimate() {
    return visible && !paused && !document.hidden && !reducedMotion.matches
      && Object.values(activity ?? {}).some(Boolean);
  }

  function tick(now) {
    if (lastFrame !== undefined) phase += Math.min(now - lastFrame, 50) / 1000;
    lastFrame = now;
    draw();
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

  function resize() {
    scale = canvas.clientWidth / WIDTH * Math.min(window.devicePixelRatio || 1, 2);
    if (!scale) return;
    canvas.width = Math.round(WIDTH * scale);
    canvas.height = Math.round(HEIGHT * scale);
    refresh();
  }

  new ResizeObserver(resize).observe(canvas);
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
