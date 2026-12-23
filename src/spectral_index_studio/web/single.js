// One source: type, paste or drop readings; the figure follows live.
import { $, h, api, put, live, guard, toast, field, select, text, number, check, seg, btn, steps, fmt, pm, figure, hit, stylePanel, downloadPanel, store, saveText, info, MARK, nice } from "./ui.js";

const blank = () => ({ label: "", nu: "", S: "", e: "", limit: false, use: true });
export const DEMO = [["TGSS", .15, 21.3, 2.8], ["GLEAM", .2, 18.4, 2.1], ["SUMSS", .843, 13.7, .7], ["RACS", .8875, 13.1, .6], ["ASKAP", .944, 12.5, .6], ["MeerKAT", 1.283, 11.4, .45], ["ASKAP", 1.367, 11, .55], ["NVSS", 1.4, 10.9, .5], ["MeerKAT", 1.656, 10.2, .45], ["ATCA", 2.1, 9.05, .55], ["VLA", 3, 8.1, .45], ["ATCA", 5.5, 6.3, .4], ["ATCA", 9, 4.95, .35], ["VLA", 15, 3.6, .4]]
  .map(([label, nu, S, e]) => ({ label, nu: String(nu), S: String(S), e: String(e), limit: false, use: true }));

export function newSingle(APP) {
  return { name: "", rows: Array.from({ length: 6 }, blank), units: { freq: APP.settings.freq, flux: APP.settings.flux }, style: structuredClone(APP.settings.style),
    fit: { model: "powerlaw", nu0: 1000, space: "flux", errors: "absolute", nu_err: 0, default_err: APP.settings.default_err, cal: 0, compare: [] } };
}

