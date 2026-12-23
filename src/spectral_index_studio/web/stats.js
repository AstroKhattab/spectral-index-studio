// Population plots: every one is a matplotlib figure with live hot-spots.
import { h, api, live, field, select, number, check, seg, btn, steps, fmt, pm, count, figure, hit, hitBar, stylePanel, downloadPanel, info, $ } from "./ui.js";
import { CLASS } from "./catalogue.js";

const KINDS = { histogram: ["Histogram", "How the values are distributed"], scatter: ["Scatter", "Any column against any other"], colour: ["Colour-colour", "Low against high frequency index"], skymap: ["Sky map", "Where the sources are"], classes: ["Classes", "Ultra-steep to inverted"], coverage: ["Readings", "Who has which frequency"] };
export const newStats = APP => ({ kind: "histogram", style: structuredClone(APP.settings.style), filter: {}, hist: { column: null, bins: 40, rule: "n", width: .05, gauss: "robust", scale: "count", by_class: true, median: true }, scatter: { x: "median_snr", y: null, logx: true, mode: "auto", trend: true, marginals: true }, colour: { a: 0, b: 1, c: null, d: null, marginals: true, trend: false, one_to_one: true, mode: "auto" }, sky: { frame: "equatorial", projection: "mollweide", cells: 60 } });

