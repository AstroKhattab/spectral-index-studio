"""The local web app. It listens on this computer only and sends nothing anywhere."""
from __future__ import annotations

import atexit
import base64
import io
import json
import math
import shutil
import tempfile
import threading
import time
import traceback
import urllib.parse
import urllib.request
import uuid
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import AUTHOR, CITATION, ORCID, ORCID_URL, REPO_URL, __version__, render
from . import io as tio
from .catalogue import CLASS_LIMITS, CLASS_NAMES, Catalogue, FitConfig, demo
from .figures import contact_sheet, thumbnail
from .fitting import FLAG_TEXT, fit
from .models import MODELS
from .standalone._style import DEFAULT_STYLE, MARKERS

WEB = Path(__file__).parent / "web"
TMP = Path(tempfile.mkdtemp(prefix="spectral-index-studio-"))
atexit.register(shutil.rmtree, TMP, True)
CATS: dict[str, Catalogue] = {}
JOBS: dict[str, dict] = {}
FILES: dict[str, tuple[Path, str]] = {}
KEEP_CATALOGUES = 3
VIZIER = ("https://vizier.cds.unistra.fr", "https://vizier.cfa.harvard.edu", "https://vizier.nao.ac.jp")


# ===================================================================== plumbing
def clean(v):
    """JSON has no NaN: use null."""
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, np.ndarray):
        return clean(v.tolist())
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return v


def answer(data, status=200):
    return JSONResponse(clean(data), status)


class LocalOnly(BaseHTTPMiddleware):
    """Other websites open in the same browser must not be able to talk to this app."""

    async def dispatch(self, request, call_next):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
        allowed = getattr(request.app.state, "hosts", {"127.0.0.1", "localhost", "::1", "testserver"})
        if "*" not in allowed and host not in allowed:
            return answer({"error": "This app only answers on this computer."}, 403)
        if request.method not in ("GET", "HEAD") and request.headers.get("x-sis") != "1":
            return answer({"error": "Request refused."}, 403)
        r = await call_next(request)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["X-Frame-Options"] = "SAMEORIGIN"
        r.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'"
        if request.url.path.startswith("/api"):
            r.headers["Cache-Control"] = "no-store" if "thumb" not in request.url.path else "private, max-age=3600"
        else:
            r.headers["Cache-Control"] = "no-cache"
        return r


def api(fn):
    """Run the work off the event loop and turn every problem into a readable message."""
    async def handler(request):
        try:
            raw = await request.body() if request.method == "POST" else b""
            body = json.loads(raw) if raw else {}
            r = await run_in_threadpool(fn, request, body)
            return r if isinstance(r, Response) else answer(r)
        except json.JSONDecodeError:
            return answer({"error": "The request was not understood."}, 400)
        except KeyError as err:
            return answer({"error": f"Not found: {err.args[0]}"}, 404)
        except (tio.TableError, ValueError) as err:
            return answer({"error": str(err)}, 400)
        except MemoryError:
            return answer({"error": "This computer ran out of memory. Try a smaller catalogue."}, 507)
        except Exception as err:
            traceback.print_exc()
            return answer({"error": f"Something went wrong: {err}"}, 500)
    return handler


def job(title, work):
    """Run ``work(progress)`` in the background; the page asks /api/job for its state."""
    jid = uuid.uuid4().hex[:12]
    state = JOBS[jid] = {"title": title, "progress": 0.0, "done": False, "error": None, "result": None}
    for old in list(JOBS)[:-30]:
        JOBS.pop(old, None)

    def run():
        try:
            state["result"] = work(lambda f: state.__setitem__("progress", float(f)))
            state["progress"] = 1.0
        except (tio.TableError, ValueError) as err:
            state["error"] = str(err)
        except Exception as err:
            traceback.print_exc()
            state["error"] = f"Something went wrong: {err}"
        state["done"] = True
    threading.Thread(target=run, daemon=True).start()
    return {"job": jid}


def get_job(request, body):
    s = JOBS.get(request.path_params["jid"])
    return s or answer({"error": "This task is gone. Start it again."}, 404)


def offer(path, filename):
    fid = uuid.uuid4().hex[:16]
    FILES[fid] = (Path(path), filename)
    return {"file": f"/api/file/{fid}", "name": filename, "size": Path(path).stat().st_size}


def get_file(request, body):
    path, name = FILES[request.path_params["fid"]]
    return FileResponse(path, filename=name)


