"""Read and write tables in every format astronomers actually use, and work out
which columns are fluxes, errors and frequencies."""
from __future__ import annotations

import csv
import difflib
import io
import re
from pathlib import Path

import numpy as np
import polars as pl

FREQ_TO_MHZ = {"Hz": 1e-6, "kHz": 1e-3, "MHz": 1.0, "GHz": 1e3}
FLUX_TO_MJY = {"uJy": 1e-3, "mJy": 1.0, "Jy": 1e3}
READS = {"csv": "CSV", "tsv": "TSV", "txt": "text", "dat": "text", "ecsv": "ECSV", "xlsx": "Excel", "xls": "Excel",
         "xlsm": "Excel", "xlsb": "Excel", "ods": "OpenDocument", "fits": "FITS", "fit": "FITS", "fts": "FITS",
         "vot": "VOTable", "xml": "VOTable", "votable": "VOTable", "parquet": "Parquet", "pq": "Parquet"}
WRITES = ("csv", "tsv", "xlsx", "fits", "vot", "ecsv", "parquet")
NULLS = ["", "NA", "N/A", "n/a", "na", "NaN", "nan", "NAN", "null", "NULL", "None", "none", "-", "--", "---", "...", "…", "INDEF", '""', "*"]
XLSX_ROWS = 1_048_575

# survey name -> frequency in MHz, used when a column says "NVSS_flux" and no number
SURVEYS = {
    "vlssr": 73.8, "vlss": 73.8, "lolss": 54, "lotss": 144, "tgss": 147.5, "gleam": 200, "wenss": 325, "wish": 352,
    "texas": 365, "txs": 365, "mrc": 408, "sumss": 843, "mgps": 843, "racslow": 887.5, "racsmid": 1367.5,
    "racshigh": 1655.5, "racs": 887.5, "emu": 943.5, "meerkat": 1284, "nvss": 1400, "first": 1400, "vlass": 3000,
    "gb6": 4850, "87gb": 4850, "pmn": 4850, "crates": 8400, "at20g": 19904,
}


class TableError(ValueError):
    """A problem the user can fix; the message says how."""


# =============================================================== reading
def extension(name):
    parts = Path(str(name)).name.lower().split(".")
    if len(parts) > 2 and parts[-1] in ("gz", "bz2"):
        return parts[-2]
    return parts[-1] if len(parts) > 1 else ""


