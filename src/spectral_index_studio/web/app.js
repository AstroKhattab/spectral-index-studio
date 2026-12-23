// Start-up, navigation, and the simple pages: dashboard, formulas, settings.
import { $, h, api, store, toast, guard, field, select, number, btn, count, figure, hitBar, hit, fmt, info, PALETTES } from "./ui.js";
import { singlePage, newSingle } from "./single.js";
import { cataloguePage, loadCatalogue, newView, CLASS } from "./catalogue.js";
import { statsPage } from "./stats.js";

const APP = window.SIS = { info: null, settings: null, single: null, cat: null, view: newView(), stats: null };
const ICON = {
  dashboard: "M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z", single: "M4 4v16h16M7 8l10 8M8 8.500h.01M12 12h.01M16 15.500h.01", catalogue: "M4 5h16v14H4zM4 10h16M4 14.500h16M10 5v14",
  stats: "M4 20h16M6 20v-6h3v6M11 20V8h3v12M16 20v-9h3v9", formulas: "M17 5H7l5.500 7L7 19h10", settings: "M4 7h9M17 7h3M4 17h3M11 17h9M15 4.500v5M9 14.500v5",
};
const PAGES = { dashboard: ["Dashboard", dashboard], single: ["Single source", singlePage], catalogue: ["Catalogue", cataloguePage], stats: ["Statistics", statsPage], formulas: ["Formulas", formulas], settings: ["Settings", settings] };
const DEFAULTS = { style: {}, freq: "GHz", flux: "mJy", image: "png", dpi: 300, default_err: 10, class_limits: [-1.3, -.5, 0] };
let shown = null;

