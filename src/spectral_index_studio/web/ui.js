// Small building blocks shared by every page. No framework, no build step.
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];

export function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k === "style") Object.assign(e.style, v);
    else if (k in e && !["list", "colspan", "for"].includes(k)) e[k] = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  e.append(...kids.flat(3).filter(k => k != null && k !== false));
  return e;
}

export const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("sis." + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("sis." + k, JSON.stringify(v)); } catch { /* full or blocked: work goes on */ } },
};

// ---------------------------------------------------------------- talking to the local server
export async function api(url, body, opt = {}) {
  let r;
  try {
    r = await fetch(url, body === undefined ? opt : { method: "POST", headers: { "x-sis": "1", "content-type": "application/json" }, body: JSON.stringify(body), ...opt });
  } catch (e) {
    if (e.name === "AbortError") throw e;
    throw new Error("The app has stopped. Start it again in the terminal, then reload this page.");
  }
  if (!r.ok) {
    let m = "Something went wrong.";
    try { m = (await r.json()).error || m; } catch { /* keep the default */ }
    throw new Error(m);
  }
  return (r.headers.get("content-type") || "").includes("json") && !opt.blob ? r.json() : r;
}

export function put(url, file, onprogress) {
  return new Promise((ok, no) => {
    const x = new XMLHttpRequest();
    x.open("PUT", url);
    x.setRequestHeader("x-sis", "1");
    x.upload.onprogress = e => e.lengthComputable && onprogress?.(e.loaded / e.total);
    x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch { /* not JSON */ } x.status < 300 ? ok(d) : no(new Error(d.error || "The upload failed.")); };
    x.onerror = () => no(new Error("The upload was interrupted."));
    x.send(file);
  });
}

export async function job(url, body, onprogress) {
  const { job: id } = await api(url, body);
  for (let wait = 80; ; wait = Math.min(wait * 1.3, 700)) {
    const s = await api("/api/job/" + id);
    onprogress?.(s.progress);
    if (s.error) throw new Error(s.error);
    if (s.done) return s.result;
    await new Promise(r => setTimeout(r, wait));
  }
}

export async function download(url, body) {
  const r = await api(url, body, { blob: true });
  const name = decodeURIComponent((r.headers.get("content-disposition") || "").split("filename*=UTF-8''")[1] || "download");
  const a = h("a", { href: URL.createObjectURL(await r.blob()), download: name });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  toast("Saved " + name);
}

export function saveText(name, text, type = "application/json") {
  const a = h("a", { href: URL.createObjectURL(new Blob([text], { type })), download: name });
  document.body.append(a); a.click(); a.remove();
}

// latest wins: a slow old answer can never replace a newer one
export function live(work, delay = 180) {
  let t, ctl, n = 0;
  const go = () => {
    clearTimeout(t);
    t = setTimeout(async () => {
      ctl?.abort(); ctl = new AbortController();
      const me = ++n;
      try { await work(ctl.signal, () => me === n); } catch (e) { if (e.name !== "AbortError" && me === n) toast(e.message, true); }
    }, delay);
  };
  go.cancel = () => clearTimeout(t);
  return go;
}

let tt;
export function toast(text, bad) {
  const e = $("#toast");
  e.textContent = text; e.className = "on" + (bad ? " bad" : "");
  clearTimeout(tt); tt = setTimeout(() => e.className = "", bad ? 7000 : 2600);
}
export const guard = fn => async (...a) => { try { return await fn(...a); } catch (e) { toast(e.message, true); } };
export async function busy(btn, fn) {
  const t = btn.textContent; btn.disabled = true; btn.textContent = "Working…";
  try { return await fn(p => btn.textContent = `Working… ${Math.round(p * 100)}%`); } catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = t; }
}