def read_table(path, sheet=None):
    """Return (DataFrame, info). info has units, notes, sheet names."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise TableError(f"There is no file at {path}")
    if path.stat().st_size == 0:
        raise TableError("The file is empty.")
    ext = extension(path.name)
    info = {"units": {}, "notes": [], "sheets": [], "format": READS.get(ext, "text")}
    try:
        if ext in ("xlsx", "xls", "xlsm", "xlsb", "ods"):
            df = _read_excel(path, sheet, info)
        elif ext in ("fits", "fit", "fts"):
            df = _read_fits(path, info)
        elif ext in ("vot", "votable", "xml", "ecsv"):
            df = _read_astropy(path, ext, info)
        elif ext in ("parquet", "pq"):
            df = pl.read_parquet(path)
        else:
            df = _read_text(path, info)
    except TableError:
        raise
    except Exception as err:
        raise TableError(f"This {info['format']} file could not be read: {str(err).splitlines()[0][:300]}") from err
    df = df.select([c for c in df.columns if df[c].dtype not in (pl.List, pl.Array, pl.Struct, pl.Object)])
    df = df.rename({c: c.strip() for c in df.columns if c != c.strip() and c.strip() not in df.columns})
    if df.width == 0 or df.height == 0:
        raise TableError("The file has no rows of data.")
    return df, info


def _read_text(path, info):
    import bz2
    import gzip
    opener = {".gz": gzip.open, ".bz2": bz2.open}.get(path.suffix.lower(), open)
    with opener(path, "rb") as fh:
        head = fh.read(200_000)
        if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
            raw = head + fh.read()
            return read_text(raw.decode("utf-16"), info)
    text = head.decode("utf-8-sig", "replace")
    lines = [ln for ln in text.splitlines()[:400]]
    skip = next((i for i, ln in enumerate(lines) if ln.strip() and not ln.lstrip().startswith("#")), 0)
    body = [ln for ln in lines[skip:] if ln.strip() and not ln.lstrip().startswith("#")][:60]
    if not body:
        raise TableError("The file has no rows of data.")
    delim = delimiter(body)
    if delim is None or any(re.fullmatch(r"[-+| ]{4,}|(-+[\t,; ]*)+", ln) for ln in body[1:3]):
        with opener(path, "rt", encoding="utf-8-sig", errors="replace") as fh:
            return read_text(fh.read(), info)
    header = _has_header(next(csv.reader([body[0]], delimiter=delim)))
    decimal = delim == ";" and bool(re.search(r"\d,\d", "".join(body[1:]))) and not re.search(r"\d\.\d", "".join(body[1:]))
    src = path if opener is open else opener(path, "rb").read()
    df = pl.read_csv(src, separator=delim, has_header=header, skip_rows=skip, comment_prefix="#", null_values=NULLS,
                     infer_schema_length=20000, ignore_errors=False, truncate_ragged_lines=True, decimal_comma=decimal,
                     encoding="utf8-lossy", try_parse_dates=False)
    return _tidy(df, header, info)


def read_text(text, info=None):
    """Parse a pasted table: tabs, commas, semicolons, pipes or spaces, with or without a header."""
    info = info if info is not None else {"units": {}, "notes": []}
    lines = [ln.replace("\u00a0", " ").rstrip(" \r") for ln in text.splitlines()]
    comments = [ln.lstrip("# ").strip() for ln in lines if ln.lstrip().startswith("#")]
    lines = [ln for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]
    lines = [ln for ln in lines if not re.fullmatch(r"[\s|+\-:=]{3,}", ln) or not re.search(r"-{2,}|={2,}|\+", ln)]
    if not lines:
        raise TableError("There is no data in the text.")
    d = delimiter(lines[:60])
    if d is None:
        rows = [ln.split() for ln in lines]
    else:
        rows = [[c.strip() for c in r] for r in csv.reader(lines, delimiter=d)]
        if d == "|" and all(r and r[0] == "" and r[-1] == "" for r in rows):
            rows = [r[1:-1] for r in rows]
    width = max(set(map(len, rows)), key=[len(r) for r in rows].count)
    head = rows[0]
    header = _has_header(head)
    if not header and d is None and comments and len(comments[-1].split()) == width:
        rows.insert(0, comments[-1].split())
        header = True
    names = rows[0] if header else [f"column_{i + 1}" for i in range(width)]
    if header and len(names) != width and d is None and len(names) > width:
        # "Freq (GHz)" splits into two words when columns are separated by spaces
        names = [m.strip() for m in re.findall(r"[^\s(\[]+(?:\s*[(\[][^)\]]*[)\]])?", lines[0])]
    body = rows[1:] if header else rows
    if header and body and all(re.fullmatch(r"(?i)[\[(]?(|-|jy|mjy|ujy|μjy|µjy|deg|[mgk]?hz|h:m:s|d:m:s|arcsec|\"h:m:s\"|jy/beam|mjy/beam)[\])]?", c.strip()) for c in body[0]):
        info["units"].update({n: u.strip() for n, u in zip(names, body[0]) if u.strip()})   # VizieR units row
        body = body[1:]
    names = (names + [f"column_{i + 1}" for i in range(len(names), width)])[:width]
    seen = {}
    for i, n in enumerate(names):
        n = n or f"column_{i + 1}"
        seen[n] = seen.get(n, 0) + 1
        names[i] = n if seen[n] == 1 else f"{n}_{seen[n]}"
    bad = sum(len(r) != width for r in body)
    if bad:
        info["notes"].append(f"{bad} line{'s' if bad > 1 else ''} had a different number of columns. Missing cells were left empty.")
    cols = {n: [(r[i] if i < len(r) else "") for r in body] for i, n in enumerate(names)}
    if not body:
        raise TableError("There is a header but no rows of data.")
    df = pl.DataFrame({n: _infer(v, d == ";") for n, v in cols.items()})
    return _tidy(df, True, info)


def delimiter(lines):
    """The separator that splits every line into the same number of parts (>1). None = spaces."""
    for d in ("\t", ";", "|"):                     # unambiguous separators win over the comma
        n = [len(r) for r in csv.reader(lines, delimiter=d)]
        if min(n) > 1 and n.count(max(set(n), key=n.count)) >= 0.9 * len(n):
            return d
    best, score = None, 0
    for d in ("\t", ",", ";", "|"):
        n = [len(r) for r in csv.reader(lines, delimiter=d)]
        common = max(set(n), key=n.count)
        s = n.count(common) / len(n) * (1 + 0.01 * min(common, 50))
        if common > 1 and s > score and n.count(common) >= 0.6 * len(n):
            if d == "," and all(re.fullmatch(r"\s*[^\s,]+(\s+[^\s,]*,?\S*)*\s*", ln) and ln.count(",") <= 1 and len(ln.split()) >= 2 for ln in lines) and not re.search(r"[A-Za-z]\s*,", lines[0]):
                continue
            best, score = d, s
    return best


def _num(s):
    s = s.strip().strip('"').lstrip("<≤>~").strip().replace("−", "-").replace("–", "-")
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"-?\d+,\d+([eE][-+]?\d+)?", s):
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _has_header(cells):
    cells = [c.strip() for c in cells if c.strip()]
    if not cells:
        return False
    return sum(_num(c) is None for c in cells) > len(cells) / 2


def _infer(values, _semi):
    nul = set(NULLS)
    out, limit = [], False
    for v in values:
        v = v.strip()
        if v in nul:
            out.append(None)
            continue
        if v[:1] in "<≤":
            limit = True
        x = _num(v)
        if x is None:
            return pl.Series([None if w.strip() in nul else w.strip() for w in values], dtype=pl.String)
        out.append(x)
    if limit:                                      # keep "<0.5" visible: it is an upper limit
        return pl.Series([None if w.strip() in nul else w.strip() for w in values], dtype=pl.String)
    return pl.Series(out, dtype=pl.Float64)


def _tidy(df, header, info):
    if not header:
        df = df.rename({c: f"column_{i + 1}" for i, c in enumerate(df.columns)})
        info["notes"].append("No header row was found, so the columns were numbered.")
    drop = [c for c in df.columns if df[c].null_count() == df.height and (c.startswith("_duplicated") or not c.strip())]
    return df.drop(drop)


def _read_excel(path, sheet, info):
    import fastexcel
    book = fastexcel.read_excel(str(path))
    info["sheets"] = list(book.sheet_names)
    name = sheet if sheet in info["sheets"] else info["sheets"][0]
    info["sheet"] = name
    # find the header row: the first row that is followed by data and mostly text
    probe = book.load_sheet(name, header_row=None, n_rows=30, dtypes="string").to_polars().rows()
    filled = [sum(c not in (None, "") for c in r) for r in probe]
    if not filled:
        raise TableError(f'The sheet "{name}" is empty.')
    top = max(filled)
    row = next((i for i, n in enumerate(filled) if n >= max(2, 0.6 * top)), 0)
    has = _has_header([str(c or "") for c in probe[row]])
    df = book.load_sheet(name, header_row=row if has else None, skip_rows=None if has else row,
                         schema_sample_rows=5000).to_polars()
    if row and has:
        info["notes"].append(f"The table starts on row {row + 1} of the sheet.")
    df = df.rename({c: re.sub(r"\s+", " ", c).strip() or f"column_{i}" for i, c in enumerate(df.columns)}, strict=False)
    out = []
    for c in df.columns:
        s = df[c]
        if s.dtype == pl.String:
            v = [w or "" for w in s.head(2000).to_list()]
            if any(w.strip() and w.strip() not in NULLS for w in v) and _infer(v, False).dtype == pl.Float64:
                f = s.str.strip_chars().replace(NULLS, [None] * len(NULLS)).str.replace_all(",", "").cast(pl.Float64, strict=False)
                if f.null_count() - s.str.strip_chars().is_in(NULLS).fill_null(True).sum() <= 0:
                    s = f.alias(c)
        out.append(s)
    df = pl.DataFrame(out)
    return _tidy(df.filter(~pl.all_horizontal(pl.all().is_null())), has, info)


def _native(a):
    a = np.asarray(a)
    return a.astype(a.dtype.newbyteorder("=")) if a.dtype.byteorder == ">" else a


def _read_fits(path, info):
    from astropy.io import fits
    with fits.open(path, memmap=True) as hdus:
        tables = [h for h in hdus if isinstance(h, (fits.BinTableHDU, fits.TableHDU)) and len(h.columns)]
        if not tables:
            raise TableError("This FITS file has no table in it. Images cannot be fitted here.")
        h = max(tables, key=lambda t: len(t.data))
        cols, wide = {}, 0
        for c in h.columns:
            a = h.data[c.name]
            if getattr(a, "ndim", 1) != 1 or a.dtype.kind in "OcV":
                wide += 1
                continue
            if a.dtype.kind in "SU":
                s = np.char.strip(np.asarray(a).astype(str))
                cols[c.name] = pl.Series(s.tolist(), dtype=pl.String)
            else:
                v = _native(a)
                if c.null is not None and v.dtype.kind in "iu":
                    v = np.where(v == c.null, np.nan, v)
                cols[c.name] = pl.Series(v)
            if c.unit:
                info["units"][c.name] = str(c.unit)
        if wide:
            info["notes"].append(f"{wide} columns hold arrays instead of single values and were skipped.")
        return pl.DataFrame(cols)


def _read_astropy(path, ext, info):
    import warnings

    from astropy.table import Table
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        t = Table.read(path, format="ascii.ecsv" if ext == "ecsv" else "votable")
    cols = {}
    for n in t.colnames:
        c = t[n]
        if c.ndim != 1:
            continue
        a = np.ma.filled(c.astype(float), np.nan) if c.dtype.kind in "iuf" and np.ma.is_masked(c) else np.asarray(c)
        if a.dtype.kind in "OSU":
            m = np.ma.getmaskarray(c)
            cols[n] = pl.Series([None if k else (v.decode() if isinstance(v, bytes) else str(v)).strip() for v, k in zip(a.tolist(), m)], dtype=pl.String)
        else:
            cols[n] = pl.Series(_native(a))
        if c.unit is not None:
            info["units"][n] = str(c.unit)
    return pl.DataFrame(cols)


# =============================================================== writing
def write_table(df, path, fmt, units=None):
    units = {k: v for k, v in (units or {}).items() if k in df.columns}
    if fmt == "csv":
        df.write_csv(path)
    elif fmt == "tsv":
        df.write_csv(path, separator="\t")
    elif fmt == "parquet":
        df.write_parquet(path)
    elif fmt == "xlsx":
        if df.height > XLSX_ROWS:
            raise TableError(f"Excel holds at most {XLSX_ROWS:,} rows and this table has {df.height:,}. Use CSV, FITS or Parquet.")
        import xlsxwriter
        with xlsxwriter.Workbook(str(path), {"constant_memory": True, "nan_inf_to_errors": False, "strings_to_urls": False,
                                             "strings_to_formulas": False}) as wb:
            ws = wb.add_worksheet("catalogue")
            bold = wb.add_format({"bold": True, "bg_color": "#EAF0FF", "bottom": 1})
            ws.freeze_panes(1, 0)
            for j, c in enumerate(df.columns):
                ws.write_string(0, j, c, bold)
                ws.set_column(j, j, min(max(len(c) + 2, 11), 28))
            for i, row in enumerate(df.iter_rows(), 1):
                for j, v in enumerate(row):
                    if v is None or (isinstance(v, float) and not np.isfinite(v)):
                        continue
                    ws.write_string(i, j, v[:32767]) if isinstance(v, str) else ws.write(i, j, v)
    elif fmt in ("fits", "vot", "ecsv"):
        from astropy import units as u
        from astropy.table import MaskedColumn, Table
        t = Table()
        for c in df.columns:
            s = df[c]
            if s.dtype.is_numeric():
                a = s.to_numpy() if s.null_count() == 0 else s.cast(pl.Float64).fill_null(float("nan")).to_numpy()
                t[c] = np.array(a)
            elif s.dtype == pl.Boolean:
                t[c] = s.fill_null(False).to_numpy()
            else:
                v = s.cast(pl.String).fill_null("")
                t[c] = MaskedColumn(np.array(v.to_list(), dtype=str), mask=s.is_null().to_numpy()) if fmt == "ecsv" else np.array(v.to_list(), dtype=str)
            if c in units:
                try:
                    t[c].unit = u.Unit(units[c])
                except (ValueError, TypeError):
                    pass
        t.write(path, format={"fits": "fits", "vot": "votable", "ecsv": "ascii.ecsv"}[fmt], overwrite=True)
    else:
        raise TableError(f"Unknown format: {fmt}")


# =============================================================== numbers from columns
def to_float(series):
    """(values, upper-limit mask). Understands "<0.5", "1,234.5" and Unicode minus signs."""
    if series.dtype.is_numeric():
        return series.cast(pl.Float64).fill_null(float("nan")).to_numpy().copy(), np.zeros(len(series), bool)
    s = series.cast(pl.String).str.strip_chars()
    limit = s.str.contains(r"^[<≤]").fill_null(False).to_numpy()
    v = s.str.replace(r"^[<≤>~]\s*", "").str.replace_all("−", "-").str.replace_all(r"(\d),(\d{3})", "$1$2").cast(pl.Float64, strict=False)
    return v.fill_null(float("nan")).to_numpy().copy(), limit.copy()


def to_degrees(series, is_ra):
    """Positions in degrees, from numbers or from sexagesimal text."""
    if series.dtype.is_numeric():
        return to_float(series)[0]
    s = series.cast(pl.String).str.strip_chars().str.replace_all("[−–]", "-")
    v = s.cast(pl.Float64, strict=False)
    if v.null_count() < len(v) or v.null_count() == 0:
        if v.null_count() <= s.null_count() + 0.5 * len(v):
            return v.fill_null(float("nan")).to_numpy().copy()
    neg = s.str.starts_with("-").fill_null(False).to_numpy()
    p = s.str.extract_all(r"\d+(?:\.\d+)?")
    get = lambda i: p.list.get(i, null_on_oob=True).cast(pl.Float64, strict=False).to_numpy()
    d = get(0) + np.nan_to_num(get(1)) / 60 + np.nan_to_num(get(2)) / 3600
    return np.where(neg, -d, d) * (15.0 if is_ra else 1.0)


# =============================================================== which column is what
_UNIT = re.compile(r"(?i)(?<![a-z])(mjy|[uμµ]jy|microjy|jy)(?![a-z])|(mjy|ujy|jy)$")
_FREQ = re.compile(r"(?i)(?<![0-9.])(\d+(?:[.p]\d+)?|\d{1,2}_\d{1,2}(?=_?ghz))[\s_]*(ghz|mhz|khz|hz)?(?![0-9])")
_ERR = re.compile(r"(?i)(^e_|^e(?=[sf](int|peak|tot|\d|_|nu|p?\d))|^e(?=[a-z]*\d+)(?!mu)|err|sigma|^sig_|unc|^d_?(?=[sf]_?\d)|_e$|_e_|^u_|_sd$|std|±|^σ)")
_FLUX = re.compile(r"(?i)(flux|^s_?\d|^f_?\d|^s$|^s_|_s$|sint|fint|stot|ftot|fpeak|speak|^[sf]p_?\d|total|integ|(^|_)int(_|$)|peak|dens|jy|^s[_ν]|^\d)")
_NOT = re.compile(r"(?i)(alpha|spec|spindex|index|chi|^_?ra|^_?de|psf|maj|minor|(^|_)pa($|_)|^[ab]_|background|bkg|resid|rms|noise|flag|ratio|snr|s2n|(^|_)sep|dist|(^|_)mag|width|^n_|nmatch|count|theta|^z$|(^|_)id$|recno|beam|local|sigma_?level|quality)")
_ID = re.compile(r"(?i)^(name|source|source_?name|src|src_?name|id|object|obj|iau.*|designation|target|gleam|racs|source_?id|component_?name|.*_name|.*_id|sourceid|cat.*id|pn_?g?)$")
_RA = re.compile(r"(?i)^_?(ra|r\.a\.|right.?ascension|ra_?j?2000|raj2000|ra_?deg|ra_?icrs|alpha_?j2000|ra[ _(\[].*)$")
_DEC = re.compile(r"(?i)^_?(de|dec|decl|declination|de_?j2000|dej2000|decj2000|dec_?j?2000|dec_?deg|de_?icrs|delta_?j2000|dec[ _(\[].*)$")
_NU = re.compile(r"(?i)^(freq.*|frequency.*|nu|ν|nu[ _(\[].*|ν[ _(\[].*|obs_?freq.*|[mg]hz|band_?freq.*)$")


def flux_unit(text):
    m = _UNIT.search(str(text or "").replace("/beam", ""))
    if not m:
        return None
    t = (m.group(1) or m.group(2)).lower().replace("μ", "u").replace("µ", "u").replace("microjy", "ujy")
    return {"mjy": "mJy", "ujy": "uJy", "jy": "Jy"}[t]


def freq_unit(text):
    m = re.search(r"(?i)(ghz|mhz|khz|hz)", str(text or ""))
    return {"ghz": "GHz", "mhz": "MHz", "khz": "kHz", "hz": "Hz"}[m.group(1).lower()] if m else None


def band_of(name):
    """(frequency in MHz, had_unit, label) read from a column name, or None."""
    flat = re.sub(r"[^a-z0-9]", "", name.lower())
    survey = next((k for k in sorted(SURVEYS, key=len, reverse=True) if k in flat and (k != "first" or "flux" in flat or flat in ("first", "efirst"))
                   and (k != "emu" or re.search(r"(^|[^a-z])e?_?emu([^a-z]|$)", name.lower()))), None)
    text = re.sub(r"(?i)(j2000|b1950|at20g|87gb|gb6)", "", name)
    for m in _FREQ.finditer(text):
        v = float(m.group(1).replace("p", ".").replace("_", "."))
        unit = (m.group(2) or "").lower()
        if v <= 0:
            continue
        if unit:
            mhz = v * {"ghz": 1e3, "mhz": 1, "khz": 1e-3, "hz": 1e-6}[unit]
        else:
            mhz = v if v >= 25 else v * 1e3
        if 5 <= mhz <= 1e6:
            return mhz, bool(unit), survey
    if survey:
        return SURVEYS[survey], True, survey
    return None


_STOP = {"FLUX", "INT", "PEAK", "TOTAL", "ERR", "ERROR", "MHZ", "GHZ", "KHZ", "MJY", "UJY", "JY", "RMS", "DENSITY", "FINT", "SINT", "STOT", "FTOT", "FPEAK", "SPEAK"}


def _tag(name):
    """An instrument name written in capitals inside a column name: S_ATCA_5500 -> ATCA."""
    for w in re.findall(r"(?<![A-Za-z])[A-Z][A-Za-z]*[A-Z][A-Za-z]*(?![a-z])", re.sub(r"(?i)[gmk]?hz|[mu]?jy", " ", name)):
        if len(w) >= 3 and w.upper() not in _STOP:
            return w
    return ""


def _nice(mhz):
    return f"{mhz / 1e3:g} GHz" if mhz >= 1000 else f"{mhz:g} MHz"


def guess_mapping(df, units=None):
    """Work out the layout. The user sees and can change every choice."""
    units = units or {}
    num = {}
    for c in df.columns:
        if df[c].dtype.is_numeric():
            num[c] = True
        elif df[c].dtype == pl.String:
            v = [x for x in df[c].drop_nulls().head(400).to_list() if x.strip() not in NULLS]
            num[c] = bool(v) and sum(_num(x) is not None for x in v) >= 0.95 * len(v)
        else:
            num[c] = False
    text = [c for c in df.columns if df[c].dtype == pl.String and not num[c]]
    ra = next((c for c in df.columns if _RA.match(c)), None)
    dec = next((c for c in df.columns if _DEC.match(c)), None)
    ids = [c for c in df.columns if _ID.match(c) and c not in (ra, dec)]
    name = (next((c for c in ids if c in text), None) or next((c for c in text if c not in (ra, dec) and df[c].n_unique() > 0.5 * df.height), None)
            or next(iter(ids), None))

    flux, errs = {}, {}
    for c in df.columns:
        if not num[c] or c in (ra, dec, name) or _NU.match(c):
            continue
        b = band_of(c)
        if b is None:
            continue
        if _NOT.search(c) and not re.search(r"(?i)flux|jy", c):
            continue
        if re.search(r"(?i)alpha|spindex|spec|chi|resid|local|background|rms|fit|model|pred", c):
            continue
        plain = re.sub(r"[^a-z]", "", re.sub(r"(?i)[gmk]?hz", "", c.lower()))
        if _ERR.search(c):
            errs.setdefault(b[0], []).append(c)
        elif _FLUX.search(c) or (b[2] and plain in (b[2], re.sub(r"\d", "", b[2]))) or flux_unit(units.get(c)):
            flux.setdefault((b[0], b[2] or _tag(c)), []).append((c, b))

    def rank(c):
        s = c.lower()
        kind = 2 if re.search(r"peak|(^|_)[sf]p_?\d|pk", s) else 0 if re.search(r"int|tot", s) else 1
        return kind, len(s), df.columns.index(c)

    bands = []
    for mhz, tag in sorted(flux, key=lambda t: (t[0], t[1] or "")):
        c, b = min(flux[mhz, tag], key=lambda t: rank(t[0]))
        strip = lambda n: re.sub(r"(?i)(^e_|err(or)?|sigma|unc(ertainty)?|^e(?=[sf])|^d(?=[sf])|_e$|std|^u_)", "", n).strip("_ ").lower()
        cand = errs.get(mhz, [])
        same = [n for n in cand if ((band_of(n) or (0, 0, None))[2] or _tag(n)) == tag]
        cand = same or [n for n in cand if len([k for k in flux if k[0] == mhz]) == 1]
        err = max(cand, key=lambda n: (difflib.SequenceMatcher(None, strip(n), c.lower()).ratio(), -abs(df.columns.index(n) - df.columns.index(c))), default=None)
        u = flux_unit(units.get(c)) or flux_unit(c)
        label = {"racslow": "RACS-low", "racsmid": "RACS-mid", "racshigh": "RACS-high", "meerkat": "MeerKAT", "lotss": "LoTSS",
                 "lolss": "LoLSS", "vlssr": "VLSSr"}.get(b[2], (b[2] or "").upper()) or _tag(c)
        bands.append({"flux": c, "err": err, "freq": mhz if mhz < 1000 else mhz / 1e3, "freq_unit": "MHz" if mhz < 1000 else "GHz",
                      "flux_unit": u or "mJy", "unit_known": bool(u), "label": label or _nice(mhz), "cal": 0.0, "use": True})
    # flux1, flux2, flux3 ... are numbers of columns, not frequencies in GHz
    raw = [re.search(r"\d+", b["flux"]) for b in bands]
    if len(bands) > 1 and all(b["freq_unit"] == "GHz" and float(b["freq"]).is_integer() and not re.search(r"(?i)hz", b["flux"]) for b in bands):
        k = sorted(int(m.group()) for m in raw if m)
        if k in (list(range(1, len(k) + 1)), list(range(len(k)))):
            for b in bands:
                b.update(freq=None, freq_unit="MHz", label=b["flux"])
    common = dict(id=name, ra=ra, dec=dec, default_err=10.0, cal=0.0)

    nu = next((c for c in df.columns if num[c] and _NU.match(c)), None)
    if nu and len(bands) < 2:
        f = next((c for c in df.columns if num[c] and c not in (nu, ra, dec) and _FLUX.search(c) and not _ERR.search(c) and not _NOT.search(c)), None)
        rest = [c for c in df.columns if num[c] and c not in (nu, ra, dec, name, f)]
        if f is None and rest:
            f = next((c for c in rest if not _ERR.search(c) and not _NOT.search(c)), None)
        if f:
            err = next((c for c in rest if c != f and (_ERR.search(c) or re.fullmatch(r"(?i)e|err|σ|sigma|rms|noise", c)) and not re.search(r"(?i)freq|^e_nu|band", c)), None)
            lab = next((c for c in text if re.search(r"(?i)survey|telescope|instr|band|array|facility|obs", c)), None)
            key = next((c for c in ids if c != lab and df[c].n_unique() < df.height), None) or next(
                (c for c in text if c != lab and c not in (ra, dec) and df[c].n_unique() < df.height), None)
            med = float(np.nanmedian(to_float(df[nu])[0]))
            fu = freq_unit(units.get(nu)) or freq_unit(nu)
            u = flux_unit(units.get(f)) or flux_unit(f)
            return {"shape": "long", **common, "id": key, "freq": nu, "freq_unit": fu or ("GHz" if med < 100 else "Hz" if med > 1e7 else "MHz"),
                    "freq_unit_known": bool(fu), "flux": f, "flux_unit": u or "mJy", "unit_known": bool(u), "err": err, "label": lab}
    return {"shape": "wide", **common, "bands": bands}


def buffer_name(name, fallback="catalogue"):
    s = re.sub(r"[^A-Za-z0-9._+-]+", "_", Path(str(name or fallback)).stem).strip("._") or fallback
    return s[:80]


__all__ = ["read_table", "read_text", "write_table", "guess_mapping", "to_float", "to_degrees", "TableError", "io"]
