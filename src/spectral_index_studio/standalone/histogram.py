from ._style import *  # noqa: F401,F403  (written in full in the downloaded script)
from ._style import dress, new_figure, np, pm, setup, words
# ---------------------------------------------------------------- histogram
CLASS_COLORS = ["#0f4a96", "#338ced", "#a7adb8", "#f47230"]
CLASS_NAMES = ["Ultra-steep", "Steep", "Flat", "Inverted"]


def bin_edges(x, bins, lo, hi):
    """A number of bins, a bin width such as "w0.05", or a rule: auto, fd, scott, sturges, sqrt."""
    if isinstance(bins, str) and bins.startswith("w"):
        w = float(bins[1:])
        k0, k1 = int(np.floor(lo / w + 1e-9)), int(np.ceil(hi / w - 1e-9))
        return w * np.arange(k0, max(k1, k0 + 1) + 1)
    e = np.histogram_bin_edges(x, bins=bins, range=(lo, hi))
    return e if len(e) <= 2001 else np.linspace(lo, hi, 2001)


def statistics(x):
    """Numbers for the values inside the plotted range."""
    q16, med, q84 = np.percentile(x, [16, 50, 84])
    sd = np.std(x, ddof=1) if len(x) > 1 else np.nan
    return {"n": len(x), "mean": np.mean(x), "sd": sd, "sem": sd / np.sqrt(len(x)), "median": med, "q16": q16, "q84": q84,
            "robust_sd": 1.4826 * np.median(np.abs(x - med))}


