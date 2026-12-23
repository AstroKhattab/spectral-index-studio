"""Draw the sample pictures on the start page. Everything shown is simulated data."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from spectral_index_studio import demo, render  # noqa: E402
from spectral_index_studio.figures import thumbnail  # noqa: E402
from spectral_index_studio.server import _cell  # noqa: E402
from spectral_index_studio.standalone import sed  # noqa: E402

OUT = ROOT / "src/spectral_index_studio/web/img"
nu = np.array([74, 150, 325, 610, 888, 1400, 3000, 5500, 9000.0])
rng = np.random.default_rng(3)
S = sed.curve("ssa", [np.log(150), -0.75, np.log(330)], nu, 1000.0)
e = 0.06 * S
d = dict(name="Peaked-spectrum source (simulated)", nu=nu, S=S + e * rng.normal(size=9), e=e, label=["VLSSr", "TGSS", "WENSS", "GMRT", "RACS", "NVSS", "VLASS", "ATCA", "ATCA"])
png, _ = render.draw("sed", d, dict(models=["ssa", "powerlaw"], nu0=1000.0), dict(width=6, height=4.4, residuals=False), "png", 150)
(OUT / "single.png").write_bytes(png)

c = demo(5000).map()
c.fit(model="auto")
a = c.columns["alpha"].to_numpy()
png, _ = render.draw("histogram", dict(value=a), dict(bins=48, gauss="robust", class_limits=[-1.3, -0.5, 0], title="Spectral indices (simulated)"), dict(width=6, height=4.4), "png", 150)
(OUT / "statistics.png").write_bytes(png)

many = c.order({"min_n": 5}, "median_snr", True)
kinds = [next(i for i in many if c.keys[c.best[i]] == k and i not in ()) for k in ("ffa_ext", "curved")] + [int(i) for i in many[3:7]]
sheet = Image.new("RGB", (3 * 480 + 40, 2 * 340 + 20), "white")
for k, i in enumerate(kinds):
    import io
    sheet.paste(Image.open(io.BytesIO(thumbnail(**_cell(c, int(i))))).convert("RGB"), ((k % 3) * 500, (k // 3) * 360))
sheet.resize((1110, 525), Image.LANCZOS).save(OUT / "catalogue.png")