APP.go = (name, force) => { if (location.hash === "#/" + name && force) route(); else if (location.hash === "#/" + name) route(); else location.hash = "#/" + name; };
function route() {
  const name = location.hash.slice(2) in PAGES ? location.hash.slice(2) : "dashboard";
  $("#nav").querySelectorAll("a").forEach(a => { const on = a.dataset.p === name; a.classList.toggle("on", on); on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
  document.title = PAGES[name][0] + " · Spectral Index Studio";
  $(".pop")?.remove();
  shown = PAGES[name][1](APP);
  $("#main").replaceChildren(shown); $("#main").scrollTop = 0;
}

// ---------------------------------------------------------------- dashboard
function dashboard() {
  const c = APP.cat, box = h("div", { style: { display: "contents" } });
  const start = (img, t, d, b, f) => h("button", { type: "button", class: "card", onclick: f }, h("img", { src: "/static/img/" + img, alt: "" }), h("h2", null, t), h("p", { class: "muted" }, d), h("span", { class: "btn p", style: { alignSelf: "flex-start", marginTop: "auto" } }, b));
  const cards = h("div", { class: "start" }, start("single.png", "One source", "Type, paste or drop a few fluxes. The figure appears as you type.", "Start", () => APP.go("single")), start("catalogue.png", "A whole catalogue", "Fit every source, even with missing readings. Get the values as new columns.", c ? "Open" : "Upload", () => APP.go("catalogue")),
    start("statistics.png", "Try it with simulated data", "5,000 simulated sources in nine surveys, with realistic gaps.", "Show me", guard(async () => { toast("Building the simulation…"); await loadCatalogue(APP, await api("/api/catalogue/demo", { n: 5000 })); const { job } = await import("./ui.js"); const u = "/api/catalogue/" + APP.cat.id; const m = await api(u + "/map", { mapping: APP.cat.mapping }); await job(u + "/fit", { fit: { model: "auto" } }); await loadCatalogue(APP, APP.cat); APP.fit.model = "auto"; APP.cat.counts = (await api(u + "/page", { limit: 1 })).counts; void m; APP.go("dashboard", true); })));
  if (!c?.fitted) { box.append(h("div", { class: "head" }, h("h1", null, "Spectral index fitting, for one source or for millions")), cards); return box; }
  const u = p => `/api/catalogue/${c.id}${p}`, kpi = h("div", { class: "kpis" });
  const list = f => { APP.view = newView(); APP.view.filter = f; APP.catStep = 3; APP.go("catalogue"); };
  api(u("/page"), { limit: 1 }).then(r => kpi.replaceChildren(...Object.entries(CLASS).map(([k, [n, col]]) => h("button", { type: "button", class: "kpi", onclick: () => list(k === "all" ? {} : { class: k }) }, h("span", null, col && h("i", { style: { background: col } }), n), h("b", { class: "num" }, count(r.counts[k])))))).catch(e => toast(e.message, true));
  const alpha = c.names.alpha || "alpha";
  const chart = (span, title, kind, plot, style, stat) => {
    const f = figure("Drawing…"), e = h("section", { class: "card", style: { gridColumn: "span " + span } }, h("header", null, h("h2", null, title), h("span", { class: "sp" }), btn("Open", () => { APP.stats = null; APP.go("stats"); setTimeout(() => { if (APP.stats && stat) { Object.assign(APP.stats, stat); APP.go("stats", true); } }); }, "s")), f.el);
    requestAnimationFrame(() => api(u("/plot"), { kind, plot, style: { ...APP.settings.style, ...style, title: "-" }, pixels: f.pixels() }).then(r => f.show(r.image, r.bars ? r.bars.filter(b => b[4]).map(b => hitBar(b, r.box, `α ${fmt(b[2], 3)} to ${fmt(b[3], 3)}\n${count(b[4])} sources\nClick to see them`, () => list({ ranges: [[alpha, b[2], b[3]]] }))) : r.points.map(([x, y, i, n]) => hit(x, y, n, () => { APP.view = newView(); APP.view.open = i; APP.catStep = 3; APP.go("catalogue"); })))).catch(e => f.say(e.message)));
    return e;
  };
  box.append(h("div", { class: "head" }, h("h1", null, c.name), h("span", { class: "muted" }, `${count(c.rows)} rows`), h("span", { class: "sp" }), btn("New catalogue", () => { APP.catStep = 0; APP.go("catalogue"); }), btn("See every fit", () => list({}), "p")), kpi,
    h("div", { class: "dash" }, chart(8, "Spectral index", "histogram", { bins: 48, gauss: "robust" }, { width: 9, height: 4.1 }, { kind: "histogram" }), chart(4, "Classes", "classes", {}, { width: 5.2, height: 4.9, size_label: 12 }, { kind: "classes" }),
      chart(6, "Who has which reading", "coverage", {}, { width: 7.6, height: 3.9 }, { kind: "coverage" }), c.mapping.ra && c.mapping.dec ? chart(6, "On the sky", "skymap", {}, { width: 7.6, height: 3.9 }, { kind: "skymap" }) : chart(6, "Against signal-to-noise", "scatter", { x: "median_snr", logx: true }, { width: 7.6, height: 3.9 }, { kind: "scatter" })), h("h2", null, "Start something else"), cards);
  return box;
}

// ---------------------------------------------------------------- formulas
function formulas() {
  const I = APP.info, li = (a, ...b) => h("div", { class: "fcard", style: { gridTemplateColumns: "230px minmax(0,1fr)", padding: "8px 0" } }, h("b", null, a), h("span", null, ...b));
  return h("div", { style: { display: "contents" } }, h("div", { class: "head" }, h("h1", null, "Formulas"), h("span", { class: "sp" }), h("a", { class: "btn", href: I.repo + "/blob/main/docs/FORMULAS.md", target: "_blank", rel: "noopener" }, "Full derivations and tests")),
    h("p", null, "The sign convention is ", h("b", null, "S ∝ ν", h("sup", null, "α")), " everywhere. Steep synchrotron has α near −0.7."),
    h("div", { class: "grid" }, I.models.map(m => h("section", { class: "card fcard" }, h("div", null, h("h2", null, m.name), h("span", { class: "small muted" }, `Needs ${m.needs} frequencies`)), h("img", { src: `/api/formula/${m.key}.svg`, alt: m.formula }), h("div", { class: "small" }, m.use, h("div", { class: "muted" }, m.reference))))),
    h("section", { class: "card" }, h("header", null, h("h2", null, "How the numbers are made")),
      li("Fit in flux", "Minimises Σ (S − f)² / σ². Levenberg-Marquardt, started from a grid search over the whole turnover range."), li("Fit in log-log", "Minimises Σ (ln S − ln f)² / (σ/S)². Power law and curved power law have an exact solution, with no iterations."),
      li("Two frequencies", "α = ln(S₁/S₂) / ln(ν₁/ν₂) and σα = √[(σ₁/S₁)² + (σ₂/S₂)²] / |ln(ν₁/ν₂)|."), li("Errors", "The covariance matrix (JᵀWJ)⁻¹ at the best fit. The band on the figure uses the full matrix, with its correlations."),
      li("Errors on both axes", "York et al. (2004), when you give a frequency error."), li("Model choice", "BIC = χ² + k ln n. The lowest value wins."), li("Peak of a curved spectrum", "ν peak = ν₀ exp(−α / 2q), for q below zero."), li("Missing readings", "They are left out of that source's fit. Nothing is filled in or interpolated."), li("Upper limits", "Drawn as arrows, not fitted.")),
    h("section", { class: "card" }, h("header", null, h("h2", null, "Please cite")), h("pre", null, I.citation), h("div", { style: { marginTop: "10px" } }, btn("Copy", () => navigator.clipboard.writeText(I.citation).then(() => toast("Copied.")), "s"))));
}

// ---------------------------------------------------------------- settings
function settings() {
  const s = structuredClone(APP.settings), I = APP.info;
  const save = () => { s.class_limits = s.class_limits.map(Number).sort((a, b) => a - b); APP.settings = s; store.set("settings", s); if (APP.fit) APP.fit.class_limits = s.class_limits; toast("Settings saved."); };
  const box = h("div", { style: { display: "contents" } }, h("div", { class: "head" }, h("h1", null, "Settings"), h("span", { class: "sp" }), btn("Save", save, "p")),
    h("section", { class: "card" }, h("header", null, h("h2", null, "Figures")), h("div", { class: "grid g4" },
      field("Font", select(I.fonts.map(f => [f, { STIXGeneral: "STIX (journal)", cmr10: "Computer Modern (LaTeX)" }[f] || f]), s.style.font || I.style.font, v => s.style.font = v)), field("Colours", select(["", ...Object.keys(PALETTES)].map(k => [k, k || "Keep as they are"]), "", v => { if (v) { s.style.palette = PALETTES[v]; s.style.color = s.style.band_color = PALETTES[v][0]; } })),
      field("Image type", select(I.images.map(x => [x, x.toUpperCase()]), s.image, v => s.image = v)), field("Resolution (dpi)", number(s.dpi, v => s.dpi = v || 300)), field("Footer on every figure", h("input", { type: "text", value: s.style.footer || "", oninput: e => s.style.footer = e.target.value })))),
    h("section", { class: "card" }, h("header", null, h("h2", null, "Data")), h("div", { class: "grid g4" }, field("Frequency unit", select(["GHz", "MHz", "kHz", "Hz"], s.freq, v => s.freq = v)), field("Flux unit", select([["mJy", "mJy"], ["uJy", "µJy"], ["Jy", "Jy"]], s.flux, v => s.flux = v)), field("If an error is empty (%)", number(s.default_err, v => s.default_err = v ?? 10)))),
    h("section", { class: "card" }, h("header", null, h("h2", null, "Spectral classes"), info("Used at the next fit.")), h("div", { class: "grid g4" }, ["Ultra-steep is below", "Steep is below", "Flat is below"].map((l, i) => field(l, number(s.class_limits[i], v => { if (v != null) s.class_limits[i] = v; }))))),
    h("section", { class: "card" }, h("header", null, h("h2", null, "About")), h("p", null, `Spectral Index Studio ${I.version}, by ${I.author}. ORCID `, h("a", { href: I.orcid_url, target: "_blank", rel: "noopener" }, I.orcid), "."), h("p", { class: "muted", style: { marginTop: "6px" } }, "It runs on this computer. Your data never leaves it."), h("div", { class: "row", style: { marginTop: "14px" } }, h("span", { class: "small muted" }, "Powered by"), h("img", { src: "/static/ozmosoft.png", alt: "Ozmosoft", style: { height: "20px" } }))));
  box.save = save;
  return box;
}

// ---------------------------------------------------------------- start
addEventListener("hashchange", route);
addEventListener("keydown", e => {
  if (!(e.metaKey || e.ctrlKey)) return;
  if (e.key === "s" && shown?.save) { e.preventDefault(); shown.save(); }
  if (e.key === "Enter" && shown?.next) { e.preventDefault(); shown.next(); }
});
addEventListener("dragover", e => e.preventDefault());
addEventListener("drop", e => e.preventDefault());

try {
  APP.info = await api("/api/info");
  APP.settings = { ...DEFAULTS, ...store.get("settings", {}) };
  APP.single = { ...newSingle(APP), ...store.get("single", {}) };
  const last = APP.info.catalogues.at(-1);
  if (last) try { await loadCatalogue(APP, last); if (APP.cat.fitted) APP.cat.counts = (await api(`/api/catalogue/${last.id}/page`, { limit: 1 })).counts; } catch { APP.cat = null; }
  const svg = p => { const t = document.createElement("template"); t.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${p}"/></svg>`; return t.content.firstChild; };
  $("#nav").append(...Object.entries(PAGES).map(([k, [n]]) => h("a", { href: "#/" + k, "data-p": k }, svg(ICON[k]), n)));
  $("#orcid").href = APP.info.orcid_url; $("#orcid").textContent = "ORCID " + APP.info.orcid;
  route();
} catch (e) { $("#main").replaceChildren(h("section", { class: "card" }, h("h1", null, "The app did not start"), h("p", null, e.message))); }
