// Native adaptation of Hack-Design's connection-status entry.
export function showConnection(element, state, label) {
  element.dataset.state = state;
  const text = element.querySelector("span");
  if (text.textContent !== label) text.textContent = label;
}
