"""The local server, used exactly as the page uses it."""
import io
import json
import time
import zipfile

import numpy as np
import pytest

pytestmark = pytest.mark.filterwarnings("ignore")
from starlette.testclient import TestClient  # noqa: E402

from spectral_index_studio import demo  # noqa: E402
from spectral_index_studio.io import read_table  # noqa: E402
from spectral_index_studio.server import create_app  # noqa: E402

ROWS = [{"label": "TGSS", "nu": "0.15", "S": "21.3", "e": "2.8"}, {"label": "NVSS", "nu": "1.4", "S": "10.9", "e": "0.5"}, {"label": "ATCA", "nu": "5.5", "S": "6.3", "e": "0.4"}, {"label": "VLA", "nu": "15", "S": "3.6", "e": "0.4"}]


@pytest.fixture(scope="module")
def web():
    return TestClient(create_app(), headers={"x-sis": "1"})


def wait(web, r):
    r = r.json()
    assert "job" in r, r
    for _ in range(600):
        s = web.get("/api/job/" + r["job"]).json()
        if s["done"]:
            assert not s["error"], s["error"]
            return s["result"]
        time.sleep(0.02)
    raise AssertionError("timed out")


@pytest.fixture(scope="module")
def cat(web):
    d = web.post("/api/catalogue/demo", json={"n": 1500}).json()
    u = "/api/catalogue/" + d["id"]
    assert web.post(u + "/map", json={"mapping": d["mapping"]}).status_code == 200
    wait(web, web.post(u + "/fit", json={"fit": {"model": "auto"}}))
    return u


def test_page_and_files_load(web):
    assert "Spectral Index Studio" in web.get("/").text
    for f in ("app.js", "ui.js", "single.js", "catalogue.js", "stats.js", "app.css", "icon.svg", "img/single.png", "ozmosoft.png"):
        assert web.get("/static/" + f).status_code == 200
    i = web.get("/api/info").json()
    assert i["orcid"] == "0009-0003-9157-7904" and len(i["models"]) == 8
    for m in i["models"]:
        assert web.get(f"/api/formula/{m['key']}.svg").content.startswith(b"<?xml")


def test_single_source(web):
    r = web.post("/api/single", json={"rows": ROWS, "fit": {"model": "powerlaw", "nu0": 1400}}).json()
    t = r["table"][0]
    from spectral_index_studio import fit
    f = fit([150, 1400, 5500, 15000], [[21.3, 10.9, 6.3, 3.6]], [[2.8, .5, .4, .4]], nu0=1400, space="flux").values()
    assert t["params"]["alpha"] == pytest.approx([f["alpha"][0][0], f["alpha"][1][0]])
    assert t["params"]["S0"] == pytest.approx([f["S0"][0][0], f["S0"][1][0]])
    assert r["image"].startswith("data:image/png;base64,") and len(r["points"]) == 4
    assert all(0 < x < 1 and 0 < y < 1 for x, y, _ in r["points"])


def test_single_source_units_do_not_change_alpha(web):
    a = web.post("/api/single", json={"rows": ROWS, "fit": {}}).json()["table"][0]["params"]
    rows = [{**r, "nu": str(float(r["nu"]) * 1e3), "S": str(float(r["S"]) / 1e3), "e": str(float(r["e"]) / 1e3)} for r in ROWS]
    b = web.post("/api/single", json={"rows": rows, "fit": {}, "units": {"freq": "MHz", "flux": "Jy"}}).json()["table"][0]["params"]
    assert a["alpha"] == pytest.approx(b["alpha"], rel=1e-6) and a["S0"] == pytest.approx(b["S0"], rel=1e-6)


def test_excluded_points_and_limits_are_not_fitted(web):
    base = web.post("/api/single", json={"rows": ROWS[:3], "fit": {}}).json()["table"][0]["params"]["alpha"]
    for extra in ({"use": False}, {"limit": True}, {"S": "<3.6"}):
        got = web.post("/api/single", json={"rows": ROWS[:3] + [{**ROWS[3], **extra}], "fit": {}}).json()["table"][0]["params"]["alpha"]
        assert got == pytest.approx(base)


@pytest.mark.parametrize("fmt", ["png", "pdf", "svg", "eps", "tiff", "jpg", "py", "csv", "tex", "zip"])
def test_single_downloads(web, fmt):
    r = web.post("/api/single/download", json={"rows": ROWS, "fit": {}, "name": "PN α/1", "format": fmt, "dpi": 100})
    assert r.status_code == 200 and len(r.content) > 100 and "attachment" in r.headers["content-disposition"]
    if fmt == "zip":
        assert {n.rsplit(".", 1)[1] for n in zipfile.ZipFile(io.BytesIO(r.content)).namelist()} == {"png", "pdf", "svg", "py", "csv", "tex", "txt"}
    if fmt == "py":
        assert "0009-0003-9157-7904" in r.text and compile(r.text, "s", "exec")


