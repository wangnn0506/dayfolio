// The original artwork has five columns and 26 occupied cells in reading order.
const journalCompanion = (() => {
  const button = document.getElementById("companion");
  const sprite = button.firstElementChild;
  const field = document.getElementById("thought");
  const toggle = document.getElementById("companionToggle");
  const visibilityKey = "dayfolio-companion-visible";
  const rotationKey = "dayfolio-companion-rotation";
  const interval = 30 * 60 * 1000;
  // Match the rows in the sprite sheet. Each entry sets a gesture and its period in seconds.
  const motions = [
    ["sway", 5.2], ["nod", 4.1], ["breathe", 4.7], ["lift", 4.3], ["peek", 4.8],
    ["nod", 3.8], ["bow", 2.8], ["breathe", 4.3], ["peek", 5.3], ["lift", 3.7],
    ["sway", 4.6], ["float", 5.4], ["float", 4.8], ["sway", 3.9], ["read", 6.2],
    ["peek", 4.2], ["nod", 3.5], ["bow", 3.4], ["sway", 3.2], ["float", 5.1],
    ["breathe", 5.3], ["lift", 4.9], ["rock", 3.6], ["nod", 4.5], ["sway", 4.1],
    ["bow", 3.9]
  ];
  const count = motions.length;
  const book = 14;
  let composing = false;
  let running = false;
  let manual = false;
  let timer, displayed;

  function loadRotation() {
    try {
      const saved = JSON.parse(localStorage.getItem(rotationKey));
      if (Number.isInteger(saved?.pose) && saved.pose >= 0 && saved.pose < count &&
          Number.isSafeInteger(saved.since) && saved.since > 0 && saved.since <= Date.now()) return saved;
    } catch { /* Replace an unreadable preference with the first pose. */ }
    const initial = {pose: 0, since: Date.now()};
    localStorage.setItem(rotationKey, JSON.stringify(initial));
    return initial;
  }

  let rotation = loadRotation();
  function elapsed() {
    return Math.max(0, Date.now() - rotation.since);
  }
  function render() {
    const typing = document.activeElement === field && (field.value.length > 0 || composing);
    const next = !manual && (typing || running) ? book :
      (rotation.pose + Math.floor(elapsed() / interval)) % count;
    if (next === displayed) return;
    displayed = next;
    const [gesture, seconds] = motions[displayed];
    sprite.style.setProperty("--gesture", "companion-" + gesture);
    sprite.style.setProperty("--period", seconds + "s");
    sprite.style.backgroundPosition = (displayed % 5 * 25) + "% " + (Math.floor(displayed / 5) * 20) + "%";
  }
  function schedule() {
    clearTimeout(timer);
    render();
    if (!document.hidden && !button.hidden) timer = setTimeout(schedule, interval - elapsed() % interval);
  }
  function show(visible) {
    toggle.checked = visible;
    button.hidden = !visible;
    schedule();
  }
  show(localStorage.getItem(visibilityKey) !== "false");
  toggle.onchange = () => {
    localStorage.setItem(visibilityKey, String(toggle.checked));
    show(toggle.checked);
  };
  window.addEventListener("storage", event => {
    if (event.key === visibilityKey) show(event.newValue !== "false");
    if (event.key === rotationKey) {
      rotation = loadRotation();
      schedule();
    }
  });
  document.addEventListener("visibilitychange", schedule);
  window.addEventListener("pageshow", schedule);

  // Keep a draft and its caret in place when the companion is clicked while writing.
  button.addEventListener("mousedown", event => {
    if (document.activeElement === field) event.preventDefault();
  });
  button.onclick = () => {
    rotation = {pose: (displayed + 1) % count, since: Date.now()};
    localStorage.setItem(rotationKey, JSON.stringify(rotation));
    manual = true;
    schedule();
  };
  function resumeReading() {
    manual = false;
    render();
  }
  field.addEventListener("focus", resumeReading);
  field.addEventListener("input", resumeReading);
  field.addEventListener("compositionstart", () => { composing = true; resumeReading(); });
  field.addEventListener("compositionend", () => { composing = false; render(); });
  field.addEventListener("blur", () => { composing = false; render(); });
  return {
    update(isRunning) {
      if (running !== isRunning) manual = false;
      running = isRunning;
      render();
    }
  };
})();
