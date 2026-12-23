"""Run a figure module, save it in any format, and write the matching Python script."""
from __future__ import annotations

import csv
import io
import pprint
import re
from importlib import import_module, resources

import matplotlib
import numpy as np
from matplotlib.colors import to_hex, to_rgb

from . import AUTHOR, CITATION, ORCID_URL, REPO_URL, __version__
from .figures import LOCK

KINDS = ("sed", "histogram", "scatter", "skymap", "classes", "coverage")
FORMATS = {"png": "image/png", "pdf": "application/pdf", "svg": "image/svg+xml", "eps": "application/postscript",
           "tiff": "image/tiff", "jpg": "image/jpeg"}


def clean_style(style, kind="sed"):
    """Keep known keys with sane values, so a typo can never crash a figure."""
    from .standalone._style import DEFAULT_STYLE
    out = {}
    for k, v in (style or {}).items():
        d = DEFAULT_STYLE.get(k)
        if k == "residuals":
            out[k] = bool(v)
        elif k not in DEFAULT_STYLE:
            continue
        elif k in ("xmin", "xmax", "ymin", "ymax"):
            try:
                v = float(v)
                if np.isfinite(v) and not (kind == "sed" and v <= 0):
                    out[k] = v
            except (TypeError, ValueError):
                pass
        elif isinstance(d, bool):
            out[k] = bool(v)
        elif isinstance(d, (int, float)):
            lo, hi = {"width": (2, 30), "height": (1.5, 30), "band_alpha": (0, 1), "band": (0, 5), "line_width": (0.1, 12),
                      "marker_size": (1, 40)}.get(k, (4, 60))
            try:
                out[k] = min(max(float(v), lo), hi)
            except (TypeError, ValueError):
                pass
        elif isinstance(d, list):
            c = [x for x in v if _color(x)] if isinstance(v, (list, tuple)) else []
            if c:
                out[k] = c
        elif "color" in k or k in ("background", "ink", "muted"):
            if _color(v):
                out[k] = v
        elif isinstance(v, str):
            out[k] = v[:400]
    return out


def _color(v):
    return isinstance(v, str) and matplotlib.colors.is_color_like(v)


def safe_text(style):
    """An unfinished "$" would stop matplotlib: show it as a plain character instead."""
    from matplotlib.mathtext import MathTextParser
    p, out = MathTextParser("path"), dict(style)
    for k in ("header", "title", "subtitle", "footer", "xlabel", "ylabel"):
        t = out.get(k)
        if t and "$" in t:
            try:
                if len(re.findall(r"(?<!\\)\$", t)) % 2:
                    raise ValueError
                for line in t.split("\n"):
                    p.parse(line)
            except Exception:
                out[k] = t.replace("\\$", "$").replace("$", r"\$")
    return out


def draw(kind, data, conf, style, fmt="png", dpi=150, hits=False):
    """Return (bytes, info)."""
    if kind not in KINDS:
        raise ValueError(f"unknown figure: {kind}")
    if fmt not in FORMATS:
        raise ValueError(f"unknown image format: {fmt}")
    mod = import_module(f".standalone.{kind}", __package__)
    st = safe_text(clean_style(style, kind))
    if fmt == "eps":                                   # EPS has no transparency: mix the colour by hand
        from .standalone._style import DEFAULT_STYLE
        full = {**DEFAULT_STYLE, **st}
        a, c, b = full["band_alpha"], np.array(to_rgb(full["band_color"])), np.array(to_rgb(full["background"]))
        st.update(band_color=to_hex(a * c + (1 - a) * b), band_alpha=1.0)
    import matplotlib.pyplot as plt
    with LOCK, matplotlib.rc_context():
        matplotlib.rcdefaults()
        plt.switch_backend("agg")
        fig = mod.make_figure(data, conf, st)
        try:
            buf = io.BytesIO()
            meta = {"png": {"Software": f"Spectral Index Studio {__version__}", "Author": f"{AUTHOR} {ORCID_URL}"},
                    "pdf": {"Creator": f"Spectral Index Studio {__version__}, {ORCID_URL}"},
                    "svg": {"Creator": f"Spectral Index Studio {__version__}, {ORCID_URL}", "Date": None}}.get(fmt)
            fig.savefig(buf, format=fmt, dpi=dpi, facecolor=fig.get_facecolor(), **({"metadata": meta} if meta else {}))
            info = _hits(kind, fig) if hits else {}
            if kind == "sed":
                info["fits"] = fig.sis["fits"]
            if kind == "histogram":
                info["stats"] = {k: float(v) for k, v in fig.sis["stats"].items()}
                info["nbins"] = len(fig.sis["counts"])
        finally:
            plt.close(fig)
    return buf.getvalue(), info


