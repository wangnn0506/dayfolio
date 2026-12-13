// Store an absolute deadline. A sleeping tab calculates the same remaining time on return.
(() => {
  const key = "dayfolio-pomodoro";
  const phases = {
    focus: {label:"专注", minutes:25},
    short: {label:"短休息", minutes:5},
    long: {label:"长休息", minutes:15}
  };
  const baseTitle = document.title;
  const duration = phase => phases[phase].minutes * 60000;
  function ready(phase = "focus", rounds = 0, notice = "") {
    return {phase, rounds, remaining:duration(phase), end:0, notice};
  }
  function read() {
    let s;
    try { s = JSON.parse(localStorage.getItem(key)); } catch { /* use a fresh timer */ }
    if (!s || !Object.hasOwn(phases, s.phase) || !Number.isSafeInteger(s.rounds) || s.rounds < 0 ||
        !Number.isSafeInteger(s.remaining) || s.remaining <= 0 || s.remaining > duration(s.phase) ||
        !Number.isSafeInteger(s.end) || s.end < 0) return ready();
    if (!s.end || s.end > Date.now()) return s;
    if (s.phase !== "focus") return ready("focus", s.rounds, "休息结束");
    const rounds = s.rounds + 1;
    return ready(rounds % 4 === 0 ? "long" : "short", rounds, "专注完成");
  }
  let tick;
  function render() {
    clearTimeout(tick);
    const s = read();
    const remaining = s.end ? Math.max(0, s.end - Date.now()) : s.remaining;
    const seconds = Math.ceil(remaining / 1000);
    const digits = [Math.floor(seconds/60), seconds%60].map(n => String(n).padStart(2,"0")).join(":");
    const phase = phases[s.phase].label;
    const paused = !s.end && remaining < duration(s.phase);
    const action = s.end ? "暂停" : paused ? "继续" : "开始" + (s.phase === "focus" ? "专注" : "休息");
    $("timerPhase").textContent = phase;
    $("timerDigits").textContent = digits;
    $("timerAction").textContent = action;
    $("timerReset").hidden = !s.end && !paused;
    const notice = paused ? "已暂停" : s.notice || "";
    if ($("timerNotice").textContent !== notice) $("timerNotice").textContent = notice;
    const shortcut = $("timerShortcut");
    shortcut.hidden = !s.end && !paused && !s.notice;
    shortcut.textContent = (s.notice || (paused ? "已暂停" : phase)) + " · " + digits;
    document.title = shortcut.hidden ? baseTitle : shortcut.textContent + " · 日笺";
    if (s.end && !document.hidden) tick = setTimeout(render, (Math.max(1, remaining) - 1) % 1000 + 1);
  }
  function save(s) {
    localStorage.setItem(key, JSON.stringify(s));
    render();
  }
  $("timerAction").onclick = () => {
    const s = read();
    if (s.end) {
      s.remaining = Math.max(1, Math.min(duration(s.phase)-1, s.end-Date.now()));
      s.end = 0;
    } else {
      s.end = Date.now() + s.remaining;
      s.notice = "";
    }
    save(s);
  };
  $("timerReset").onclick = () => {
    const s = read();
    save(ready(s.phase, s.rounds));
  };
  $("timerShortcut").onclick = () => { toggleSidebar(true); $("timerAction").focus(); };
  window.addEventListener("storage", e => { if (e.key === key || e.key === null) render(); });
  window.addEventListener("pageshow", render);
  document.addEventListener("visibilitychange", render);
  render();
})();
