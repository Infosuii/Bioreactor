// Native adaptation of Hack-Design's presence-transition entry.
export function showFeedback(element, message, state, reducedMotion) {
  if (element.textContent === message && element.dataset.state === state) return;
  const animate = Boolean(element.textContent) && !reducedMotion;
  element.getAnimations().forEach(animation => animation.cancel());
  element.textContent = message;
  element.dataset.state = state;
  if (animate) {
    element.animate([{opacity: .55, transform: "translateY(4px)"}, {opacity: 1, transform: "translateY(0)"}],
                    {duration: 160, easing: "cubic-bezier(.2,.65,.3,1)"});
  }
}
