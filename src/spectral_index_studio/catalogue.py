"""One table of sources: map the columns, fit every row, filter, sort and export.

Not every source has every measurement.  Missing readings simply do not enter that
source's fit, and ``n_freq`` says how many frequencies each result is based on.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

import numpy as np
import polars as pl

from . import io as tio
from .fitting import FLAG_TEXT, count_distinct, fit, two_point
from .models import MODELS

CLASS_LIMITS = (-1.3, -0.5, 0.0)
CLASSES = ("ultra", "steep", "flat", "inverted")
CLASS_NAMES = {"ultra": "Ultra-steep", "steep": "Steep", "flat": "Flat", "inverted": "Inverted", "none": "No fit"}
AUTO = ("powerlaw", "curved", "ffa_ext")


@dataclass
class FitConfig:
    model: str = "powerlaw"             # a model key, or "auto" = lowest BIC of ``candidates``
    candidates: tuple = AUTO
    nu0: float = 1000.0                 # MHz
    space: str = "flux"
    errors: str = "absolute"
    nu_err: float = 0.0                 # fractional frequency error, power law only
    min_points: int = 2
    min_dbic: float = 2.0               # how much better a curved model must be
    class_limits: tuple = CLASS_LIMITS

    @classmethod
    def make(cls, d):
        d = {k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__ and v is not None}
        c = cls(**d)
        c.nu0, c.nu_err, c.min_dbic = float(c.nu0), float(c.nu_err), float(c.min_dbic)
        c.min_points = max(2, int(c.min_points))
        c.candidates = tuple(k for k in c.candidates if k in MODELS) or AUTO
        c.class_limits = tuple(sorted(float(v) for v in c.class_limits))
        if c.model != "auto" and c.model not in MODELS:
            raise tio.TableError(f"Unknown model: {c.model}")
        if len(c.class_limits) != 3:
            raise tio.TableError("Three class limits are needed.")
        return c


@dataclass
class Catalogue:
    df: pl.DataFrame
    name: str = "catalogue"
    source: str = ""
    info: dict = field(default_factory=lambda: {"units": {}, "notes": [], "sheets": []})
    mapping: dict = None
    config: FitConfig = None
    results: dict = None                # model key -> FitResult
    columns: pl.DataFrame = None        # the new columns, one row per source

    def __post_init__(self):
        self.lock = threading.RLock()
        self._cache = {}
        self.version = 0
        self.nu = None

    # ------------------------------------------------------------ open
    @classmethod
    def open(cls, path, sheet=None, name=None):
        df, info = tio.read_table(path, sheet)
        return cls(df, tio.buffer_name(name or path), str(path), info)

    def guess(self):
        return tio.guess_mapping(self.df, self.info["units"])

    # ------------------------------------------------------------ map columns to numbers
    def map(self, mapping=None):
        m = dict(mapping or self.guess())
        if m.get("shape") == "long":
            self._map_long(m)
        else:
            self._map_wide(m)
        self.mapping, self.results, self.columns, self.config = m, None, None, None
        self._cache.clear()
        self.version += 1
        return self

    def _need(self, col, what):
        if not col or col not in self.df.columns:
            raise tio.TableError(f"Choose the column for the {what}.")
        return self.df[col]

    def _errors(self, S, e, cal, default):
        """sigma^2 = column^2 + (calibration x S)^2; missing errors use the default percentage."""
        with np.errstate(invalid="ignore"):
            e = np.where(e > 0, e, np.nan)
        guess = np.isnan(e) & np.isfinite(S)
        e = np.where(guess, np.abs(S) * float(default or 0) / 100.0, e)
        return np.sqrt(e ** 2 + (np.asarray(cal, float) / 100.0 * S) ** 2), guess

    def _map_wide(self, m):
        bands = [b for b in m.get("bands", []) if b.get("use", True) and b.get("flux")]
        if len(bands) < 2:
            raise tio.TableError("Choose at least two flux columns with their frequencies.")
        S, E, lim = [], [], []
        for b in bands:
            try:
                f = float(b.get("freq"))
            except (TypeError, ValueError):
                f = 0
            if not (np.isfinite(f) and f > 0):
                raise tio.TableError(f'Type the frequency for the column "{b["flux"]}".')
            s, l1 = tio.to_float(self._need(b["flux"], "flux"))
            k = tio.FLUX_TO_MJY[b.get("flux_unit", "mJy")]
            e = tio.to_float(self._need(b["err"], "error"))[0] if b.get("err") else np.full(len(s), np.nan)
            S.append(s * k)
            E.append(e * (k if b.get("err_kind", "abs") == "abs" else np.abs(s) * k / 100))
            lim.append(l1)
        self.S = np.stack(S, 1)
        cal = [float(b.get("cal") or 0) or float(m.get("cal") or 0) for b in bands]
        self.e, self.guessed = self._errors(self.S, np.stack(E, 1), cal, m.get("default_err", 10))
        self.limit = np.stack(lim, 1)
        self.nu = np.array([float(b["freq"]) * tio.FREQ_TO_MHZ[b.get("freq_unit", "MHz")] for b in bands])
        self.labels = [b.get("label") or tio._nice(v) for b, v in zip(bands, self.nu)]
        self.point_label = None
        self.flux_unit = bands[0].get("flux_unit", "mJy")
        self.first = np.arange(self.df.height)
        self.inverse = self.first
        self._names(m)

    def _map_long(self, m):
        nu = tio.to_float(self._need(m.get("freq"), "frequency"))[0] * tio.FREQ_TO_MHZ[m.get("freq_unit", "MHz")]
        s, lim = tio.to_float(self._need(m.get("flux"), "flux"))
        k = tio.FLUX_TO_MJY[m.get("flux_unit", "mJy")]
        s = s * k
        e = tio.to_float(self._need(m["err"], "error"))[0] * k if m.get("err") else np.full(len(s), np.nan)
        e, guess = self._errors(s, e, float(m.get("cal") or 0), m.get("default_err", 10))
        if m.get("id"):
            key = self._need(m["id"], "source name").cast(pl.String).fill_null("")
            code = key.rank("dense").to_numpy().astype(np.int64) - 1
        else:
            code = np.zeros(len(s), np.int64)
        order = np.argsort(code, kind="stable")
        c = code[order]
        start = np.r_[0, np.flatnonzero(np.diff(c)) + 1]
        size = np.diff(np.r_[start, len(c)])
        first = order[start]                                     # keep the order of the file
        rank = np.empty(len(first), np.int64)
        rank[np.argsort(first, kind="stable")] = np.arange(len(first))
        row = np.repeat(rank, size)
        col = np.arange(len(c)) - np.repeat(start, size)
        width = int(size.max())
        if width > 5000:
            raise tio.TableError(f"One source has {width:,} readings. Check the source name column.")

        def grid(v, fill):
            g = np.full((len(first), width), fill, dtype=np.asarray(v).dtype if fill is False else float)
            g[row, col] = v[order]
            return g
        self.S, self.e, self.nu = grid(s, np.nan), grid(e, np.nan), grid(nu, np.nan)
        self.limit, self.guessed = grid(lim, False), grid(guess, False)
        self.labels = None
        self.point_label = None
        if m.get("label") and m["label"] in self.df.columns:
            idx = np.full((len(first), width), -1, np.int64)
            idx[row, col] = order
            self.point_label = (self.df[m["label"]].cast(pl.String).fill_null(""), idx)
        self.flux_unit = m.get("flux_unit", "mJy")
        self.first = np.sort(first)
        inv = np.empty(len(s), np.int64)
        inv[order] = row
        self.inverse = inv
        self._names(m)

    def _names(self, m):
        src = self.df[m["id"]].cast(pl.String) if m.get("id") in self.df.columns else None
        if src is None:
            one = m.get("shape") == "long"
            self.ids = pl.Series("source", [self.name] if one else [f"Row {i + 1}" for i in range(len(self.first))])
        else:
            v = src[self.first]
            blank = v.is_null() | (v.str.strip_chars() == "")
            self.ids = pl.select(pl.when(blank).then(pl.lit("Row ") + pl.Series(np.arange(1, len(v) + 1)).cast(pl.String)).otherwise(v)).to_series().alias("source")
        self.ra = self.dec = None
        if m.get("ra") in self.df.columns and m.get("dec") in self.df.columns:
            self.ra = tio.to_degrees(self.df[m["ra"]], True)[self.first]
            self.dec = tio.to_degrees(self.df[m["dec"]], False)[self.first]

    # ------------------------------------------------------------ coverage: who has which reading
    @property
    def n(self):
        return len(self.S)

    @property
    def usable(self):
        with np.errstate(invalid="ignore"):
            return np.isfinite(self.S) & (self.S > 0) & (self.e > 0) & ~self.limit & (np.broadcast_to(self.nu, self.S.shape) > 0)

    def coverage(self):
        use = self.usable
        n = use.sum(1)
        out = {"sources": self.n, "bands": [], "readings": int(use.sum()), "limits": int(self.limit.sum()),
               "assumed_errors": int((self.guessed & use).sum()),
               "per_source": np.bincount(n).tolist(), "complete": int((n == n.max()).sum()) if self.n else 0,
               "fittable": int((count_distinct(np.broadcast_to(self.nu, self.S.shape), use) >= 2).sum()), "max": int(n.max()) if self.n else 0}
        if self.nu.ndim == 1:
            for j, v in enumerate(self.nu):
                g = use[:, j]
                out["bands"].append({"label": self.labels[j], "freq": float(v), "n": int(g.sum()),
                                     "median": float(np.median(self.S[g, j])) if g.any() else None})
        else:
            v, c = np.unique(np.round(np.where(use, self.nu, np.nan)[use], 6), return_counts=True)
            top = np.sort(np.argsort(-c)[:40])
            out["bands"] = [{"label": tio._nice(float(v[i])), "freq": float(v[i]), "n": int(c[i]), "median": None} for i in top]
            out["frequencies"] = len(v)
        return out

    # ------------------------------------------------------------ fit
    def fit(self, config=None, progress=None, **kw):
        c = config if isinstance(config, FitConfig) else FitConfig.make({**(config or {}), **kw})
        if self.nu is None:
            self.map()
        keys = list(dict.fromkeys(("powerlaw",) + c.candidates)) if c.model == "auto" else [c.model]
        nu_err = np.broadcast_to(self.nu, self.S.shape) * c.nu_err if c.nu_err > 0 and keys == ["powerlaw"] else None
        res = {}
        for i, k in enumerate(keys):
            step = (lambda f, i=i: progress((i + 0.95 * f) / len(keys))) if progress else None
            res[k] = fit(self.nu, self.S, self.e, k, c.nu0, "log" if nu_err is not None else c.space, c.errors,
                         nu_err, ~self.limit, step)
        best = np.zeros(self.n, int)
        dbic = None
        if len(keys) > 1:
            b = np.stack([np.where((res[k].flag == 0) & ((res[k].dof > 0) | (k == "powerlaw")), res[k].bic, np.inf) for k in keys])
            alt = b[1:].argmin(0) + 1
            with np.errstate(invalid="ignore"):
                gain = b[0] - b[alt, np.arange(self.n)]
            best = np.where(np.nan_to_num(gain, nan=-1, posinf=np.inf) >= c.min_dbic, alt, 0)
            dbic = np.where(best > 0, gain, 0.0)
            dbic = np.where(np.isfinite(dbic), dbic, np.nan)
        columns = self._columns(c, keys, res, best, dbic)
        with self.lock:
            self.config, self.results, self.keys, self.best, self.columns = c, res, keys, best, columns
            self._cache.clear()
            self.version += 1
        if progress:
            progress(1.0)
        return self

    def _columns(self, c, keys, res, best, dbic):
        n, rows = self.n, np.arange(self.n)
        pick = lambda get: np.stack([get(res[k]) for k in keys])[best, rows]
        flag = pick(lambda r: r.flag)
        n_used = pick(lambda r: r.n_used)
        flag = np.where((flag == 0) & (n_used < c.min_points), 1, flag)
        ok = flag == 0
        k_mjy = tio.FLUX_TO_MJY[self.flux_unit]

        def value(*names, scale=1.0):
            v, e = np.full(n, np.nan), np.full(n, np.nan)
            for i, k in enumerate(keys):
                vals = res[k].values()
                name = next((x for x in names if x in vals), None)
                if name:
                    g = ok & (best == i)
                    v[g], e[g] = vals[name][0][g] * scale, vals[name][1][g] * scale
            return v, e

        out = {}
        nu_shown = f"{c.nu0:g}MHz" if c.nu0 < 1000 else f"{c.nu0 / 1000:g}GHz"
        out["alpha"], out["e_alpha"] = value("alpha")
        self.new_units = {}
        s, es = value("S0", "S_syn", "A", scale=1 / k_mjy)
        s_name = {"freefree": "A_thin", "syn_th": f"S_syn_{nu_shown}"}.get(c.model, f"S_{nu_shown}")
        out[s_name], out["e_" + s_name] = s, es
        self.new_units[s_name] = self.new_units["e_" + s_name] = self.flux_unit
        for p, label, unit, scale in (("q", "q", None, 1), ("nu_t", "nu_turnover_MHz", "MHz", 1), ("nu_b", "nu_break_MHz", "MHz", 1),
                                      ("S_th", f"S_thermal_{nu_shown}", self.flux_unit, 1 / k_mjy)):
            if any(p in MODELS[k].params for k in keys):
                out[label], out["e_" + label] = value(p, scale=scale)
                if unit:
                    self.new_units[label] = self.new_units["e_" + label] = unit
        if "curved" in keys:
            nup, e_nup, _ = res["curved"].peak()
            g = ok & (best == keys.index("curved"))
            nu2 = np.broadcast_to(self.nu, self.S.shape)
            with np.errstate(all="ignore"):
                span = np.nanmax(np.where(self.usable, nu2, -np.inf), 1), np.nanmin(np.where(self.usable, nu2, np.inf), 1)
                g &= (nup < span[0] * 3) & (nup > span[1] / 3)          # a peak far outside the data is not a measurement
            out["nu_peak_MHz"], out["e_nu_peak_MHz"] = np.where(g, nup, np.nan), np.where(g, e_nup, np.nan)
            self.new_units["nu_peak_MHz"] = self.new_units["e_nu_peak_MHz"] = "MHz"
        if any(k not in ("powerlaw", "curved") for k in keys):
            loc = [res[k].local_index() for k in keys]
            out["alpha_local"] = np.where(ok, np.stack([v for v, _ in loc])[best, rows], np.nan)
            out["e_alpha_local"] = np.where(ok, np.stack([e for _, e in loc])[best, rows], np.nan)
        chi, dof = pick(lambda r: r.chi2), pick(lambda r: r.dof)
        out["chi2"] = np.where(ok, chi, np.nan)
        out["dof"] = np.maximum(dof, 0)
        out["chi2_red"] = np.where(ok, pick(lambda r: r.chi2_red), np.nan)
        out["p_value"] = np.where(ok, pick(lambda r: r.p_value), np.nan)
        out["n_freq"] = n_used
        use = self.usable
        nu2 = np.broadcast_to(self.nu, self.S.shape)
        with np.errstate(all="ignore"):
            lo, hi = np.where(use, nu2, np.inf).min(1), np.where(use, nu2, -np.inf).max(1)
        out["nu_min_MHz"], out["nu_max_MHz"] = np.where(use.any(1), lo, np.nan), np.where(use.any(1), hi, np.nan)
        self.new_units["nu_min_MHz"] = self.new_units["nu_max_MHz"] = "MHz"
        if dbic is not None:
            out["dBIC"] = np.where(ok, dbic, np.nan)
        df = pl.DataFrame(out)
        a = df["alpha"].to_numpy()
        if "alpha_local" in out:
            a = np.where(np.isfinite(a), a, out["alpha_local"])
        self.class_code = np.where(ok & np.isfinite(a), np.searchsorted(c.class_limits, np.nan_to_num(a), side="right"), 4)
        lookup = np.array([CLASS_NAMES[k] for k in CLASSES] + ["No fit"])
        df = df.with_columns(pl.Series("spectral_class", lookup[self.class_code]),
                             pl.Series("fit_model", np.array([MODELS[k].name for k in keys])[best]),
                             pl.Series("fit_status", np.array([FLAG_TEXT[i] for i in range(5)])[flag]))
        self.flag = flag
        # never overwrite a column that is already in the file
        clash = {x: x + "_sis" for x in df.columns if x in self.df.columns}
        self.new_units = {clash.get(x, x): u for x, u in self.new_units.items()}
        self.renamed = clash
        return df.rename(clash)

    def col(self, name):
        """The new column ``name``, whatever it had to be called."""
        return self.columns[self.renamed.get(name, name)]

    # ------------------------------------------------------------ table, filters, sorting
    def value(self, name):
        """Any column as numbers, one per source: new columns first, then the file's."""
        if self.columns is not None and name in self.columns.columns:
            return self.columns[name].cast(pl.Float64).fill_null(float("nan")).to_numpy()
        if name == "median_snr":
            return self._keep("snr", lambda: _nanmedian(np.where(self.usable, self.S / np.where(self.e > 0, self.e, np.nan), np.nan)))
        if name.startswith("index:"):                            # two-point index between two bands
            i, j = map(int, name[6:].split(","))
            return two_point(self.nu[i], self._pos(i), self.e[:, i], self.nu[j], self._pos(j), self.e[:, j])[0]
        if name.startswith("flux:"):
            return self._pos(int(name[5:]))
        if name in self.df.columns:
            return tio.to_float(self.df[name])[0][self.first]
        raise tio.TableError(f'There is no column called "{name}".')

    def _pos(self, j):
        return np.where(self.usable[:, j], self.S[:, j], np.nan)

    def _keep(self, key, make):
        if key not in self._cache:
            if len(self._cache) > 40:
                self._cache.clear()
            self._cache[key] = make()
        return self._cache[key]

    def select(self, flt=None):
        """Row numbers that pass the filter."""
        f = {k: v for k, v in (flt or {}).items() if v not in (None, "", [], "all")}
        if not f:
            return np.arange(self.n)
        return self._keep(("sel", repr(sorted(f.items(), key=lambda t: t[0]))), lambda: self._select(f))

    def _select(self, f):
        keep = np.ones(self.n, bool)
        if "class" in f and self.columns is not None:
            k = f["class"]
            keep &= self.class_code == (CLASSES.index(k) if k in CLASSES else 4)
        if "search" in f:
            keep &= self.ids.str.to_lowercase().str.contains(str(f["search"]).strip().lower(), literal=True).fill_null(False).to_numpy()
        if "min_n" in f:
            keep &= (self.columns[self.renamed.get("n_freq", "n_freq")].to_numpy() if self.columns is not None else self.usable.sum(1)) >= int(f["min_n"])
        if "exact_n" in f:
            keep &= self.usable.sum(1) == int(f["exact_n"])
        if "band" in f and self.nu.ndim == 1:
            keep &= self.usable[:, int(f["band"])]
        for name, lo, hi in f.get("ranges", []):
            v = self.value(name)
            with np.errstate(invalid="ignore"):
                if lo is not None:
                    keep &= v >= float(lo)
                if hi is not None:
                    keep &= v < float(hi)
        if "picked" in f:
            m = np.zeros(self.n, bool)
            m[[i for i in f["picked"] if 0 <= int(i) < self.n]] = True
            keep &= m
        return np.flatnonzero(keep)

    def order(self, flt=None, sort=None, desc=False):
        idx = self.select(flt)
        if not sort:
            return idx
        key = ("ord", repr(flt), sort, bool(desc))

        def make():
            if sort == "source":
                o = self.ids[idx].arg_sort(descending=bool(desc)).to_numpy()
                return idx[o]
            v = self.value(sort)[idx]
            o = np.argsort(-v if desc else v, kind="stable")          # NaN goes last both ways
            return idx[o]
        return self._keep(key, make)

    def class_counts(self, flt=None):
        f = {k: v for k, v in (flt or {}).items() if k != "class"}
        c = np.bincount(self.class_code[self.select(f)], minlength=5)
        return {"all": int(c.sum()), **{k: int(c[i]) for i, k in enumerate(CLASSES)}, "none": int(c[4])}

    # ------------------------------------------------------------ one source
    def freqs(self, i):
        return self.nu if self.nu.ndim == 1 else self.nu[i]

    def reading_labels(self, i):
        if self.labels is not None:
            return list(self.labels)
        if self.point_label is None:
            return [""] * self.S.shape[1]
        s, idx = self.point_label
        return [s[int(k)] if k >= 0 else "" for k in idx[i]]

    def readings(self, i):
        """All readings of one source as plain rows, missing ones included for wide tables."""
        nu, lab = self.freqs(i), self.reading_labels(i)
        rows = []
        for j in range(self.S.shape[1]):
            if not np.isfinite(nu[j]):
                continue
            has = np.isfinite(self.S[i, j])
            if self.nu.ndim == 2 and not has:
                continue
            rows.append({"label": lab[j], "nu": float(nu[j]), "S": float(self.S[i, j]) if has else None,
                         "e": float(self.e[i, j]) if has and np.isfinite(self.e[i, j]) else None, "limit": bool(self.limit[i, j]),
                         "assumed": bool(self.guessed[i, j])})
        return rows

    def best_fit(self, i):
        k = self.keys[self.best[i]]
        r = self.results[k]
        good = self.flag[i] == 0
        return k, (r.theta[i] if good else None), (r.cov[i] if good else None)

    # ------------------------------------------------------------ export
    def table(self, per="source", rows=None, only_new=False):
        """The original table with the new columns on the right."""
        new = self.columns
        if self.mapping["shape"] == "long":
            if per == "reading":
                take = self.inverse
                if rows is not None:
                    keep = np.isin(self.inverse, rows)
                    return pl.concat([self.df.filter(keep), new[take[keep]]], how="horizontal")
                return pl.concat([self.df, new[take]], how="horizontal")
            base = pl.DataFrame({self.mapping.get("id") or "source": self.ids})
            if self.ra is not None:
                base = base.with_columns(pl.Series("ra_deg", self.ra), pl.Series("dec_deg", self.dec))
        else:
            base = self.df
        if only_new:
            base = pl.DataFrame({self.mapping.get("id") or "source": self.ids})
        out = pl.concat([base, new], how="horizontal")
        return out if rows is None else out[np.asarray(rows)]

    def export(self, path, fmt=None, per="source", rows=None, only_new=False):
        fmt = fmt or tio.extension(path)
        tio.write_table(self.table(per, rows, only_new), path, fmt, {**self.info["units"], **self.new_units})
        return path