// ---------------------------------------------------------------- tooltips
const tip = $("#tip");
export function showTip(text, x, y) {
  tip.textContent = text; tip.hidden = false;
  const b = tip.getBoundingClientRect();
  tip.style.left = Math.max(6, Math.min(x + 13, innerWidth - b.width - 8)) + "px";
  tip.style.top = (y + 16 + b.height > innerHeight ? y - b.height - 12 : y + 16) + "px";
}
export const hideTip = () => tip.hidden = true;
document.addEventListener("pointerover", e => { const t = e.target.closest?.("[data-tip]"); t ? showTip(t.dataset.tip, e.clientX, e.clientY) : hideTip(); });
document.addEventListener("focusin", e => { const t = e.target.closest?.("[data-tip]"); if (t && t.matches(":focus-visible")) { const b = t.getBoundingClientRect(); showTip(t.dataset.tip, b.left, b.bottom - 8); } });
document.addEventListener("focusout", hideTip);
export const info = text => h("button", { class: "i", type: "button", "data-tip": text, "aria-label": text, onclick: e => { e.preventDefault(); const b = e.target.getBoundingClientRect(); showTip(text, b.left, b.bottom - 8); } }, "i");

// ---------------------------------------------------------------- fields
export const field = (label, control, help) => h("label", { class: "f" }, h("span", null, label, help && info(help)), control);
export function select(options, value, onchange, props = {}) {
  const s = h("select", { ...props, onchange: e => onchange(e.target.value) },
    options.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; return h("option", { value: v ?? "" }, t); }));
  s.value = value ?? "";
  if (s.selectedIndex < 0 && s.options.length) s.selectedIndex = 0;
  return s;
}
export const text = (value, oninput, props = {}) => h("input", { type: "text", value: value ?? "", spellcheck: false, autocomplete: "off", ...props, oninput: e => oninput(e.target.value) });
export function number(value, oninput, props = {}) {
  return h("input", { type: "text", inputMode: "decimal", value: value ?? "", autocomplete: "off", ...props, oninput: e => {
    const t = e.target.value.trim().replace(",", ".").replace("−", "-"), v = t === "" ? null : Number(t);
    e.target.classList.toggle("bad", t !== "" && !Number.isFinite(v));
    if (t === "" || Number.isFinite(v)) oninput(v);
  } });
}
export const check = (label, value, onchange, help) => h("label", { class: "chk" }, h("input", { type: "checkbox", checked: !!value, onchange: e => onchange(e.target.checked) }), label, help && info(help));
export function seg(options, value, onpick) {
  const e = h("div", { class: "seg", role: "tablist" });
  for (const [v, t] of options) e.append(h("button", { type: "button", role: "tab", class: v === value ? "on" : "", "aria-selected": v === value, onclick: ev => {
    $$("button", e).forEach(b => { b.classList.toggle("on", b === ev.currentTarget); b.setAttribute("aria-selected", b === ev.currentTarget); }); onpick(v);
  } }, t));
  return e;
}
export const btn = (label, onclick, cls = "", props = {}) => h("button", { type: "button", class: "btn " + cls, onclick, ...props }, label);

// replaceChildren that ignores null and false
export const fill = (e, ...k) => e.replaceChildren(...k.flat(3).filter(x => x != null && x !== false));

export function steps(list, now, pick) {
  return h("div", { class: "steps", role: "navigation", "aria-label": "Steps" }, list.map((s, i) => h("button", {
    type: "button", class: (i === now ? "on " : "") + (s.done ? "done" : ""), disabled: s.locked, "aria-current": i === now ? "step" : null, onclick: () => pick(i),
  }, h("i", null, s.done && i !== now ? "✓" : String(i + 1)), h("span", null, h("b", null, s.name), h("em", null, s.note || " ")))));
}