@pytest.mark.parametrize("body,word", [({"rows": []}, "at least two"), ({"rows": [{"nu": "a", "S": "b"}]}, "at least two"), ({"rows": ROWS[:1], "fit": {}}, None),
                                       ({"rows": [{"nu": 1, "S": 2}, {"nu": 2, "S": 1}], "fit": {"default_err": 0}}, "error")])
def test_problems_are_explained(web, body, word):
    r = web.post("/api/single", json=body)
    if word:
        assert r.status_code == 400 and word in r.json()["error"]
    else:
        assert "too few points" in " ".join(r.json()["notes"])


def test_paste_and_file_for_one_source(web):
    r = web.post("/api/single/parse", json={"text": "Survey Freq(GHz) S(mJy) err\nA 0.15 20 2\nB 1.4 <5 0.3"}).json()
    assert [x["nu"] for x in r["rows"]] == [0.15, 1.4] and r["rows"][1]["limit"] and r["units"] == {"freq": "GHz", "flux": "mJy"}
    r = web.post("/api/single/parse", json={"text": "150 20 2\n1400 5 0.3"}).json()
    assert r["units"]["freq"] == "MHz" and any("Check that" in n for n in r["notes"])
    r = web.put("/api/single/file?name=a.csv", content=b"freq_MHz,flux_Jy,e_flux\n150,0.02,0.002\n1400,0.005,0.0003\n").json()
    assert r["units"] == {"freq": "MHz", "flux": "Jy"} and r["rows"][0]["S"] == 0.02


def test_upload_map_fit_export(web, tmp_path):
    df = demo(300).df
    p = tmp_path / "in.csv"
    df.write_csv(p)
    d = web.put("/api/catalogue?name=my%20cat.csv", content=p.read_bytes()).json()
    u = "/api/catalogue/" + d["id"]
    assert d["name"] == "my_cat" and len(d["mapping"]["bands"]) == 9
    cov = web.post(u + "/map", json={"mapping": d["mapping"]}).json()["coverage"]
    assert cov["sources"] == 300 and cov["fittable"] < 300
    r = wait(web, web.post(u + "/fit", json={"fit": {"model": "powerlaw"}}))
    assert r["counts"]["all"] == 300 and r["counts"]["none"] == 300 - cov["fittable"]
    for fmt in ("csv", "xlsx", "fits", "vot", "ecsv", "parquet", "tsv"):
        f = wait(web, web.post(u + "/export", json={"format": fmt}))
        q = tmp_path / ("o." + fmt)
        q.write_bytes(web.get(f["file"]).content)
        assert read_table(q)[0].height == 300
    f = wait(web, web.post(u + "/export", json={"format": "csv", "filter": {"class": "steep"}, "only_new": True}))
    assert web.get(f["file"]).text.count("\n") - 1 == r["counts"]["steep"]
    assert "MAPPING" in web.post(u + "/script", json={}).text


def test_sending_the_same_columns_again_keeps_the_fit(web):
    """The page saves the columns with a short delay, so the save can arrive after the fit."""
    d = web.post("/api/catalogue/demo", json={"n": 500}).json()
    u = "/api/catalogue/" + d["id"]
    m = {"mapping": d["mapping"]}
    assert web.post(u + "/map", json=m).json()["fitted"] is False
    wait(web, web.post(u + "/fit", json={"fit": {}}))
    assert web.post(u + "/map", json=m).json()["fitted"] is True and web.post(u + "/page", json={}).status_code == 200
    m["mapping"]["cal"] = 5
    assert web.post(u + "/map", json=m).json()["fitted"] is False and web.post(u + "/page", json={}).status_code == 400


def test_filter_sort_and_pages(web, cat):
    r = web.post(cat + "/page", json={"sort": "alpha", "limit": 200}).json()
    a = [x["values"]["alpha"] for x in r["rows"]]
    assert a == sorted(a) and r["total"] == 1500 and sum(v for k, v in r["counts"].items() if k != "all") == 1500
    for k in ("ultra", "steep", "flat", "inverted", "none"):
        assert web.post(cat + "/page", json={"filter": {"class": k}}).json()["total"] == r["counts"][k]
    q = web.post(cat + "/page", json={"filter": {"min_n": 5, "ranges": [["alpha", -1, -0.5]]}, "limit": 200}).json()
    assert q["rows"] and all(sum(x["has"]) >= 5 and -1 <= x["values"]["alpha"] < -0.5 for x in q["rows"])
    name = r["rows"][3]["source"]
    assert web.post(cat + "/page", json={"filter": {"search": name[4:12].lower()}}).json()["rows"][0]["source"][4:12] == name[4:12]