def _nanmedian(a):
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return np.nanmedian(a, 1)


# =============================================================== simulated catalogue for the demo
def demo(n=5000, seed=7):
    """A clearly labelled simulation with realistic gaps: survey footprints and flux limits
    decide who has which reading, so most sources miss some of them."""
    from .models import evaluate
    rng = np.random.default_rng(seed)
    ra, dec = rng.uniform(0, 360, n), np.degrees(np.arcsin(rng.uniform(-1, np.sin(np.radians(45)), n)))
    #        name        MHz    5-sigma mJy, dec range, calibration %
    sv = [("GLEAM", 200, 35, -90, 30, 8), ("TGSS", 147.5, 25, -53, 90, 10), ("SUMSS", 843, 8, -90, -30, 5), ("RACS", 887.5, 1.6, -90, 41, 5),
          ("MeerKAT", 1284, 0.3, -90, 45, 4), ("NVSS", 1400, 2.5, -40, 90, 3), ("VLASS", 3000, 1.0, -40, 90, 6), ("ATCA", 5500, 0.5, -90, -20, 5),
          ("AT20G", 19904, 20, -90, 0, 5)]
    nu = np.array([s[1] for s in sv], float)
    s0 = np.minimum(1.3 * rng.random(n) ** (-1 / 0.95), 30000)          # N(>S) ~ S^-0.95 at 1 GHz
    kind = rng.choice(4, n, p=[0.74, 0.12, 0.08, 0.06])
    al = np.where(kind == 2, rng.normal(-0.15, 0.25, n), rng.normal(-0.78, 0.17, n))
    th = {"powerlaw": np.column_stack([np.log(s0), al]), "curved": np.column_stack([np.log(s0), al, rng.normal(-0.16, 0.06, n)]),
          "ffa_ext": np.column_stack([np.log(s0 * 1.1), al, np.log(rng.uniform(120, 420, n))])}
    f = evaluate("powerlaw", nu, th["powerlaw"], 1000.0)
    f = np.where((kind == 1)[:, None], evaluate("curved", nu, th["curved"], 1000.0), f)
    f = np.where((kind == 3)[:, None], evaluate("ffa_ext", nu, th["ffa_ext"], 1000.0), f)
    noise = np.array([s[2] for s in sv]) / 5 * rng.uniform(0.8, 1.3, (n, len(sv)))
    e = np.hypot(noise, f * np.array([s[5] for s in sv]) / 100)
    S = f + e * rng.standard_normal(f.shape)
    seen = (S > 5 * noise) & (dec[:, None] >= [s[3] for s in sv]) & (dec[:, None] <= [s[4] for s in sv])
    seen[:, 7] &= rng.random(n) < 0.35                                  # targeted follow-up, not a survey
    S, e = np.where(seen, S, np.nan), np.where(seen, e, np.nan)
    keep = seen.any(1)
    h, d = ra / 15, np.abs(dec)
    name = [f"SIM J{int(a):02d}{int(a % 1 * 60):02d}{int(a * 60 % 1 * 60):02d}{'-' if z < 0 else '+'}{int(b):02d}{int(b % 1 * 60):02d}{int(b * 60 % 1 * 60):02d}"
            for a, b, z in zip(h, d, dec)]
    out = {"name": name, "ra": ra.round(5), "dec": dec.round(5)}
    for j, s in enumerate(sv):
        out[f"S_{s[0]}_{s[1]:g}MHz"] = np.round(S[:, j], 3)
        out[f"e_S_{s[0]}_{s[1]:g}MHz"] = np.round(e[:, j], 3)
    df = pl.DataFrame(out).fill_nan(None).filter(keep)
    cat = Catalogue(df, "simulated_demo", "simulated", {"units": {c: "mJy" for c in df.columns if "MHz" in c}, "sheets": [], "format": "simulation",
                                                        "notes": ["This is a simulation, not real data."]})
    return cat
