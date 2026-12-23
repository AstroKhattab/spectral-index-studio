"""Compare our spectral indices with the published GLEAM catalogue, source by source.

Downloads part of VizieR table VIII/100/gleamegc (Hurley-Walker et al. 2017, MNRAS 464, 1146), refits the
20 sub-band fluxes as the paper describes (2 % internal flux scale error, 3 % south of dec -72 and north of
+18.5) and writes docs/images/validation_gleam.png.   Run:  python tools/validate_gleam.py [rows]
"""
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from spectral_index_studio import fit  # noqa: E402
from spectral_index_studio.standalone._style import dress, setup  # noqa: E402

BANDS = "076 084 092 099 107 115 122 130 143 151 158 166 174 181 189 197 204 212 220 227".split()
rows = int(sys.argv[1]) if len(sys.argv) > 1 else 6000
cols = ["DEJ2000", *[p + b for b in BANDS for p in ("Fint", "e_Fint")], "alpha", "e_alpha", "chi2", "Fintfit200"]
query = f"/viz-bin/asu-tsv?-source=VIII/100/gleamegc&-out.max={rows}" + "".join("&-out=" + c for c in cols)
for host in ("https://vizier.cds.unistra.fr", "https://vizier.cfa.harvard.edu"):
    try:
        text = urllib.request.urlopen(host + query, timeout=60).read().decode()
        if "Fint076" in text:
            break
    except OSError as err:
        print(host, err)
else:
    raise SystemExit("VizieR did not answer.")
lines = [ln for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
name = lines[0].split("\t")
num = lambda s: float(s) if s.strip() else np.nan
T = np.array([[num(v) for v in ln.split("\t")] for ln in lines[3:]])
col = lambda c: T[:, name.index(c)]
nu = np.array([float(b) for b in BANDS])
S, e, dec = np.stack([col("Fint" + b) for b in BANDS], 1), np.stack([col("e_Fint" + b) for b in BANDS], 1), col("DEJ2000")
cal = np.where((dec > 18.5) | (dec < -72), 0.03, 0.02)[:, None]
r = fit(nu, S, np.hypot(e, cal * S), nu0=200.0, space="log")
a, ea = r.values()["alpha"]
ok = np.isfinite(col("alpha")) & (r.flag == 0)
d = (a - col("alpha"))[ok]
print(f"sources with a published index   {ok.sum()}")
print(f"median difference in alpha       {np.median(d):+.6f}")
print(f"99 % of sources agree within     {np.percentile(abs(d), 99):.5f}")
print(f"our error / published error      {np.median((ea / col('e_alpha'))[ok]):.4f}")
print(f"our chi2_red / published         {np.median((r.chi2_red / col('chi2'))[ok]):.4f}")
print(f"our S200 / published S200        {np.median((r.values()['S0'][0] / col('Fintfit200'))[ok]):.5f}")
st = setup({"size_label": 12, "size_tick": 10})
fig, (ax, bx) = plt.subplots(1, 2, figsize=(9.4, 4.2), layout="constrained", width_ratios=[1, 1.15])
lim = np.percentile(a[ok], [0.2, 99.8])
ax.plot(lim, lim, color=st["muted"], lw=1)
ax.errorbar(col("alpha")[ok], a[ok], fmt="o", ms=2.6, color=st["color"], mec="none", alpha=0.5, rasterized=True)
ax.set(xlim=lim, ylim=lim, xlabel="Published GLEAM $\\alpha$", ylabel="Spectral Index Studio $\\alpha$")
bx.hist(d * 1e3, np.linspace(-2, 2, 81), color=st["color"], edgecolor="white", lw=0.4)
bx.set(xlabel="Difference in $\\alpha$  ($\\times10^{-3}$)", ylabel="Number of sources")
bx.annotate(f"$N$ = {ok.sum():,}\nmedian = ${np.median(d) * 1e3:.3f}\\times10^{{-3}}$\n99% within {np.percentile(abs(d), 99):.4f}", (1, 1), xycoords="axes fraction", xytext=(-10, -10),
            textcoords="offset points", ha="right", va="top", linespacing=1.6)
for x in (ax, bx):
    dress(x, st)
fig.savefig(ROOT / "docs/images/validation_gleam.png", dpi=170)
