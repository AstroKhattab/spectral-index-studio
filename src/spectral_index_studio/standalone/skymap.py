from ._style import *  # noqa: F401,F403  (written in full in the downloaded script)
from ._style import new_figure, np, setup
# ---------------------------------------------------------------- all-sky map
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patheffects import withStroke

DIVERGING = LinearSegmentedColormap.from_list("sis_div", ["#0e3d7e", "#338ced", "#c3dcf6", "#efefef", "#f9c9ad", "#ee7b3c", "#a83a10"])
# J2000 equatorial -> Galactic rotation (Hipparcos, ESA SP-1200, Sect. 1.5.3)
TO_GALACTIC = np.array([[-0.0548755604, -0.8734370902, -0.4838350155],
                        [0.4941094279, -0.4448296300, 0.7469822445],
                        [-0.8676661490, -0.1980763734, 0.4559837762]])


def galactic(ra, dec):
    a, d = np.radians(ra), np.radians(dec)
    v = TO_GALACTIC @ np.array([np.cos(d) * np.cos(a), np.cos(d) * np.sin(a), np.sin(d)])
    return np.degrees(np.arctan2(v[1], v[0])) % 360, np.degrees(np.arcsin(np.clip(v[2], -1, 1)))


def make_figure(DATA, PLOT, STYLE):
    st = setup(STYLE)
    lon, lat, c = (np.asarray(DATA[k], float) for k in ("ra", "dec", "value"))
    good = np.isfinite(lon) & np.isfinite(lat) & np.isfinite(c) & (np.abs(lat) <= 90)
    lon, lat, c = lon[good], lat[good], c[good]
    if len(c) == 0:
        raise ValueError("there are no positions to plot")
    gal = PLOT.get("frame") == "galactic"
    if gal:
        lon, lat = galactic(lon, lat)
    centre = 0.0 if gal else PLOT.get("centre", 180.0)
    x = -np.radians((lon - centre + 180) % 360 - 180)            # longitude grows to the left
    y = np.radians(lat)
    mid = np.median(c)
    half = max(np.percentile(np.abs(c - mid), 95), 1e-6)
    lo = PLOT["vmin"] if PLOT.get("vmin") is not None else mid - half
    hi = PLOT["vmax"] if PLOT.get("vmax") is not None else mid + half

    fig = new_figure(st, PLOT.get("title", ""))
    ax = fig.add_subplot(projection=PLOT.get("projection", "mollweide"))
    ax.set_facecolor(st["background"])
    if len(c) > PLOT.get("max_points", 30000):
        # median in equal-area cells
        ny = int(PLOT.get("cells", 60))
        ex, ez = np.linspace(-np.pi, np.pi, 2 * ny + 1), np.linspace(-1, 1, ny + 1)
        ix = np.clip(np.digitize(x, ex) - 1, 0, 2 * ny - 1)
        iy = np.clip(np.digitize(np.sin(y), ez) - 1, 0, ny - 1)
        k = iy * 2 * ny + ix
        order = np.lexsort((c, k))
        ks, start, count = np.unique(k[order], return_index=True, return_counts=True)
        cs = c[order]
        med = 0.5 * (cs[start + (count - 1) // 2] + cs[start + count // 2])
        img = np.full(2 * ny * ny, np.nan)
        img[ks] = med
        m = ax.pcolormesh(ex, np.arcsin(ez), img.reshape(ny, 2 * ny), cmap=DIVERGING, vmin=lo, vmax=hi, rasterized=True, zorder=1)
        label = "Median " + PLOT.get("label", "spectral index $\\alpha$")
    else:
        s = PLOT.get("size") or float(np.clip(9000 / len(c), 1.5, 30))
        m = ax.scatter(x, y, s=s, c=c, cmap=DIVERGING, vmin=lo, vmax=hi, lw=0.25 if s > 6 else 0,
                       edgecolors=st["ink"], rasterized=len(c) > 3000, zorder=2)
        t = PLOT.get("label", "spectral index $\\alpha$")
        label = t[0].upper() + t[1:]
    ax.grid(True, color=st["muted"], lw=0.4, alpha=0.45)
    ticks = np.arange(-150, 151, 60)
    ax.set_xticks(np.radians(ticks))
    ax.set_xticklabels([f"{int((centre - t) % 360)}°" if gal else f"{int((centre - t) % 360 / 15)}h" for t in ticks])
    ax.tick_params(labelsize=st["size_tick"] * 0.85, colors=st["ink"])
    for t in ax.get_xticklabels():                               # readable on top of the sources
        t.set_path_effects([withStroke(linewidth=2.5, foreground=st["background"])])
        t.set_zorder(5)
    cb = fig.colorbar(m, ax=ax, orientation="horizontal", pad=0.05, aspect=40, shrink=0.72, extend="both")
    cb.set_label(label)
    cb.outline.set_visible(False)
    if st["note"] != "none":
        frame = "Galactic" if gal else "Equatorial (J2000)"
        ax.annotate(f"$N$ = {len(c):,}\n{frame}", (0, 0), xycoords="axes fraction", xytext=(0, -6), textcoords="offset points",
                    va="top", color=st["muted"], fontsize=st["size_text"] * 0.95)
    fig.sis = {"axes": ax}
    return fig
