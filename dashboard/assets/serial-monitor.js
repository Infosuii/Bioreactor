const timestamps = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit", minute: "2-digit", second: "2-digit",
});

export function createSerialMonitor(output, sourceLabel, empty, toggle) {
  let paused = false;
  let state;
  let lastLine;

  function render() {
    const gateway = state?.link === "two-board-sim" || state?.link === "serial";
    sourceLabel.textContent = state?.mode === "demo" ? (gateway ? "Gateway USB serial" : "Mock controller serial") :
      state?.mode === "live" ? "Forwarded Arduino serial" : "Waiting for controller";
    if (paused) return;
    const lines = state?.serial ?? [];
    const latest = lines.at(-1);
    empty.hidden = Boolean(latest);
    empty.textContent = state?.mode === "demo" ? (gateway ? "Waiting for gateway output" : "Waiting for mock controller output") : "Waiting for forwarded Arduino output";
    toggle.disabled = !latest;
    if (latest?.id === lastLine?.id && latest?.received_at === lastLine?.received_at) return;
    const follow = output.scrollHeight - output.clientHeight - output.scrollTop < 24;
    const offset = output.scrollTop;
    const firstVisible = [...output.children].find(row => row.offsetTop + row.offsetHeight > offset);
    const anchor = firstVisible?.dataset.serialKey;
    const inset = firstVisible ? offset - firstVisible.offsetTop : 0;
    lastLine = latest;

    const fragment = document.createDocumentFragment();
    for (const entry of lines) {
      const row = document.createElement("div");
      row.className = "serial-line";
      row.dataset.serialKey = `${entry.id}:${entry.received_at}`;
      const time = document.createElement("time");
      time.dateTime = entry.received_at;
      time.textContent = timestamps.format(new Date(entry.received_at));
      const message = document.createElement("span");
      message.textContent = entry.text;
      if (state.mode === "demo") message.dataset.kind = entry.text.split(" ", 1)[0];
      row.append(time, message);
      fragment.append(row);
    }
    output.replaceChildren(fragment);
    if (follow) output.scrollTop = output.scrollHeight;
    else {
      const previous = [...output.children].find(row => row.dataset.serialKey === anchor);
      output.scrollTop = previous ? previous.offsetTop + inset : 0;
    }
  }

  toggle.addEventListener("click", () => {
    paused = !paused;
    toggle.textContent = paused ? "Resume output" : "Pause output";
    toggle.setAttribute("aria-pressed", String(paused));
    render();
    if (!paused) output.scrollTop = output.scrollHeight;
  });

  return snapshot => {
    state = snapshot;
    render();
  };
}