export function singlePage(APP) {
  const S = APP.single, F = S.fit, models = APP.info.models;
  let last = null, step = 0;
  const fig = figure(), res = h("div", { class: "res" }), notes = h("div", { class: "notes" }), table = h("div"), stepBox = h("div"), dataBox = h("div"), title = h("h1");
  const filled = () => S.rows.filter(r => String(r.nu).trim() && String(r.S).trim());

  // ------------------------------------------------------------ steps
  const cards = ["#data-card", "#fit-card", "#style-card", "#download-card"];
  const go = i => { step = i; paintSteps(); const c = $(cards[i], page); c.scrollIntoView({ block: "nearest", behavior: "smooth" }); c.classList.remove("flash"); void c.offsetWidth; c.classList.add("flash"); };
  const paintSteps = () => {
    const n = filled().length, t = last?.table.find(t => t.key === last.shown), ok = t?.ok;
    stepBox.replaceChildren(steps([
      { name: "Data", note: n ? `${n} reading${n > 1 ? "s" : ""}` : "type, paste or drop a file", done: n > 1 },
      { name: "Fit", note: ok ? `${t.name}${t.params.alpha ? ", α = " + fmt(t.params.alpha[0], 3) : ""}` : "choose the model", done: !!ok },
      { name: "Style", note: "words, fonts, colours" }, { name: "Download", note: "image, script, table" }], step, go));
    title.textContent = S.name || "Single source";
  };

  // ------------------------------------------------------------ draw
  const draw = live(async (signal, current) => {
    store.set("single", S); paintSteps();
    if (filled().length < 2) { last = null; res.replaceChildren(); table.replaceChildren(); notes.replaceChildren(); return empty(); }
    fig.busy(true);
    try {
      const r = await api("/api/single", { ...S, pixels: fig.pixels() }, { signal });
      if (!current()) return;
      last = r; paint(); paintSteps();
      const main = r.table.find(t => t.key === r.shown);
      await fig.show(r.image, r.points.map(([x, y, i]) => { const q = S.rows[i]; return hit(x, y, `${q.label || "Reading " + (i + 1)}\n${q.nu} ${S.units.freq}\n${q.limit ? "< " : ""}${q.S}${q.e ? " ± " + q.e : ""} ${S.units.flux.replace("u", "µ")}\nClick to ${q.use === false ? "use it again" : "leave it out"}`, () => { q.use = q.use === false; paintData(); draw(); }); }));
      void main;
    } catch (e) {
      if (e.name === "AbortError" || !current()) return;
      last = null; res.replaceChildren(); table.replaceChildren(); notes.replaceChildren(); fig.say(e.message); paintSteps();
    } finally { if (current()) fig.busy(false); }
  });
  const empty = () => fig.say(h("b", null, "Type at least two frequencies and fluxes."), h("br"), "You can also paste from Excel straight into the table, or ", h("a", { href: "#", onclick: e => { e.preventDefault(); demo(); } }, "load an example"), ".");

  function paint() {
    const r = last, t = r.table.find(x => x.key === r.shown), u = S.units, kf = { Hz: 1e6, kHz: 1e3, MHz: 1, GHz: 1e-3 }[u.freq], ks = { uJy: 1e3, mJy: 1, Jy: 1e-3 }[u.flux], su = " " + u.flux.replace("u", "µ");
    const box = (l, v, help) => h("div", null, h("span", null, l, help && info(help)), h("b", null, v));
    const ref = nice(r.nu0), P = t.params || {}, out = [];
    const flux = k => pm(P[k][0] * ks, P[k][1] * ks, su), freq = k => pm(P[k][0] * kf, P[k][1] * kf, " " + u.freq);
    if (t.ok) {
      if (P.alpha) out.push(box("Spectral index α", pm(...P.alpha), "S is proportional to ν to the power α. The error is 1σ."));
      if (P.S0) out.push(box("Flux at " + ref, flux("S0")));
      if (P.S_syn) out.push(box("Synchrotron at " + ref, flux("S_syn")), box("Thermal at " + ref, flux("S_th")));
      if (P.A) out.push(box("Amplitude A", flux("A"), "The optically thin flux scale at the turnover frequency."));
      if (P.q) out.push(box("Curvature q", pm(...P.q), "|q| above 0.2 is significant curvature (Callingham et al. 2017)."));
      if (P.nu_t) out.push(box("Turnover", freq("nu_t"), "Where the optical depth is 1."));
      if (P.nu_b) out.push(box("Break", freq("nu_b")));
      if (!P.alpha) out.push(box("Local index at " + ref, pm(...t.local)));
      if (out.length < 4) out.push(box("χ² / dof", t.dof > 0 ? `${fmt(t.chi2)} / ${t.dof}` : "exact, dof = 0", "Near 1 per degree of freedom is a good fit. With 0 degrees of freedom the fit cannot be tested."));
      if (out.length < 4) out.push(box("p-value", t.p == null ? "–" : fmt(t.p, 3), "The chance of a χ² this large if the model is right."));
    }
    res.replaceChildren(...out.slice(0, 4));
    notes.replaceChildren(...r.notes.map(n => h("div", null, "• " + n)));
    table.replaceChildren(h("section", { class: "card" }, h("header", null, h("h2", null, "All models on these readings"), info("Every model is fitted each time. The lowest BIC is the best balance of fit and simplicity. A difference above 6 is strong evidence.")),
      h("div", { class: "scroll" }, h("table", { class: "t w" }, h("thead", null, h("tr", null, ["Model", "α", "χ² / dof", "p", "ΔBIC", "Compare"].map((c, i) => h("th", { class: i && i < 5 ? "n" : "" }, c)))),
        h("tbody", null, r.table.map(m => {
          const p = m.params || {}, x = p.q ? "q = " + pm(...p.q) : p.nu_t ? "νt = " + pm(p.nu_t[0] * kf, p.nu_t[1] * kf, " " + u.freq) : p.nu_b ? "νb = " + pm(p.nu_b[0] * kf, p.nu_b[1] * kf, " " + u.freq) : p.S_th ? "thermal " + pm(p.S_th[0] * ks, p.S_th[1] * ks, su) : "";
          return h("tr", { class: "pick " + (m.key === r.shown ? "on" : ""), onclick: () => { F.model = m.key; paintFit(); draw(); } }, h("td", null, m.name, m.key === r.best ? h("b", null, "  ★ best") : ""),
            m.ok ? [h("td", { class: "n" }, p.alpha ? pm(...p.alpha) : "–", x ? h("div", { class: "muted" }, x) : ""), h("td", { class: "n" }, `${fmt(m.chi2)} / ${m.dof}`), h("td", { class: "n" }, m.p == null ? "–" : fmt(m.p, 2)), h("td", { class: "n" }, m.dbic == null ? "–" : fmt(m.dbic, 3))] : h("td", { colspan: 4, class: "muted" }, m.status),
            h("td", { onclick: e => e.stopPropagation() }, m.ok && m.key !== r.shown && h("input", { type: "checkbox", "aria-label": "Draw " + m.name + " too", checked: F.compare.includes(m.key), onchange: e => { F.compare = F.compare.filter(k => k !== m.key); if (e.target.checked) F.compare.push(m.key); draw(); } })));
        }))))));
  }

  // ------------------------------------------------------------ data card
  let tab = "type";
  function rowsTable() {
    const t = h("table", { class: "edit" }, h("colgroup", null, ["24px", "", "64px", "62px", "54px", "24px", "26px", "24px"].map(w => h("col", { style: w ? { width: w } : null }))),
      h("thead", null, h("tr", null, h("th", { "data-tip": "Use this reading in the fit" }, ""), h("th", null, "Survey"), h("th", null, "ν"), h("th", null, "S"), h("th", null, "σ"), h("th", { "data-tip": "Tick for an upper limit. It is drawn as an arrow and not fitted." }, "<"), h("th", null, ""), h("th", null, ""))));
    const b = h("tbody");
    const cell = (r, k, i, j, ph) => h("input", { value: r[k] ?? "", placeholder: ph, spellcheck: false, autocomplete: "off", "aria-label": `${k} row ${i + 1}`, "data-c": `${i}-${j}`, oninput: e => { r[k] = e.target.value; if (i === S.rows.length - 1) { S.rows.push(blank()); addRow(S.rows.length - 1); } mark(e.target, k); draw(); },
      onkeydown: e => { const d = { Enter: [1, 0], ArrowDown: [1, 0], ArrowUp: [-1, 0] }[e.key]; if (d) { e.preventDefault(); $(`[data-c="${i + d[0]}-${j}"]`, b)?.focus(); } }, onpaste: e => paste(e, i, j) });
    const mark = (el, k) => k !== "label" && el.classList.toggle("bad", !!el.value.trim() && !/^[<≤]?\s*[-−+]?[\d.,]+(e[-+]?\d+)?$/i.test(el.value.trim()));
    const addRow = i => {
      const r = S.rows[i];
      b.append(h("tr", { class: r.use === false ? "off" : "" }, h("td", { class: "c" }, h("input", { type: "checkbox", checked: r.use !== false, "aria-label": "Use row " + (i + 1), onchange: e => { r.use = e.target.checked; e.target.closest("tr").classList.toggle("off", !r.use); draw(); } })),
        h("td", null, cell(r, "label", i, 0, "")), h("td", null, cell(r, "nu", i, 1, S.units.freq)), h("td", null, cell(r, "S", i, 2, S.units.flux.replace("u", "µ"))), h("td", null, cell(r, "e", i, 3, "")),
        h("td", { class: "c" }, h("input", { type: "checkbox", checked: r.limit, "aria-label": "Upper limit row " + (i + 1), onchange: e => { r.limit = e.target.checked; draw(); } })),
        h("td", { class: "c" }, h("button", { class: "dot", type: "button", style: { background: r.color || "#c9d3e2" }, "aria-label": "Colour and marker", "data-tip": "Colour and marker of this point", onclick: e => look(e.currentTarget, r) })),
        h("td", { class: "c" }, h("button", { class: "x", type: "button", "aria-label": "Remove row " + (i + 1), onclick: () => { S.rows.splice(i, 1); if (!S.rows.length) S.rows.push(blank()); paintData(); draw(); } }, "×"))));
    };
    S.rows.forEach((_, i) => addRow(i));
    t.append(b);
    return h("div", { class: "tscroll" }, t);
  }
  function look(at, r) {
    $(".pop")?.remove();
    const p = h("div", { class: "pop" }, field("Colour", h("input", { type: "color", value: r.color || "#257de0", oninput: e => { r.color = e.target.value; at.style.background = r.color; draw(); } })),
      field("Marker", select([["", "Automatic"], ...APP.info.markers.map(m => [m, MARK[m] || m])], r.marker || "", v => { r.marker = v || null; draw(); })),
      h("div", { class: "row" }, btn("Automatic", () => { r.color = r.marker = null; at.style.background = "#c9d3e2"; p.remove(); draw(); }, "s"), btn("Done", () => p.remove(), "s p")));
    const b = at.getBoundingClientRect(), m = $("#main").getBoundingClientRect();
    Object.assign(p.style, { left: b.left - m.left + "px", top: b.bottom - m.top + $("#main").scrollTop + 6 + "px" });
    $("#main").style.position = "relative"; $("#main").append(p); $("input", p).focus();
    const away = e => { if (!p.contains(e.target) && e.target !== at) { p.remove(); removeEventListener("pointerdown", away); } };
    addEventListener("pointerdown", away);
    p.onkeydown = e => e.key === "Escape" && p.remove();
  }
  async function paste(e, i, j) {
    const t = e.clipboardData.getData("text");
    if (!/[\t\n]/.test(t.trim())) return;
    e.preventDefault();
    const lines = t.replace(/\r/g, "").split("\n").filter(l => l.trim()), keys = ["label", "nu", "S", "e"];
    const head = /[a-z]{2,}/i.test(lines[0].split("\t").slice(1).join(""));
    if (head || !/\t/.test(t) || (i === 0 && j === 0)) return load(t);
    lines.forEach((l, a) => { const r = S.rows[i + a] ||= blank(); l.split("\t").forEach((v, k) => { if (keys[j + k]) r[keys[j + k]] = v.trim(); }); });
    S.rows.push(blank()); paintData(); draw();
  }
  const put_rows = d => {
    S.rows = d.rows.map(r => ({ ...blank(), label: r.label || "", nu: String(r.nu), S: String(r.S), e: r.e == null ? "" : String(r.e), limit: r.limit })); S.rows.push(blank());
    S.units = { ...S.units, ...d.units }; if (d.name) S.name = d.name;
    tab = "type"; paintData(); draw(); toast(`${d.rows.length} readings loaded.` + (d.notes.length ? " " + d.notes.join(" ") : ""));
  };
  const load = guard(async t => put_rows(await api("/api/single/parse", { text: t })));
  const loadFile = guard(async f => {
    if (/\.sis\.json$|\.json$/i.test(f.name)) return session(JSON.parse(await f.text()));
    put_rows(await put("/api/single/file?name=" + encodeURIComponent(f.name), f)); if (!S.name) { S.name = f.name.replace(/\.[^.]+$/, ""); paintData(); draw(); }
  });
  function session(d) { if (!d?.rows || !d.fit) throw new Error("This is not a saved session."); Object.assign(S, { ...newSingle(APP), ...d }); APP.go("single", true); toast("Session opened."); }
  function demo() { S.rows = structuredClone(DEMO); S.rows.push(blank()); S.name = "Example planetary nebula"; S.units = { freq: "GHz", flux: "mJy" }; paintData(); draw(); }
  const pickFile = () => h("input", { type: "file", accept: ".csv,.tsv,.txt,.dat,.xlsx,.xls,.ods,.fits,.fit,.vot,.xml,.ecsv,.parquet,.json", onchange: e => e.target.files[0] && loadFile(e.target.files[0]) }).click();

  function paintData() {
    const units = () => h("div", { class: "grid g2" }, field("Frequency unit", select(["GHz", "MHz", "kHz", "Hz"], S.units.freq, v => { S.units.freq = v; paintData(); draw(); })), field("Flux unit", select([["mJy", "mJy"], ["uJy", "µJy"], ["Jy", "Jy"]], S.units.flux, v => { S.units.flux = v; paintData(); draw(); })));
    const area = h("textarea", { placeholder: "Survey   Freq(GHz)   S(mJy)   err\nASKAP    0.944       12.5     0.6\nATCA     2.1         9.1      0.55\n\nTabs, commas, semicolons or spaces.\nWith or without a header." });
    const body = { type: () => [field("Source name", text(S.name, v => { S.name = v; draw(); }, { placeholder: "used as the title" })), rowsTable(), units()],
      paste: () => [area, btn("Use this data", () => load(area.value), "p")],
      file: () => [dropZone(loadFile, pickFile, "Drop a file here", "Excel, CSV, text, FITS, VOTable, Parquet"), h("p", { class: "small muted" }, "Columns and units are found for you.")] }[tab]();
    dataBox.replaceChildren(h("section", { class: "card", id: "data-card" }, h("header", null, h("h2", null, "Data"), h("span", { class: "sp" }), btn("Example", demo, "s"), btn("Clear", () => { const n = newSingle(APP); S.rows = n.rows; S.name = ""; paintData(); draw(); }, "s")),
      h("div", { class: "grid" }, seg([["type", "Type"], ["paste", "Paste"], ["file", "File"]], tab, v => { tab = v; paintData(); }), ...body)));
  }

  // ------------------------------------------------------------ fit card
  const fitBox = h("div");
  function paintFit() {
    const m = models.find(x => x.key === F.model), nuF = { Hz: 1e-6, kHz: 1e-3, MHz: 1, GHz: 1e3 }[S.units.freq];
    fitBox.replaceChildren(h("section", { class: "card", id: "fit-card" }, h("header", null, h("h2", null, "Fit")), h("div", { class: "grid" },
      field("Model", select([["auto", "Best model, by BIC"], ...models.map(x => [x.key, x.name])], F.model, v => { F.model = v; paintFit(); draw(); })),
      m ? h("div", null, h("img", { src: `/api/formula/${m.key}.svg`, alt: m.formula, style: { maxWidth: "100%", height: "24px", objectFit: "contain", objectPosition: "left" } }), h("p", { class: "small muted" }, m.use)) : h("p", { class: "small muted" }, "All eight models are fitted. The lowest BIC wins."),
      h("div", { class: "grid g2" }, field(`Reference ν₀ (${S.units.freq})`, number(+(F.nu0 / nuF).toPrecision(8), v => { if (v > 0) { F.nu0 = v * nuF; draw(); } }), "The flux and local slope are given here. It never changes α of a power law."),
        field("Fit space", select([["flux", "Flux"], ["log", "Log-log"]], F.space, v => { F.space = v; draw(); }), "Flux: least squares on S, the unbiased choice for Gaussian noise.\nLog-log: a straight-line fit of ln S. Slightly biased below a signal-to-noise of about 10."),
        field("Parameter errors", select([["absolute", "As given"], ["scaled", "Scaled by χ²"], ["inflate", "Scale up only"]], F.errors, v => { F.errors = v; draw(); }), "As given: trust your flux errors.\nScaled: multiply by √(χ²/dof), like SciPy's default.\nScale up only: do that only when χ²/dof is above 1."),
        field("Calibration error (%)", number(F.cal, v => { F.cal = v || 0; draw(); }), "Added in quadrature to every error."),
        field("If σ is empty (%)", number(F.default_err, v => { F.default_err = v || 0; draw(); }), "Used for readings without an error."),
        field("Frequency error (%)", number(F.nu_err, v => { F.nu_err = v || 0; draw(); }), "For wide bands. The power law then uses York et al. (2004), with errors on both axes.")))));
  }

  const page = h("div", { style: { display: "contents" } }, stepBox,
    h("div", { class: "head" }, title, h("span", { class: "sp" }), btn("Open", pickFile, "", { "data-tip": "A data file or a saved session" }), btn("Save session", () => { saveText((S.name || "session").replace(/[^\w.+-]+/g, "_") + ".sis.json", JSON.stringify(S, null, 1)); toast("Session saved."); }), btn("Next step", () => go(Math.min(step + 1, 3)), "p")),
    h("div", { class: "bench" }, h("div", { class: "col" }, dataBox, fitBox),
      h("div", { class: "col" }, h("section", { class: "card" }, res, fig.el, notes), table),
      h("div", { class: "col" }, stylePanel(APP, S.style, draw, "sed"), downloadPanel(APP, "Download", "/api/single/download", () => S, [["LaTeX table", "tex"], ["Data (CSV)", "csv"]]))));
  page.addEventListener("dragover", e => e.preventDefault());
  page.addEventListener("drop", e => { e.preventDefault(); if (e.dataTransfer.files[0]) loadFile(e.dataTransfer.files[0]); });
  page.next = () => go(Math.min(step + 1, 3));
  paintData(); paintFit(); paintSteps(); empty(); draw();
  return page;
}

export function dropZone(onfile, pick, big, small) {
  const z = h("div", { class: "drop", role: "button", tabindex: 0, onclick: pick, onkeydown: e => (e.key === "Enter" || e.key === " ") && pick() }, h("b", null, big), h("span", { class: "muted" }, small), h("span", { class: "btn" }, "Choose a file"));
  for (const t of ["dragenter", "dragover"]) z.addEventListener(t, e => { e.preventDefault(); z.classList.add("over"); });
  for (const t of ["dragleave", "drop"]) z.addEventListener(t, () => z.classList.remove("over"));
  z.addEventListener("drop", e => { e.preventDefault(); e.stopPropagation(); if (e.dataTransfer.files[0]) onfile(e.dataTransfer.files[0]); });
  return z;
}
