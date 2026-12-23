"""A real browser clicks through the whole app. Skipped when Playwright is not installed."""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-m", "spectral_index_studio", "--no-browser", "--port", str(port)], env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    for _ in range(150):
        try:
            socket.create_connection(("127.0.0.1", port), 0.3).close()
            break
        except OSError:
            time.sleep(0.2)
    yield f"http://127.0.0.1:{port}/"
    p.terminate()
    p.wait()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:
            try:
                b = p.chromium.launch(channel="chrome")
            except Exception:
                pytest.skip("no browser")
        yield b
        b.close()


@pytest.fixture
def page(browser, url):
    c = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
    c.grant_permissions(["clipboard-read", "clipboard-write"])
    pg, problems = c.new_page(), []
    pg.on("pageerror", lambda e: problems.append(str(e)))
    pg.on("console", lambda m: problems.append(m.text) if m.type == "error" and "400" not in m.text else None)
    pg.set_default_timeout(15000)
    yield pg
    c.close()
    assert not problems, problems


def src(pg):
    return pg.locator(".bench .pic img").first.get_attribute("src")


def changed(pg, old):
    pg.wait_for_function("o => { const i = document.querySelector('.bench .pic img'); return i && i.src !== o; }", arg=old)


def test_single_source(page, url, tmp_path):
    page.goto(url + "#/single")
    for i, (a, b, c, d) in enumerate([("TGSS", "0.15", "21.3", "2.8"), ("NVSS", "1.4", "10.9", "0.5"), ("ATCA", "5.5", "6.3", "0.4")]):
        for j, v in enumerate((a, b, c, d)):
            page.locator(f'[data-c="{i}-{j}"]').fill(v)
    page.wait_for_selector(".bench .pic img")
    assert "Spectral index" in page.locator(".res").inner_text() and "−0." in page.locator(".res b").first.inner_text()
    old = src(page)
    page.locator("#style-card input").first.fill("My header")
    changed(page, old)
    for tab in ("Fonts", "Colours", "Axes", "Marks"):
        page.locator("#style-card").get_by_role("tab", name=tab).click()
    old = src(page)
    page.locator("#style-card").get_by_label("Ready-made looks").select_option("Dark slide")
    changed(page, old)
    old = src(page)
    page.locator(".hit").nth(1).click()                       # leave one point out by clicking it
    changed(page, old)
    assert page.locator(".edit tr.off").count() == 1
    old = src(page)
    page.locator("#fit-card select").first.select_option("curved")
    page.wait_for_function("() => document.querySelector('.notes').innerText.includes('Curved')")
    for name, ext in (("Download image", ".png"), ("Python script", ".py"), ("Everything (ZIP)", ".zip"), ("LaTeX table", ".tex")):
        with page.expect_download() as d:
            page.locator("#download-card").get_by_role("button", name=name).click()
        assert d.value.suggested_filename.endswith(ext) and Path(d.value.path()).stat().st_size > 100
    page.reload()
    page.wait_for_selector(".bench .pic img")                 # the work is still there
    assert page.locator('[data-c="0-0"]').input_value() == "TGSS"


def test_paste_from_excel_into_the_table(page, url):
    page.goto(url + "#/single")
    page.get_by_role("button", name="Clear").click()
    page.evaluate("navigator.clipboard.writeText('Survey\\tFreq (MHz)\\tS (mJy)\\terr\\nGLEAM\\t200\\t18.4\\t2.1\\nRACS\\t887.5\\t13.1\\t0.6\\nVLASS\\t3000\\t8.1\\t0.45')")
    page.locator('[data-c="0-0"]').click()
    page.keyboard.press("ControlOrMeta+V")
    page.wait_for_selector(".bench .pic img")
    assert page.locator('[data-c="2-0"]').input_value() == "VLASS" and page.locator('[data-c="2-1"]').input_value() == "3000"
    assert page.locator("#data-card select").first.input_value() == "MHz"


def test_catalogue_from_file_to_export(page, url, tmp_path):
    from spectral_index_studio import demo
    from spectral_index_studio.io import read_table, write_table
    f = tmp_path / "fluxes.xlsx"
    write_table(demo(250).df, f, "xlsx")
    page.goto(url + "#/catalogue")
    with page.expect_file_chooser() as c:
        page.get_by_role("button", name="Choose a file").click()
    c.value.set_files(str(f))
    page.wait_for_selector(".cov")
    assert page.locator(".map tbody tr").count() == 9
    page.get_by_role("button", name="Next: fit").click()
    page.locator(".opt", has_text="Best model for each source").click()
    page.locator(".btn.big").click()
    page.wait_for_selector(".wall .th")
    assert page.locator(".wall .th").count() == 24
    page.wait_for_function("() => [...document.querySelectorAll('.wall img')].slice(0, 6).every(i => i.complete && i.naturalWidth > 0)")
    page.wait_for_selector(".strip .bar")
    total = page.locator(".kpi b").first.inner_text()
    page.locator(".kpi", has_text="Steep").nth(1).click()
    page.wait_for_function("t => !document.querySelector('.row .num')?.innerText.endsWith('of ' + t)", arg=total)
    page.locator(".kpi").first.click()
    page.locator(".wall .th").nth(3).click()
    page.wait_for_selector(".draw .pic img")
    page.get_by_role("tab", name="Table").click()
    page.locator(".t th button", has_text="alpha").first.click()
    page.wait_for_selector('th[aria-sort="ascending"]')
    page.get_by_role("button", name="Next: export").click()
    with page.expect_download() as d:
        page.locator(".opt", has_text="FITS").click()
    out = tmp_path / "o.fits"
    d.value.save_as(out)
    t, _ = read_table(out)
    assert t.height == 250 and "alpha" in t.columns
    page.goto(url + "#/stats")
    page.wait_for_selector(".bench .pic img")
    for name in ("Scatter", "Colour-colour", "Sky map", "Classes", "Readings", "Histogram"):
        old = src(page)
        page.locator("#kind-card .opt", has_text=name).first.click()
        changed(page, old)
    old = src(page)
    page.get_by_role("slider", name="Number of bins").fill("90")
    changed(page, old)
    n = page.locator(".bar").count()
    assert n == 90
    page.goto(url + "#/dashboard")
    page.wait_for_function("() => document.querySelectorAll('.dash .pic img').length === 4")


@pytest.mark.parametrize("data", [False, True])
@pytest.mark.parametrize("width", [390, 1024, 1920])
def test_no_page_is_wider_than_the_screen(page, url, width, data):
    page.set_viewport_size({"width": width, "height": 900})
    if data:
        page.goto(url + "#/single")
        page.get_by_role("button", name="Example").click()
        page.wait_for_selector(".bench .pic img")
        page.goto(url + "#/catalogue")
        page.wait_for_timeout(300)
        if page.locator(".wall").count() == 0:
            page.get_by_role("button", name="Open the simulation").click()
            page.get_by_role("button", name="Next: fit").click()
            page.locator(".btn.big").click()
            page.wait_for_selector(".wall .th")
        page.locator(".wall .th").first.click()
        page.wait_for_selector(".draw .pic img")
    for p in ("dashboard", "single", "catalogue", "stats", "formulas", "settings"):
        page.goto(url + "#/" + p)
        page.wait_for_timeout(900 if data else 300)
        over = page.evaluate("() => { const m = document.querySelector('#main'); return Math.max(m.scrollWidth - m.clientWidth, document.documentElement.scrollWidth - innerWidth); }")
        assert over <= 1, (p, width, over)
