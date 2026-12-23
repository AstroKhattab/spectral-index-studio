from ._style import *  # noqa: F401,F403  (written in full in the downloaded script)
from ._style import MARKERS, dress, log_axis, new_figure, np, plt, pm, setup, words
# ---------------------------------------------------------------- the fit
from scipy.optimize import least_squares
from scipy.special import gammaincc


def slab(tau):
    """(1 - e^-tau)/tau, accurate for any tau."""
    tau = np.minimum(tau, 1e300)
    return np.where(tau < 1e-9, 1.0, -np.expm1(-tau) / np.maximum(tau, 1e-9))


# S(nu) for each model. nu and nu0 in MHz. Convention: S ~ nu^(+alpha)
MODELS = {
    "powerlaw": lambda nu, nu0, S0, alpha: S0 * (nu / nu0) ** alpha,
    "curved": lambda nu, nu0, S0, alpha, q: S0 * (nu / nu0) ** alpha * np.exp(q * np.log(nu / nu0) ** 2),
    "freefree": lambda nu, nu0, A, nut: A * (nu / nut) ** -0.1 * slab((nu / nut) ** -2.1),
    "ffa_ext": lambda nu, nu0, S0, alpha, nut: S0 * (nu / nu0) ** alpha * np.exp(-(nu / nut) ** -2.1),
    "ffa_int": lambda nu, nu0, S0, alpha, nut: S0 * (nu / nu0) ** alpha * slab((nu / nut) ** -2.1),
    "ssa": lambda nu, nu0, S0, alpha, nut: S0 * (nu / nu0) ** alpha * slab((nu / nut) ** (alpha - 2.5)),
    "syn_th": lambda nu, nu0, Ssyn, alpha, Sth: Ssyn * (nu / nu0) ** alpha + Sth * (nu / nu0) ** -0.1,
    "cutoff": lambda nu, nu0, S0, alpha, nub: S0 * (nu / nu0) ** alpha * np.exp(-nu / nub),
}
NAMES = {"powerlaw": "Power law", "curved": "Curved power law", "freefree": "Free-free emission",
         "ffa_ext": "Free-free screen", "ffa_int": "Internal free-free absorption",
         "ssa": "Synchrotron self-absorption", "syn_th": "Synchrotron + thermal", "cutoff": "Exponential cut-off"}
# which parameters are fitted as natural logarithms (they must stay positive)
LOGGED = {"powerlaw": [1, 0], "curved": [1, 0, 0], "freefree": [1, 1], "ffa_ext": [1, 0, 1], "ffa_int": [1, 0, 1],
          "ssa": [1, 0, 1], "syn_th": [1, 0, 0], "cutoff": [1, 0, 1]}


def curve(model, theta, nu, nu0):
    with np.errstate(over="ignore", under="ignore"):
        return MODELS[model](nu, nu0, *[np.exp(t) if lg else t for t, lg in zip(theta, LOGGED[model])])


def starts(model, nu, S, nu0):
    """Starting points for the search: a straight line, plus a grid of turnover frequencies."""
    good = S > 0
    a, lnS = np.polyfit(np.log(nu[good] / nu0), np.log(S[good]), 1)
    lo, hi = np.log(nu.min()), np.log(nu.max())
    if model == "powerlaw":
        return [[lnS, a]]
    if model == "curved":
        return [[lnS, a, 0.0]]
    if model == "syn_th":
        return [[lnS, al, f * np.exp(lnS)] for al in (-0.6, -1.0, -1.5) for f in (0.05, 0.3)]
    grid = np.linspace(lo - 1, hi, 7) if model != "cutoff" else np.linspace(lo, hi + 2, 7)
    if model == "freefree":
        return [[lnS, t] for t in grid]
    return [[lnS + 0.3, al, t] for t in grid for al in (min(a, -0.3), -0.8)]