// ---------------------------------------------------------------- numbers
export function fmt(v, d = 4) {
  if (v == null || !Number.isFinite(v)) return "–";
  const a = Math.abs(v);
  if (a !== 0 && (a >= 1e6 || a < 1e-3)) return v.toExponential(Math.min(d - 1, 2)).replace("-", "−").replace("e+", "e");
  return String(+v.toPrecision(d)).replace("-", "−");
}
export function pm(v, e, unit = "") {
  if (v == null) return "–";
  if (!(e > 0)) return fmt(v) + unit;
  const big = Math.max(Math.abs(v), e);
  if (big >= 1e6 || big < 1e-4) return `${v.toExponential(2)} ± ${e.toExponential(1)}`.replaceAll("e+", "e").replaceAll("-", "−") + unit;
  const d = Math.min(Math.max(0, 1 - Math.floor(Math.log10(e))), 8);
  return `${v.toFixed(d)} ± ${e.toFixed(d)}`.replace("-", "−") + unit;
}
export const count = n => (n ?? 0).toLocaleString("en-US");
export const nice = mhz => mhz >= 1000 ? `${+(mhz / 1000).toPrecision(6)} GHz` : `${+mhz.toPrecision(6)} MHz`;

// ---------------------------------------------------------------- a Python picture with live hot-spots
export function figure(empty = "") {
  const pic = h("div", { class: "pic", hidden: true }), msg = h("div", { class: "msg" }, empty), el = h("div", { class: "view" }, pic, msg);
  let img;
  return {
    el,
    busy(on) { el.classList.toggle("busy", on); },
    say(...t) { pic.hidden = true; msg.hidden = false; msg.replaceChildren(...t); },
    async show(src, marks = []) {
      const n = h("img", { src, alt: "Figure drawn by matplotlib", draggable: true });
      await n.decode().catch(() => { });
      img = n; pic.replaceChildren(img, ...marks); pic.hidden = false; msg.hidden = true;
    },
    pixels: (w = el.clientWidth) => Math.round(Math.min(Math.max(w, 420) * Math.min(devicePixelRatio || 1, 2) * 1.05, 2400)),
  };
}
export const hit = (x, y, tipText, onclick) => h("button", { class: "hit", type: "button", tabindex: -1, "data-tip": tipText, "aria-label": tipText, style: { left: x * 100 + "%", top: y * 100 + "%" }, onclick });
export const hitBar = (b, box, tipText, onclick) => h("button", { class: "bar", type: "button", tabindex: -1, "data-tip": tipText, "aria-label": tipText, style: { left: b[0] * 100 + "%", width: (b[1] - b[0]) * 100 + "%", top: box[0] * 100 + "%", height: (box[1] - box[0]) * 100 + "%" }, onclick });

// ---------------------------------------------------------------- style panel: every word, font and colour
export const PALETTES = {
  "Studio": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
  "Okabe-Ito": ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#000000"],
  "Muted": ["#332288", "#CC6677", "#117733", "#DDCC77", "#88CCEE", "#882255", "#44AA99", "#999933"],
  "Black and grey": ["#111111", "#666666", "#999999", "#444444", "#808080", "#2b2b2b", "#b0b0b0", "#5a5a5a"],
};
export const LOOKS = {
  "Journal": { font: "STIXGeneral", background: "#ffffff", ink: "#191919", muted: "#666666", grid_color: "#e6e8ec", grid: true, line_color: "#191919", color: "#257de0", band_color: "#257de0", palette: PALETTES.Studio, box: true, ticks_in: true, size_title: 14, size_label: 13, size_tick: 11, size_text: 10.5 },
  "Modern": { font: "Helvetica", background: "#ffffff", ink: "#111827", muted: "#5b6472", grid_color: "#edf0f4", grid: true, line_color: "#111827", color: "#1f6fd1", band_color: "#1f6fd1", palette: PALETTES.Studio, box: false, ticks_in: false, size_title: 15, size_label: 12, size_tick: 10.5, size_text: 10.5 },
  "Black and white": { font: "STIXGeneral", background: "#ffffff", ink: "#000000", muted: "#444444", grid: false, line_color: "#000000", color: "#111111", band_color: "#777777", palette: PALETTES["Black and grey"], box: true, ticks_in: true, size_title: 14, size_label: 13, size_tick: 11, size_text: 10.5 },
  "Dark slide": { font: "Helvetica", background: "#101827", ink: "#f3f6fb", muted: "#a9b6ca", grid_color: "#243046", grid: true, line_color: "#f3f6fb", color: "#5aa9ff", band_color: "#5aa9ff", palette: ["#5aa9ff", "#ff9a5c", "#2fd3b3", "#ffc94d", "#f79ac0", "#5fd06b", "#a99bff", "#ff7b7b"], box: true, ticks_in: true, size_title: 18, size_label: 15, size_tick: 13, size_text: 12.5 },
};
export const SIZES = { "": "Choose a size", "3.5x3.1": "Journal, one column (3.5 in)", "7.1x4.8": "Journal, two columns (7.1 in)", "6x5": "Standard (6 × 5 in)", "10x5.6": "Slide (10 × 5.6 in)", "12x9": "Poster (12 × 9 in)" };

