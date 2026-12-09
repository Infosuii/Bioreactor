// Native adaptation of Hack-Design's number-flow entry for confirmed targets only.
export function showReportedNumber(element, text, value, commandId, motionAllowed) {
  if (element.textContent === text) return;
  const previous = Number(element.dataset.value);
  const changed = Number.isFinite(previous) && Number.isFinite(value) && previous !== value;
  element.textContent = text;
  element.dataset.value = value ?? "";
  if (motionAllowed && commandId && changed) {
    element.getAnimations().forEach(animation => animation.cancel());
    element.animate(
      [{opacity: .45, transform: `translateY(${value > previous ? 5 : -5}px)`},
       {opacity: 1, transform: "translateY(0)"}],
      {duration: 200, easing: "cubic-bezier(.2,.65,.3,1)"});
  }
}