def _hits(kind, fig):
    """Where the marks are, as fractions of the picture, so the page can show tooltips."""
    s, W, H = fig.sis, fig.bbox.width, fig.bbox.height
    ax = s["axes"]

    def frac(x, y):
        p = ax.transData.transform(np.column_stack([x, y]))
        return p[:, 0] / W, 1 - p[:, 1] / H
    if kind == "sed":
        with np.errstate(all="ignore"):
            y = np.where(s["y"] > 0, s["y"], np.nan)
            x, y = frac(s["x"], y)
        return {"points": [[round(float(a), 5), round(float(b), 5), i] for i, (a, b) in enumerate(zip(x, y)) if np.isfinite(a + b)]}
    if kind == "histogram":
        e = s["edges"]
        x, _ = frac(e, np.full(len(e), max(ax.get_ylim()[0], 1e-300)))
        b = ax.get_position()
        return {"bars": [[round(float(x[i]), 5), round(float(x[i + 1]), 5), float(e[i]), float(e[i + 1]), int(s["counts"][i])] for i in range(len(e) - 1)],
                "box": [1 - b.y1, 1 - b.y0]}
    if kind == "scatter" and s["mode"] == "points" and len(s["x"]) <= 4000:
        x, y = frac(s["x"], s["y"])
        ok = np.isfinite(x + y) & (x >= 0) & (x <= 1) & (y >= 0) & (y <= 1)
        return {"points": [[round(float(a), 5), round(float(b), 5), int(i)] for a, b, i in zip(x[ok], y[ok], s["index"][ok])]}
    return {}


# ===================================================================== scripts
HEAD = '''#!/usr/bin/env python3
"""{title}

Made with Spectral Index Studio {version}  ({repo})
Please cite: {author}, ORCID {orcid}

Needs:  pip install numpy scipy matplotlib
Run:    python {file}
"""
'''


def _source(name):
    text = resources.files(__package__).joinpath("standalone", f"{name}.py").read_text("utf-8")
    return "\n".join(ln for ln in text.splitlines() if not ln.startswith("from ._style")).strip("\n") + "\n"


def _lit(name, value):
    return f"{name} = " + pprint.pformat(_plain(value), width=112, compact=True, sort_dicts=False) + "\n"


def _plain(v):
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, np.ndarray):
        return [_plain(x) for x in v.tolist()]
    if isinstance(v, np.generic):
        return v.item()
    return v


def sed_script(data, conf, style, name="sed", dpi=300):
    st = safe_text(clean_style(style))
    return (HEAD.format(title=f"Radio spectrum of {data.get('name') or 'one source'}", version=__version__, repo=REPO_URL, author=AUTHOR,
                        orcid=ORCID_URL, file=f"{name}.py")
            + "# ---------------------------------------------------------------- your data: MHz and mJy\n" + _lit("DATA", data)
            + "\n# how it is fitted: nu0 in MHz, space = flux or log, errors = absolute, scaled or inflate\n" + _lit("FIT", conf)
            + "\n# how it looks: any key of DEFAULT_STYLE below can go here\n" + _lit("STYLE", st) + "\n"
            + _source("_style") + "\n\n" + _source("sed")
            + f'''

if __name__ == "__main__":
    figure = make_figure(DATA, FIT, STYLE)
    figure.savefig({name + ".png"!r}, dpi={int(dpi)}, facecolor=figure.get_facecolor())
    figure.savefig({name + ".pdf"!r}, facecolor=figure.get_facecolor())
    for r in figure.sis["fits"]:
        print(NAMES[r["model"]])
        for t, s, is_log in zip(r["theta"], np.sqrt(np.diag(r["cov"])), LOGGED[r["model"]]):
            print("   %.6g +/- %.2g" % ((np.exp(t), np.exp(t) * s) if is_log else (t, s)))
        print("   chi2 = %.3f, dof = %d, p = %.3g" % (r["chi2"], r["dof"], r["p"]))
''')