export function stylePanel(APP, style, changed, kind) {
  const D = APP.info.style, val = k => style[k] ?? D[k];
  const set = (k, v) => { if (v == null || v === "" && !["header", "footer", "title", "subtitle", "xlabel", "ylabel"].includes(k)) delete style[k]; else style[k] = v; changed(); };
  const body = h("div", { class: "grid" });
  const T = (k, l, ph, help) => field(l, text(style[k], v => set(k, v), { placeholder: ph || "" }), help);
  const N = (k, l, help) => field(l, number(style[k] ?? D[k], v => set(k, v)), help);
  const C = (k, l) => field(l, h("input", { type: "color", value: val(k), oninput: e => set(k, e.target.value) }));
  const B = (k, l, help) => check(l, k === "residuals" ? style[k] !== false : val(k), v => set(k, v), help);
  const tabs = {
    words: () => [
      T("header", "Header", "small line on top"), T("title", "Title", "automatic", "Leave empty for the automatic text. Type - to hide it.\nMaths works between dollar signs: $\\alpha$, $S_\\nu$."),
      T("subtitle", "Subtitle"), T("xlabel", "X axis title", "automatic"), T("ylabel", "Y axis title", "automatic"), T("footer", "Footer", "source, date, credit"),
      field("Title position", select([["left", "Left"], ["center", "Centre"]], val("title_align"), v => set("title_align", v)))],
    fonts: () => [
      field("Font", select(APP.info.fonts.map(f => [f, { STIXGeneral: "STIX (journal)", cmr10: "Computer Modern (LaTeX)" }[f] || f]), val("font"), v => set("font", v)), "Every font on this computer. For papers, STIX and Computer Modern match LaTeX."),
      h("div", { class: "grid g2" }, N("size_title", "Title size"), N("size_subtitle", "Subtitle size"), N("size_label", "Axis title size"), N("size_tick", "Number size"), N("size_text", "Text size")), B("bold_title", "Bold title")],
    colours: () => [
      h("div", { class: "pals" }, Object.entries(PALETTES).map(([n, p]) => h("button", { type: "button", onclick: () => { style.palette = p; style.color = p[0]; style.band_color = p[0]; draw(); changed(); } }, h("span", null, n), p.map(c => h("i", { style: { background: c } }))))),
      h("div", { class: "grid g2" }, C("color", kind === "sed" ? "Points" : "Bars and points"), C("line_color", "Fit line"), C("band_color", "Error band"), C("background", "Background"), C("ink", "Text and axes"), C("muted", "Small text"), C("grid_color", "Grid")),
      kind === "sed" && B("color_by_label", "One colour per survey")],
    axes: () => [
      field("Size", select(Object.entries(SIZES), "", v => { if (!v) return; const [w, x] = v.split("x"); style.width = +w; style.height = +x; draw(); changed(); })),
      h("div", { class: "grid g2" }, N("width", "Width (in)"), N("height", "Height (in)"), N("xmin", "X from"), N("xmax", "X to"), N("ymin", "Y from"), N("ymax", "Y to")),
      B("grid", "Grid"), B("minor_ticks", "Minor ticks"), B("ticks_in", "Ticks inside"), B("box", "Full frame")],
    marks: () => [
      kind === "sed" && B("residuals", "Residual panel"),
      h("div", { class: "grid g2" },
        kind === "sed" && field("Marker", select(APP.info.markers.map(m => [m, MARK[m] || m]), val("marker"), v => set("marker", v))), kind === "sed" && N("marker_size", "Marker size"),
        N("line_width", "Line width"), field("Line style", select([["-", "Solid"], ["--", "Dashed"], [":", "Dotted"], ["-.", "Dash-dot"]], val("line_style"), v => set("line_style", v))),
        kind === "sed" && field("Error band", select([["0", "Off"], ["1", "1σ"], ["2", "2σ"], ["3", "3σ"]], String(val("band")), v => set("band", +v))), kind === "sed" && N("band_alpha", "Band opacity")),
      field("Legend", select([["best", "Automatic"], ["none", "Hidden"], "upper right", "upper left", "lower right", "lower left"], val("legend"), v => set("legend", v))),
      field(kind === "sed" ? "Fit results on the figure" : "Numbers on the figure", select([["best", "Automatic"], ["none", "Hidden"], "upper right", "upper left", "lower right", "lower left"], val("note"), v => set("note", v)))],
  };
  let tab = "words";
  const draw = () => body.replaceChildren(...tabs[tab]().filter(Boolean));
  draw();
  return h("section", { class: "card", id: "style-card" },
    h("header", null, h("h2", null, "Style"), h("span", { class: "sp" }), select([["", "Ready-made looks"], ...Object.keys(LOOKS)], "", v => { if (LOOKS[v]) { Object.assign(style, structuredClone(LOOKS[v])); draw(); changed(); } }, { style: { width: "158px" }, "aria-label": "Ready-made looks" })),
    seg([["words", "Words"], ["fonts", "Fonts"], ["colours", "Colours"], ["axes", "Axes"], ["marks", "Marks"]], tab, v => { tab = v; draw(); }), h("div", { style: { height: "10px" } }), body,
    h("div", { class: "row", style: { marginTop: "12px" } }, btn("Reset style", () => { for (const k of Object.keys(style)) delete style[k]; Object.assign(style, structuredClone(APP.settings.style)); draw(); changed(); }, "s")));
}
export const MARK = { o: "● circle", s: "■ square", "^": "▲ triangle", D: "◆ diamond", v: "▼ down", P: "✚ plus", X: "✖ cross", p: "⬟ pentagon", h: "⬢ hexagon", "<": "◀ left", ">": "▶ right", "*": "★ star", d: "♦ thin diamond", 8: "⯃ octagon" };