export function statsPage(APP) {
  const box = h("div", { style: { display: "contents" } }), c = APP.cat;
  if (!c?.fitted) {
    box.append(h("h1", null, "Statistics"), h("section", { class: "card", style: { textAlign: "center", padding: "60px" } }, h("h2", null, c ? "Fit the catalogue first." : "Open a catalogue first."), h("p", { class: "muted", style: { margin: "8px 0 18px" } }, "The plots use the fitted spectral indices."), btn(c ? "Go to the fit" : "Open a catalogue", () => APP.go("catalogue"), "p big")));
    return box;
  }
  const S = APP.stats ||= newStats(APP), nm = k => c.names[k] || k, url = p => `/api/catalogue/${c.id}${p}`;
  S.hist.column ||= nm("alpha"); S.scatter.y ||= nm("alpha");
  const fig = figure(), stat = h("div"), stepBox = h("div"), kinds = h("div"), opts = h("div"), filt = h("div");
  let cols = null, step = 0;

  const request = () => {
    const base = { style: S.style, filter: S.filter };
    if (S.kind === "histogram") { const H = S.hist; return { ...base, kind: "histogram", plot: { ...H, bins: H.rule === "n" ? H.bins : H.rule === "w" ? "w" + H.width : H.rule } }; }
    if (S.kind === "scatter") return { ...base, kind: "scatter", plot: S.scatter };
    if (S.kind === "colour") { const q = S.colour; return { ...base, kind: "scatter", plot: { ...q, x: `index:${q.a},${q.b}`, y: `index:${q.c},${q.d}`, title: "Radio colour-colour plot" } }; }
    if (S.kind === "skymap") return { ...base, kind: "skymap", plot: S.sky };
    return { ...base, kind: S.kind, plot: {} };
  };
  const toList = ranges => { APP.view.filter = { ...S.filter, ranges: [...(S.filter.ranges || []), ...ranges] }; APP.view.offset = 0; APP.catStep = 3; APP.go("catalogue"); };
  const draw = live(async (signal, current) => {
    paintSteps(); fig.busy(true);
    try {
      const r = await api(url("/plot"), { ...request(), pixels: fig.pixels() }, { signal });
      if (!current()) return;
      const col = S.hist.column;
      await fig.show(r.image, r.bars ? r.bars.map(b => hitBar(b, r.box, `${fmt(b[2])} to ${fmt(b[3])}\n${count(b[4])} sources\nClick to see them`, () => toList([[col, b[2], b[3]]])))
        : r.points.map(([x, y, i, name]) => hit(x, y, name + "\nClick to open", () => { APP.view.open = i; APP.catStep = 3; APP.go("catalogue"); })));
      const s = r.stats;
      stat.replaceChildren(s ? h("div", { class: "res", style: { marginTop: "12px" } }, [["Sources in range", count(s.n)], ["Median", fmt(s.median)], ["Mean", pm(s.mean, s.sem)], ["Standard deviation", fmt(s.sd)], ["16% to 84%", `${fmt(s.q16, 3)} to ${fmt(s.q84, 3)}`], ["Robust σ (MAD)", fmt(s.robust_sd)], ["Bins", count(r.nbins)], ["Outside the range", count(s.outside)]].map(([a, b]) => h("div", null, h("span", null, a), h("b", null, b)))) : h("p", { class: "muted small", style: { marginTop: "8px" } }, `${count(r.n)} sources pass the filter.`));
    } catch (e) { if (e.name !== "AbortError" && current()) { fig.say(e.message); stat.replaceChildren(); } } finally { if (current()) fig.busy(false); }
  }, 140);

  const ids = ["#kind-card", "#data-card", "#style-card", "#download-card"];
  const go = i => { step = i; paintSteps(); const e = $(ids[i], box); e.scrollIntoView({ block: "nearest", behavior: "smooth" }); e.classList.remove("flash"); void e.offsetWidth; e.classList.add("flash"); };
  const paintSteps = () => stepBox.replaceChildren(steps([{ name: "Plot", note: KINDS[S.kind][0], done: true }, { name: "Data", note: Object.values(S.filter).some(Boolean) ? "filtered" : "all sources", done: true }, { name: "Style", note: "words, fonts, colours" }, { name: "Download", note: "image, script, data" }], step, go));

  const colOptions = () => [["Fitted values", cols.new], ["Your columns", cols.file]].flatMap(([, l]) => l.map(x => [x, x])).concat([["median_snr", "median signal-to-noise"]], cols.bands.map((b, i) => ["flux:" + i, "flux at " + b]));
  function paintKinds() {
    kinds.replaceChildren(h("section", { class: "card", id: "kind-card" }, h("header", null, h("h2", null, "Plot")), h("div", { class: "grid g2" }, Object.entries(KINDS).map(([k, [n, d]]) => h("button", { type: "button", class: "opt " + (S.kind === k ? "on" : ""), "aria-pressed": S.kind === k, disabled: (k === "skymap" && !cols.sky) || (k === "colour" && cols.bands.length < 3), "data-tip": k === "skymap" && !cols.sky ? "Needs RA and Dec columns" : k === "colour" && cols.bands.length < 3 ? "Needs three shared frequencies" : null, onclick: () => { S.kind = k; paintKinds(); paintOpts(); draw(); } }, h("b", null, n), h("span", null, d)))), h("div", { style: { height: "10px" } }), opts));
  }
  function paintOpts() {
    const set = (o, k) => v => { o[k] = v === "" ? null : v; draw(); }, C = colOptions();
    let e = [];
    if (S.kind === "histogram") {
      const H = S.hist, val = h("b", { class: "num small" }, H.bins), slider = h("input", { type: "range", min: 5, max: 300, value: H.bins, "aria-label": "Number of bins", oninput: ev => { H.bins = +ev.target.value; val.textContent = H.bins; draw(); } });
      e = [field("Column", select(C, H.column, v => { H.column = v; H.min = H.max = null; paintOpts(); draw(); })),
        field("Bins", select([["n", "Number of bins"], ["w", "Bin width"], ["fd", "Freedman-Diaconis rule"], ["scott", "Scott's rule"], ["sturges", "Sturges' rule"], ["sqrt", "Square root rule"], ["auto", "NumPy automatic"]], H.rule, v => { H.rule = v; paintOpts(); draw(); })),
        H.rule === "n" && h("div", null, h("div", { class: "row" }, h("span", { class: "small" }, "Number of bins"), h("span", { class: "sp" }), val), slider), H.rule === "w" && field("Bin width", number(H.width, v => { if (v > 0) { H.width = v; draw(); } })),
        h("div", { class: "grid g2" }, field("From", number(H.min, set(H, "min"), { placeholder: "auto" })), field("To", number(H.max, set(H, "max"), { placeholder: "auto" })),
          field("Height shows", select([["count", "Number"], ["fraction", "Fraction"], ["density", "Density"]], H.scale, set(H, "scale"))), field("Gaussian", select([["robust", "Robust (median, MAD)"], ["plain", "Mean and σ"], ["none", "Off"]], H.gauss, set(H, "gauss")))),
        field("Split by", select([["", "Nothing"], ["fit_model", "Fitted model"], ["spectral_class", "Spectral class"], ...cols.text.map(t => [t, t])], H.group, v => { H.group = v || null; draw(); })),
        h("div", { class: "grid g2" }, check("Class colours", H.by_class, set(H, "by_class")), check("Median line", H.median, set(H, "median")), check("Smooth curve", H.kde, set(H, "kde")), check("Log height", H.log, set(H, "log")), check("Cumulative", H.cumulative, set(H, "cumulative")))];
    } else if (S.kind === "scatter") {
      const q = S.scatter;
      e = [field("X", select(C, q.x, set(q, "x"))), field("Y", select(C, q.y, set(q, "y"))), field("Colour by", select([["", "One colour"], ...C], q.color, v => { q.color = v || null; draw(); })),
        field("Draw as", select([["auto", "Automatic"], ["points", "Points"], ["density", "Density"]], q.mode, set(q, "mode"))),
        h("div", { class: "grid g2" }, check("Log x", q.logx, set(q, "logx")), check("Log y", q.logy, set(q, "logy")), check("Running median", q.trend, set(q, "trend")), check("Side histograms", q.marginals, set(q, "marginals")))];
    } else if (S.kind === "colour") {
      const q = S.colour, B = cols.bands.map((b, i) => [String(i), b]), n = B.length, s = k => v => { q[k] = +v; draw(); };
      if (q.c == null) { q.a = 0; q.b = Math.floor((n - 1) / 2); q.c = q.b; q.d = n - 1; const best = [...c.coverage.bands.keys()].sort((x, y) => c.coverage.bands[y].n - c.coverage.bands[x].n).slice(0, 3).sort((x, y) => x - y); if (best.length === 3) [q.a, q.b, q.c, q.d] = [best[0], best[1], best[1], best[2]]; }
      e = [h("b", { class: "small" }, "X: index between"), h("div", { class: "grid g2" }, select(B, String(q.a), s("a"), { "aria-label": "X from" }), select(B, String(q.b), s("b"), { "aria-label": "X to" })), h("b", { class: "small" }, "Y: index between"), h("div", { class: "grid g2" }, select(B, String(q.c), s("c"), { "aria-label": "Y from" }), select(B, String(q.d), s("d"), { "aria-label": "Y to" })), field("Draw as", select([["auto", "Automatic"], ["points", "Points"], ["density", "Density"]], q.mode, set(q, "mode"))),
        h("div", { class: "grid g2" }, check("No-curvature line", q.one_to_one, set(q, "one_to_one")), check("Side histograms", q.marginals, set(q, "marginals")))];
    } else if (S.kind === "skymap") {
      const q = S.sky;
      e = [field("Colour by", select(C, q.column || nm("alpha"), set(q, "column"))), h("div", { class: "grid g2" }, field("Frame", select([["equatorial", "Equatorial"], ["galactic", "Galactic"]], q.frame, set(q, "frame"))), field("Projection", select([["mollweide", "Mollweide"], ["aitoff", "Aitoff"], ["hammer", "Hammer"]], q.projection, set(q, "projection"))), field("Colour from", number(q.vmin, set(q, "vmin"), { placeholder: "auto" })), field("Colour to", number(q.vmax, set(q, "vmax"), { placeholder: "auto" })), field("Cells", number(q.cells, set(q, "cells")), "Used above 30,000 sources: the median in equal-area cells."))];
    }
    opts.replaceChildren(h("div", { class: "grid" }, ...e.filter(Boolean)));
  }
  function paintFilter() {
    const F = S.filter, R = (name, lo, hi) => { const l = (F.ranges || []).filter(r => r[0] !== name); if (lo != null || hi != null) l.push([name, lo, hi]); F.ranges = l.length ? l : null; draw(); }, cur = n => (F.ranges || []).find(r => r[0] === n) || [];
    filt.replaceChildren(h("section", { class: "card", id: "data-card" }, h("header", null, h("h2", null, "Which sources"), h("span", { class: "sp" }), btn("All", () => { S.filter = {}; paintFilter(); draw(); }, "s")), h("div", { class: "grid g2" },
      field("Class", select([["", "All"], ...Object.entries(CLASS).slice(1).map(([k, v]) => [k, v[0]])], F.class, v => { F.class = v || null; draw(); })), field("Readings, at least", number(F.min_n, v => { F.min_n = v; draw(); }, { placeholder: "2" })),
      field("Signal-to-noise, at least", number(cur("median_snr")[1], v => R("median_snr", v, null), { placeholder: "0" })), field("χ²/dof, below", number(cur(nm("chi2_red"))[2], v => R(nm("chi2_red"), null, v), { placeholder: "any" })), field("Error of α, below", number(cur(nm("e_alpha"))[2], v => R(nm("e_alpha"), null, v), { placeholder: "any" }))),
      h("div", { style: { marginTop: "10px" } }, btn("See these sources", () => toList([]), "s"))));
  }
  box.append(stepBox, h("div", { class: "head" }, h("h1", null, "Statistics"), h("span", { class: "muted" }, c.name), h("span", { class: "sp" }), btn("Next step", () => go(Math.min(step + 1, 3)), "p")),
    h("div", { class: "bench" }, h("div", { class: "col" }, kinds, filt), h("div", { class: "col" }, h("section", { class: "card" }, fig.el, stat)), h("div", { class: "col" }, stylePanel(APP, S.style, draw, "plot"), downloadPanel(APP, "Download", url("/plot/download"), request, [["Data (CSV)", "csv"]]))));
  box.next = () => go(Math.min(step + 1, 3));
  paintSteps(); fig.say("Drawing…");
  api(url("/columns")).then(r => { cols = r; if ((S.kind === "skymap" && !r.sky) || (S.kind === "colour" && r.bands.length < 3)) S.kind = "histogram"; paintKinds(); paintOpts(); paintFilter(); draw(); }).catch(e => fig.say(e.message));
  return box;
}
