// A whole catalogue in five guided steps: upload, match columns, fit, explore, export.
import { $, h, api, put, job, live, guard, busy, toast, download, field, select, text, number, check, seg, btn, steps, fill, fmt, pm, count, nice, figure, hit, hitBar, info, stylePanel } from "./ui.js";
import { dropZone } from "./single.js";

export const CLASS = { all: ["All sources", null], ultra: ["Ultra-steep", "#0f4a96"], steep: ["Steep", "#338ced"], flat: ["Flat", "#a7adb8"], inverted: ["Inverted", "#f47230"] };
export const newView = () => ({ filter: {}, sort: "", desc: false, offset: 0, limit: 24, mode: "wall", bins: 40, open: null });
export const newFit = APP => ({ model: "powerlaw", candidates: ["powerlaw", "curved", "ffa_ext"], nu0: 1000, space: "flux", errors: "absolute", nu_err: 0, min_points: 2, min_dbic: 2, class_limits: APP.settings.class_limits });

export async function loadCatalogue(APP, d) {
  APP.cat = await api("/api/catalogue/" + d.id); APP.view = newView(); APP.fit = newFit(APP); APP.map = APP.cat.mapping;
  if (APP.cat.config) Object.assign(APP.fit, { ...APP.cat.config, nu_err: APP.cat.config.nu_err * 100 });
}

