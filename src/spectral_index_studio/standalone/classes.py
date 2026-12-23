from ._style import *  # noqa: F401,F403  (written in full in the downloaded script)
from ._style import new_figure, np, setup
# ---------------------------------------------------------------- share of each class
CLASS_COLORS = ["#0f4a96", "#338ced", "#a7adb8", "#f47230"]
CLASS_NAMES = ["Ultra-steep", "Steep", "Flat", "Inverted"]


def make_figure(DATA, PLOT, STYLE):
    st = setup(STYLE)
    a = np.asarray(DATA["value"], float)
    a = a[np.isfinite(a)]
    if len(a) == 0:
        raise ValueError("there are no values to plot")
    lim = PLOT["class_limits"]
    n = np.bincount(np.searchsorted(lim, a, side="right"), minlength=4)
    rule = [f"$\\alpha < {lim[0]:g}$", f"${lim[0]:g}$ to ${lim[1]:g}$", f"${lim[1]:g}$ to ${lim[2]:g}$", f"$\\alpha \\geq {lim[2]:g}$"]
    fig = new_figure(st, PLOT.get("title", ""))
    ax, tx = fig.subplots(1, 2, width_ratios=[1.15, 1])
    ax.pie(np.maximum(n, 1e-9), colors=CLASS_COLORS, startangle=90, counterclock=False, radius=1.15,
           wedgeprops=dict(width=0.36, edgecolor=st["background"], linewidth=2))
    ax.text(0, 0.06, f"{len(a):,}", ha="center", va="center", fontsize=st["size_title"] * 1.35, fontweight="bold")
    ax.text(0, -0.2, "sources", ha="center", va="center", color=st["muted"], fontsize=st["size_text"])
    tx.axis("off")
    tx.set_xlim(0, 1)
    tx.set_ylim(0, 1)
    for i in range(4):
        y = 0.86 - i * 0.235
        tx.plot(0.03, y, "s", ms=9, color=CLASS_COLORS[i])
        tx.text(0.12, y, CLASS_NAMES[i], va="center", fontsize=st["size_label"], fontweight="bold")
        tx.text(0.12, y - 0.085, f"{n[i]:,}  ({100 * n[i] / len(a):.1f}%)   {rule[i]}", va="center", color=st["muted"], fontsize=st["size_text"])
    fig.sis = {"axes": ax, "counts": n}
    return fig