def test_side_panel_repeats_the_catalogue_value(web, cat):
    for x in web.post(cat + "/page", json={"filter": {"min_n": 4}, "limit": 12}).json()["rows"]:
        s = web.get(f"{cat}/source/{x['i']}").json()
        assert len(s["rows"]) == sum(x["has"]) and len(s["rows"]) + len(s["missing"]) == 9
        r = web.post("/api/single", json={"rows": s["rows"], "units": s["units"], "fit": {"model": s["model"], "nu0": s["fit"]["nu0"], "space": s["fit"]["space"]}}).json()
        t = next(t for t in r["table"] if t["key"] == s["model"])
        assert t["params"]["alpha"][0] == pytest.approx(x["values"]["alpha"], abs=1e-5)
        assert web.get(f"{cat}/thumb/{x['i']}.png").content.startswith(b"\x89PNG")


@pytest.mark.parametrize("kind,plot", [("histogram", {}), ("histogram", {"bins": "w0.1", "group": "fit_model"}), ("histogram", {"column": "S_NVSS_1400MHz", "log": True, "cumulative": True}), ("scatter", {}),
                                       ("scatter", {"x": "index:0,5", "y": "index:5,6", "one_to_one": True}), ("scatter", {"x": "median_snr", "color": "n_freq", "logx": True}), ("skymap", {"frame": "galactic", "projection": "aitoff"}), ("classes", {}), ("coverage", {})])
def test_plots(web, cat, kind, plot):
    r = web.post(cat + "/plot", json={"kind": kind, "plot": plot})
    assert r.status_code == 200, r.text
    assert r.json()["image"].startswith("data:image/png")
    for fmt in ("pdf", "py", "csv"):
        assert web.post(cat + "/plot/download", json={"kind": kind, "plot": plot, "format": fmt}).status_code == 200


def test_histogram_bar_opens_the_right_sources(web, cat):
    r = web.post(cat + "/plot", json={"kind": "histogram", "plot": {"bins": 25}}).json()
    for b in r["bars"][5:20]:
        assert web.post(cat + "/page", json={"filter": {"ranges": [["alpha", b[2], b[3]]]}}).json()["total"] == b[4]


def test_pdf_of_every_fit(web, cat):
    f = wait(web, web.post(cat + "/book", json={"filter": {"class": "inverted"}}))
    assert web.get(f["file"]).content.startswith(b"%PDF")


def test_other_websites_are_refused(web, cat):
    bare = TestClient(create_app())
    assert bare.post("/api/catalogue/demo", json={}).status_code == 403
    assert bare.get("/api/info", headers={"host": "evil.example"}).status_code == 403
    assert "frame" not in bare.get("/").text.lower() and "default-src 'self'" in bare.get("/").headers["content-security-policy"]


def test_missing_things_are_404(web, cat):
    assert web.get("/api/catalogue/nope").status_code == 404 and web.get(cat + "/thumb/999999.png").status_code == 404
    assert web.post("/api/catalogue/path", json={"path": "/no/such/file.csv"}).json()["error"].startswith("There is no file")
    assert web.get("/api/file/../../etc/passwd").status_code == 404


def test_command_line(tmp_path, capsys):
    from spectral_index_studio.cli import main
    p = tmp_path / "c.csv"
    demo(80).df.write_csv(p)
    assert main(["fit", str(p), "-o", str(tmp_path / "o.fits"), "--model", "auto", "--cal", "3"]) == 0
    assert "0009-0003-9157-7904" in capsys.readouterr().out and read_table(tmp_path / "o.fits")[0].height == 80
    assert main(["fit", "nothing.csv", "-o", "x.csv"]) == 2


def test_catalogue_script_runs(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    from spectral_index_studio import Catalogue, render
    p = tmp_path / "c.csv"
    demo(80).df.write_csv(p)
    c = Catalogue.open(p).map().fit(model="auto")
    (tmp_path / "fit_catalogue.py").write_text(render.catalogue_script(c), "utf-8")
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"), "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, "fit_catalogue.py"], cwd=tmp_path, capture_output=True, text=True, env=env, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    np.testing.assert_allclose(read_table(tmp_path / "catalogue_with_alpha.csv")[0]["alpha"].cast(float).fill_null(np.nan).to_numpy(), c.columns["alpha"].to_numpy(), rtol=1e-12)
    assert json.dumps(c.mapping)
