"""Batch fitting: the same exact mathematics for one source or for ten million.

Two fit spaces
    "log"   minimise  sum[(ln S - ln f)^2 / (sigma_S/S)^2]
            Straight lines and parabolas have a closed-form, exact solution.
    "flux"  minimise  sum[(S - f)^2 / sigma_S^2]
            Vectorised Levenberg-Marquardt. Better at low signal-to-noise, and it
            can use measurements that scattered to zero or below.

Frequency errors (bandwidth) are handled for the power law by York et al. (2004)
regression in log space.

Errors on the parameters
    "absolute"  the covariance matrix from your flux errors, unchanged (default)
    "scaled"    multiplied by the reduced chi-square
    "inflate"   multiplied by the reduced chi-square only when it is above 1 (PDG)
With zero degrees of freedom (2 points, power law) there is no chi-square to scale
with, so the propagated flux errors are always used.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.special import gammaincc

from .models import MODELS

CHUNK = 50_000

FLAG_OK, FLAG_FEW, FLAG_RANGE, FLAG_NOCONV, FLAG_UNCONSTRAINED = 0, 1, 2, 3, 4
FLAG_TEXT = {
    FLAG_OK: "ok",
    FLAG_FEW: "too few points",
    FLAG_RANGE: "too few different frequencies",
    FLAG_NOCONV: "did not converge",
    FLAG_UNCONSTRAINED: "parameters not constrained",
}


@dataclass
class FitResult:
    model: str
    space: str
    nu0: float
    theta: np.ndarray        # (n, k) fitted vector, amplitudes and frequencies as ln
    cov: np.ndarray          # (n, k, k) covariance of theta, after error scaling
    chi2: np.ndarray
    n_used: np.ndarray
    dof: np.ndarray
    flag: np.ndarray
    extra: dict = field(default_factory=dict)

    # -- statistics --------------------------------------------------------
    @property
    def chi2_red(self):
        with np.errstate(all="ignore"):
            return np.where(self.dof > 0, self.chi2 / np.maximum(self.dof, 1), np.nan)

    @property
    def p_value(self):
        return np.where(self.dof > 0,
                        gammaincc(np.maximum(self.dof, 1) / 2.0, np.maximum(self.chi2, 0) / 2.0),
                        np.nan)

    @property
    def bic(self):
        k = self.theta.shape[1]
        with np.errstate(all="ignore"):
            return self.chi2 + k * np.log(self.n_used)

    # -- values in natural units --------------------------------------------
    def values(self):
        """dict name -> (value, 1-sigma error), logs undone with the delta method."""
        m = MODELS[self.model]
        out = {}
        for j, (name, is_log) in enumerate(zip(m.params, m.logged)):
            v, e = self.theta[:, j], np.sqrt(np.maximum(self.cov[:, j, j], 0))
            if is_log:
                with np.errstate(over="ignore"):
                    v = np.exp(v)
                e = v * e
            out[name] = (v, e)
        return out

    def local_index(self, nu=None):
        """Local slope dlnS/dlnnu at ``nu`` (default nu0) with its error."""
        m = MODELS[self.model]
        x = np.full((len(self.theta), 1), float(self.nu0 if nu is None else nu))
        s = m.slope(x, self.theta, self.nu0)[:, 0]
        k = self.theta.shape[1]
        g = np.empty((len(self.theta), k))
        for j in range(k):
            h = 1e-5 * np.maximum(1.0, np.abs(self.theta[:, j]))
            up, dn = self.theta.copy(), self.theta.copy()
            up[:, j] += h
            dn[:, j] -= h
            g[:, j] = (m.slope(x, up, self.nu0)[:, 0] - m.slope(x, dn, self.nu0)[:, 0]) / (2 * h)
        var = np.einsum("ni,nij,nj->n", g, self.cov, g)
        return s, np.sqrt(np.maximum(var, 0))

    def peak(self):
        """Peak frequency and flux of a curved (concave) spectrum: nu_p = nu0 exp(-alpha/2q)."""
        if self.model != "curved":
            raise ValueError("peak() is defined for the curved power law")
        lnS, a, q = self.theta.T
        with np.errstate(all="ignore"):
            ln = -a / (2 * q)
            ok = (q < 0) & (np.abs(ln) < 50)
            nup = np.where(ok, self.nu0 * np.exp(np.where(ok, ln, 0)), np.nan)
            sp = np.where(ok, np.exp(lnS - np.where(ok, a * a / (4 * q), 0)), np.nan)
            g = np.stack([np.zeros_like(a), -1 / (2 * q), a / (2 * q * q)], -1)
            e = nup * np.sqrt(np.maximum(np.einsum("ni,nij,nj->n", g, self.cov, g), 0))
        return nup, np.where(ok, e, np.nan), sp

    def predict(self, nu):
        f, _ = MODELS[self.model].evaluate(np.atleast_2d(nu), self.theta, self.nu0)
        return f

    def band(self, nu):
        """1-sigma error of the model curve at each ``nu`` (delta method)."""
        f, d = MODELS[self.model].evaluate(np.atleast_2d(nu), self.theta, self.nu0)
        var = np.einsum("nmi,nij,nmj->nm", d, self.cov, d)
        return f, np.sqrt(np.maximum(var, 0))


# ===================================================================== helpers
def _prepare(nu, S, e, space, use):
    S = np.atleast_2d(np.asarray(S, float))
    e = np.broadcast_to(np.asarray(e, float), S.shape)
    nu = np.broadcast_to(np.asarray(nu, float), S.shape)
    ok = np.isfinite(S) & np.isfinite(e) & np.isfinite(nu)
    with np.errstate(invalid="ignore"):
        ok &= (e > 0) & (nu > 0)
        if space == "log":
            ok &= S > 0
    if use is not None:
        ok &= np.broadcast_to(np.asarray(use, bool), S.shape)
    return nu, S, e, ok


def count_distinct(nu, ok):
    """Number of different frequencies among the used points of every row."""
    x = np.where(ok, nu, np.inf)
    x = np.sort(x, axis=1)
    with np.errstate(invalid="ignore"):
        new = np.isfinite(x[:, 1:]) & (x[:, 1:] > x[:, :-1] * (1 + 1e-9))
    return np.isfinite(x[:, 0]).astype(int) + new.sum(1)


def _scale_cov(cov, chi2, dof, errors):
    if errors == "absolute":
        return cov
    f = np.where(dof > 0, chi2 / np.maximum(dof, 1), 1.0)
    if errors == "inflate":
        f = np.maximum(f, 1.0)
    elif errors != "scaled":
        raise ValueError(f"unknown error treatment: {errors}")
    return cov * f[:, None, None]


# ===================================================================== closed forms
def _wls_poly(L, y, w, deg):
    """Exact weighted least squares of y = c0 + c1 L + c2 L^2 for every row.

    Solved in centred and scaled coordinates, then moved back to L = 0, so it
    stays accurate even when nu0 is far away from the data.
    """
    W = w.sum(1)
    c = (w * L).sum(1) / W
    z = L - c[:, None]
    s = np.sqrt((w * z * z).sum(1) / W)
    s = np.where(s > 0, s, 1.0)
    z = z / s[:, None]
    P = np.stack([z ** j for j in range(deg + 1)], -1)
    A = np.einsum("nmi,nm,nmj->nij", P, w, P)
    b = np.einsum("nmi,nm,nm->ni", P, w, y)
    Ainv = np.linalg.inv(A)
    t = np.einsum("nij,nj->ni", Ainv, b)
    # one step of iterative refinement removes the last rounding error
    t += np.einsum("nij,nj->ni", Ainv, b - np.einsum("nij,nj->ni", A, t))
    k = deg + 1
    T = np.zeros((len(L), k, k))
    u = -c / s
    T[:, 0, 0] = 1
    T[:, 0, 1] = u
    T[:, 1, 1] = 1 / s
    if deg == 2:
        T[:, 0, 2] = u * u
        T[:, 1, 2] = 2 * u / s
        T[:, 2, 2] = 1 / (s * s)
    r = y - np.einsum("nmi,ni->nm", P, t)
    return (np.einsum("nij,nj->ni", T, t),
            np.einsum("nij,njk,nlk->nil", T, Ainv, T),
            (w * r * r).sum(1))


def _york(L, y, sx, sy, ok, iters=100):
    """York, Evensen, Lopez Martinez & De Basabe Delgado 2004, Am. J. Phys. 72, 367 (r = 0)."""
    vx = np.where(ok, sx * sx, 0.0)
    vy = np.where(ok, sy * sy, 1.0)
    m = ok.astype(float)
    th, _, _ = _wls_poly(L, y, m / vy, 1)
    b = th[:, 1]
    for _ in range(iters):
        W = m / (vy + (b * b)[:, None] * vx)
        SW = W.sum(1)
        X, Y = (W * L).sum(1) / SW, (W * y).sum(1) / SW
        U, V = L - X[:, None], y - Y[:, None]
        beta = W * (U * vy + b[:, None] * V * vx)
        new = (W * beta * V).sum(1) / (W * beta * U).sum(1)
        done = np.abs(new - b) <= 1e-13 * np.maximum(1, np.abs(b))
        b = new
        if done.all():
            break
    W = m / (vy + (b * b)[:, None] * vx)
    SW = W.sum(1)
    X, Y = (W * L).sum(1) / SW, (W * y).sum(1) / SW
    U, V = L - X[:, None], y - Y[:, None]
    beta = W * (U * vy + b[:, None] * V * vx)
    a = Y - b * X
    xa = X[:, None] + beta                      # adjusted x values
    xb = (W * xa).sum(1) / SW
    vb = 1.0 / (W * (xa - xb[:, None]) ** 2).sum(1)
    cov = np.empty((len(L), 2, 2))
    cov[:, 1, 1] = vb
    cov[:, 0, 0] = 1.0 / SW + xb * xb * vb
    cov[:, 0, 1] = cov[:, 1, 0] = -xb * vb
    chi2 = (W * (y - a[:, None] - b[:, None] * L) ** 2).sum(1)
    return np.stack([a, b], -1), cov, chi2


# ===================================================================== starting values
def _start(key, nu, S, e, ok, nu0):
    """Global grid search. For fixed (nu_t, alpha) the amplitude is linear, so each
    grid point is an exact least-squares solution. This avoids local minima."""
    n = len(S)
    pos = ok & (S > 0)
    y = np.log(np.where(pos, S, 1.0))
    w = np.where(pos, (np.where(pos, S, 1.0) / np.where(pos, e, 1.0)) ** 2, 0.0)
    L = np.log(np.where(ok, nu, nu0) / nu0)
    few = count_distinct(nu, pos) < 2
    w = np.where(few[:, None], np.where(ok, 1.0, 0.0), w)   # solved, but flagged later
    w = np.where(w.sum(1, keepdims=True) == 0, 1.0, w)
    if key == "powerlaw" or key == "curved":
        th, _, _ = _wls_poly(L + (few[:, None] * np.arange(L.shape[1]) * 1e-3), y, w, 1)
        return th if key == "powerlaw" else np.column_stack([th, np.zeros(n)])

    lnu = np.where(pos, np.log(np.where(ok, nu, nu0)), np.nan)
    with np.errstate(all="ignore"):
        lo = np.nanmin(np.where(pos.any(1, keepdims=True), lnu, 0.0), 1)
        hi = np.nanmax(np.where(pos.any(1, keepdims=True), lnu, 0.0), 1)
    best = np.full(n, np.inf)
    out = np.zeros((n, MODELS[key].needs))
    W = w.sum(1)

    def keep(theta, chi2):
        better = chi2 < best
        best[better] = chi2[better]
        out[better] = theta[better]

    lnu_all = np.log(np.where(ok, nu, nu0))
    if key == "freefree":
        for f in np.linspace(-2.5, 0.5, 31):
            lt = lo + f * np.maximum(hi - lo, 0.7)
            shape = _lnshape(key, lnu_all, None, lt, nu0)
            a = (w * (y - shape)).sum(1) / W
            keep(np.column_stack([a, lt]), (w * (y - shape - a[:, None]) ** 2).sum(1))
    elif key in ("ffa_ext", "ffa_int", "cutoff"):
        grid = np.linspace(-1.5, 1.0, 26) if key != "cutoff" else np.linspace(-0.5, 2.5, 26)
        for f in grid:
            lt = lo + f * np.maximum(hi - lo, 0.7)
            shape = _lnshape(key, lnu_all, None, lt, nu0)
            Lj = L + few[:, None] * np.arange(L.shape[1]) * 1e-3
            th, _, c = _wls_poly(Lj, np.maximum(y - shape, -1e6), w, 1)
            keep(np.column_stack([th, lt]), c)
    elif key == "ssa":
        for f in np.linspace(-1.5, 1.0, 21):
            lt = lo + f * np.maximum(hi - lo, 0.7)
            for al in (-2.0, -1.5, -1.1, -0.8, -0.5, -0.2, 0.2):
                shape = _lnshape(key, lnu_all, al, lt, nu0) + al * L
                a = (w * (y - shape)).sum(1) / W
                keep(np.column_stack([a, np.full(n, al), lt]),
                     (w * (y - shape - a[:, None]) ** 2).sum(1))
    elif key == "syn_th":
        wf = np.where(ok, 1.0 / np.where(ok, e, 1.0) ** 2, 0.0)
        s = np.where(ok, S, 0.0)
        t = np.exp(-0.1 * L)
        for al in np.linspace(-2.4, -0.3, 22):
            p = np.exp(al * L)
            pp, pt, tt = (wf * p * p).sum(1), (wf * p * t).sum(1), (wf * t * t).sum(1)
            sp, st = (wf * p * s).sum(1), (wf * t * s).sum(1)
            det = pp * tt - pt * pt
            with np.errstate(all="ignore"):
                a, b = (tt * sp - pt * st) / det, (pp * st - pt * sp) / det
                bad = ~(a > 0) | ~np.isfinite(b)
                a, b = np.where(bad, np.maximum(sp / pp, 1e-300), a), np.where(bad, 0.0, b)
                c = (wf * (s - a[:, None] * p - b[:, None] * t) ** 2).sum(1)
            keep(np.column_stack([np.log(a), np.full(n, al), b]), np.where(np.isfinite(c), c, np.inf))
    return out


def _lnshape(key, lnu, al, lt, nu0):
    from .models import TAU_INDEX, _exp, _ln_escape
    d = lnu - lt[:, None]
    if key == "cutoff":
        return -_exp(d)
    if key == "ssa":
        return _ln_escape(_exp((al - 2.5) * d))
    tau = _exp(TAU_INDEX * d)
    if key == "ffa_ext":
        return -tau
    if key == "freefree":
        return -0.1 * d + _ln_escape(tau)
    return _ln_escape(tau)


# ===================================================================== Levenberg-Marquardt
def _lm(key, nu, S, e, ok, nu0, space, theta, iters=300):
    """Vectorised Levenberg-Marquardt with a per-source damping factor.

    A source has converged when a full Gauss-Newton step would lower chi-square by
    less than 1e-14, i.e. it sits within ~1e-7 sigma of the minimum.
    """
    model = MODELS[key]
    n, k = theta.shape
    x = np.where(ok, nu, nu0)
    w = np.where(ok, 1.0 / np.where(ok, e, 1.0), 0.0)
    s = np.where(ok, S, 0.0)
    if space == "log":
        s1 = np.where(ok, S, 1.0)
        w = np.where(ok, s1 / np.where(ok, e, 1.0), 0.0)
        s = np.log(s1)

    def system(i, th, jac=True):
        f, d = model.evaluate(x[i], th, nu0)
        if space == "log":
            bad = (f <= 0) & ok[i]
            f1 = np.where(f > 0, f, 1.0)
            r = (s[i] - np.log(f1)) * w[i]
            r = np.where(bad, 1e150, r)
            J = d / f1[..., None] * w[i][..., None] if jac else None
        else:
            r = (s[i] - f) * w[i]
            J = d * w[i][..., None] if jac else None
        with np.errstate(over="ignore", invalid="ignore"):
            c = (r * r).sum(1)
        return r, J, np.where(np.isfinite(c), c, np.inf)

    theta = theta.copy()
    lam = np.full(n, 1e-3)
    conv = np.zeros(n, bool)
    act = np.arange(n)
    r, J, chi = system(act, theta)
    chi2 = chi.copy()
    eye = np.eye(k)
    for _ in range(iters):
        A = np.einsum("nmi,nmj->nij", J, J)
        g = np.einsum("nmi,nm->ni", J, r)
        D = np.sqrt(np.maximum(np.einsum("nii->ni", A), 1e-300))
        An = A / D[:, :, None] / D[:, None, :]           # unit diagonal: scale free
        gn = g / D
        full = _solve(An + 1e-13 * eye, gn)
        gain = np.einsum("ni,ni->n", full, gn)
        done = (gain < 1e-14 * np.maximum(1.0, chi2[act])) & np.isfinite(gain)
        conv[act[done]] = True
        go = ~done & (lam[act] < 1e14)
        if not go.any():
            break
        act, An, gn, D, r, J = act[go], An[go], gn[go], D[go], r[go], J[go]
        step = _solve(An + lam[act][:, None, None] * eye, gn) / D
        step = np.clip(np.nan_to_num(step), -5, 5) if all(model.logged[:1]) and key != "syn_th" else np.nan_to_num(step)
        new = theta[act] + step
        r2, J2, c2 = system(act, new)
        good = c2 <= chi2[act]
        tiny = np.abs(chi2[act] - c2) <= 1e-13 * np.maximum(1.0, chi2[act])
        idx = act[good]
        theta[idx], chi2[idx] = new[good], c2[good]
        r[good], J[good] = r2[good], J2[good]
        lam[idx] = np.maximum(lam[idx] / 5, 1e-15)
        lam[act[~good]] *= 4
        # numerically flat: nothing left to gain in double precision
        flat = tiny & (lam[act] > 1e6)
        conv[act[flat]] = True
        keep = ~flat
        act, r, J = act[keep], r[keep], J[keep]
        if len(act) == 0:
            break

    _, J, chi2 = system(np.arange(n), theta)
    A = np.einsum("nmi,nmj->nij", J, J)
    D = np.sqrt(np.maximum(np.einsum("nii->ni", A), 1e-300))
    An = A / D[:, :, None] / D[:, None, :]
    ev = np.linalg.eigvalsh(np.nan_to_num(An))
    singular = ev[:, 0] < 1e-10
    An[singular] = eye
    cov = np.linalg.inv(An) / D[:, :, None] / D[:, None, :]
    cov[singular] = np.nan
    return theta, cov, chi2, conv, singular


def _solve(A, b):
    try:
        return np.linalg.solve(A, b[..., None])[..., 0]
    except np.linalg.LinAlgError:
        return np.einsum("nij,nj->ni", np.linalg.pinv(np.nan_to_num(A)), np.nan_to_num(b))


# ===================================================================== public API
def fit(nu, S, e, model="powerlaw", nu0=1000.0, space=None, errors="absolute",
        nu_err=None, use=None, progress=None):
    """Fit one model to every row of ``S``.

    nu      (m,) shared frequencies, or (n, m) one set per source
    S, e    (n, m) flux densities and 1-sigma errors, same unit; NaN = missing
    nu_err  optional frequency errors, same shape rules as ``nu`` (power law only)
    space   "flux" (default) or "log"; with frequency errors the fit is always in log space
    use     optional boolean mask of points to include
    """
    if space is None:
        space = "flux" if nu_err is None else "log"
    if model not in MODELS:
        raise ValueError(f"unknown model: {model}")
    if space not in ("log", "flux"):
        raise ValueError(f"unknown fit space: {space}")
    if nu_err is not None and model != "powerlaw":
        raise ValueError("frequency errors are supported for the power law only")
    if nu_err is not None:
        space = "log"
    if not (np.isfinite(nu0) and nu0 > 0):
        raise ValueError("the reference frequency must be above zero")
    nu, S, e, ok = _prepare(nu, S, e, space, use)
    n, k = len(S), MODELS[model].needs
    out = FitResult(model, space, float(nu0), np.full((n, k), np.nan), np.full((n, k, k), np.nan),
                    np.full(n, np.nan), ok.sum(1), ok.sum(1) - k, np.zeros(n, int))
    if nu_err is not None:
        nu_err = np.broadcast_to(np.nan_to_num(np.asarray(nu_err, float)), S.shape)
    for i0 in range(0, n, CHUNK):
        sl = slice(i0, min(i0 + CHUNK, n))
        _fit_chunk(out, sl, nu[sl], S[sl], e[sl], ok[sl], None if nu_err is None else nu_err[sl], errors)
        if progress:
            progress(sl.stop / n)
    return out


def _fit_chunk(out, sl, nu, S, e, ok, nu_err, errors):
    model, space, nu0 = out.model, out.space, out.nu0
    k = MODELS[model].needs
    flag = np.zeros(len(S), int)
    flag[count_distinct(nu, ok) < k] = FLAG_RANGE
    flag[ok.sum(1) < k] = FLAG_FEW
    if space == "flux" and model != "syn_th":
        # the starting point needs two positive fluxes
        flag[(flag == 0) & (count_distinct(nu, ok & (np.nan_to_num(S) > 0)) < min(k, 2))] = FLAG_FEW
    g = flag == 0
    if g.any():
        nu, S, e, ok = nu[g], S[g], e[g], ok[g]
        conv = np.ones(len(S), bool)
        sing = np.zeros(len(S), bool)
        if space == "log" and model in ("powerlaw", "curved"):
            S1 = np.where(ok, S, 1.0)
            L = np.log(np.where(ok, nu, nu0) / nu0)
            y, sy = np.log(S1), np.where(ok, e, 1.0) / S1
            if nu_err is not None:
                th, cov, chi2 = _york(L, y, nu_err[g] / np.where(ok, nu, 1.0), sy, ok)
            else:
                th, cov, chi2 = _wls_poly(L, y, np.where(ok, 1 / sy ** 2, 0.0), k - 1)
        else:
            th = _start(model, nu, S, e, ok, nu0)
            th, cov, chi2, conv, sing = _lm(model, nu, S, e, ok, nu0, space, th)
        f = np.zeros(len(S), int)
        f[~conv] = FLAG_NOCONV
        f[sing] = FLAG_UNCONSTRAINED
        flag[g] = f
        dof = ok.sum(1) - k
        cov = _scale_cov(cov, chi2, dof, errors)
        T = np.full((len(flag), k), np.nan)
        C = np.full((len(flag), k, k), np.nan)
        X = np.full(len(flag), np.nan)
        T[g], C[g], X[g] = th, cov, chi2
        out.theta[sl], out.cov[sl], out.chi2[sl] = T, C, X
    out.flag[sl] = flag


def two_point(nu1, S1, e1, nu2, S2, e2):
    """Two-frequency spectral index and its propagated error."""
    with np.errstate(all="ignore"):
        ln = np.log(np.asarray(nu1, float) / nu2)
        bad = ~((np.asarray(S1) > 0) & (np.asarray(S2) > 0))
        a = np.log(np.asarray(S1, float) / S2) / ln
        s = np.sqrt((np.asarray(e1) / S1) ** 2 + (np.asarray(e2) / S2) ** 2) / np.abs(ln)
    return np.where(bad, np.nan, a), np.where(bad, np.nan, s)