export function cataloguePage(APP) {
  const box = h("div", { style: { display: "contents" } }), stepBox = h("div"), body = h("div", { style: { display: "contents" } }), head = h("div", { class: "head" });
  box.append(stepBox, head, body);
  let step = APP.catStep ?? (APP.cat?.fitted ? 3 : APP.cat ? 1 : 0);
  const url = p => `/api/catalogue/${APP.cat.id}${p}`;

  function paint() {
    APP.catStep = step;
    const c = APP.cat, cov = c?.coverage, n = c?.counts;
    stepBox.replaceChildren(steps([
      { name: "Upload", note: c ? `${c.name}, ${count(c.rows)} rows` : "Excel, CSV, FITS and more", done: !!c },
      { name: "Match columns", note: cov ? `${cov.bands.length} frequencies` : "found for you, you check", done: !!cov, locked: !c },
      { name: "Fit", note: c?.fitted ? APP.info.models.find(m => m.key === APP.fit.model)?.name || "Best by BIC" : "choose the model", done: !!c?.fitted, locked: !cov },
      { name: "Explore", note: n ? `${count(n.all - n.none)} fitted` : "every fit on one wall", done: false, locked: !c?.fitted },
      { name: "Export", note: "new columns, PDF, script", locked: !c?.fitted }], step, i => { step = i; paint(); }));
    head.replaceChildren(); body.replaceChildren();
    [upload, match, fitStep, explore, exportStep][step]();
  }
  const title = (t, ...right) => fill(head, h("h1", null, t), h("span", { class: "sp" }), ...right);
  const next = i => { step = i; paint(); $("#main").scrollTop = 0; };
  const opened = async d => { await loadCatalogue(APP, d); toast(`${count(d.rows)} rows read.`); next(1); };

  // ------------------------------------------------------------ 1 upload
  function upload() {
    title("Upload a catalogue", APP.cat && btn("Next: match columns", () => next(1), "p"));
    const prog = h("div", { class: "prog", hidden: true }, h("i")), say = p => { prog.hidden = false; prog.firstChild.style.width = Math.round(p * 100) + "%"; };
    const send = guard(async f => { say(.02); try { await opened(await put("/api/catalogue?name=" + encodeURIComponent(f.name), f, p => say(p * .7))); } finally { prog.hidden = true; } });
    const pick = () => h("input", { type: "file", accept: APP.info.reads.map(x => "." + x).join(",") + ",.gz,.bz2", onchange: e => e.target.files[0] && send(e.target.files[0]) }).click();
    const area = h("textarea", { style: { minHeight: "96px" }, placeholder: "Copy a table in Excel and paste it here" }), path = text("", () => { }, { placeholder: APP.info.home + "/data/catalogue.fits" }), link = text("", () => { }, { placeholder: "VIII/100/gleamegc  or  https://…" });
    let max = 10000, demo = 5000;
    const card = (t, tip, ...k) => h("section", { class: "card" }, h("header", null, h("h2", null, t), info(tip)), h("div", { class: "grid" }, ...k));
    body.append(dropZone(send, pick, "Drop your catalogue here", "Excel, CSV, TSV, text, FITS, VOTable, ECSV, Parquet. Millions of rows are fine. Empty cells are fine."), prog,
      h("div", { class: "grid g4" },
        card("Paste from Excel", "One row per source, or one row per reading. The header row helps to find the columns.", area, btn("Use this table", e => busy(e.currentTarget, async () => opened(await api("/api/catalogue/text", { text: area.value }))))),
        card("Open a file by its path", "Fastest for very large files: nothing is copied.", path, btn("Open", e => busy(e.currentTarget, async () => opened(await api("/api/catalogue/path", { path: path.value }))))),
        card("VizieR or a web link", "Type a VizieR table name, or a link to a table file. This is the only feature that uses the internet.", link, field("Rows at most", number(max, v => max = v || 10000)), btn("Download and open", e => busy(e.currentTarget, async p => opened(await job("/api/catalogue/url", { url: link.value, limit: max }, p))))),
        card("Try a simulated catalogue", "Not real data. Nine surveys with realistic gaps, so most sources miss some readings.", field("Sources", select([["500", "500"], ["5000", "5,000"], ["100000", "100,000"], ["1000000", "1,000,000"]], String(demo), v => demo = +v)), btn("Open the simulation", e => busy(e.currentTarget, async () => opened(await api("/api/catalogue/demo", { n: demo })))))));
  }

  // ------------------------------------------------------------ 2 match columns
  function match() {
    const c = APP.cat, m = APP.map = structuredClone(APP.map || c.mapping), cols = [["", "– none –"], ...c.columns.map(x => [x, x])];
    title("Which column is what?", c.sheets.length > 1 && field("", select(c.sheets, c.sheet, guard(async v => { const d = await api(url("/sheet"), { sheet: v }); await loadCatalogue(APP, d); paint(); }), { "aria-label": "Sheet" })), btn("Find them again", () => { APP.map = null; paint(); }), btn("Next: fit", e => busy(e.currentTarget, async () => { later.cancel(); await check_(); if (c.coverage) next(2); }), "p"));
    const left = h("div"), side = h("div");
    const cov = d => side.replaceChildren(h("section", { class: "card" }, h("header", null, h("h2", null, "Who has which reading"), info("A source is fitted on the readings it has. Gaps are never filled in.")), d ? coverage(d) : h("p", { class: "muted" }, "Checking…")));
    let asked = 0, dirty = false;
    const check_ = async () => { const me = ++asked; dirty = false; try { const r = await api(url("/map"), { mapping: m }); if (me !== asked) return; c.coverage = r.coverage; c.fitted = r.fitted; if (!r.fitted) c.counts = null; APP.map = m; cov(r.coverage); } catch (e) { if (me !== asked) return; c.coverage = null; side.replaceChildren(h("section", { class: "card" }, h("h2", null, "One thing to fix"), h("p", { style: { marginTop: "8px" } }, e.message))); } };
    const later = live(check_, 350), recheck = () => { dirty = true; later(); };
    APP.flush = async () => { if (dirty) { later.cancel(); await check_(); } };       // a change made just before leaving still counts
    const set = (o, k) => v => { o[k] = v === "" ? null : v; recheck(); };
    const U = [["mJy", "mJy"], ["uJy", "µJy"], ["Jy", "Jy"]], FU = ["MHz", "GHz", "kHz", "Hz"];
    const draw = () => {
      const common = h("section", { class: "card" }, h("header", null, h("h2", null, "Source and errors")), h("div", { class: "grid g5" },
        field("Source name", select(cols, m.id, set(m, "id"))), field("RA", select(cols, m.ra, set(m, "ra")), "Only for the sky map."), field("Dec", select(cols, m.dec, set(m, "dec"))),
        field("Empty error (%)", number(m.default_err, v => { m.default_err = v || 0; recheck(); }), "Percentage of the flux used where a reading has no error."),
        field("Calibration error (%)", number(m.cal, v => { m.cal = v || 0; recheck(); }), "Added in quadrature to every error. A band can have its own value.")));
      const shape = seg([["wide", "One row per source"], ["long", "One row per reading"]], m.shape, v => { m.shape = v; if (v === "wide") m.bands ||= []; draw(); recheck(); });
      let main;
      if (m.shape === "long") main = h("div", { class: "grid g4" },
        field("Frequency", select(cols, m.freq, set(m, "freq"))), field("Frequency unit", select(FU, m.freq_unit || (m.freq_unit = "MHz"), set(m, "freq_unit"))), field("Flux", select(cols, m.flux, set(m, "flux"))), field("Flux unit", select(U, m.flux_unit || (m.flux_unit = "mJy"), set(m, "flux_unit"))),
        field("Error", select(cols, m.err, set(m, "err"))), field("Survey or telescope", select(cols, m.label, set(m, "label"))));
      else main = h("div", { class: "grid" }, h("div", { class: "scroll", style: { maxHeight: "46vh" } }, h("table", { class: "map" }, h("thead", null, h("tr", null, ["", "Flux column", "Error column", "Frequency", "", "Flux unit", "Extra error %", "Name on plots", ""].map(t => h("th", null, t)))),
        h("tbody", null, m.bands.map((b, i) => { const tr = h("tr", { class: b.use ? "" : "off" },
          h("td", null, h("input", { type: "checkbox", checked: b.use, "aria-label": "Use " + b.flux, onchange: e => { b.use = e.target.checked; tr.classList.toggle("off", !b.use); recheck(); } })),
          h("td", null, select(cols, b.flux, set(b, "flux"), { "aria-label": "Flux column" })), h("td", null, select(cols, b.err, set(b, "err"), { "aria-label": "Error column" })),
          h("td", { style: { width: "92px" } }, number(b.freq == null ? "" : +(+b.freq).toPrecision(8), v => { b.freq = v; recheck(); }, { class: b.freq ? "" : "bad", "aria-label": "Frequency" })), h("td", { style: { width: "82px" } }, select(FU, b.freq_unit, set(b, "freq_unit"), { "aria-label": "Frequency unit" })),
          h("td", { style: { width: "82px" } }, select(U, b.flux_unit, set(b, "flux_unit"), { "aria-label": "Flux unit" })), h("td", { style: { width: "84px" } }, number(b.cal || "", v => { b.cal = v || 0; recheck(); }, { placeholder: "0", "aria-label": "Extra error" })),
          h("td", null, text(b.label, v => { b.label = v; recheck(); }, { "aria-label": "Name on plots" })), h("td", null, h("button", { class: "x", type: "button", "aria-label": "Remove", onclick: () => { m.bands.splice(i, 1); draw(); recheck(); } }, "×"))); return tr; })))),
        h("div", { class: "row" }, btn("+ Add a frequency", () => { m.bands.push({ flux: null, err: null, freq: null, freq_unit: "MHz", flux_unit: m.bands.at(-1)?.flux_unit || "mJy", unit_known: true, label: "", cal: 0, use: true }); draw(); }, "s"), m.bands.length > 1 && field("", select([["", "Same flux unit for all"], ...U], "", v => { if (v) { m.bands.forEach(b => b.flux_unit = v); draw(); recheck(); } }), "")));
      const unsure = m.shape === "long" ? m.unit_known === false : (m.bands || []).some(b => !b.unit_known);
      left.replaceChildren(h("div", { class: "grid" }, h("section", { class: "card" }, h("header", null, h("h2", null, "Frequencies and fluxes"), h("span", { class: "sp" }), h("div", { style: { width: "330px" } }, shape)), main,
        h("div", { class: "notes" }, [...c.notes, unsure && "The file gives no flux unit, so mJy is assumed. Please check it."].filter(Boolean).map(n => h("div", null, "• " + n)))), common, preview()));
    };
    const preview = () => h("section", { class: "card" }, h("header", null, h("h2", null, "First rows of the file"), h("span", { class: "muted small" }, `${count(c.rows)} rows, ${c.columns.length} columns`)), h("div", { class: "scroll", style: { maxHeight: "260px" } }, h("table", { class: "t" }, h("thead", null, h("tr", null, c.columns.map(x => h("th", null, x, c.units[x] && h("span", { class: "muted" }, ` (${c.units[x]})`))))), h("tbody", null, c.preview.map(r => h("tr", null, r.map(v => h("td", { class: typeof v === "number" ? "n" : "" }, v == null ? "–" : typeof v === "number" ? fmt(v, 6) : v))))))));
    draw(); cov(null); recheck();
    body.append(h("div", { class: "cw" }, left, side));
  }
  function coverage(d) {
    const top = Math.max(...d.per_source, 1);
    return h("div", { class: "grid" }, h("div", { class: "grid g2" }, [["Sources", d.sources], ["Can be fitted", d.fittable], ["Readings", d.readings], ["Upper limits", d.limits]].map(([l, v]) => h("div", null, h("span", { class: "small muted" }, l), h("div", { class: "num", style: { fontSize: "19px", fontWeight: 700 } }, count(v))))),
      h("h3", null, "Sources with each frequency"), h("div", { class: "cov" }, d.bands.map(b => h("div", { "data-tip": `${b.label}: ${nice(b.freq)}\n${count(b.n)} of ${count(d.sources)} sources` }, h("span", null, b.label), h("u", null, h("i", { style: { width: 100 * b.n / d.sources + "%" } })), h("span", { class: "num" }, `${count(b.n)} (${fmt(100 * b.n / d.sources, 3)}%)`)))),
      h("h3", null, "Readings per source"), h("div", { class: "cov" }, d.per_source.map((n, k) => [n, k]).filter(([n, k]) => n || k < 2).slice(0, 30).map(([n, k]) => h("div", null, h("span", null, k === 1 ? "1 reading" : k + " readings"), h("u", null, h("i", { style: { width: 100 * n / top + "%", background: k < 2 ? "#8b96a8" : "" } })), h("span", { class: "num" }, count(n))))),
      d.assumed_errors > 0 && h("p", { class: "small muted" }, `${count(d.assumed_errors)} readings have no error in the file. The default percentage is used for them.`));
  }

  // ------------------------------------------------------------ 3 fit
  function fitStep() {
    const c = APP.cat, F = APP.fit, d = c.coverage, prog = h("div", { class: "prog", hidden: true }, h("i"));
    const run = e => busy(e.currentTarget, async p => {
      prog.hidden = false;
      try {
        await APP.flush?.();
        const r = await job(url("/fit"), { fit: { ...F, nu_err: (F.nu_err || 0) / 100 } }, x => { p(x); prog.firstChild.style.width = 100 * x + "%"; });
        Object.assign(c, { fitted: true, counts: r.counts, names: r.names, new: r.new, version: r.version }); APP.view = newView(); APP.stats = null;
        toast(`${count(r.counts.all - r.counts.none)} sources fitted in ${r.seconds} s.` + (r.counts.none ? ` ${count(r.counts.none)} have no fit.` : "")); next(3);
      } finally { prog.hidden = true; }
    });
    title(`Fit ${count(d.sources)} sources`, btn(`Fit ${count(d.fittable)} sources`, run, "p big"));
    const opts = h("div", { class: "opts" }), more = h("div");
    const draw = () => {
      opts.replaceChildren(...[{ key: "auto", name: "Best model for each source", use: "Tries several models. The lowest BIC wins, source by source." }, ...APP.info.models].map(m => h("button", { type: "button", class: "opt " + (F.model === m.key ? "on" : ""), "aria-pressed": F.model === m.key, onclick: () => { F.model = m.key; draw(); } },
        h("b", null, m.name), h("span", null, m.use), m.formula ? h("img", { src: `/api/formula/${m.key}.svg`, alt: m.formula }) : h("span", null, "ΔBIC is saved as a column."), m.needs && h("span", { class: "muted" }, `Needs ${m.needs}+ frequencies`))));
      more.replaceChildren(h("section", { class: "card" }, h("header", null, h("h2", null, "Settings")), h("div", { class: "grid g4" },
        field("Reference ν₀ (MHz)", number(F.nu0, v => { if (v > 0) F.nu0 = v; }), "The fitted flux is given at this frequency."),
        field("Fit space", select([["flux", "Flux (recommended)"], ["log", "Log-log (fastest)"]], F.space, v => F.space = v), "Flux: unbiased for Gaussian noise. A million power laws take about 10 seconds.\nLog-log: exact straight-line solution, about 1 second. It is the method of the GLEAM catalogue."),
        field("Parameter errors", select([["absolute", "As given"], ["scaled", "Scaled by χ²"], ["inflate", "Scale up only"]], F.errors, v => F.errors = v), "As given: trust your flux errors. Scaled: multiply by √(χ²/dof). Scale up only: when χ²/dof is above 1."),
        field("Readings needed", number(F.min_points, v => F.min_points = Math.max(2, Math.round(v || 2))), "Sources with fewer readings get no fit."),
        F.model === "powerlaw" && field("Frequency error (%)", number(F.nu_err, v => F.nu_err = v || 0), "For wide bands: York et al. (2004), errors on both axes."),
        F.model === "auto" && field("BIC gain needed", number(F.min_dbic, v => F.min_dbic = v ?? 2), "A more complex model must win by this much. 2 is positive evidence, 6 is strong.")),
        F.model === "auto" && h("div", { class: "row", style: { marginTop: "10px" } }, h("b", { class: "small" }, "Models to try"), APP.info.models.filter(m => m.key !== "powerlaw").map(m => check(m.name, F.candidates.includes(m.key), v => { F.candidates = F.candidates.filter(k => k !== m.key); if (v) F.candidates.push(m.key); })))));
    };
    draw(); body.append(prog, opts, more);
  }

  // ------------------------------------------------------------ 4 explore
  function explore() {
    const c = APP.cat, V = APP.view, kpi = h("div", { class: "kpis" }), list = h("div"), side = h("div"), pager = h("div", { class: "row" }), strip = figure(), stat = h("div", { class: "vals" }), cw = h("div", { class: "cw solo" });
    const alpha = c.names.alpha || "alpha", chips = h("div", { class: "row" });
    let page = null;
    const nm = k => c.names[k] || k;
    const changed = () => { V.offset = 0; load(); hist(); };
    const load = live(async (signal, current) => {
      const r = await api(url("/page"), { filter: V.filter, sort: V.sort, desc: V.desc, offset: V.offset, limit: V.limit }, { signal });
      if (!current()) return;
      page = r; cards(); rows(); paintPager(); paintChips();
    }, 60);
    const hist = live(async (signal, current) => {
      strip.busy(true);
      try {
        const r = await api(url("/plot"), { kind: "histogram", filter: V.filter, plot: { bins: V.bins, median: false, title: " " }, style: { width: 10, height: 2, note: "none", legend: "none", ylabel: "Sources", size_label: 9.5, size_tick: 8.5, title: "-", minor_ticks: false, box: false }, pixels: strip.pixels() }, { signal });
        if (!current()) return;
        await strip.show(r.image, r.bars.filter(b => b[4]).map(b => hitBar(b, r.box, `α ${fmt(b[2], 3)} to ${fmt(b[3], 3)}\n${count(b[4])} sources\nClick to see them`, () => { V.filter.ranges = [...(V.filter.ranges || []).filter(x => x[0] !== alpha), [alpha, b[2], b[3]]]; changed(); })));
        const s = r.stats; stat.replaceChildren(...[["Sources", count(s.n)], ["Median α", fmt(s.median, 3)], ["Mean α", pm(s.mean, s.sem)], ["Spread (σ)", fmt(s.sd, 3)], ["16% to 84%", `${fmt(s.q16, 3)} to ${fmt(s.q84, 3)}`]].flatMap(([a, b]) => [h("span", null, a), h("b", null, b)]));
      } catch (e) { if (e.name !== "AbortError" && current()) { strip.say(e.message); stat.replaceChildren(); } } finally { if (current()) strip.busy(false); }
    }, 120);
    const cards = () => kpi.replaceChildren(...Object.entries(CLASS).map(([k, [name, color]]) => h("button", { type: "button", class: "kpi " + ((V.filter.class || "all") === k ? "on" : ""), onclick: () => { V.filter.class = k === "all" ? null : k; changed(); } },
      h("span", null, color && h("i", { style: { background: color } }), name), h("b", { class: "num" }, count(page.counts[k])))));
    const paintChips = () => fill(chips, ...(V.filter.ranges || []).map((r, i) => btn(`${r[0]}: ${r[1] == null ? "" : fmt(r[1], 3)} to ${r[2] == null ? "" : fmt(r[2], 3)}  ×`, () => { V.filter.ranges.splice(i, 1); if (!V.filter.ranges.length) delete V.filter.ranges; changed(); }, "s")),
      page.counts.none > 0 && btn(V.filter.class === "none" ? "Showing sources without a fit  ×" : `${count(page.counts.none)} without a fit`, () => { V.filter.class = V.filter.class === "none" ? null : "none"; changed(); }, "s"));
    const has = r => h("div", { class: "has" }, r.has ? r.has.map((y, j) => h("i", { class: y ? "y" : "", "data-tip": `${page.bands[j]}: ${y ? "has a reading" : "no reading"}` })) : null, h("span", null, r.has ? `${r.has.reduce((a, b) => a + b, 0)} of ${r.has.length}` : `${r.values[nm("n_freq")]} readings`));
    function rows() {
      if (!page.rows.length) return list.replaceChildren(h("section", { class: "card" }, h("p", { style: { textAlign: "center", padding: "30px" } }, "No source passes this filter. "), h("div", { style: { textAlign: "center" } }, btn("Show all sources", () => { V.filter = {}; explore_(); }))));
      if (V.mode === "wall") return list.replaceChildren(h("div", { class: "wall" }, page.rows.map(r => h("button", { type: "button", class: "th " + (V.open === r.i ? "on" : ""), onclick: () => open(r.i), "data-i": r.i }, h("b", { title: r.source }, r.source), h("img", { loading: "lazy", decoding: "async", alt: `Spectrum of ${r.source}`, src: url(`/thumb/${r.i}.png?v=${page.version}`) }), has(r)))));
      const first = ["alpha", "e_alpha", page.columns[2], page.columns[3], "n_freq", "chi2_red", "spectral_class", "fit_model"].map(nm), cols = [...first, ...page.columns.filter(k => !first.includes(k))], th = (k, t, n) => h("th", { class: n ? "n" : "", "aria-sort": V.sort === k ? (V.desc ? "descending" : "ascending") : "none" }, h("button", { type: "button", onclick: () => { V.desc = V.sort === k ? !V.desc : false; V.sort = k; V.offset = 0; load(); } }, t + (V.sort === k ? (V.desc ? " ↓" : " ↑") : "")));
      list.replaceChildren(h("div", { class: "scroll", style: { background: "#fff", maxHeight: "calc(100vh - 300px)" } }, h("table", { class: "t" }, h("thead", null, h("tr", null, th("source", "Source"), cols.map(k => /spectral_class|fit_model|fit_status/.test(k) ? h("th", null, k) : th(k, k, 1)))),
        h("tbody", null, page.rows.map(r => h("tr", { class: "pick " + (V.open === r.i ? "on" : ""), tabindex: 0, onclick: () => open(r.i), onkeydown: e => e.key === "Enter" && open(r.i), "data-i": r.i }, h("td", null, h("b", null, r.source)), cols.map(k => h("td", { class: typeof r.values[k] === "string" ? "" : "n" }, typeof r.values[k] === "string" ? r.values[k] : fmt(r.values[k])))))))));
    }
    const paintPager = () => { const a = V.offset + 1, b = Math.min(V.offset + V.limit, page.total); pager.replaceChildren(btn("‹ Previous", () => { V.offset = Math.max(0, V.offset - V.limit); load(); }, "s", { disabled: V.offset === 0 }), h("span", { class: "num" }, page.total ? `${count(a)}–${count(b)} of ${count(page.total)}` : "0"), btn("Next ›", () => { V.offset += V.limit; load(); }, "s", { disabled: b >= page.total })); };

    // ---- the side panel for one source
    const style = structuredClone(APP.settings.style);
    const open = guard(async i => {
      V.open = i; list.querySelectorAll("[data-i]").forEach(e => e.classList.toggle("on", +e.dataset.i === i)); cw.classList.remove("solo");
      const s = await api(url("/source/" + i)); if (V.open !== i) return;
      const f = figure(), v = s.values, K = nm;
      const payload = () => ({ name: s.name, rows: s.rows, units: s.units, fit: { model: s.model, nu0: s.fit.nu0, space: s.fit.space, errors: s.fit.errors, nu_err: s.fit.nu_err, default_err: 0, cal: 0, compare: [] }, style, pixels: f.pixels() });
      const at = page?.rows.findIndex(r => r.i === i) ?? -1, near = d => page?.rows[at + d];
      side.replaceChildren(h("section", { class: "card draw" }, h("header", null, h("h2", { style: { overflow: "hidden", textOverflow: "ellipsis" } }, s.name), h("span", { class: "sp" }), h("button", { class: "x", type: "button", "aria-label": "Previous source", disabled: !near(-1), onclick: () => open(near(-1).i) }, "‹"), h("button", { class: "x", type: "button", "aria-label": "Next source", disabled: !near(1), onclick: () => open(near(1).i) }, "›"), h("button", { class: "x", type: "button", "aria-label": "Close", onclick: () => { V.open = null; side.replaceChildren(); cw.classList.add("solo"); rows(); } }, "×")),
        f.el, h("div", { class: "vals", style: { margin: "10px 0" } }, [["Model", v[K("fit_model")]], ["Spectral index α", pm(v[K("alpha")], v[K("e_alpha")])], ["χ² / dof", v[K("dof")] ? `${fmt(v[K("chi2")])} / ${v[K("dof")]}` : "exact"], ["Readings", `${s.rows.length}`], ["No reading at", s.missing.join(", ") || "none missing"], v[K("fit_status")] !== "ok" && ["Status", v[K("fit_status")]]].filter(Boolean).flatMap(([a, b]) => [h("span", null, a), h("b", { style: { whiteSpace: "normal" } }, b)])),
        h("div", { class: "grid g2" }, btn("Edit this source", () => { const n = { ...APP.single, ...payload(), style: structuredClone(style) }; n.rows = n.rows.map(r => ({ ...r, nu: String(r.nu), S: String(r.S), e: r.e == null ? "" : String(r.e), use: true })); n.rows.push({ label: "", nu: "", S: "", e: "", use: true }); APP.single = n; APP.go("single"); }, "p"), btn("Image", () => guard(() => download("/api/single/download", { ...payload(), format: APP.settings.image, dpi: APP.settings.dpi }))()), btn("Python script", () => guard(() => download("/api/single/download", { ...payload(), format: "py" }))()), btn("Everything (ZIP)", () => guard(() => download("/api/single/download", { ...payload(), format: "zip", dpi: APP.settings.dpi }))()))));
      if (s.rows.length < 2) return f.say("This source has only one usable reading. A spectral index needs two.");
      f.busy(true);
      try { const r = await api("/api/single", payload()); await f.show(r.image, r.points.map(([x, y, j]) => hit(x, y, `${s.rows[j].label}\n${s.rows[j].nu} GHz\n${s.rows[j].S} ± ${s.rows[j].e} ${s.units.flux}`))); } catch (e) { f.say(e.message); } finally { f.busy(false); }
    });
    const explore_ = () => { head.replaceChildren(); body.replaceChildren(); explore(); };
    const F = V.filter, bins = h("input", { type: "range", min: 5, max: 200, value: V.bins, "aria-label": "Number of bins", oninput: e => { V.bins = +e.target.value; binText.textContent = V.bins + " bins"; hist(); } }), binText = h("b", { class: "small num" }, V.bins + " bins");
    body.append(kpi, h("div", { class: "tool" }, h("input", { type: "search", placeholder: "Search a source", value: F.search || "", "aria-label": "Search a source", oninput: e => { F.search = e.target.value; changed(); } }),
      select([["", "File order"], [alpha + "|0", "Steepest first"], [alpha + "|1", "Flattest first"], ["median_snr|1", "Best signal-to-noise"], [nm("n_freq") + "|1", "Most readings"], [nm("chi2_red") + "|1", "Worst fit first"], [nm("e_alpha") + "|0", "Smallest error"], ["source|0", "Name"]], V.sort ? `${V.sort}|${+V.desc}` : "", v => { const [k, d] = v.split("|"); V.sort = k; V.desc = d === "1"; V.offset = 0; load(); }, { "aria-label": "Sort" }),
      select([["", "Any number of readings"], ...Array.from({ length: Math.max(0, (c.coverage?.max || 2) - 2) }, (_, i) => [String(i + 3), `${i + 3} or more readings`])], String(F.min_n || ""), v => { F.min_n = +v || null; changed(); }, { "aria-label": "Readings" }),
      select([["12", "12 per page"], ["24", "24 per page"], ["48", "48 per page"], ["96", "96 per page"]], String(V.limit), v => { V.limit = +v; V.offset = 0; load(); }, { "aria-label": "Per page" }),
      h("div", { style: { width: "150px" } }, seg([["wall", "Wall"], ["table", "Table"]], V.mode, v => { V.mode = v; rows(); })), chips, h("span", { class: "sp" }), btn("Statistics", () => APP.go("stats")), btn("Next: export", () => next(4), "p")),
      h("section", { class: "card strip" }, strip.el, h("div", { class: "grid" }, stat, h("div", null, h("div", { class: "row" }, h("span", { class: "small" }, "Bin size"), h("span", { class: "sp" }), binText), bins))), cw, pager);
    cw.append(list, side); load(); hist();
    if (V.open != null) open(V.open);
  }

  // ------------------------------------------------------------ 5 export
  function exportStep() {
    const c = APP.cat, V = APP.view, f = Object.values(V.filter).some(v => v && (!Array.isArray(v) || v.length));
    let per = "source", only = false, part = false;
    title("Export", btn("Back to the wall", () => next(3)));
    const get = (e, u, b) => busy(e.currentTarget, async p => { const r = await job(url(u), { ...b, filter: part ? V.filter : null }, p); const a = h("a", { href: r.file, download: r.name }); document.body.append(a); a.click(); a.remove(); toast("Saved " + r.name); });
    const kinds = { csv: ["CSV", "Opens everywhere"], xlsx: ["Excel", "Up to 1,048,575 rows"], fits: ["FITS", "With units, for TOPCAT"], vot: ["VOTable", "Virtual Observatory"], ecsv: ["ECSV", "Text with units, for Astropy"], parquet: ["Parquet", "Smallest and fastest"], tsv: ["TSV", "Tab separated"] };
    body.append(h("section", { class: "card" }, h("header", null, h("h2", null, "The catalogue with its new columns"), info("Your columns stay as they are. The new ones are added on the right. A name that already exists gets the ending _sis.")),
      h("div", { class: "row", style: { marginBottom: "12px", gap: "20px" } }, f && check("Only the filtered sources", false, v => part = v), check("Only the name and the new columns", false, v => only = v), c.mapping.shape === "long" && h("div", { style: { width: "330px" } }, seg([["source", "One row per source"], ["reading", "One row per reading"]], per, v => per = v))),
      h("div", { class: "opts" }, Object.entries(kinds).map(([k, [n, d]]) => h("button", { type: "button", class: "opt", onclick: e => { const b = $("b", e.currentTarget); get({ currentTarget: b }, "/export", { format: k, per, only_new: only }); } }, h("b", null, n), h("span", null, d)))),
      h("p", { class: "small", style: { marginTop: "12px" } }, h("b", null, "New columns: "), c.new.map(n => [h("code", null, n), " "]))),
      h("div", { class: "grid g3" },
        h("section", { class: "card" }, h("header", null, h("h2", null, "Every fit as a PDF")), h("p", { class: "muted", style: { marginBottom: "12px" } }, "20 spectra per page, vector quality. Up to 20,000 sources."), btn("Make the PDF", e => get(e, "/book", { sort: V.sort, desc: V.desc }), "p")),
        h("section", { class: "card" }, h("header", null, h("h2", null, "The Python script")), h("p", { class: "muted", style: { marginBottom: "12px" } }, "Repeats this whole analysis: same columns, same settings."), btn("Download the script", () => guard(() => download(url("/script"), {}))(), "p")),
        h("section", { class: "card" }, h("header", null, h("h2", null, "Statistics and plots")), h("p", { class: "muted", style: { marginBottom: "12px" } }, "Histogram, scatter, colour-colour, sky map, classes and coverage."), btn("Open Statistics", () => APP.go("stats"), "p"))));
  }
  box.next = () => step < 4 && !$$locked(step + 1) && next(step + 1);
  const $$locked = i => (i === 1 && !APP.cat) || (i === 2 && !APP.cat?.coverage) || (i > 2 && !APP.cat?.fitted);
  paint();
  return box;
}
