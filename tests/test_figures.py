"""The downloaded script must draw exactly the picture the app shows."""
import io
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

from spectral_index_studio import demo, fit, render
from spectral_index_studio.models import MODELS
from spectral_index_studio.standalone import sed

NU = np.array([76, 150, 200, 408, 843, 1400, 3000, 5500, 9000, 18000.0])
TRUE = {"powerlaw": [np.log(50), -0.75], "curved": [np.log(50), -0.6, -0.22], "freefree": [np.log(30), np.log(900)], "ffa_ext": [np.log(80), -0.8, np.log(180)],
        "ffa_int": [np.log(80), -0.8, np.log(400)], "ssa": [np.log(120), -0.7, np.log(500)], "syn_th": [np.log(40), -0.95, 8.0], "cutoff": [np.log(60), -0.5, np.log(9000)]}


def source(key, seed=0, noise=0.05):
    f = sed.curve(key, TRUE[key], NU, 1000.0)
    e = noise * f
    return {"name": f"Test {key}", "nu": NU, "S": f + e * np.random.default_rng(seed).standard_normal(len(NU)), "e": e, "label": list("abcdefghij")}


@pytest.mark.parametrize("space", ["flux", "log"])
@pytest.mark.parametrize("key", MODELS)
def test_script_fit_equals_the_engine(key, space):
    """Two independent implementations (SciPy in the script, the batch engine in the app)."""
    for seed in range(4):
        d = source(key, seed)
        r = fit(NU, d["S"][None], d["e"][None], key, 1000.0, space)
        s = sed.fit(NU, d["S"], d["e"], key, 1000.0, space)                # no hint from the engine
        sig = np.sqrt(np.diag(s["cov"]))
        assert r.chi2[0] == pytest.approx(s["chi2"], rel=1e-6)
        np.testing.assert_allclose((r.theta[0] - s["theta"]) / sig, 0, atol=1e-3)
        np.testing.assert_allclose(np.sqrt(np.diag(r.cov[0])), sig, rtol=5e-3)
        assert r.p_value[0] == pytest.approx(s["p"], rel=1e-5)
        v = np.geomspace(60, 20000, 12)
        np.testing.assert_allclose(r.band(v)[1][0], sed.sigma_band(s, v, 1000.0), rtol=1e-2)


def test_script_york_equals_the_engine():
    d = source("powerlaw")
    r = fit(NU, d["S"][None], d["e"][None], nu_err=NU * 0.05)
    s = sed.fit(NU, d["S"], d["e"], "powerlaw", 1000.0, nu_err=0.05)
    np.testing.assert_allclose(r.theta[0], s["theta"], rtol=1e-9)
    np.testing.assert_allclose(r.cov[0], s["cov"], rtol=1e-8)


def run_script(folder, name, text, extra=()):
    for n, t in [(name + ".py", text), *extra]:
        (folder / n).write_text(t, encoding="utf-8")
    p = subprocess.run([sys.executable, name + ".py"], cwd=folder, capture_output=True, text=True, timeout=120, env={"MPLBACKEND": "agg", "PATH": "", "HOME": str(folder.parent)})
    assert p.returncode == 0, p.stderr
    return np.asarray(Image.open(folder / (name + ".png")).convert("RGB")), p.stdout


def picture(png):
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))


@pytest.mark.parametrize("style,models", [
    ({}, ["powerlaw"]),
    ({"title": "A $\\alpha$ title", "header": "Top", "footer": "Bottom", "subtitle": "Sub", "xlabel": "nu", "ylabel": "S", "font": "DejaVu Sans", "background": "#101827", "ink": "#ffffff", "title_align": "center"}, ["ssa", "powerlaw"]),
    ({"residuals": False, "band": 3, "width": 3.5, "height": 3.1, "legend": "none", "box": False, "xmin": 0.05, "ymax": 900}, ["curved"])])
def test_sed_script_draws_the_same_pixels(tmp_path, style, models):
    d = source("ssa")
    d["limit"] = [False] * 9 + [True]
    d["use"] = [True, False] + [True] * 8
    conf = {"models": models, "nu0": 1000.0, "space": "flux", "errors": "absolute"}
    png, info = render.draw("sed", d, conf, style, "png", 120)
    img, out = run_script(tmp_path, "sed", render.sed_script(d, conf, style, "sed", 120))
    np.testing.assert_array_equal(img, picture(png))
    assert "chi2" in out and len(info["fits"]) == len(models)


PLOTS = {"histogram": {"bins": 33, "gauss": "robust", "kde": True, "class_limits": [-1.3, -.5, 0], "title": "T"}, "scatter": {"logx": True, "xlabel": "x", "ylabel": "y"},
         "skymap": {}, "classes": {"class_limits": [-1.3, -.5, 0]}, "coverage": {"total": 900}}