def make_figure(DATA, PLOT, STYLE):
    st = setup(STYLE)
    x = np.asarray(DATA["value"], float)
    good = np.isfinite(x)
    group = np.asarray(DATA["group"])[good] if DATA.get("group") is not None else None
    x = x[good]
    if len(x) == 0:
        raise ValueError("there are no values to plot")
    # automatic range: almost everything, but a few wild values may not squeeze the rest
    q = np.percentile(x, [0.1, 16, 50, 84, 99.9])
    lo = PLOT.get("min") if PLOT.get("min") is not None else max(q[0], q[2] - 5 * (q[2] - q[1])) if q[2] > q[1] else q[0]
    hi = PLOT.get("max") if PLOT.get("max") is not None else min(q[4], q[2] + 5 * (q[3] - q[2])) if q[3] > q[2] else q[4]
    if not hi > lo:
        lo, hi = lo - 0.5, lo + 0.5
    keep = (x >= lo) & (x <= hi)
    if not keep.any():
        raise ValueError("no values fall inside the chosen range")
    inside = x[keep]
    edges = bin_edges(inside, PLOT.get("bins", "fd"), lo, hi)
    width, mid = np.diff(edges), (edges[1:] + edges[:-1]) / 2
    norm = PLOT.get("scale", "count")                         # count, density or fraction
    cum = PLOT.get("cumulative", False)

    def heights(v, total):
        c = np.histogram(v, edges)[0].astype(float)
        h = np.cumsum(c) if cum else c
        if norm == "fraction" or (norm == "density" and cum):
            h = h / total
        elif norm == "density":
            h = h / (total * width)
        return h, c

    fig = new_figure(st, PLOT.get("title", ""))
    ax = fig.add_subplot()
    h, counts = heights(inside, len(inside))
    gap = dict(edgecolor=st["background"], linewidth=0.8 if len(mid) < 90 else 0.0)
    if group is not None:
        names = PLOT.get("groups") or list(dict.fromkeys(group[keep].tolist()))[:6]
        for i, g in enumerate(names):
            v = inside[group[keep] == g]
            hh, _ = heights(v, max(len(v), 1))
            color = st["palette"][i % len(st["palette"])]
            ax.stairs(hh, edges, color=color, lw=st["line_width"], label=f"{g} ({len(v):,})", zorder=3)
            ax.stairs(hh, edges, color=color, fill=True, alpha=0.13, zorder=2)
    elif PLOT.get("class_limits"):
        k = np.searchsorted(PLOT["class_limits"], mid, side="right")
        ax.bar(mid, h, width, color=[CLASS_COLORS[i] for i in k], zorder=2, **gap)
        for i in sorted(set(k.tolist())):
            ax.bar(np.nan, np.nan, color=CLASS_COLORS[i], label=CLASS_NAMES[i])
    else:
        ax.bar(mid, h, width, color=st["color"], zorder=2, **gap)

    s = {**statistics(inside), "outside": int(len(x) - len(inside))}
    grid = np.linspace(edges[0], edges[-1], 500)
    unit = {"count": len(inside) * np.mean(width), "fraction": np.mean(width), "density": 1.0}[norm]
    if PLOT.get("gauss") in ("robust", "plain") and not cum and group is None and s["sd"] > 0:
        m, sd = (s["median"], s["robust_sd"]) if PLOT["gauss"] == "robust" else (s["mean"], s["sd"])
        if sd > 0:
            ax.plot(grid, unit * np.exp(-0.5 * ((grid - m) / sd) ** 2) / (sd * np.sqrt(2 * np.pi)),
                    color=st["line_color"], lw=st["line_width"], ls=st["line_style"], zorder=4,
                    label=f"Gaussian, $\\sigma$ = {sd:.3f}")
    if PLOT.get("kde") and not cum and group is None and s["sd"] > 0:
        # kernel density from a fine histogram: exact enough and fast for millions
        fine = np.linspace(edges[0], edges[-1], 2049)
        c = np.histogram(inside, fine)[0] / (len(inside) * (fine[1] - fine[0]))
        bw = 0.9 * min(s["sd"], (s["q84"] - s["q16"]) / 2 or s["sd"]) * len(inside) ** -0.2
        z = np.arange(-1023, 1024) * (fine[1] - fine[0])
        ker = np.exp(-0.5 * (z / bw) ** 2)
        d = np.convolve(c, ker / ker.sum(), "same") if ker.sum() > 0 else c
        ax.plot((fine[1:] + fine[:-1]) / 2, unit * d, color="#f47230", lw=st["line_width"], zorder=4, label="Smoothed density")
    if PLOT.get("median", True) and group is None:
        ax.axvline(s["median"], color=st["ink"], lw=1.2, ls=(0, (4, 3)), zorder=5, label=f"Median ${s['median']:.3f}$")
    for v in PLOT.get("lines") or []:
        ax.axvline(v, color=st["muted"], lw=1.0, ls=":", zorder=5)
        ax.annotate(f"{v:g}", (v, 1), xycoords=("data", "axes fraction"), xytext=(3, -4), textcoords="offset points",
                    va="top", fontsize=st["size_text"] * 0.9, color=st["muted"])

    if PLOT.get("log"):
        ax.set_yscale("log")
        low = h[h > 0].min() if (h > 0).any() else 1
        ax.set_ylim(low * 0.6, None)
    else:
        ax.set_ylim(0, (np.nanmax(h) if group is None else ax.dataLim.y1) * (1.3 if PLOT.get("class_limits") or group is not None else 1.14) or 1)
    ax.set_xlim(st["xmin"] if st["xmin"] is not None else edges[0], st["xmax"] if st["xmax"] is not None else edges[-1])
    if st["ymax"] is not None:
        ax.set_ylim(top=st["ymax"])
    dress(ax, st)
    ax.grid(False, axis="x")
    ax.set_xlabel(words(st, "xlabel", PLOT.get("xlabel", "Spectral index $\\alpha$  ($S_\\nu \\propto \\nu^{\\alpha}$)")))
    auto = {"count": "Number of sources", "fraction": "Fraction of sources", "density": "Probability density"}[norm]
    ax.set_ylabel(words(st, "ylabel", ("Cumulative " + auto[0].lower() + auto[1:]) if cum else auto))
    # text goes to the emptier side
    right = np.sum(h[len(h) * 2 // 3:]) <= np.sum(h[:max(len(h) // 3, 1)])
    if cum:
        right = False
    if st["note"] != "none" and group is None:
        t = (f"$N$ = {s['n']:,}\nmean {pm(s['mean'], s['sem'])}\n"
             f"median ${s['median']:.3f}^{{+{s['q84'] - s['median']:.3f}}}_{{-{s['median'] - s['q16']:.3f}}}$")
        side = {"upper left": False, "upper right": True}.get(st["note"], right)
        ax.annotate(t, (1 if side else 0, 1), xycoords="axes fraction", xytext=(-10 if side else 10, -10),
                    textcoords="offset points", ha="right" if side else "left", va="top", linespacing=1.55, zorder=6)
        right = not side
    if st["legend"] != "none" and ax.get_legend_handles_labels()[0]:
        ax.legend(loc=st["legend"] if st["legend"] != "best" else "upper right" if right else "upper left", labelspacing=0.35)
    fig.sis = {"axes": ax, "edges": edges, "counts": counts, "heights": h, "stats": s}
    return fig
