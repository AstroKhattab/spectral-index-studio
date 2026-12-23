from ._style import *  # noqa: F401,F403  (written in full in the downloaded script)
from ._style import dress, log_axis, matplotlib, new_figure, np, setup, words
# ---------------------------------------------------------------- two columns against each other
from matplotlib.colors import LinearSegmentedColormap, LogNorm
from matplotlib.patheffects import withStroke
from scipy.stats import spearmanr

BLUES = LinearSegmentedColormap.from_list("sis_blue", ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])


def make_figure(DATA, PLOT, STYLE):
    st = setup(STYLE)
    x, y = np.asarray(DATA["x"], float), np.asarray(DATA["y"], float)
    logx, logy = PLOT.get("logx", False), PLOT.get("logy", False)
    good = np.isfinite(x) & np.isfinite(y) & ((x > 0) | (not logx)) & ((y > 0) | (not logy))
    c = np.asarray(DATA["color"], float) if DATA.get("color") is not None else None
    if c is not None:
        good &= np.isfinite(c)
        c = c[good]
    ex, ey = (np.asarray(DATA[k], float)[good] if DATA.get(k) is not None else None for k in ("ex", "ey"))
    x, y = x[good], y[good]
    if len(x) == 0:
        raise ValueError("there are no pairs of values to plot")

    def limits(v, log, a, b):
        lo, hi = np.percentile(v, [0.05, 99.95]) if len(v) > 2000 else (v.min(), v.max())
        if log:
            pad = (hi / lo) ** 0.05 if hi > lo else 1.5
            lo, hi = lo / pad, hi * pad
        else:
            pad = 0.05 * (hi - lo) or 0.5
            lo, hi = lo - pad, hi + pad
        return (lo if a is None else a), (hi if b is None else b)

    x0, x1 = limits(x, logx, st["xmin"], st["xmax"])
    y0, y1 = limits(y, logy, st["ymin"], st["ymax"])
    fig = new_figure(st, PLOT.get("title", ""))
    if PLOT.get("marginals", True):
        gs = fig.add_gridspec(2, 2, width_ratios=[5, 1], height_ratios=[1, 4.4], wspace=0.0, hspace=0.0)
        ax = fig.add_subplot(gs[1, 0])
        tx, ty = fig.add_subplot(gs[0, 0], sharex=ax), fig.add_subplot(gs[1, 1], sharey=ax)
    else:
        ax, tx, ty = fig.add_subplot(), None, None
    ax.set_xscale("log" if logx else "linear")
    ax.set_yscale("log" if logy else "linear")

    mode = PLOT.get("mode", "auto")
    if mode == "auto":
        mode = "density" if len(x) > 4000 and c is None else "points"
    if mode == "density":
        ext = [np.log10(v) if lg else v for v, lg in ((x0, logx), (x1, logx), (y0, logy), (y1, logy))]
        inside = (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
        hb = ax.hexbin(x[inside], y[inside], gridsize=PLOT.get("cells", 60), xscale="log" if logx else "linear",
                       yscale="log" if logy else "linear", extent=ext, cmap=BLUES, norm=LogNorm(), mincnt=1,
                       linewidths=0.15, zorder=2)
        cb = fig.colorbar(hb, ax=[a for a in (ax, ty) if a is not None], pad=0.015, aspect=32, shrink=0.98)
        cb.set_label("Sources per cell")
        cb.outline.set_visible(False)
    else:
        size = PLOT.get("size") or float(np.clip(3000 / len(x), 2.5, 34))
        if len(x) <= 600 and (ex is not None or ey is not None):
            ax.errorbar(x, y, yerr=None if ey is None else np.nan_to_num(ey), xerr=None if ex is None else np.nan_to_num(ex),
                        fmt="none", ecolor=st["muted"], elinewidth=0.7, alpha=0.6, zorder=2)
        sc = ax.scatter(x, y, s=size, c=st["color"] if c is None else c, cmap=None if c is None else BLUES,
                        alpha=0.85 if len(x) < 3000 else 0.45, lw=0.4 if size > 8 else 0, edgecolors=st["background"],
                        rasterized=len(x) > 3000, zorder=3,
                        **({} if c is None else dict(vmin=np.percentile(c, 2), vmax=np.percentile(c, 98))))
        if c is not None:
            cb = fig.colorbar(sc, ax=[a for a in (ax, ty) if a is not None], pad=0.015, aspect=32, shrink=0.98)
            cb.set_label(PLOT.get("color_label", ""))
            cb.outline.set_visible(False)

    if PLOT.get("trend", True) and len(x) >= 40:
        k = int(np.clip(len(x) // 40, 4, 14))
        order = np.argsort(x, kind="stable")
        parts = np.array_split(order, k)
        px = [np.median(x[p]) for p in parts]
        q = np.array([np.percentile(y[p], [16, 50, 84]) for p in parts])
        ax.plot(px, q[:, 1], "-o", color=st["line_color"], ms=4.5, lw=st["line_width"], mec=st["background"], mew=0.8,
                zorder=5, label="Running median")
        ax.plot(px, q[:, 0], "--", color=st["line_color"], lw=1.0, zorder=5, label="16th and 84th percentile")
        ax.plot(px, q[:, 2], "--", color=st["line_color"], lw=1.0, zorder=5)
    if PLOT.get("one_to_one"):
        lo, hi = min(x0, y0), max(x1, y1)
        ax.plot([lo, hi], [lo, hi], color=st["muted"], lw=1.1, ls="-", zorder=4, label="No curvature")
        ax.axhline(0, color=st["muted"], lw=0.8, ls=":", zorder=4)
        ax.axvline(0, color=st["muted"], lw=0.8, ls=":", zorder=4)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    dress(ax, st)
    if logx:
        log_axis(ax.xaxis, x0, x1, st["minor_ticks"])
    if logy:
        log_axis(ax.yaxis, y0, y1, st["minor_ticks"])
    for a, v, lo, hi, lg, way in ((tx, x, x0, x1, logx, "vertical"), (ty, y, y0, y1, logy, "horizontal")):
        if a is None:
            continue
        e = np.geomspace(lo, hi, 46) if lg else np.linspace(lo, hi, 46)
        a.hist(v, e, orientation=way, color=st["color"], alpha=0.85, edgecolor=st["background"], lw=0.4)
        a.axis("off")
    ax.set_xlabel(words(st, "xlabel", PLOT.get("xlabel", "x")))
    ax.set_ylabel(words(st, "ylabel", PLOT.get("ylabel", "y")))
    if st["legend"] != "none" and ax.get_legend_handles_labels()[0]:
        ax.legend(loc=st["legend"], labelspacing=0.35)
    if st["note"] != "none":
        t = f"$N$ = {len(x):,}"
        if len(x) >= 10 and PLOT.get("spearman", True):
            r = spearmanr(x, y)
            t += f"\nSpearman $\\rho$ = {r.statistic:.3f},  $p$ = {r.pvalue:.1g}"
        ax.annotate(t, (0, 0), xycoords="axes fraction", xytext=(10, 10), textcoords="offset points",
                    linespacing=1.5, zorder=6, path_effects=[withStroke(linewidth=3, foreground=st["background"])])
    fig.sis = {"axes": ax, "x": x, "y": y, "index": np.flatnonzero(good), "mode": mode}
    return fig
