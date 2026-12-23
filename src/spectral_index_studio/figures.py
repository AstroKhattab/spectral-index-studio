"""Fast drawing for the gallery: small SED previews and printable contact sheets.

They use the results the catalogue fit already produced, so nothing is fitted twice.
"""
from __future__ import annotations

import io
import threading

import matplotlib

matplotlib.use("Agg")
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from .models import MODELS

LOCK = threading.RLock()          # matplotlib is not thread-safe
_thumb = {}


def draw_sed(ax, nu, S, e, used, model, theta, nu0, cov=None, title="", note="", fx=1e-3, color="#257de0", big=False):
    """One small SED on an existing log-log axes. ``nu`` in MHz."""
    good = np.isfinite(S) & (S > 0) & np.isfinite(nu) & (nu > 0)
    if good.any():
        x, y = nu[good] * fx, S[good]
        er = np.where(np.isfinite(e[good]), e[good], 0.0)
        x0, x1 = x.min() / 1.35, x.max() * 1.35
        lo, hi = np.maximum(y - er, 0.5 * y).min(), (y + er).max()
        pad = max((hi / lo) ** 0.13, 1.18)
        if theta is not None and np.isfinite(theta).all():
            g = np.geomspace(x0, x1, 60)
            f, d = MODELS[model].evaluate(g[None] / fx, theta[None], nu0)
            f = f[0]
            if cov is not None and np.isfinite(cov).all():
                b = np.sqrt(np.maximum(np.einsum("mi,ij,mj->m", d[0], cov, d[0]), 0))
                ax.fill_between(g, np.maximum(f - b, lo * 1e-3), f + b, color=color, alpha=0.16, lw=0, zorder=1)
            ax.plot(g, f, color="#191919", lw=1.3 if big else 1.1, zorder=2)
        u = used[good]
        ax.errorbar(x[u], y[u], yerr=[np.minimum(er[u], 0.99 * y[u]), er[u]], fmt="o", ms=4.6, color=color, mec="white", mew=0.6,
                    elinewidth=1, capsize=0, zorder=3)
        if (~u).any():
            ax.plot(x[~u], y[~u], "o", ms=4.4, mfc="white", mec="#8a94a6", mew=1, zorder=3)
        ax.set_xlim(x0, x1)
        ax.set_ylim(lo / pad, hi * pad)
    else:
        ax.text(0.5, 0.5, "no positive flux", transform=ax.transAxes, ha="center", va="center", color="#666666", fontsize=8)
    if title:
        ax.set_title(title, fontsize=8, loc="left", pad=3, color="#191919", fontweight="bold")
    if note:
        ax.text(0.97, 0.95, note, transform=ax.transAxes, ha="right", va="top", fontsize=8, color="#191919")


def _plain(ax):
    from matplotlib.ticker import FixedFormatter, FixedLocator, NullFormatter, NullLocator
    ax.set_xscale("log")
    ax.set_yscale("log")
    for axis, lim in ((ax.xaxis, ax.get_xlim()), (ax.yaxis, ax.get_ylim())):
        lo, hi = lim
        span = np.log10(hi / lo)
        for steps in ((1,), (1, 3), (1, 2, 5), (1, 2, 3, 5, 7), (1, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 9)):
            t = [s * 10.0 ** k for k in range(int(np.floor(np.log10(lo))), int(np.ceil(np.log10(hi))) + 1) for s in steps]
            t = [v for v in t if lo * 1.02 <= v <= hi / 1.02]
            if len(t) >= 3:
                break
        if len(t) < 2:
            t = [float(f"{v:.3g}") for v in np.geomspace(lo * 10 ** (0.15 * span), hi / 10 ** (0.15 * span), 3)]
        t = t[::max(1, int(np.ceil(len(t) / 5)))]
        axis.set_major_locator(FixedLocator(t))
        axis.set_major_formatter(FixedFormatter([f"{v:g}" if 1e-3 <= v < 1e5 else f"$10^{{{int(np.floor(np.log10(v)))}}}$" for v in t]))
        axis.set_minor_locator(NullLocator())
        axis.set_minor_formatter(NullFormatter())
    ax.tick_params(labelsize=7, length=3, direction="in", colors="#4b5563", top=True, right=True)
    ax.grid(True, color="#eceef2", lw=0.6)
    ax.set_axisbelow(True)
    for s in ax.spines.values():
        s.set(color="#9aa3b2", lw=0.7)


def thumbnail(scale=2, **kw):
    """PNG bytes of one preview card, 240 x 170 points on screen."""
    with LOCK, matplotlib.rc_context({"font.family": ["Helvetica", "Arial", "DejaVu Sans"], "mathtext.fontset": "stixsans"}):
        fig = _thumb.get("fig")
        if fig is None:
            fig = _thumb["fig"] = Figure(figsize=(2.4, 1.7), dpi=100 * scale, facecolor="white")
            FigureCanvasAgg(fig)
        fig.clear()
        ax = fig.add_axes([0.165, 0.125, 0.81, 0.85])
        ax.set_xscale("log")
        ax.set_yscale("log")
        draw_sed(ax, **kw)
        _plain(ax)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=100 * scale, pil_kwargs={"compress_level": 3})
        return buf.getvalue()


def contact_sheet(pdf, cells, rows=5, cols=4, xlabel="Frequency (GHz)", ylabel="Flux density", header=""):
    """Write one page of previews to an open PdfPages."""
    with LOCK, matplotlib.rc_context({"font.family": ["Helvetica", "Arial", "DejaVu Sans"], "mathtext.fontset": "stixsans", "pdf.fonttype": 42}):
        fig = Figure(figsize=(8.27, 11.69), facecolor="white")
        FigureCanvasAgg(fig)
        axes = fig.subplots(rows, cols, squeeze=False, gridspec_kw=dict(left=0.08, right=0.975, top=0.935, bottom=0.06, wspace=0.24, hspace=0.34))
        for ax, kw in zip(axes.flat, cells):
            ax.set_xscale("log")
            ax.set_yscale("log")
            draw_sed(ax, **kw)
            _plain(ax)
        for ax in list(axes.flat)[len(cells):]:
            ax.axis("off")
        fig.supxlabel(xlabel, fontsize=10, y=0.02)
        fig.supylabel(ylabel, fontsize=10, x=0.012)
        fig.text(0.08, 0.968, header, fontsize=10, color="#666666")
        pdf.savefig(fig)
