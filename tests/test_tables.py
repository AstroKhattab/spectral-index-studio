"""Reading, writing, column detection and - above all - sources that miss readings."""
import gzip

import numpy as np
import polars as pl
import pytest

from spectral_index_studio import Catalogue, demo, fit
from spectral_index_studio.io import TableError, guess_mapping, read_table, read_text

NU = {"TGSS": 147.5, "RACS": 887.5, "NVSS": 1400.0, "VLASS": 3000.0}


def small():
    """Five sources; only the first has every reading."""
    n = None
    return pl.DataFrame({
        "name": ["A", "B", "C", "D", "E"], "ra": [10.0, 20, 30, 40, 50], "dec": [-1.0, -2, -3, -4, -5],
        "S_TGSS_147.5MHz": [100.0, 50, n, n, n], "e_S_TGSS_147.5MHz": [10.0, 5, n, n, n],
        "S_RACS_887.5MHz": [30.0, n, 12, n, n], "e_S_RACS_887.5MHz": [1.0, n, 0.5, n, n],
        "S_NVSS_1400MHz": [20.0, 10, 9, 5, n], "e_S_NVSS_1400MHz": [0.6, 0.4, 0.4, 0.3, n],
        "S_VLASS_3000MHz": [11.0, n, 5, n, n], "e_S_VLASS_3000MHz": [0.6, n, 0.3, n, n]})


def test_each_source_is_fitted_on_the_readings_it_has():
    c = Catalogue(small()).map()
    c.fit(space="log")
    assert c.columns["n_freq"].to_list() == [4, 2, 3, 1, 0]
    assert c.columns["fit_status"].to_list() == ["ok", "ok", "ok", "too few points", "too few points"]
    # B has two readings: the exact two-point formula
    a = np.log(50 / 10) / np.log(147.5 / 1400)
    s = np.hypot(5 / 50, 0.4 / 10) / np.log(1400 / 147.5)
    assert c.columns["alpha"][1] == pytest.approx(a, rel=1e-12) and c.columns["e_alpha"][1] == pytest.approx(s, rel=1e-12)
    # C: identical to a fit on its three readings alone
    r = fit([887.5, 1400, 3000], [[12, 9, 5.0]], [[0.5, 0.4, 0.3]], space="log")
    assert c.columns["alpha"][2] == pytest.approx(r.theta[0, 1], rel=1e-12)
    assert np.isnan(c.columns["alpha"][3]) and np.isnan(c.columns["alpha"][4])
    assert c.columns["nu_min_MHz"][2] == 887.5 and c.columns["nu_max_MHz"][1] == 1400


def test_coverage_counts():
    v = Catalogue(small()).map().coverage()
    assert [b["n"] for b in v["bands"]] == [2, 2, 4, 2]
    assert v["per_source"] == [1, 1, 1, 1, 1] and v["fittable"] == 3 and v["readings"] == 10


@pytest.mark.parametrize("space", ["log", "flux"])
def test_wide_and_long_layouts_give_the_same_answer(space):
    w = Catalogue(demo(400).df).map()
    rows = []
    for i in np.random.default_rng(0).permutation(w.n):                    # shuffled sources
        rows += [(w.ids[int(i)], r["label"], r["nu"] / 1e3, r["S"], r["e"]) for r in w.readings(int(i)) if r["S"] is not None]
    rows = [rows[i] for i in np.random.default_rng(1).permutation(len(rows))]   # and shuffled readings
    lg = Catalogue(pl.DataFrame(rows, schema=["source", "survey", "freq_GHz", "flux_mJy", "e_flux"], orient="row"))
    m = lg.guess()
    assert (m["shape"], m["id"], m["freq"], m["freq_unit"], m["flux"], m["err"], m["label"]) == ("long", "source", "freq_GHz", "GHz", "flux_mJy", "e_flux", "survey")
    w.fit(space=space)
    lg.map(m).fit(space=space)
    a = w.table().select("name", "alpha", "e_alpha", "n_freq").rename({"name": "source"}).sort("source")
    b = lg.table().select("source", "alpha", "e_alpha", "n_freq").sort("source")
    assert a["source"].to_list() == b["source"].to_list() and a["n_freq"].to_list() == b["n_freq"].to_list()
    tol = 1e-9 if space == "log" else 1e-6
    np.testing.assert_allclose(a["alpha"].to_numpy(), b["alpha"].to_numpy(), rtol=tol, atol=tol)
    np.testing.assert_allclose(a["e_alpha"].to_numpy(), b["e_alpha"].to_numpy(), rtol=1e-6)
    per = lg.table("reading")                       # values repeated on every reading of a source
    assert per.height == len(rows) and per.group_by("source").agg(pl.col("alpha").n_unique())["alpha"].max() == 1