LOADER = '''

def read_columns(path, text=()):
    """Columns of a CSV file as arrays. "nan" marks a missing value."""
    with open(path, encoding="utf-8") as fh:
        names = fh.readline().strip().split(",")
    numeric = [i for i, n in enumerate(names) if n not in text]
    table = np.loadtxt(path, delimiter=",", skiprows=1, usecols=numeric, ndmin=2)
    out = {names[i]: table[:, k] for k, i in enumerate(numeric)}
    for i, n in enumerate(names):
        if n in text:
            out[n] = np.loadtxt(path, delimiter=",", skiprows=1, usecols=i, dtype=str, quotechar='"', ndmin=1)
    return out
'''


def plot_script(kind, conf, style, name="figure", dpi=300, text=()):
    """The script for a population figure. It reads ``<name>_data.csv`` next to it."""
    st = safe_text(clean_style(style, kind))
    return (HEAD.format(title=conf.get("title") or f"Spectral index {kind}", version=__version__, repo=REPO_URL, author=AUTHOR,
                        orcid=ORCID_URL, file=f"{name}.py")
            + "# what is drawn\n" + _lit("PLOT", conf) + "\n# how it looks: any key of DEFAULT_STYLE below can go here\n" + _lit("STYLE", st) + "\n"
            + _source("_style") + "\n\n" + _source(kind) + LOADER
            + f'''

if __name__ == "__main__":
    DATA = read_columns({name + "_data.csv"!r}, text={tuple(text)!r})
    figure = make_figure(DATA, PLOT, STYLE)
    figure.savefig({name + ".png"!r}, dpi={int(dpi)}, facecolor=figure.get_facecolor())
    figure.savefig({name + ".pdf"!r}, facecolor=figure.get_facecolor())
''')


def data_csv(data):
    """The plotted numbers as CSV text, full precision. Returns (text, names of text columns)."""
    cols = {k: v for k, v in data.items() if v is not None}
    text = [k for k, v in cols.items() if np.asarray(v).dtype.kind in "OSU"]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    arrays = [np.asarray(v).tolist() for v in cols.values()]
    n = max(map(len, arrays))
    w.writerows(zip(*[[repr(x) if isinstance(x, float) else x for x in a] + ["nan"] * (n - len(a)) for a in arrays]))
    return buf.getvalue(), text


def catalogue_script(cat, path=None, out="catalogue_with_alpha.csv"):
    from dataclasses import asdict
    src = path or cat.source or "your_catalogue.csv"
    sheet = f", sheet={cat.info.get('sheet')!r}" if cat.info.get("sheet") else ""
    opening = f"demo({cat.info['demo']})" if cat.info.get("demo") else f"Catalogue.open({str(src)!r}{sheet})"
    return f'''#!/usr/bin/env python3
"""Fit every source in {cat.name} and save the table with the new columns.

Made with Spectral Index Studio {__version__}  ({REPO_URL})
Please cite: {AUTHOR}, ORCID {ORCID_URL}

Needs:  pip install git+{REPO_URL}@v{__version__}
Run:    python fit_catalogue.py
"""
from spectral_index_studio import {"demo" if cat.info.get("demo") else "Catalogue"}

# which column is what
{_lit("MAPPING", cat.mapping)}
# how it is fitted: nu0 in MHz
{_lit("FIT", asdict(cat.config) if cat.config else {{}})}
if __name__ == "__main__":
    catalogue = {opening}
    catalogue.map(MAPPING)
    catalogue.fit(FIT)
    print(catalogue.columns.select("{cat.renamed.get('alpha', 'alpha')}", "{cat.renamed.get('e_alpha', 'e_alpha')}").describe())
    catalogue.export({out!r})
    print("saved", {out!r}, "| cite:", {CITATION!r})
'''
