(() => {
  const photo = document.getElementById("photoBackdrop");
  const file = document.getElementById("photoFile");
  const choose = document.getElementById("choosePhoto");
  const reset = document.getElementById("resetPhoto");
  const status = document.getElementById("photoStatus");
  const surfaces = document.querySelectorAll(".frosted");
  const stops = ["--glass-left", "--glass-middle", "--glass-right"];
  const sample = document.createElement("canvas");
  sample.width = 24;
  sample.height = 6;
  const pixels = sample.getContext("2d", {willReadFrequently:true});
  let url;

  function tintSurfaces() {
    if (!url || !photo.complete || !photo.naturalWidth || !pixels) return;
    const backdrop = photo.getBoundingClientRect();
    if (!backdrop.width || !backdrop.height) return;
    const scale = Math.max(backdrop.width / photo.naturalWidth, backdrop.height / photo.naturalHeight);
    const cropX = (photo.naturalWidth - backdrop.width / scale) / 2;
    const cropY = (photo.naturalHeight - backdrop.height / scale) / 2;
    for (const surface of surfaces) {
      const rect = surface.getBoundingClientRect();
      const left = Math.max(rect.left, backdrop.left), top = Math.max(rect.top, backdrop.top);
      const width = Math.min(rect.right, backdrop.right) - left;
      const height = Math.min(rect.bottom, backdrop.bottom) - top;
      if (width <= 0 || height <= 0) continue;
      pixels.drawImage(photo, cropX + (left - backdrop.left) / scale, cropY + (top - backdrop.top) / scale,
                       width / scale, height / scale, 0, 0, sample.width, sample.height);
      tintSurface(surface);
    }
  }

  function tintSurface(surface) {
    const data = pixels.getImageData(0, 0, sample.width, sample.height).data;
    const vertical = surface.id === "sidebar";
    const sums = stops.map(() => [0, 0, 0]);
    for (let y = 0; y < sample.height; y++) {
      for (let x = 0; x < sample.width; x++) {
        const band = Math.floor(3 * (vertical ? y / sample.height : x / sample.width));
        const offset = 4 * (y * sample.width + x);
        for (let c = 0; c < 3; c++) sums[band][c] += data[offset + c];
      }
    }
    const count = sample.width * sample.height / 3;
    const bands = sums.map(rgb => rgb.map(sum => Math.round(sum / count)));
    const luminance = rgb => {
      const linear = rgb.map(value => value <= 10 ? value / 3294.6 : ((value / 255 + .055) / 1.055) ** 2.4);
      return .2126 * linear[0] + .7152 * linear[1] + .0722 * linear[2];
    };
    const light = bands.map(luminance);
    const brightness = surface.id === "capture" ? .65 * light[0] + .35 * light[1]
                       : (light[0] + 2 * light[1] + light[2]) / 4;
    const dark = brightness < .18;
    surface.classList.toggle("dark-glass", dark);
    bands.forEach((rgb, index) => {
      const tint = rgb.map(channel => Math.round(.84 * channel + .16 * (dark ? 0 : 255)));
      surface.style.setProperty(stops[index], tint.join(" "));
    });
  }
  photo.addEventListener("load", tintSurfaces);
  const resize = new ResizeObserver(tintSurfaces);
  resize.observe(photo.parentElement);
  for (const surface of surfaces) resize.observe(surface);
  let frame = 0;
  window.addEventListener("scroll", () => {
    if (!url || frame) return;
    frame = requestAnimationFrame(() => { frame = 0; tintSurfaces(); });
  }, {passive:true});
  function display(blob) {
    if (url) URL.revokeObjectURL(url);
    url = blob ? URL.createObjectURL(blob) : null;
    photo.hidden = reset.hidden = !url;
    if (url) photo.src = url;
    else {
      photo.removeAttribute("src");
      for (const surface of surfaces) {
        surface.classList.remove("dark-glass");
        for (const name of stops) surface.style.removeProperty(name);
      }
    }
  }
  async function perform(action) {
    if (choose.disabled) return;
    choose.disabled = reset.disabled = true;
    status.textContent = "";
    try { await action(); }
    catch (error) { status.textContent = error.message || "背景设置失败，请重试"; }
    finally { choose.disabled = reset.disabled = false; file.value = ""; }
  }
  async function prepare(imageFile) {
    if (!["image/jpeg","image/png","image/webp"].includes(imageFile.type))
      throw Error("请选择 JPG、PNG 或 WebP 图片");
    if (imageFile.size > 32 * 1024 * 1024) throw Error("请选择小于 32 MB 的图片");
    const source = URL.createObjectURL(imageFile);
    try {
      const image = new Image();
      image.src = source;
      await image.decode().catch(()=>{throw Error("无法读取这张图片，请换一张")});
      const scale = Math.min(1, 2560 / Math.max(image.naturalWidth,image.naturalHeight));
      const c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(image.naturalWidth * scale));
      c.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const ctx = c.getContext("2d");
      ctx.fillStyle = "#f6f5f1"; ctx.fillRect(0,0,c.width,c.height);
      ctx.drawImage(image,0,0,c.width,c.height);
      return await new Promise((resolve,reject)=>c.toBlob(b=>b?resolve(b):reject(Error("图片转换失败")),"image/jpeg",.86));
    } finally { URL.revokeObjectURL(source); }
  }
  choose.onclick = () => file.click();
  file.onchange = () => { if (file.files[0]) perform(async () => {
    const blob = await prepare(file.files[0]);
    const r = await fetch("/api/wallpaper",{method:"PUT",headers:{"Content-Type":"image/jpeg"},body:blob});
    if (!r.ok) throw Error("背景保存失败，请重试");
    display(blob);
  }); };
  reset.onclick = () => perform(async () => {
    if (!(await fetch("/api/wallpaper",{method:"DELETE"})).ok) throw Error("恢复失败，请重试");
    display(null);
  });
  perform(async () => {
    const r=await fetch("/api/wallpaper",{cache:"no-store"});
    if (!r.ok) throw Error("背景读取失败");
    display(r.status===204?null:await r.blob());
  });
})();
