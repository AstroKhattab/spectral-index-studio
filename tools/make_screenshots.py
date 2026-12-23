"""Take the README pictures from the real, running app (simulated data)."""
import base64
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/images"
PORT = "8793"
srv = subprocess.Popen([sys.executable, "-m", "spectral_index_studio", "--no-browser", "--port", PORT], env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
try:
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", int(PORT)), 0.3).close()
            break
        except OSError:
            time.sleep(0.2)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        pg = b.new_page(viewport={"width": 1520, "height": 940}, device_scale_factor=2)
        U = f"http://127.0.0.1:{PORT}/#/"
        shot = lambda n: (pg.mouse.move(900, 6), pg.wait_for_timeout(2900), pg.screenshot(path=OUT / n))
        pg.goto(U + "single")
        pg.get_by_role("button", name="Example").click()
        pg.wait_for_selector(".bench .pic img")
        pg.locator("#fit-card select").first.select_option("curved")
        pg.locator("#style-card").get_by_role("tab", name="Colours").click()
        shot("single.png")
        pg.goto(U + "catalogue")
        pg.get_by_role("button", name="Open the simulation").click()
        pg.wait_for_selector(".cov")
        shot("match.png")
        pg.get_by_role("button", name="Next: fit").click()
        pg.locator(".opt", has_text="Best model for each source").click()
        pg.locator(".btn.big").click()
        pg.wait_for_selector(".wall .th")
        pg.locator(".tool select").nth(1).select_option("5")
        pg.locator(".tool select").first.select_option("median_snr|1")
        pg.wait_for_timeout(1200)
        i = pg.evaluate("""async () => { const r = await fetch('/api/catalogue/' + SIS.cat.id + '/page', {method: 'POST', headers: {'x-sis': '1'}, body: JSON.stringify({filter: {min_n: 5}, sort: 'median_snr', desc: true, limit: 24})});
            return (await r.json()).rows.findIndex(x => x.values.fit_model.includes('screen')); }""")
        pg.locator(".th").nth(max(i, 0)).click()
        pg.wait_for_selector(".draw .pic img")
        shot("explore.png")
        pg.goto(U + "stats")
        pg.wait_for_selector(".bench .pic img")
        shot("statistics.png")
        pg.locator("#kind-card .opt", has_text="Colour-colour").click()
        pg.wait_for_timeout(700)
        shot("colour.png")
        pg.goto(U + "dashboard")
        pg.wait_for_function("() => document.querySelectorAll('.dash .pic img').length === 4")
        shot("dashboard.png")
        im = lambda n: "data:image/png;base64," + base64.b64encode((OUT / n).read_bytes()).decode()
        icon = (ROOT / "src/spectral_index_studio/web/icon.svg").read_text()
        page = b.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=1.5)
        page.set_content(f"""<style>body{{margin:0;width:1600px;height:1000px;overflow:hidden;position:relative;background:radial-gradient(1200px 700px at 78% 12%,#3f69b3 0,#24395f 52%,#162540 100%);font-family:-apple-system,'Helvetica Neue',Arial,sans-serif;color:#fff}}
        .t{{position:absolute;left:70px;top:54px;display:flex;gap:26px;align-items:center}}.t svg{{width:92px}}h1{{margin:0;font-size:62px;letter-spacing:-.025em}}p{{margin:4px 0 0;font-size:26px;color:#cfdef7}}
        img{{position:absolute;border-radius:14px;box-shadow:0 40px 90px #04091699,0 0 0 1px #ffffff22}}</style><div class=t>{icon}<div><h1>Spectral Index Studio</h1><p>Spectral index fitting, for one radio source or for millions</p></div></div>
        <img src="{im('explore.png')}" style="width:1120px;left:70px;top:212px"><img src="{im('single.png')}" style="width:800px;right:44px;top:436px">""")
        page.wait_for_timeout(600)
        page.screenshot(path=OUT / "hero.png")
        b.close()
finally:
    srv.terminate()
    srv.wait()