def fit(nu, S, e, model, nu0, space="flux", errors="absolute", nu_err=0.0, start=None):
    """Best fit, covariance matrix, chi-square and p-value."""
    if nu_err > 0 and model == "powerlaw":        # York et al. 2004: errors on both axes
        x, y, vx, vy = np.log(nu / nu0), np.log(S), np.full(len(nu), nu_err ** 2), (e / S) ** 2
        b = np.polyfit(x, y, 1)[0]
        for _ in range(200):
            W = 1 / (vy + b * b * vx)
            X, Y = np.average(x, weights=W), np.average(y, weights=W)
            beta = W * ((x - X) * vy + b * (y - Y) * vx)
            b = np.sum(W * beta * (y - Y)) / np.sum(W * beta * (x - X))
        a, xa = Y - b * X, X + beta
        xm = np.average(xa, weights=W)
        vb = 1 / np.sum(W * (xa - xm) ** 2)
        theta, chi2 = np.array([a, b]), np.sum(W * (y - a - b * x) ** 2)
        cov = np.array([[1 / W.sum() + xm ** 2 * vb, -xm * vb], [-xm * vb, vb]])
    else:
        def residuals(t):
            f = curve(model, t, nu, nu0)
            if space == "log":
                return (np.log(S) - np.log(np.maximum(f, 1e-300))) / (e / S)
            return (S - f) / e
        best = None
        for t0 in ([start] if start is not None else starts(model, nu, S, nu0)):
            r = least_squares(residuals, t0, jac="3-point", x_scale="jac", xtol=1e-14, ftol=1e-14, gtol=1e-14)
            if best is None or r.cost < best.cost:
                best = r
        theta, chi2, cov = best.x, 2 * best.cost, np.linalg.pinv(best.jac.T @ best.jac)
    dof = len(nu) - len(theta)
    if dof > 0 and (errors == "scaled" or (errors == "inflate" and chi2 > dof)):
        cov = cov * chi2 / dof
    p = float(gammaincc(dof / 2, chi2 / 2)) if dof > 0 else np.nan
    return {"model": model, "theta": theta, "cov": cov, "chi2": float(chi2), "dof": dof, "p": p}


def sigma_band(r, nu, nu0):
    """1-sigma error of the curve, from the covariance matrix."""
    J = np.empty((len(nu), len(r["theta"])))
    for j, t in enumerate(r["theta"]):
        h = 1e-5 * max(1.0, abs(t))
        up, dn = r["theta"].copy(), r["theta"].copy()
        up[j], dn[j] = t + h, t - h
        J[:, j] = (curve(r["model"], up, nu, nu0) - curve(r["model"], dn, nu, nu0)) / (2 * h)
    return np.sqrt(np.maximum(np.einsum("mi,ij,mj->m", J, r["cov"], J), 0))


def summary(r, nu0, funit, sunit, fscale, sscale):
    """The lines written on the figure."""
    v = [np.exp(t) if lg else t for t, lg in zip(r["theta"], LOGGED[r["model"]])]
    s = np.sqrt(np.maximum(np.diag(r["cov"]), 0))
    s = [a * b if lg else b for a, b, lg in zip(v, s, LOGGED[r["model"]])]
    ref = f"{nu0 * fscale:g}\\,\\mathrm{{{funit}}}"
    out = []
    if r["model"] == "freefree":
        out += [f"$A$ = {pm(v[0] * sscale, s[0] * sscale, ' ' + sunit)}", f"$\\nu_t$ = {pm(v[1] * fscale, s[1] * fscale, ' ' + funit)}"]
    else:
        name = "S_{syn}" if r["model"] == "syn_th" else f"S_{{{ref}}}"
        out += [f"$\\alpha$ = {pm(v[1], s[1])}", f"${name}$ = {pm(v[0] * sscale, s[0] * sscale, ' ' + sunit)}"]
        if r["model"] == "curved":
            out.insert(1, f"$q$ = {pm(v[2], s[2])}")
        elif r["model"] == "syn_th":
            out.append(f"$S_{{th}}$ = {pm(v[2] * sscale, s[2] * sscale, ' ' + sunit)}")
        elif len(v) == 3:
            sub = "b" if r["model"] == "cutoff" else "t"
            out.append(f"$\\nu_{sub}$ = {pm(v[2] * fscale, s[2] * fscale, ' ' + funit)}")
    if r["dof"] > 0:
        out.append(f"$\\chi^2/\\mathrm{{dof}}$ = {r['chi2']:.2f}/{r['dof']},  $p$ = {r['p']:.2g}")
    return out


# ---------------------------------------------------------------- the figure
FREQ = {"Hz": 1e6, "kHz": 1e3, "MHz": 1.0, "GHz": 1e-3}
FLUX = {"uJy": 1e3, "mJy": 1.0, "Jy": 1e-3}