@pytest.mark.parametrize("fmt", ["csv", "tsv", "xlsx", "fits", "vot", "ecsv", "parquet"])
def test_every_format_round_trips(tmp_path, fmt):
    c = Catalogue(small()).map()
    c.fit()
    p = tmp_path / f"out.{fmt}"
    c.export(p)
    d, info = read_table(p)
    assert d.columns == small().columns + c.columns.columns
    for k in ("alpha", "e_alpha", "S_1GHz", "chi2"):
        np.testing.assert_allclose(d[k].cast(pl.Float64).fill_null(float("nan")).to_numpy(), c.columns[k].to_numpy(), rtol=1e-12)
    assert d["name"].to_list() == list("ABCDE") and d["spectral_class"].to_list() == c.columns["spectral_class"].to_list()
    if fmt in ("fits", "vot", "ecsv"):
        assert info["units"]["S_1GHz"] == "mJy"
    again = Catalogue(d.select(small().columns), info=info).map()          # and can be fitted again
    np.testing.assert_allclose(again.fit().columns["alpha"].to_numpy(), c.columns["alpha"].to_numpy(), rtol=1e-12)


def test_existing_columns_are_never_overwritten():
    d = small().with_columns(pl.Series("alpha", [9.0] * 5))
    c = Catalogue(d).map()
    c.fit()
    t = c.table()
    assert t["alpha"].to_list() == [9.0] * 5 and "alpha_sis" in t.columns and c.col("alpha")[0] == t["alpha_sis"][0]


NAMES = [
    (["Fint076", "e_Fint076", "Fp076", "e_Fp076", "Fint151", "e_Fint151", "bckg076", "rms076", "alpha", "Fintfit200"], [("Fint076", "e_Fint076", 76), ("Fint151", "e_Fint151", 151)]),
    (["int_flux_076", "err_int_flux_076", "peak_flux_076", "int_flux_227", "err_int_flux_227"], [("int_flux_076", "err_int_flux_076", 76), ("int_flux_227", "err_int_flux_227", 227)]),
    (["NVSS_flux", "NVSS_err", "SUMSS_flux", "SUMSS_err"], [("SUMSS_flux", "SUMSS_err", 843), ("NVSS_flux", "NVSS_err", 1400)]),
    (["S1.4", "e_S1.4", "S_5.5GHz", "e_S_5.5GHz", "S_150_MHz", "e_S_150_MHz"], [("S_150_MHz", "e_S_150_MHz", 150), ("S1.4", "e_S1.4", 1400), ("S_5.5GHz", "e_S_5.5GHz", 5500)]),
    (["150 MHz", "150 MHz err", "1.4 GHz", "1.4 GHz err"], [("150 MHz", "150 MHz err", 150), ("1.4 GHz", "1.4 GHz err", 1400)]),
    (["S_NVSS_1400", "e_S_NVSS_1400", "S_FIRST_1400", "e_S_FIRST_1400", "S_GMRT_610", "e_S_GMRT_610"],
     [("S_GMRT_610", "e_S_GMRT_610", 610), ("S_FIRST_1400", "e_S_FIRST_1400", 1400), ("S_NVSS_1400", "e_S_NVSS_1400", 1400)]),
    (["S144", "S1400"], [("S144", None, 144), ("S1400", None, 1400)]),
]


@pytest.mark.parametrize("cols,want", NAMES)
def test_column_names_are_understood(cols, want):
    d = pl.DataFrame({"name": ["x", "y"], **{c: [1.0, 2.0] for c in cols}})
    got = [(b["flux"], b["err"], b["freq"] * (1000 if b["freq_unit"] == "GHz" else 1)) for b in guess_mapping(d)["bands"]]
    assert got == [(f, e, pytest.approx(v)) for f, e, v in want]


def test_numbered_columns_ask_for_a_frequency():
    d = pl.DataFrame({"name": ["x"], **{f"{k}{i}": [1.0] for i in (1, 2, 3) for k in ("flux", "err")}})
    m = guess_mapping(d)
    assert [b["freq"] for b in m["bands"]] == [None] * 3
    with pytest.raises(TableError, match="Type the frequency"):
        Catalogue(d).map(m)


TEXTS = ["Survey Freq(GHz) S(mJy) err\nA 0.15 20 2\nB 1.4 5 0.3", "Survey,Freq (GHz),S (mJy),err\nA,0.15,20,2\nB,1.4,5,0.3", "Survey\tFreq(GHz)\tS(mJy)\terr\nA\t0.15\t20\t2\nB\t1.4\t5\t0.3",
         "Survey;Freq(GHz);S(mJy);err\nA;0,15;20,0;2,0\nB;1,4;5,0;0,3", "| Survey | Freq(GHz) | S(mJy) | err |\n|---|---|---|---|\n| A | 0.15 | 20 | 2 |\n| B | 1.4 | 5 | 0.3 |",
         "# a comment\nSurvey Freq(MHz) S(Jy) err\nA 150 0.02 0.002\nB 1400 0.005 0.0003"]