export function downloadPanel(APP, title, url, body, extra = []) {
  const s = APP.settings;
  const go = f => guard(() => download(url, { ...body(), format: f, dpi: s.dpi }))();
  let f = s.image;
  return h("section", { class: "card", id: "download-card" }, h("header", null, h("h2", null, title)),
    h("div", { class: "grid g2" }, field("Image type", select([["png", "PNG"], ["pdf", "PDF (vector)"], ["svg", "SVG (vector)"], ["eps", "EPS (vector)"], ["tiff", "TIFF"], ["jpg", "JPG"]], f, v => f = v)),
      field("Resolution", select([["150", "150 dpi, screen"], ["300", "300 dpi, print"], ["600", "600 dpi, journal"], ["1200", "1200 dpi"]], String(s.dpi), v => { s.dpi = +v; }), "Vector files stay sharp at any size.")),
    h("div", { class: "grid", style: { marginTop: "10px" } }, btn("Download image", e => busy(e.currentTarget, () => download(url, { ...body(), format: f, dpi: s.dpi })), "p"),
      h("div", { class: "grid g2" }, btn("Python script", () => go("py"), "", { "data-tip": "The exact script that drew this figure, with your data and style written in." }), btn("Everything (ZIP)", () => go("zip"), "", { "data-tip": "PNG, PDF, SVG, the script and the data." }), extra.map(([l, x]) => btn(l, () => go(x))))));
}
