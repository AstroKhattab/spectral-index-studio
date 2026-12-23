from ._style import *  # noqa: F401,F403  (written in full in the downloaded script)
from ._style import dress, new_figure, np, setup, words
# ---------------------------------------------------------------- who has which reading
from matplotlib.ticker import MaxNLocator


def make_figure(DATA, PLOT, STYLE):
    st = setup(STYLE)
    names, n = list(DATA["bands"]), np.asarray(DATA["count"], float)
    per, total = np.asarray(DATA["per_source"], float), float(PLOT["total"])
    fig = new_figure(st, PLOT.get("title", ""))
    ax, bx = fig.subplots(1, 2, width_ratios=[1.25, 1])
    y = np.arange(len(names))[::-1]
    ax.barh(y, np.full(len(n), 100.0), 0.62, color=st["grid_color"], zorder=1)
    ax.barh(y, 100 * n / total, 0.62, color=st["color"], zorder=2)
    if len(names) <= 25:
        for yi, v in zip(y, n):
            ax.annotate(f"{int(v):,}", (100, yi), xytext=(5, 0), textcoords="offset points", va="center",
                        fontsize=st["size_text"] * 0.92, color=st["muted"], annotation_clip=False)
    ax.set_yticks(y, names)
    ax.set_xlim(0, 100)
    ax.set_xlabel(words(st, "xlabel", "Sources with this reading (%)"))
    k = np.arange(len(per))
    bx.bar(k, per, 0.78, color=[st["muted"] if i < 2 else st["color"] for i in k], zorder=2)
    bx.set_xlabel("Readings per source")
    bx.set_ylabel(words(st, "ylabel", "Number of sources"))
    bx.xaxis.set_major_locator(MaxNLocator(integer=True, nbins=10))
    st = {**st, "minor_ticks": False, "box": False}
    for a in (ax, bx):
        dress(a, st)
        a.tick_params(which="both", length=0 if a is ax else 3.5)
    ax.grid(False)
    bx.grid(False, axis="x")
    fig.sis = {"axes": bx}
    return fig