@pytest.mark.parametrize("kind", PLOTS)
def test_plot_scripts_draw_the_same_pixels(tmp_path, kind):
    c = demo(900).map().fit()
    a = c.value("alpha")
    data = {"histogram": {"value": a}, "scatter": {"x": c.value("median_snr"), "y": a}, "skymap": {"ra": c.ra, "dec": c.dec, "value": a}, "classes": {"value": a},
            "coverage": {"bands": c.labels, "count": c.usable.sum(0).tolist(), "per_source": np.bincount(c.usable.sum(1)).tolist()}}[kind]
    png, _ = render.draw(kind, data, PLOTS[kind], {}, "png", 90)
    text, cols = render.data_csv(data)
    img, _ = run_script(tmp_path, "fig", render.plot_script(kind, PLOTS[kind], {}, "fig", 90, cols), [("fig_data.csv", text)])
    np.testing.assert_array_equal(img, picture(png))


def test_grouped_histogram_script(tmp_path):
    rng = np.random.default_rng(0)
    data = {"value": rng.normal(size=500), "group": np.where(rng.random(500) < .5, 'one, "quoted"', "two")}
    png, _ = render.draw("histogram", data, {"bins": 20}, {}, "png", 90)
    text, cols = render.data_csv(data)
    img, _ = run_script(tmp_path, "fig", render.plot_script("histogram", {"bins": 20}, {}, "fig", 90, cols), [("fig_data.csv", text)])
    np.testing.assert_array_equal(img, picture(png))


@pytest.mark.parametrize("fmt,magic", [("png", b"\x89PNG"), ("pdf", b"%PDF"), ("svg", b"<?xml"), ("eps", b"%!PS"), ("tiff", (b"II*\0", b"MM\0*")), ("jpg", b"\xff\xd8")])
def test_image_formats(fmt, magic):
    b, _ = render.draw("sed", source("powerlaw"), {"models": ["powerlaw"], "nu0": 1000.0}, {}, fmt, 100)
    assert b.startswith(magic) and len(b) > 5000


def test_png_size_is_exactly_what_was_asked():
    b, _ = render.draw("sed", source("powerlaw"), {"models": ["powerlaw"], "nu0": 1000.0}, {"width": 3.5, "height": 3}, "png", 600)
    assert Image.open(io.BytesIO(b)).size == (2100, 1800)


@pytest.mark.parametrize("style", [{"title": "price $5"}, {"title": "$\\bad{$"}, {"width": "x"}, {"color": "nonsense", "band": 99}, {"font": "No Such Font"}, {"xmin": -5, "ymin": 0}, {"unknown": 1}])
def test_odd_styles_never_break_a_figure(style):
    assert render.draw("sed", source("powerlaw"), {"models": ["powerlaw"], "nu0": 1000.0}, style, "png", 60)[0]


def test_histogram_counts_and_bins():
    x = np.random.default_rng(1).normal(-.7, .3, 5000)
    for bins, n in ((17, 17), ("w0.1", None), ("fd", None)):
        _, i = render.draw("histogram", {"value": x}, {"bins": bins, "min": -2, "max": 1}, {}, "png", 60, True)
        assert sum(b[4] for b in i["bars"]) == ((x >= -2) & (x <= 1)).sum()
        assert n is None or i["nbins"] == n
    _, i = render.draw("histogram", {"value": x}, {"bins": "w0.1", "min": -2, "max": 1}, {}, "png", 60, True)
    np.testing.assert_allclose([b[3] - b[2] for b in i["bars"]], 0.1)
    assert i["stats"]["mean"] == pytest.approx(x[(x >= -2) & (x <= 1)].mean())


def test_galactic_coordinates():
    from astropy.coordinates import SkyCoord

    from spectral_index_studio.standalone.skymap import galactic
    ra, dec = np.array([0, 83.6, 266.4, 192.9]), np.array([0, 22.0, -28.9, 27.1])
    g = SkyCoord(ra, dec, unit="deg").galactic
    lon, lat = galactic(ra, dec)
    np.testing.assert_allclose(lon, g.l.deg, atol=1e-3)
    np.testing.assert_allclose(lat, g.b.deg, atol=1e-3)


def test_smooth_curve_has_the_right_area():
    from spectral_index_studio.standalone import histogram
    x = np.random.default_rng(1).normal(-.7, .3, 20000)
    fig = histogram.make_figure({"value": x}, {"bins": 40, "kde": True, "scale": "density", "median": False}, {})
    line = next(ln for ln in fig.sis["axes"].lines if ln.get_label() == "Smoothed density")
    u, v = line.get_data()
    assert np.trapezoid(v, u) == pytest.approx(1, abs=0.01)
    assert v.max() == pytest.approx(1 / (0.3 * np.sqrt(2 * np.pi)), rel=0.05)