@pytest.mark.parametrize("text", TEXTS)
def test_pasted_text(text):
    info = {"units": {}, "notes": []}
    c = Catalogue(read_text(text, info), info=info).map()
    np.testing.assert_allclose(np.sort(c.nu[0]), [150, 1400])
    np.testing.assert_allclose(np.sort(c.S[0]), [5, 20])
    np.testing.assert_allclose(np.sort(c.e[0]), [0.3, 2])


def test_units_limits_and_assumed_errors():
    d = pl.DataFrame({"name": ["a", "b"], "S_150MHz_Jy": [0.1, 0.2], "e_S_150MHz_Jy": [0.01, None], "S_1.4GHz_uJy": ["9000", "<500"], "S_5GHz_mJy": [3.0, 1.5]})
    m = guess_mapping(d)
    m["default_err"], m["cal"] = 5, 3
    c = Catalogue(d).map(m)
    np.testing.assert_allclose(c.S, [[100, 9, 3], [200, 0.5, 1.5]])
    assert c.limit.tolist() == [[False] * 3, [False, True, False]]
    np.testing.assert_allclose(c.e[0], [np.hypot(10, 3), 9 * np.hypot(.05, .03), 3 * np.hypot(.05, .03)])
    assert c.coverage()["limits"] == 1 and c.coverage()["assumed_errors"] == 4
    assert c.fit().columns["n_freq"].to_list() == [3, 2]


def test_sexagesimal_and_text_files(tmp_path):
    p = tmp_path / "t.txt.gz"
    p.write_bytes(gzip.compress(b"name  RAJ2000  DEJ2000  S150 e_S150 S1400 e_S1400\nx 05:40:12.0 -69:25:30 20 2 4 0.2\ny 12:00:00 +10:30:00 30 2 -- --\n"))
    c = Catalogue.open(p).map()
    np.testing.assert_allclose(c.ra, [85.05, 180])
    np.testing.assert_allclose(c.dec, [-69.425, 10.5])
    assert c.fit().columns["n_freq"].to_list() == [2, 1]


def test_excel_with_a_title_above_the_table(tmp_path):
    import xlsxwriter
    p = tmp_path / "t.xlsx"
    with xlsxwriter.Workbook(str(p)) as wb:
        wb.add_worksheet("notes").write(0, 0, "nothing here")
        ws = wb.add_worksheet("fluxes")
        ws.write(0, 0, "My catalogue, December 2026")
        for i, r in enumerate([["name", "S_150", "e_S_150", "S_1400", "e_S_1400"], ["a", 20, 2, 4, .2], ["b", 30, 2, "", ""], ["c", "N/A", "", 4, .1]]):
            for j, v in enumerate(r):
                ws.write(i + 2, j, v)
    c = Catalogue.open(p, sheet="fluxes").map()
    assert c.info["sheets"] == ["notes", "fluxes"] and c.fit().columns["n_freq"].to_list() == [2, 1, 1]


def test_auto_model_recovers_the_right_physics():
    from spectral_index_studio import evaluate
    rng = np.random.default_rng(5)
    nu = np.array([74, 150, 325, 610, 888, 1400, 3000, 5500, 9000.0])
    th = {"powerlaw": [np.log(80), -.75], "curved": [np.log(80), -.6, -.3], "ffa_ext": [np.log(80), -.8, np.log(200)]}
    S = np.concatenate([np.tile(evaluate(k, nu, t, 1000.0), (100, 1)) for k, t in th.items()])
    e = .03 * S
    S = S + e * rng.standard_normal(S.shape)
    d = pl.DataFrame({"name": [str(i) for i in range(300)], **{f"S_{v:g}MHz": S[:, j] for j, v in enumerate(nu)}, **{f"e_S_{v:g}MHz": e[:, j] for j, v in enumerate(nu)}})
    c = Catalogue(d).map().fit(model="auto", min_dbic=6)
    got = c.columns["fit_model"].to_numpy().reshape(3, 100)
    for row, name in zip(got, ("Power law", "Curved power law", "Power law behind a free-free screen")):
        assert (row == name).mean() > 0.95


@pytest.mark.parametrize("make,words", [(lambda p: p.write_text(""), "empty"), (lambda p: p.write_text("just one line of words here"), "no rows|two flux"),
                                        (lambda p: p.write_bytes(bytes(range(256)) * 20), "read|two flux|no rows|rows of data|There is")])
def test_bad_files_give_a_clear_message(tmp_path, make, words):
    p = tmp_path / "bad.csv"
    make(p)
    with pytest.raises(TableError, match=words):
        Catalogue.open(p).map()