def make_figure(DATA, FIT, STYLE):
    st = setup(STYLE)
    funit, sunit = DATA.get("freq_unit", "GHz"), DATA.get("flux_unit", "mJy")
    fx, sx = FREQ[funit], FLUX[sunit]
    sname = "$\\mu$Jy" if sunit == "uJy" else sunit
    nu, S, e = (np.array(DATA[k], float) for k in ("nu", "S", "e"))
    n = len(nu)
    limit = np.array(DATA.get("limit") or [False] * n, bool)
    use = np.array(DATA.get("use") or [True] * n, bool) & ~limit
    label = [str(x or "") for x in (DATA.get("label") or [""] * n)]
    nu0 = FIT["nu0"]
    space = FIT.get("space", "flux")
    ok = use & (e > 0) & (nu > 0) & ((S > 0) | (space == "flux"))

    fits = []
    for m in FIT["models"]:
        if len(np.unique(nu[ok])) >= len(LOGGED[m]):
            fits.append(fit(nu[ok], S[ok], e[ok], m, nu0, space, FIT.get("errors", "absolute"),
                            FIT.get("nu_err", 0.0), (FIT.get("start") or {}).get(m)))

    residual = st.get("residuals", True) and bool(fits)
    fig = new_figure(st, DATA.get("name", ""))
    if residual:
        gs = fig.add_gridspec(2, 1, height_ratios=[3.6, 1], hspace=0)
        ax = fig.add_subplot(gs[0])
        rx = fig.add_subplot(gs[1], sharex=ax)
    else:
        ax, rx = fig.add_subplot(), None
    ax.set_xscale("log")
    ax.set_yscale("log")

    # ---- limits
    seen = S > 0
    pad = 10 ** (0.09 * max(np.log10(nu.max() / nu.min()), 0.5))
    x0, x1 = st["xmin"] or nu.min() / pad * fx, st["xmax"] or nu.max() * pad * fx
    low = np.where((S - e > 0.25 * S) & ~limit, S - e, S * 0.75)[seen]
    top = np.where(limit, S, S + e)[seen]
    ypad = 10 ** (0.10 * max(np.log10(top.max() / low.min()), 0.6))
    y0, y1 = st["ymin"] or low.min() / ypad * sx, st["ymax"] or top.max() * ypad * sx
    grid = np.geomspace(x0, x1, 400) / fx

    # ---- curves
    for i, r in enumerate(fits):
        color = st["line_color"] if i == 0 else st["palette"][(i + 1) % len(st["palette"])]
        f = curve(r["model"], r["theta"], grid, nu0)
        if st["band"] and i == 0 and np.isfinite(r["cov"]).all():
            b = st["band"] * sigma_band(r, grid, nu0)
            ax.fill_between(grid * fx, np.maximum(f - b, 1e-30) * sx, (f + b) * sx, color=st["band_color"],
                            alpha=st["band_alpha"], lw=0, zorder=1)
        ax.plot(grid * fx, f * sx, color=color, lw=st["line_width"], ls=st["line_style"] if i == 0 else "--",
                zorder=2, label=NAMES[r["model"]])
        if r["model"] == "syn_th" and i == 0:
            Ss, a, St = np.exp(r["theta"][0]), r["theta"][1], r["theta"][2]
            ax.plot(grid * fx, Ss * (grid / nu0) ** a * sx, color=st["muted"], lw=1.1, ls=":", label="Synchrotron")
            if St > 0:
                ax.plot(grid * fx, St * (grid / nu0) ** -0.1 * sx, color=st["muted"], lw=1.1, ls="-.", label="Thermal")

    # ---- points
    order = list(dict.fromkeys(label))
    colors, markers = DATA.get("color") or [None] * n, DATA.get("marker") or [None] * n
    looks = []
    for i in range(n):
        k = order.index(label[i])
        many = st["color_by_label"] and len(order) > 1
        looks.append((colors[i] or (st["palette"][k % len(st["palette"])] if many else st["color"]),
                      markers[i] or (MARKERS[k % len(MARKERS)] if many else st["marker"])))
    named = set()
    for i in np.argsort(nu, kind="stable"):
        if not seen[i]:
            continue
        c, m = looks[i]
        name = label[i] if label[i] and label[i] not in named else None
        named.add(label[i])
        kw = dict(marker=m, ms=st["marker_size"], color=c, mec=st["background"] if use[i] else c,
                  mfc=c if use[i] else st["background"], mew=0.9 if use[i] else 1.3, ls="none", zorder=4)
        if limit[i]:
            ax.annotate("", (nu[i] * fx, S[i] * sx * 0.62), (nu[i] * fx, S[i] * sx),
                        arrowprops=dict(arrowstyle="-|>", color=c, lw=1.4, shrinkA=0, shrinkB=0), zorder=3)
            ax.plot(nu[i] * fx, S[i] * sx, marker="_", ms=st["marker_size"] * 1.7, mew=1.8, color=c, ls="none",
                    zorder=4, label=f"{name} (limit)" if name else None)
        else:
            down = min(e[i], S[i] * 0.999)
            ax.errorbar(nu[i] * fx, S[i] * sx, yerr=[[down * sx], [e[i] * sx]], ecolor=c, elinewidth=1.3,
                        capsize=2.5, capthick=1.1, label=name, **kw)
        if rx is not None and ok[i]:
            f = curve(fits[0]["model"], fits[0]["theta"], nu[i:i + 1], nu0)[0]
            pull = (S[i] - f) / e[i] if space == "flux" else (np.log(S[i]) - np.log(f)) * S[i] / e[i]
            rx.errorbar(nu[i] * fx, pull, yerr=1, ecolor=c, elinewidth=1.2, capsize=2, **kw)

    # ---- how busy is each corner? Busy corners on both sides: add empty space on top
    corners = {"upper right": (1, 1), "lower left": (0, 0), "upper left": (0, 1), "lower right": (1, 0)}

    def crowding(y0, y1):
        px = [np.log(nu[seen] * fx / x0) / np.log(x1 / x0)] * 3
        py = [np.log(v[seen] * sx / y0) / np.log(y1 / y0) for v in (S, np.maximum(S - e, 1e-300), S + e)]
        for r in fits:
            px.append(np.linspace(0, 1, 80))
            f = curve(r["model"], r["theta"], np.geomspace(x0, x1, 80) / fx, nu0)
            py.append(np.log(np.maximum(f, 1e-300) * sx / y0) / np.log(y1 / y0))
        px, py = np.concatenate(px), np.concatenate(py)
        inside = (px >= 0) & (px <= 1) & (py >= 0) & (py <= 1)
        return {k: np.sum(inside & (abs(px - cx) < 0.42) & (abs(py - cy) < 0.34)) + 1e-3 * (cx + 2 * cy == 1)
                for k, (cx, cy) in corners.items()}

    crowd = crowding(y0, y1)
    if st["ymax"] is None and sorted(crowd.values())[1] > 3:
        y1 *= (y1 / y0) ** 0.42
        crowd = crowding(y0, y1)
    # ---- axes
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    dress(ax, st)
    log_axis(ax.xaxis, x0, x1, st["minor_ticks"], labels=rx is None)
    log_axis(ax.yaxis, y0, y1, st["minor_ticks"])
    ax.set_ylabel(words(st, "ylabel", f"Flux density $S_\\nu$ ({sname})"))
    foot = rx if rx is not None else ax
    if rx is not None:
        dress(rx, st)
        log_axis(rx.xaxis, x0, x1, st["minor_ticks"])
        rx.axhline(0, color=st["line_color"], lw=1.1, zorder=1)
        rx.axhspan(-1, 1, color=st["band_color"], alpha=st["band_alpha"] * 0.6, lw=0, zorder=0)
        big = max(2.6, *(abs(v) * 1.15 for v in rx.dataLim.intervaly if np.isfinite(v)))
        rx.set_ylim(-big, big)
        rx.set_ylabel("Residual ($\\sigma$)", fontsize=st["size_label"] * 0.86)
        ax.tick_params(axis="x", which="both", labelbottom=False)
        fig.align_ylabels([ax, rx])
    foot.set_xlabel(words(st, "xlabel", f"Frequency $\\nu$ ({funit})"))

    # ---- fit results and legend, each in the emptiest corner
    free = sorted(corners, key=crowd.get)
    note_at = st["note"] if st["note"] in corners else free[0]
    if fits and st["note"] != "none":
        cx, cy = corners[note_at]
        ax.annotate("\n".join(summary(fits[0], nu0, funit, sname, fx, sx)), (cx, cy), xycoords="axes fraction",
                    xytext=(-10 if cx else 10, -10 if cy else 10), textcoords="offset points",
                    ha="right" if cx else "left", va="top" if cy else "bottom", fontsize=st["size_text"],
                    linespacing=1.55, zorder=6)
    handles, names = ax.get_legend_handles_labels()
    if st["legend"] != "none" and len(names) > (1 if len(fits) == 1 and not named - {""} else 0):
        rest = [c for c in free if c != note_at]
        ax.legend(handles, names, loc=st["legend"] if st["legend"] in corners else rest[0],
                  ncols=2 if len(names) > 7 else 1, handletextpad=0.5, labelspacing=0.35, columnspacing=1.0,
                  borderaxespad=0.7)
    fig.sis = {"fits": fits, "axes": ax, "x": nu * fx, "y": S * sx}      # used by the app for tooltips
    return fig
