// Store a fraction of the usable area so a moved companion stays reachable on resize.
(() => {
  const pet = $("companion");
  const slider = $("companionSize");
  const home = $("companionHome");
  const main = document.querySelector("main");
  const capture = $("capture");
  const key = "dayfolio-companion-layout";
  let size = 100, position = null, drag = null, suppressClick = false;

  function restore() {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(key)); } catch { /* use defaults */ }
    size = Number.isInteger(saved?.size) && saved.size >= 75 && saved.size <= 175 ? saved.size : 100;
    const point = saved?.position;
    position = point && [point.x, point.y].every(v => Number.isFinite(v) && v >= 0 && v <= 1) ? point : null;
    slider.value = size;
    applySize();
  }
  function save() { localStorage.setItem(key, JSON.stringify({size, position})); }
  function applySize() {
    pet.style.setProperty("--pet-scale", size / 100);
    pet.classList.toggle("enlarged", size > 100);
    slider.setAttribute("aria-valuetext", size + "%");
    slider.title = size + "%";
    place();
  }
  function bounds() {
    const box = main.getBoundingClientRect(), viewport = window.visualViewport;
    const x = Math.max(box.left, viewport?.offsetLeft ?? 0) + 4;
    const y = (viewport?.offsetTop ?? 0) + 4;
    const right = Math.min(box.right, (viewport?.offsetLeft ?? 0) + (viewport?.width ?? innerWidth));
    const bottom = Math.min(capture.getBoundingClientRect().top, y - 4 + (viewport?.height ?? innerHeight));
    return {x, y, width: Math.max(0, right - 4 - x - pet.offsetWidth),
      height: Math.max(0, bottom - 4 - y - pet.offsetHeight)};
  }
  function place() {
    home.hidden = !position || pet.hidden;
    slider.disabled = pet.hidden;
    pet.classList.toggle("floating", !!position);
    if (!position || pet.hidden) return;
    const area = bounds();
    pet.style.left = Math.round(area.x + position.x * area.width) + "px";
    pet.style.top = Math.round(area.y + position.y * area.height) + "px";
  }
  function move(x, y) {
    pet.classList.add("floating");
    const area = bounds();
    const fraction = (value, span) => Math.min(1, Math.max(0, value / (span || 1)));
    position = {x: fraction(x - area.x, area.width), y: fraction(y - area.y, area.height)};
    place();
  }
  function reset() { position = null; place(); save(); }
  home.onclick = reset;
  slider.oninput = () => { size = Number(slider.value); applySize(); save(); };
  pet.addEventListener("pointerdown", e => {
    if (!e.isPrimary || e.button !== 0) return;
    const box = pet.getBoundingClientRect();
    suppressClick = false;
    drag = {id:e.pointerId, x:e.clientX, y:e.clientY, dx:e.clientX-box.left, dy:e.clientY-box.top, moved:false};
    pet.setPointerCapture(e.pointerId);
  });
  pet.addEventListener("pointermove", e => {
    if (drag?.id !== e.pointerId) return;
    if (!drag.moved && Math.hypot(e.clientX-drag.x, e.clientY-drag.y) < 6) return;
    drag.moved = true;
    move(e.clientX - drag.dx, e.clientY - drag.dy);
  });
  function finish(e) {
    if (drag?.id !== e.pointerId) return;
    suppressClick = drag.moved;
    if (drag.moved) save();
    drag = null;
  }
  pet.addEventListener("pointerup", finish);
  pet.addEventListener("lostpointercapture", finish);
  pet.addEventListener("click", e => {
    if (suppressClick && e.detail) e.stopImmediatePropagation();
    suppressClick = false;
  }, true);
  pet.addEventListener("keydown", e => {
    if (e.key === "Home") { e.preventDefault(); reset(); return; }
    const offset = {ArrowLeft:[-1,0], ArrowRight:[1,0], ArrowUp:[0,-1], ArrowDown:[0,1]}[e.key];
    if (!offset) return;
    e.preventDefault();
    const box = pet.getBoundingClientRect();
    move(box.left + 12*offset[0], box.top + 12*offset[1]); save();
  });
  new MutationObserver(place).observe(pet, {attributes:true, attributeFilter:["hidden"]});
  const observer = new ResizeObserver(place);
  for (const element of [main, capture]) observer.observe(element);
  window.addEventListener("scroll", place, {passive:true});
  window.addEventListener("resize", place);
  window.visualViewport?.addEventListener("resize", place);
  window.visualViewport?.addEventListener("scroll", place);
  window.addEventListener("storage", e => { if (e.key === key) restore(); });
  restore();
})();
