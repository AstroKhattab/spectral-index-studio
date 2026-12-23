# ---------------------------------------------------------------- shared look
import numpy as np
import matplotlib
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedFormatter, FixedLocator, LogLocator, MaxNLocator, NullFormatter

DEFAULT_STYLE = {
    # words ("" = automatic, "-" = leave out)
    "header": "", "title": "", "subtitle": "", "footer": "", "xlabel": "", "ylabel": "",
    "title_align": "left",
    # fonts
    "font": "STIXGeneral", "size_title": 14, "size_subtitle": 10.5, "size_label": 13,
    "size_tick": 11, "size_text": 10.5, "bold_title": True,
    # page
    "width": 6.0, "height": 5.0, "background": "#ffffff", "ink": "#191919", "muted": "#666666",
    # axes
    "grid": True, "grid_color": "#e6e8ec", "minor_ticks": True, "ticks_in": True, "box": True,
    "xmin": None, "xmax": None, "ymin": None, "ymax": None,
    # marks
    "color": "#257de0", "line_color": "#191919", "line_width": 1.8, "line_style": "-",
    "band": 1, "band_color": "#257de0", "band_alpha": 0.18,
    "marker": "o", "marker_size": 7.5, "color_by_label": True,
    "palette": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
    "legend": "best", "note": "best",
}
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "p", "h", "<", ">", "*", "d", "8"]


def setup(style):
    """Merge with the defaults and set fonts. Returns the complete style."""
    st = {**DEFAULT_STYLE, **style}
    serif = any(w in st["font"] for w in ("STIX", "Times", "Serif", "Roman", "Georgia", "Palatino",
                                          "Charter", "Baskerville", "cmr"))
    plt.rcParams.update({
        "font.family": [st["font"], "STIXGeneral" if serif else "DejaVu Sans", "DejaVu Sans"],
        "mathtext.fontset": ("cm" if st["font"].startswith("cmr") else "stix" if serif else
                             "dejavusans" if "DejaVu" in st["font"] else "stixsans"),
        "axes.formatter.use_mathtext": True, "axes.unicode_minus": True,
        "text.color": st["ink"], "axes.labelcolor": st["ink"], "axes.edgecolor": st["ink"],
        "xtick.color": st["ink"], "ytick.color": st["ink"], "axes.linewidth": 0.9,
        "font.size": st["size_text"], "axes.labelsize": st["size_label"],
        "xtick.labelsize": st["size_tick"], "ytick.labelsize": st["size_tick"],
        "legend.fontsize": st["size_text"], "legend.frameon": False,
        "pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "path", "svg.hashsalt": "sis",
        "figure.dpi": 100, "savefig.dpi": 100,
    })
    return st


def words(st, key, automatic=""):
    v = st.get(key) or ""
    return "" if v.strip() == "-" else (v or automatic)


def new_figure(st, title="", subtitle=""):
    """A figure whose header, title, subtitle and footer never touch the axes."""
    fig = plt.figure(figsize=(st["width"], st["height"]), facecolor=st["background"])
    H, y = st["height"] * 72.0, st["height"] * 72.0 - 6
    left = st["title_align"] == "left"
    x, ha = (0.02, "left") if left else (0.5, "center")
    for key, auto, size, weight, color in (
            ("header", "", st["size_text"] * 0.92, "normal", st["muted"]),
            ("title", title, st["size_title"], "bold" if st["bold_title"] else "normal", st["ink"]),
            ("subtitle", subtitle, st["size_subtitle"], "normal", st["muted"])):
        text = words(st, key, auto)
        if text:
            fig.text(x, y / H, text, ha=ha, va="top", fontsize=size, fontweight=weight, color=color)
            y -= size * 1.42 * (1 + text.count("\n"))
    bottom = 4.0
    text = words(st, "footer")
    if text:
        size = st["size_text"] * 0.85
        fig.text(x, bottom / H, text, ha=ha, va="bottom", fontsize=size, color=st["muted"])
        bottom += size * 1.45 * (1 + text.count("\n"))
    fig.set_layout_engine("constrained", rect=(0, bottom / H, 1, (y - bottom) / H), w_pad=0.06, h_pad=0.04)
    return fig


def dress(ax, st):
    ax.set_facecolor(st["background"])
    ax.set_axisbelow(True)
    if st["grid"]:
        ax.grid(True, which="major", color=st["grid_color"], lw=0.7)
    side = st["box"]
    ax.spines[["top", "right"]].set_visible(side)
    d = "in" if st["ticks_in"] else "out"
    ax.tick_params(which="major", direction=d, length=5.5, width=0.9, top=side, right=side)
    ax.tick_params(which="minor", direction=d, length=3, width=0.7, top=side, right=side)
    if st["minor_ticks"] and ax.get_xscale() == "linear":
        ax.xaxis.set_minor_locator(matplotlib.ticker.AutoMinorLocator())
    if st["minor_ticks"] and ax.get_yscale() == "linear":
        ax.yaxis.set_minor_locator(matplotlib.ticker.AutoMinorLocator())


def log_axis(axis, lo, hi, minor=True, labels=True):
    """Readable log ticks: 0.2, 0.5, 1, 2, 5 ... on short axes, powers of ten on long ones."""
    span = np.log10(hi / lo)
    steps = (1, 2, 3, 4, 5, 6, 7, 8, 9) if span < 0.7 else (1, 2, 5) if span < 2.1 else (1,)
    e = range(int(np.floor(np.log10(lo))) - 1, int(np.ceil(np.log10(hi))) + 1)
    t = [s * 10.0 ** k for k in e for s in steps if lo <= s * 10.0 ** k <= hi]
    if len(t) < 3:                                        # a very short axis: evenly spaced round numbers
        t = [v for v in MaxNLocator(5, steps=[1, 2, 2.5, 5, 10]).tick_values(lo, hi) if lo <= v <= hi]
    if span >= 5:
        t = t[::int(np.ceil(span / 6))]

    def name(v):
        if 1e-3 <= v < 1e5:
            return f"{v:g}"
        k = int(np.floor(np.log10(v) + 1e-9))
        m = v / 10.0 ** k
        return (f"$10^{{{k}}}$" if abs(m - 1) < 1e-6 else f"${m:g}\\times10^{{{k}}}$")
    axis.set_major_locator(FixedLocator(t))
    axis.set_major_formatter(FixedFormatter([name(v) for v in t]) if labels else NullFormatter())
    axis.set_minor_locator(LogLocator(subs=np.arange(2, 10), numticks=99) if minor else FixedLocator([]))
    axis.set_minor_formatter(NullFormatter())


def pm(v, e, unit=""):
    """Value ± error, rounded to two significant digits of the error."""
    if not np.isfinite(v):
        return "not defined"
    if not (np.isfinite(e) and e > 0):
        return f"${v:.4g}${unit}"
    big = max(abs(v), e)
    if big >= 1e5 or big < 1e-3:
        k = int(np.floor(np.log10(big)))
        d = max(0, 1 - int(np.floor(np.log10(e / 10.0 ** k))))
        return f"$({v / 10.0 ** k:.{d}f} \\pm {e / 10.0 ** k:.{d}f})\\times10^{{{k}}}${unit}"
    d = max(0, 1 - int(np.floor(np.log10(e))))
    return f"${v:.{d}f} \\pm {e:.{d}f}${unit}"