def attach(data, filename, media="application/octet-stream"):
    ascii_name = filename.encode("ascii", "replace").decode().replace("?", "_").replace('"', "")
    return Response(data, media_type=media, headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{urllib.parse.quote(filename)}"})


@lru_cache
def fonts():
    from matplotlib import font_manager
    have = {f.name for f in font_manager.fontManager.ttflist if not f.name.startswith((".", "Last"))}
    first = ["STIXGeneral", "STIX Two Text", "Times New Roman", "Times", "cmr10", "Helvetica", "Helvetica Neue", "Arial", "Avenir Next",
             "Georgia", "Palatino", "Charter", "DejaVu Sans", "DejaVu Serif"]
    top = [f for f in first if f in have]
    skip = ("STIXNonUni", "STIXSize", "cmex", "cmsy", "cmmi", "cmtt", "cmss", "cmb10", "Noto Sans ", "Webdings", "Wingdings", "Symbol", "DejaVu Sans Display")
    return top + sorted(f for f in have - set(top) if not f.startswith(skip))


def info(request, body):
    return {"version": __version__, "author": AUTHOR, "orcid": ORCID, "orcid_url": ORCID_URL, "repo": REPO_URL, "citation": CITATION,
            "models": [{"key": m.key, "name": m.name, "short": m.short, "formula": m.formula, "latex": m.latex, "needs": m.needs, "use": m.use,
                        "reference": m.reference, "params": m.params} for m in MODELS.values()],
            "fonts": fonts(), "style": DEFAULT_STYLE, "markers": MARKERS, "class_limits": CLASS_LIMITS, "class_names": CLASS_NAMES,
            "reads": sorted(tio.READS), "writes": tio.WRITES, "images": list(render.FORMATS), "home": str(Path.home()),
            "catalogues": [{"id": k, "name": c.name, "rows": c.df.height} for k, c in CATS.items()]}


def formula(request, body):
    """One formula as an SVG picture, drawn by matplotlib like everything else."""
    m = MODELS[request.path_params["key"]]
    return Response(_formula(m.latex), media_type="image/svg+xml")


@lru_cache(64)
def _formula(tex):
    import matplotlib
    from matplotlib.backends.backend_svg import FigureCanvasSVG
    from matplotlib.figure import Figure
    with render.LOCK, matplotlib.rc_context({"mathtext.fontset": "stix", "svg.fonttype": "path", "svg.hashsalt": "f"}):
        fig = Figure()
        FigureCanvasSVG(fig)
        fig.text(0, 0, f"${tex}$", fontsize=15, color="#111827")
        b = io.BytesIO()
        fig.savefig(b, format="svg", bbox_inches="tight", pad_inches=0.04, transparent=True)
    return b.getvalue()


# ===================================================================== one source
def _rows(body):
    """Rows from the page -> arrays in MHz and mJy, with the same error rules as a catalogue."""
    u, f = body.get("units", {}), body.get("fit", {})
    kf, ks = tio.FREQ_TO_MHZ[u.get("freq", "GHz")], tio.FLUX_TO_MJY[u.get("flux", "mJy")]
    dflt, cal = float(f.get("default_err") or 0), float(f.get("cal") or 0)
    out, skipped, assumed = [], [], 0
    for i, r in enumerate(body.get("rows", [])):
        limit = bool(r.get("limit"))
        vals = []
        for k in ("nu", "S", "e"):
            t = r.get(k)
            if isinstance(t, str):
                t = t.strip()
                if k == "S" and t[:1] in ("<", "≤"):
                    limit = True
                t = tio._num(t) if t else None
            vals.append(float(t) if t is not None else math.nan)
        nu, S, e = vals
        if math.isnan(nu) and math.isnan(S):
            continue
        if not (nu > 0) or not math.isfinite(nu) or not math.isfinite(S) or (S <= 0 and (limit or not e > 0)):
            skipped.append(i + 1)
            continue
        if not (e > 0) and not limit:
            e, assumed = abs(S) * dflt / 100, assumed + 1
        e = math.hypot(e if e > 0 else 0.0, cal / 100 * S)
        out.append({"row": i, "label": str(r.get("label") or "").strip()[:60], "nu": nu * kf, "S": S * ks, "e": (e if not limit else 0.0) * ks,
                    "limit": limit, "use": r.get("use", True) is not False, "color": r.get("color") if render._color(r.get("color")) else None,
                    "marker": r.get("marker") if r.get("marker") in MARKERS else None})
    return out, skipped, assumed


def _single(body):
    pts, skipped, assumed = _rows(body)
    f, u = body.get("fit", {}), body.get("units", {})
    if not pts:
        raise tio.TableError("Type at least two frequencies with their flux.")
    nu, S, e = (np.array([p[k] for p in pts], float) for k in ("nu", "S", "e"))
    limit, use = np.array([p["limit"] for p in pts]), np.array([p["use"] for p in pts])
    nu0 = float(f.get("nu0") or 1000.0)
    nu_err = max(float(f.get("nu_err") or 0), 0) / 100
    space, errors = f.get("space", "flux"), f.get("errors", "absolute")
    model = f.get("model", "powerlaw")
    ok = use & ~limit
    if not (e[ok] > 0).any():
        raise tio.TableError("No reading has an error. Type the errors, or set a default error above zero.")
    table, start = [], {}
    for k, m in MODELS.items():
        r = fit(nu, S[None], e[None], k, nu0, "log" if nu_err > 0 and k == "powerlaw" else space, errors, nu * nu_err if nu_err > 0 and k == "powerlaw" else None, ok[None])
        flag = int(r.flag[0])
        row = {"key": k, "name": m.name, "short": m.short, "ok": flag == 0, "status": FLAG_TEXT[flag], "n": int(r.n_used[0]), "dof": int(r.dof[0]),
               "chi2": float(r.chi2[0]), "chi2_red": float(r.chi2_red[0]), "p": float(r.p_value[0]), "bic": float(r.bic[0])}
        if flag == 0:
            row["params"] = {n: [float(v[0]), float(s[0])] for n, (v, s) in r.values().items()}
            loc, el = r.local_index()
            row["local"] = [float(loc[0]), float(el[0])]
            if k == "curved":
                p, ep, sp = r.peak()
                row["peak"] = [float(p[0]), float(ep[0]), float(sp[0])]
            if k == "syn_th":
                a, t = r.values()["S_syn"][0][0], r.values()["S_th"][0][0]
                row["thermal_fraction"] = float(t / (a + t))
            start[k] = [float(v) for v in r.theta[0]]
        table.append(row)
    fair = [t for t in table if t["ok"] and t["bic"] is not None and (t["dof"] > 0 or t["key"] == "powerlaw")]
    if fair:
        low = min(t["bic"] for t in fair)
        for t in table:
            t["dbic"] = t["bic"] - low if t in fair else None
    best = min(fair, key=lambda t: t["bic"])["key"] if fair else "powerlaw"
    shown = best if model == "auto" else model
    models = [m for m in dict.fromkeys([shown] + [k for k in f.get("compare", []) if k in MODELS]) if m in start]
    data = {"name": str(body.get("name") or ""), "freq_unit": u.get("freq", "GHz"), "flux_unit": u.get("flux", "mJy"),
            "nu": nu.tolist(), "S": S.tolist(), "e": e.tolist(), "label": [p["label"] for p in pts]}
    for k, off in (("limit", False), ("use", True), ("color", None), ("marker", None)):
        if any(p[k] != off for p in pts):
            data[k] = [p[k] for p in pts]
    conf = {"models": models, "nu0": nu0, "space": space, "errors": errors}
    if nu_err > 0:
        conf["nu_err"] = nu_err
    conf["start"] = {k: start[k] for k in models}
    notes = []
    if skipped:
        notes.append(f"Row{'s' if len(skipped) > 1 else ''} {', '.join(map(str, skipped))}: not a usable frequency and flux, so left out.")
    if assumed:
        notes.append(f"{assumed} reading{'s have' if assumed > 1 else ' has'} no error. {f.get('default_err') or 0:g}% was used.")
    chosen = next(t for t in table if t["key"] == shown)
    if not chosen["ok"]:
        notes.append(f"{chosen['name']}: {chosen['status']}. It needs {MODELS[shown].needs} different frequencies or better coverage.")
    if space == "log" and (S[ok] <= 0).any():
        notes.append("Readings at or below zero cannot be used in a log fit.")
    return data, conf, table, shown, best, notes, [p["row"] for p in pts]


def single_fit(request, body):
    data, conf, table, shown, best, notes, rows = _single(body)
    png, extra = render.draw("sed", data, conf, body.get("style"), "png", _preview_dpi(body), True)
    return {"image": _b64(png), "points": [[x, y, rows[i]] for x, y, i in extra["points"]], "table": table, "shown": shown, "best": best, "notes": notes,
            "nu0": conf["nu0"]}


def _preview_dpi(body):
    w = float((body.get("style") or {}).get("width") or DEFAULT_STYLE["width"])
    return int(min(max(float(body.get("pixels") or 1500) / max(w, 1), 60), 400))


def _b64(png):
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _dpi(body):
    return int(min(max(float(body.get("dpi") or 300), 50), 1200))


def _pack(images, script, base, extra=()):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in [*images, (f"{base}.py", script), *extra]:
            z.writestr(name, blob)
        z.writestr("CITE.txt", f"Please cite:\n{CITATION}\n")
    return b.getvalue()


def single_download(request, body):
    data, conf, table, shown, *_ = _single(body)
    fmt, base, style = body.get("format", "png"), tio.buffer_name(body.get("name"), "sed"), body.get("style")
    if fmt == "py":
        return attach(render.sed_script(data, conf, style, base, _dpi(body)), base + ".py", "text/x-python")
    if fmt == "csv":
        return attach(_single_csv(data), base + "_data.csv", "text/csv")
    if fmt == "tex":
        return attach(_latex(data, table, shown, conf), base + ".tex", "application/x-tex")
    if fmt == "zip":
        ims = [(f"{base}.{k}", render.draw("sed", data, conf, style, k, _dpi(body))[0]) for k in ("png", "pdf", "svg")]
        return attach(_pack(ims, render.sed_script(data, conf, style, base, _dpi(body)), base,
                            [(base + "_data.csv", _single_csv(data)), (base + ".tex", _latex(data, table, shown, conf))]), base + ".zip", "application/zip")
    blob, _ = render.draw("sed", data, conf, style, fmt, _dpi(body))
    return attach(blob, f"{base}.{fmt}", render.FORMATS[fmt])


def _single_csv(d):
    n = len(d["nu"])
    lim, use = d.get("limit") or [False] * n, d.get("use") or [True] * n
    rows = ["label,freq_MHz,flux_mJy,e_flux_mJy,upper_limit,used"]
    for i in range(n):
        lab = '"' + d["label"][i].replace('"', '""') + '"'
        rows.append(f"{lab},{d['nu'][i]:.10g},{d['S'][i]:.10g},{d['e'][i]:.6g},{int(lim[i])},{int(use[i] and not lim[i])}")
    return "\n".join(rows) + "\n"


def _tex(s):
    for a, b in (("\\", r"\textbackslash "), ("&", r"\&"), ("%", r"\%"), ("_", r"\_"), ("#", r"\#"), ("$", r"\$"), ("{", r"\{"), ("}", r"\}")):
        s = s.replace(a, b) if a != "\\" else s.replace(a, " ")
    return s


def _pm_tex(v, s):
    if v is None or not math.isfinite(v):
        return r"\dots"
    if not (s and math.isfinite(s) and s > 0):
        return f"${v:.4g}$"
    d = max(0, 1 - int(math.floor(math.log10(s))))
    return f"${v:.{min(d, 8)}f} \\pm {s:.{min(d, 8)}f}$"


def _latex(d, table, shown, conf):
    t = next(x for x in table if x["key"] == shown)
    kf, ks = render_units(d)
    n = len(d["nu"])
    unit = r"$\mu$Jy" if d["flux_unit"] == "uJy" else d["flux_unit"]
    lim = d.get("limit") or [False] * n
    out = [f"% Made with Spectral Index Studio {__version__}. Cite: {AUTHOR}, ORCID {ORCID_URL}", r"\begin{table}", r"\centering",
           r"\caption{Flux densities of " + _tex(d["name"] or "the source") + ".}", r"\begin{tabular}{lcc}", r"\hline",
           f"Survey & $\\nu$ ({d['freq_unit']}) & $S_\\nu$ ({unit}) \\\\", r"\hline"]
    for i in range(n):
        v = f"$<{d['S'][i] * ks:.4g}$" if lim[i] else _pm_tex(d["S"][i] * ks, d["e"][i] * ks)
        out.append(f"{_tex(d['label'][i]) or '--'} & {d['nu'][i] * kf:.6g} & {v} \\\\")
    out += [r"\hline", r"\end{tabular}", r"\end{table}", ""]
    if t["ok"]:
        names = {"S0": r"S_0", "alpha": r"\alpha", "q": "q", "nu_t": r"\nu_t", "nu_b": r"\nu_b", "S_syn": r"S_{\rm syn}", "S_th": r"S_{\rm th}", "A": "A"}
        out.append(f"% {t['name']}, reference frequency {conf['nu0'] * kf:g} {d['freq_unit']}")
        out.append(f"${MODELS[shown].latex}$\\\\".replace(r"_{syn}", r"_{\rm syn}").replace(r"_{th}", r"_{\rm th}"))
        for k, (v, s) in t["params"].items():
            unit, z = ("", 1) if k in ("alpha", "q") else (f"~{d['freq_unit']}", kf) if k.startswith("nu") else ("~" + d["flux_unit"].replace("uJy", r"$\mu$Jy"), ks)
            out.append(f"${names[k]} = {_pm_tex(v * z, s * z).strip('$')}${unit}\\\\")
        if t["dof"] > 0:
            out.append(f"$\\chi^2/{{\\rm dof}} = {t['chi2']:.2f}/{t['dof']}$, $p = {t['p']:.3g}$")
    return "\n".join(out) + "\n"


def render_units(d):
    return 1 / tio.FREQ_TO_MHZ[d["freq_unit"]], 1 / tio.FLUX_TO_MJY[d["flux_unit"]]


def _to_rows(df, inf):
    """Any table with readings of one source -> rows for the editor."""
    m = tio.guess_mapping(df, inf["units"])
    if m["shape"] == "wide" and len(m["bands"]) < 2:
        num = [c for c in df.columns if df[c].dtype.is_numeric()]
        txt = [c for c in df.columns if c not in num]
        if len(num) < 2:
            raise tio.TableError("I need at least a frequency column and a flux column.")
        med = float(np.nanmedian(tio.to_float(df[num[0]])[0]))
        m = {"shape": "long", "id": None, "ra": None, "dec": None, "freq": num[0], "freq_unit": "GHz" if med < 100 else "Hz" if med > 1e7 else "MHz",
             "freq_unit_known": False, "flux": num[1], "flux_unit": "mJy", "unit_known": False, "err": num[2] if len(num) > 2 else None, "label": txt[0] if txt else None}
    m["default_err"], m["cal"] = 0, 0
    c = Catalogue(df, "paste", "", inf).map(m)
    fu = m.get("freq_unit") or "GHz"
    su = m.get("flux_unit") or m["bands"][0]["flux_unit"]
    rows = [{"label": r["label"], "nu": float(f"{r['nu'] / tio.FREQ_TO_MHZ[fu]:.10g}"), "S": float(f"{r['S'] / tio.FLUX_TO_MJY[su]:.10g}"),
             "e": float(f"{r['e'] / tio.FLUX_TO_MJY[su]:.10g}") if r["e"] else None, "limit": r["limit"]} for r in c.readings(0) if r["S"] is not None]
    notes = list(inf["notes"])
    known = m.get("unit_known", True) if m["shape"] == "long" else all(b["unit_known"] for b in m["bands"])
    if not m.get("freq_unit_known", True):
        notes.append(f"No frequency unit was found. Check that {fu} is right.")
    if not known:
        notes.append(f"No flux unit was found. Check that {su} is right.")
    if c.n > 1:
        notes.append(f"This table has {c.n:,} sources. The first one is shown. Use Catalogue for all of them.")
    return {"rows": rows, "units": {"freq": fu, "flux": su}, "name": "" if c.ids[0] in ("paste", "Row 1") else c.ids[0], "notes": notes}


def parse(request, body):
    inf = {"units": {}, "notes": [], "sheets": []}
    return _to_rows(tio.read_text(body.get("text", ""), inf), inf)


async def single_file(request):
    try:
        path = await _receive(request)
        return answer(await run_in_threadpool(lambda: _to_rows(*tio.read_table(path))))
    except tio.TableError as err:
        return answer({"error": str(err)}, 400)
    except Exception as err:
        traceback.print_exc()
        return answer({"error": f"The file could not be read: {err}"}, 400)


# ===================================================================== catalogues
async def _receive(request):
    name = Path(request.query_params.get("name") or "table.csv").name
    ext = "." + ".".join(name.split(".")[-2:]) if name.endswith((".gz", ".bz2")) else Path(name).suffix
    path = TMP / f"{uuid.uuid4().hex}{ext.lower()}"
    with open(path, "wb") as fh:
        async for chunk in request.stream():
            await run_in_threadpool(fh.write, chunk)
    return path


def _add(cat):
    cid = uuid.uuid4().hex[:10]
    while len(CATS) >= KEEP_CATALOGUES:
        CATS.pop(next(iter(CATS)))
    CATS[cid] = cat
    return {"id": cid, **_describe(cat)}


def _describe(cat):
    head = cat.df.head(8)
    return {"name": cat.name, "source": cat.source, "rows": cat.df.height, "columns": cat.df.columns, "units": cat.info["units"], "notes": cat.info["notes"],
            "format": cat.info.get("format"), "sheets": cat.info.get("sheets", []), "sheet": cat.info.get("sheet"),
            "numeric": [c for c in cat.df.columns if cat.df[c].dtype.is_numeric()], "preview": [list(r) for r in head.iter_rows()],
            "mapping": cat.mapping or cat.guess(), "mapped": cat.mapping is not None, "fitted": cat.columns is not None}


async def upload(request):
    try:
        path = await _receive(request)
        name = request.query_params.get("name") or "catalogue"

        def work():
            c = Catalogue.open(path, name=name)
            c.source, c.path = name, path
            return _add(c)
        return answer(await run_in_threadpool(work))
    except tio.TableError as err:
        return answer({"error": str(err)}, 400)
    except Exception as err:
        traceback.print_exc()
        return answer({"error": f"The file could not be read: {err}"}, 400)


def open_path(request, body):
    p = Path(str(body.get("path", "")).strip().strip("'\"")).expanduser()
    c = Catalogue.open(p, body.get("sheet"))
    c.path = p
    return _add(c)


def open_text(request, body):
    inf = {"units": {}, "notes": [], "sheets": [], "format": "pasted text"}
    return _add(Catalogue(tio.read_text(body.get("text", ""), inf), "pasted_catalogue", "pasted text", inf))


def open_demo(request, body):
    n = int(min(max(int(body.get("n") or 5000), 10), 2_000_000))
    c = demo(n)
    c.info["demo"] = n
    return _add(c)


def change_sheet(request, body):
    old = CATS[request.path_params["cid"]]
    c = Catalogue.open(old.path, body["sheet"], old.source)
    c.source, c.path = old.source, old.path
    CATS[request.path_params["cid"]] = c
    return {"id": request.path_params["cid"], **_describe(c)}


def open_url(request, body):
    """A link to a table, or a VizieR catalogue name such as VIII/100/gleamegc."""
    text = str(body.get("url", "")).strip()
    limit = int(min(max(int(body.get("limit") or 10000), 1), 5_000_000))
    if not text:
        raise tio.TableError("Type a link or a VizieR catalogue name.")
    web = text.lower().startswith(("http://", "https://"))
    if web:
        links = [text]
    else:
        q = urllib.parse.urlencode({"-source": text, "-out.max": limit}) + "&-out.all"
        links = [f"{v}/viz-bin/asu-binfits?{q}" for v in VIZIER]

    def work(progress):
        last = "no answer"
        for k, link in enumerate(links):
            try:
                req = urllib.request.Request(link, headers={"User-Agent": f"spectral-index-studio/{__version__}"})
                with urllib.request.urlopen(req, timeout=25 if len(links) > 1 and k < len(links) - 1 else 120) as r:
                    if not r.geturl().lower().startswith(("http://", "https://")):
                        raise tio.TableError("Only web links can be opened here.")
                    name = Path(urllib.parse.urlparse(r.geturl()).path).name or "table"
                    ext = ".fits" if not web else ("." + tio.extension(name) if tio.extension(name) in tio.READS else
                                                   ".fits" if "fits" in (r.headers.get("content-type") or "") else ".csv")
                    path = TMP / f"{uuid.uuid4().hex}{ext}"
                    size, got = int(r.headers.get("content-length") or 0), 0
                    with open(path, "wb") as fh:
                        while chunk := r.read(1 << 18):
                            fh.write(chunk)
                            got += len(chunk)
                            progress(0.9 * (got / size if size else 1 - math.exp(-got / 3e7)))
                c = Catalogue.open(path, name=text.replace("/", "_") if not web else name)
                c.source, c.path = text, path
                return _add(c)
            except tio.TableError as err:
                last = str(err)
                if web:
                    raise
            except Exception as err:
                last = str(err)
        raise tio.TableError(f"The table could not be opened: {last}")
    return job("Downloading", work)


def describe(request, body):
    cid = request.path_params["cid"]
    c = CATS[cid]
    out = {"id": cid, **_describe(c)}
    if c.nu is not None:
        out["coverage"] = c.coverage()
    if c.columns is not None:
        out.update(config=c.config.__dict__, new=c.columns.columns, names=c.renamed)
    return out


def map_columns(request, body):
    c = CATS[request.path_params["cid"]]
    asked = json.dumps(body.get("mapping"), sort_keys=True)
    with c.__dict__.setdefault("lock", threading.Lock()):            # never while a fit is running
        if c.nu is None or c.__dict__.get("asked") != asked:         # the same columns again must not erase the fit
            c.map(body.get("mapping"))
            c.asked = asked
    return {"fitted": c.columns is not None, "coverage": c.coverage(), "mapping": c.mapping, "sample": c.readings(0)[:12], "first": c.ids[0]}


def start_fit(request, body):
    c = CATS[request.path_params["cid"]]
    if c.nu is None:
        raise tio.TableError("Match the columns first.")
    conf = FitConfig.make(body.get("fit"))
    t0 = time.time()

    def work(progress):
        with c.__dict__.setdefault("lock", threading.Lock()):
            c.fit(conf, progress)
        return {"seconds": round(time.time() - t0, 2), "counts": c.class_counts(), "new": c.columns.columns, "names": c.renamed, "version": c.version,
                "status": dict(c.col("fit_status").value_counts().rows()), "models": dict(c.col("fit_model").value_counts().rows())}
    return job("Fitting", work)


def _fitted(request):
    c = CATS[request.path_params["cid"]]
    if c.columns is None:
        raise tio.TableError("Run the fit first.")
    return c


def page(request, body):
    """One page of sources, with the counts for the five cards."""
    c = _fitted(request)
    flt = body.get("filter")
    idx = c.order(flt, body.get("sort"), body.get("desc"))
    off, lim = max(int(body.get("offset") or 0), 0), min(max(int(body.get("limit") or 24), 1), 200)
    part = idx[off:off + lim]
    new = c.columns[part]
    wide = c.nu.ndim == 1
    has = c.usable[part] if wide else None
    rows = []
    for k, (i, r) in enumerate(zip(part.tolist(), new.iter_rows(named=True))):
        rows.append({"i": i, "source": c.ids[i], "has": has[k].astype(int).tolist() if wide else None, "values": r})
    return {"total": len(idx), "rows": rows, "counts": c.class_counts(flt), "columns": c.columns.columns, "names": c.renamed, "bands": c.labels if wide else None, "version": c.version}


def thumb(request, body):
    c = _fitted(request)
    i = int(request.path_params["i"])
    if not 0 <= i < c.n:
        raise KeyError(i)
    return Response(thumbnail(**_cell(c, i)), media_type="image/png")


def _cell(c, i, title=""):
    key, th, cov = c.best_fit(i)
    nu = c.freqs(i)
    k = 1 / tio.FLUX_TO_MJY[c.flux_unit]
    a, e = c.col("alpha")[i], c.col("e_alpha")[i]
    note = "" if a is None or not math.isfinite(a) else f"α = {a:.2f} ± {e:.2f}".replace("-", "−")
    fx = 1e-3 if np.nanmax(nu) >= 1000 else 1.0
    th = None if th is None else np.array(th)
    if th is not None:                       # show the unit of the file: shift ln(amplitude)
        th[0] += math.log(k)
        if key == "syn_th":
            th[2] *= k
            cov = cov * np.outer([1, 1, k], [1, 1, k])
    return dict(nu=np.asarray(nu, float), S=c.S[i] * k, e=c.e[i] * k, used=c.usable[i], model=key, theta=th, nu0=c.config.nu0, cov=cov, note=note, fx=fx, title=title)


def source(request, body):
    c = _fitted(request)
    i = int(request.path_params["i"])
    if not 0 <= i < c.n:
        raise KeyError(i)
    key, *_ = c.best_fit(i)
    kf, ks = tio.FREQ_TO_MHZ["GHz"], tio.FLUX_TO_MJY[c.flux_unit]
    rows = c.readings(i)
    return {"i": i, "name": c.ids[i], "units": {"freq": "GHz", "flux": c.flux_unit}, "model": key, "readings": len(rows),
            "missing": [r["label"] or tio._nice(r["nu"]) for r in rows if r["S"] is None],
            "rows": [{"label": r["label"], "nu": float(f"{r['nu'] / kf:.10g}"), "S": float(f"{r['S'] / ks:.8g}"), "e": float(f"{r['e'] / ks:.8g}") if r["e"] else None,
                      "limit": r["limit"]} for r in rows if r["S"] is not None],
            "values": c.columns.row(i, named=True), "fit": {"nu0": c.config.nu0, "space": c.config.space, "errors": c.config.errors, "nu_err": c.config.nu_err * 100}}


def numeric_columns(request, body):
    """Everything a plot can use."""
    c = _fitted(request)
    new = [n for n in c.columns.columns if c.columns[n].dtype.is_numeric()]
    old = [n for n in c.df.columns if c.df[n].dtype.is_numeric()]
    text = [n for n in c.df.columns if not c.df[n].dtype.is_numeric() and 1 < c.df[n].n_unique() <= 12] if c.df.height < 3_000_000 else []
    bands = c.labels if c.nu.ndim == 1 else []
    return {"new": new, "file": old, "text": text, "bands": bands, "sky": c.ra is not None, "names": c.renamed}


NICE = {"alpha": "Spectral index $\\alpha$", "e_alpha": "Error of $\\alpha$", "q": "Curvature $q$", "chi2_red": "Reduced $\\chi^2$", "p_value": "$p$-value",
        "n_freq": "Readings used", "median_snr": "Median signal-to-noise", "alpha_local": "Local spectral index", "dBIC": "$\\Delta$BIC", "chi2": "$\\chi^2$",
        "nu_peak_MHz": "Peak frequency (MHz)", "nu_turnover_MHz": "Turnover frequency (MHz)"}


def _label(c, name):
    base = {v: k for k, v in c.renamed.items()}.get(name, name)
    if base in NICE:
        return NICE[base]
    if name.startswith("index:"):
        i, j = map(int, name[6:].split(","))
        return f"$\\alpha$  ({tio._nice(c.nu[i])} to {tio._nice(c.nu[j])})"
    if name.startswith("flux:"):
        return f"Flux density at {tio._nice(c.nu[int(name[5:])])} (mJy)"
    unit = c.new_units.get(name) or c.info["units"].get(name)
    if base.startswith("S_") and base[2:3].isdigit():
        return f"Flux density at {base[2:].replace('GHz', ' GHz').replace('MHz', ' MHz')} ({unit})"
    return (name.replace("_", " ") + (f" ({unit})" if unit else "")).replace("$", "")


def _plot(c, body):
    kind, p = body.get("kind", "histogram"), dict(body.get("plot") or {})
    idx = c.select(body.get("filter"))
    title = p.get("title", "")
    if len(idx) == 0:
        raise tio.TableError("No source passes this filter.")
    if kind == "histogram":
        col = p.get("column") or c.renamed.get("alpha", "alpha")
        base = {v: k for k, v in c.renamed.items()}.get(col, col)
        bins = p.get("bins", "fd")
        if isinstance(bins, (int, float)):
            bins = int(min(max(bins, 1), 2000))
        elif not (bins in ("auto", "fd", "scott", "sturges", "sqrt", "rice", "doane") or (bins[:1] == "w" and (tio._num(bins[1:]) or 0) > 0)):
            raise tio.TableError("The bin setting was not understood.")
        conf = {"title": title or ("Spectral index distribution" if base == "alpha" else ""), "bins": bins, "min": p.get("min"), "max": p.get("max"),
                "scale": p.get("scale", "count"), "cumulative": bool(p.get("cumulative")), "log": bool(p.get("log")), "gauss": p.get("gauss", "none"),
                "kde": bool(p.get("kde")), "median": p.get("median", True) is not False, "lines": [float(v) for v in p.get("lines") or []]}
        data = {"value": c.value(col)[idx]}
        if base != "alpha" or p.get("xlabel"):
            conf["xlabel"] = _label(c, col)
        if p.get("group"):
            g = p["group"]
            t = c.col("spectral_class") if g == "spectral_class" else c.col("fit_model") if g == "fit_model" else c.df[g][c.first]
            data["group"] = np.array(t.cast(str).fill_null("missing").to_list(), dtype=str)[idx]
        elif p.get("by_class", True) and base == "alpha":
            conf["class_limits"] = list(c.config.class_limits)
    elif kind == "scatter":
        x, y, col = p.get("x") or "median_snr", p.get("y") or c.renamed.get("alpha", "alpha"), p.get("color")
        conf = {"title": title, "xlabel": _label(c, x), "ylabel": _label(c, y), "logx": bool(p.get("logx")), "logy": bool(p.get("logy")), "mode": p.get("mode", "auto"),
                "trend": p.get("trend", True) is not False, "marginals": p.get("marginals", True) is not False, "one_to_one": bool(p.get("one_to_one"))}
        data = {"x": c.value(x)[idx], "y": c.value(y)[idx]}
        if col:
            data["color"], conf["color_label"] = c.value(col)[idx], _label(c, col)
        for k, name in (("ex", x), ("ey", y)):
            if len(idx) <= 600 and "e_" + name in c.columns.columns:
                data[k] = c.value("e_" + name)[idx]
    elif kind == "skymap":
        if c.ra is None:
            raise tio.TableError("The sky map needs position columns. Choose RA and Dec under Match columns.")
        col = p.get("column") or c.renamed.get("alpha", "alpha")
        conf = {"title": title or "Spectral index on the sky", "projection": p.get("projection", "mollweide"), "frame": p.get("frame", "equatorial"),
                "cells": int(min(max(int(p.get("cells") or 60), 10), 300)), "vmin": p.get("vmin"), "vmax": p.get("vmax")}
        if col != c.renamed.get("alpha", "alpha"):
            conf["label"] = _label(c, col)
        data = {"ra": c.ra[idx], "dec": c.dec[idx], "value": c.value(col)[idx]}
    elif kind == "classes":
        conf = {"title": title or "Spectral classes", "class_limits": list(c.config.class_limits)}
        data = {"value": c.value(c.renamed.get("alpha", "alpha"))[idx]}
    elif kind == "coverage":
        u = c.usable[idx]
        cov = c.coverage()["bands"]
        n = [int(u[:, j].sum()) for j in range(u.shape[1])] if c.nu.ndim == 1 else [b["n"] for b in cov]
        conf = {"title": title or "Readings per source", "total": len(idx)}
        data = {"bands": [b["label"] for b in cov], "count": n, "per_source": np.bincount(u.sum(1), minlength=u.shape[1] + 1 if c.nu.ndim == 1 else 0).tolist()}
    else:
        raise tio.TableError("Unknown plot.")
    return kind, data, conf, idx


def plot(request, body):
    c = _fitted(request)
    kind, data, conf, idx = _plot(c, body)
    png, extra = render.draw(kind, data, conf, body.get("style"), "png", _preview_dpi(body), True)
    pts = [[x, y, int(idx[i]), c.ids[int(idx[i])]] for x, y, i in extra.get("points", [])]
    return {"image": _b64(png), "bars": extra.get("bars"), "box": extra.get("box"), "points": pts, "stats": extra.get("stats"), "nbins": extra.get("nbins"), "n": len(idx)}


def plot_download(request, body):
    c = _fitted(request)
    kind, data, conf, _ = _plot(c, body)
    fmt, base, style = body.get("format", "png"), f"{c.name}_{kind}", body.get("style")
    if fmt in ("py", "zip", "csv"):
        csv_text, text = render.data_csv(data)
        if fmt == "csv":
            return attach(csv_text, base + "_data.csv", "text/csv")
        script = render.plot_script(kind, conf, style, base, _dpi(body), text)
        ims = [(f"{base}.{k}", render.draw(kind, data, conf, style, k, _dpi(body))[0]) for k in (("png", "pdf", "svg") if fmt == "zip" else ())]
        return attach(_pack(ims, script, base, [(base + "_data.csv", csv_text)]), f"{base}{'_script' if fmt == 'py' else ''}.zip", "application/zip")
    blob, _ = render.draw(kind, data, conf, style, fmt, _dpi(body))
    return attach(blob, f"{base}.{fmt}", render.FORMATS[fmt])


def export(request, body):
    c = _fitted(request)
    fmt = body.get("format", "csv")
    if fmt not in tio.WRITES:
        raise tio.TableError("Unknown format.")
    rows = np.sort(c.select(body["filter"])) if body.get("filter") else None
    if fmt == "xlsx" and (len(rows) if rows is not None else (c.df.height if body.get("per") == "reading" else c.n)) > tio.XLSX_ROWS:
        raise tio.TableError(f"Excel holds at most {tio.XLSX_ROWS:,} rows. Use CSV, FITS or Parquet, or filter first.")

    def work(progress):
        progress(0.2)
        path = TMP / f"{uuid.uuid4().hex}.{fmt}"
        c.export(path, fmt, body.get("per", "source"), rows, bool(body.get("only_new")))
        return offer(path, f"{c.name}_with_alpha.{fmt}")
    return job("Writing the catalogue", work)


BOOK_MAX = 20000


def book(request, body):
    """Every fit, 20 per page, in one PDF."""
    c = _fitted(request)
    idx = c.order(body.get("filter"), body.get("sort"), body.get("desc"))
    if len(idx) > BOOK_MAX:
        raise tio.TableError(f"A PDF of {len(idx):,} plots is too large. Filter down to {BOOK_MAX:,} sources or fewer.")

    def work(progress):
        from matplotlib.backends.backend_pdf import PdfPages
        path = TMP / f"{uuid.uuid4().hex}.pdf"
        pages = max(math.ceil(len(idx) / 20), 1)
        unit = "GHz" if np.nanmax(c.nu) >= 1000 else "MHz"
        with PdfPages(path, metadata={"Title": f"{c.name}: spectral index fits", "Author": f"{AUTHOR} {ORCID_URL}"}) as pdf:
            for p in range(pages):
                cells = [{**_cell(c, int(i), c.ids[int(i)][:34]), "fx": 1e-3 if unit == "GHz" else 1.0} for i in idx[p * 20:p * 20 + 20]]
                contact_sheet(pdf, cells, xlabel=f"Frequency ({unit})", ylabel=f"Flux density ({'µJy' if c.flux_unit == 'uJy' else c.flux_unit})",
                              header=f"{c.name}    page {p + 1} of {pages}    Spectral Index Studio, {ORCID_URL}")
                progress((p + 1) / pages)
        return offer(path, f"{c.name}_all_fits.pdf")
    return job("Drawing every fit", work)


def script(request, body):
    c = _fitted(request)
    return attach(render.catalogue_script(c), "fit_catalogue.py", "text/x-python")


async def index(request):
    return FileResponse(WEB / "index.html")


def create_app(hosts=None):
    P, G = ["POST"], ["GET"]
    c = "/api/catalogue/{cid}"
    app = Starlette(routes=[
        Route("/", index), Route("/api/info", api(info)), Route("/api/formula/{key}.svg", api(formula)),
        Route("/api/job/{jid}", api(get_job)), Route("/api/file/{fid}", api(get_file)),
        Route("/api/single", api(single_fit), methods=P), Route("/api/single/download", api(single_download), methods=P),
        Route("/api/single/parse", api(parse), methods=P), Route("/api/single/file", single_file, methods=["PUT"]),
        Route("/api/catalogue", upload, methods=["PUT"]), Route("/api/catalogue/path", api(open_path), methods=P),
        Route("/api/catalogue/text", api(open_text), methods=P), Route("/api/catalogue/demo", api(open_demo), methods=P),
        Route("/api/catalogue/url", api(open_url), methods=P), Route(c, api(describe), methods=G),
        Route(c + "/sheet", api(change_sheet), methods=P), Route(c + "/map", api(map_columns), methods=P), Route(c + "/fit", api(start_fit), methods=P),
        Route(c + "/page", api(page), methods=P), Route(c + "/thumb/{i:int}.png", api(thumb)), Route(c + "/source/{i:int}", api(source)),
        Route(c + "/columns", api(numeric_columns)), Route(c + "/plot", api(plot), methods=P), Route(c + "/plot/download", api(plot_download), methods=P),
        Route(c + "/export", api(export), methods=P), Route(c + "/book", api(book), methods=P), Route(c + "/script", api(script), methods=P),
        Mount("/static", StaticFiles(directory=WEB)),
    ], middleware=[Middleware(LocalOnly), Middleware(GZipMiddleware, minimum_size=2000)])
    if hosts:
        app.state.hosts = set(hosts)
    return app
