"""The formulas, checked against sources that do not share any code with the engine."""
import numpy as np
import pytest
from scipy import stats
from scipy.optimize import curve_fit, least_squares

from spectral_index_studio.fitting import fit, two_point
from spectral_index_studio.models import MODELS, evaluate

NU = np.array([76, 150, 200, 408, 843, 1400, 3000, 5500, 9000, 18000.0])
NU0 = 1000.0
# a true theta for every model (amplitudes and frequencies are ln)
TRUE = {
    "powerlaw": [np.log(50), -0.75],
    "curved": [np.log(50), -0.6, -0.22],
    "freefree": [np.log(30), np.log(900)],
    "ffa_ext": [np.log(80), -0.8, np.log(180)],
    "ffa_int": [np.log(80), -0.8, np.log(400)],
    "ssa": [np.log(120), -0.7, np.log(500)],
    "syn_th": [np.log(40), -0.95, 8.0],
    "cutoff": [np.log(60), -0.5, np.log(9000)],
}

# ---- plain re-statements of the published equations, written independently ----
INDEPENDENT = {
    "powerlaw": lambda v, S0, a: S0 * (v / NU0) ** a,
    "curved": lambda v, S0, a, q: S0 * (v / NU0) ** a * np.exp(q * np.log(v / NU0) ** 2),
    "freefree": lambda v, A, vt: A * (v / vt) ** 2 * (1 - np.exp(-(v / vt) ** -2.1)),
    "ffa_ext": lambda v, S0, a, vt: S0 * (v / NU0) ** a * np.exp(-(v / vt) ** -2.1),
    "ffa_int": lambda v, S0, a, vt: S0 * (v / NU0) ** a * (1 - np.exp(-(v / vt) ** -2.1)) / (v / vt) ** -2.1,
    "ssa": lambda v, S0, a, vt: S0 * (v / NU0) ** a * (1 - np.exp(-(v / vt) ** (a - 2.5))) / (v / vt) ** (a - 2.5),
    "syn_th": lambda v, Ss, a, St: Ss * (v / NU0) ** a + St * (v / NU0) ** -0.1,
    "cutoff": lambda v, S0, a, vb: S0 * (v / NU0) ** a * np.exp(-v / vb),
}


def natural(key, theta):
    return [np.exp(t) if lg else t for t, lg in zip(theta, MODELS[key].logged)]


@pytest.mark.parametrize("key", MODELS)
def test_model_matches_published_equation(key):
    v = np.geomspace(60, 30000, 200)
    np.testing.assert_allclose(evaluate(key, v, TRUE[key], NU0),
                               INDEPENDENT[key](v, *natural(key, TRUE[key])), rtol=1e-9)


@pytest.mark.parametrize("key", MODELS)
def test_derivatives_and_slope_match_finite_differences(key):
    m, th = MODELS[key], np.array([TRUE[key]])
    v = np.geomspace(60, 30000, 60)[None]
    f, d = m.evaluate(v, th, NU0)
    for j in range(m.needs):
        h = 1e-6 * max(1, abs(th[0, j]))
        up, dn = th.copy(), th.copy()
        up[0, j] += h
        dn[0, j] -= h
        num = (m.evaluate(v, up, NU0)[0] - m.evaluate(v, dn, NU0)[0]) / (2 * h)
        np.testing.assert_allclose(d[..., j], num, rtol=2e-6, atol=1e-7 * f.max())
    h = 1e-6
    num = (np.log(m.evaluate(v * np.exp(h), th, NU0)[0]) - np.log(m.evaluate(v * np.exp(-h), th, NU0)[0])) / (2 * h)
    np.testing.assert_allclose(m.slope(v, th, NU0), num, rtol=1e-6, atol=1e-7)


def test_physical_limits():
    s = lambda k, v, th: MODELS[k].slope(np.array([[v]]), np.array([th]), NU0)[0, 0]
    assert s("freefree", 1e-1, TRUE["freefree"]) == pytest.approx(2.0, abs=1e-6)    # optically thick
    assert s("freefree", 1e8, TRUE["freefree"]) == pytest.approx(-0.1, abs=1e-6)    # optically thin
    assert s("ssa", 1e-1, TRUE["ssa"]) == pytest.approx(2.5, abs=1e-6)
    assert s("ssa", 1e8, TRUE["ssa"]) == pytest.approx(-0.7, abs=1e-6)
    assert s("ffa_int", 1e-2, TRUE["ffa_int"]) == pytest.approx(-0.8 + 2.1, abs=1e-6)
    assert s("ffa_ext", 1e8, TRUE["ffa_ext"]) == pytest.approx(-0.8, abs=1e-6)


def fake(key, n, noise=0.05, seed=1):
    rng = np.random.default_rng(seed)
    f = evaluate(key, NU, TRUE[key], NU0)
    e = np.broadcast_to(noise * f, (n, len(NU))).copy()
    return f + e * rng.standard_normal((n, len(NU))), e


@pytest.mark.parametrize("space", ["log", "flux"])
@pytest.mark.parametrize("key", MODELS)
def test_agrees_with_scipy(key, space):
    """Values and errors against scipy.optimize.least_squares, started at the truth."""
    S, e = fake(key, 40)
    r = fit(NU, S, e, key, NU0, space)
    assert (r.flag == 0).all()
    fun = INDEPENDENT[key]
    p0 = np.array(TRUE[key], float)
    for i in range(len(S)):
        def resid(t, i=i):
            f = fun(NU, *natural(key, t))
            if space == "log":
                return (np.log(S[i]) - np.log(f)) / (e[i] / S[i])
            return (S[i] - f) / e[i]
        o = least_squares(resid, p0, x_scale="jac", xtol=1e-15, ftol=1e-15, gtol=1e-15, jac="3-point")
        cov = np.linalg.inv(o.jac.T @ o.jac)
        sig = np.sqrt(np.diag(cov))
        assert r.chi2[i] <= 2 * o.cost * (1 + 1e-9) + 1e-9           # never a worse minimum
        if abs(r.chi2[i] - 2 * o.cost) < 1e-6:                       # same minimum
            np.testing.assert_allclose((r.theta[i] - o.x) / sig, 0, atol=2e-4)
            np.testing.assert_allclose(r.cov[i], cov, rtol=2e-3, atol=2e-3 * np.outer(sig, sig).max())


def test_powerlaw_equals_curve_fit_and_polyfit():
    S, e = fake("powerlaw", 25, 0.08, 5)
    flux = fit(NU, S, e, "powerlaw", NU0, "flux").values()
    log = fit(NU, S, e, "powerlaw", NU0, "log")
    for i in range(25):
        p, c = curve_fit(INDEPENDENT["powerlaw"], NU, S[i], [50, -0.7], e[i], absolute_sigma=True, xtol=1e-14, ftol=1e-14)
        assert flux["alpha"][0][i] == pytest.approx(p[1], abs=1e-6)
        assert flux["alpha"][1][i] == pytest.approx(c[1, 1] ** .5, rel=1e-4)
        assert flux["S0"][0][i] == pytest.approx(p[0], rel=1e-6)
        assert flux["S0"][1][i] == pytest.approx(c[0, 0] ** .5, rel=1e-4)
        p, c = np.polyfit(np.log(NU / NU0), np.log(S[i]), 1, w=S[i] / e[i], cov="unscaled")
        np.testing.assert_allclose(log.theta[i], p[::-1], rtol=1e-10)
        np.testing.assert_allclose(log.cov[i], c[::-1, ::-1], rtol=1e-9)
    p, c = np.polyfit(np.log(NU / NU0), np.log(S[0]), 2, w=S[0] / e[0], cov="unscaled")
    r = fit(NU, S, e, "curved", NU0, "log")
    np.testing.assert_allclose(r.theta[0], p[::-1], rtol=1e-8)
    np.testing.assert_allclose(r.cov[0], c[::-1, ::-1], rtol=1e-8)


def test_two_points_have_the_propagated_error_not_zero():
    """The old single-file tool reported ± 0 here."""
    r = fit([150.0, 1400.0], [[100.0, 20.0]], [[10.0, 1.0]], nu0=1400.0)
    a, s = r.values()["alpha"]
    assert a[0] == pytest.approx(np.log(100 / 20) / np.log(150 / 1400), rel=1e-12)
    assert s[0] == pytest.approx(np.hypot(0.1, 0.05) / np.log(1400 / 150), rel=1e-12)
    a2, s2 = two_point(150, 100, 10, 1400, 20, 1)
    assert (a2, s2) == (pytest.approx(a[0]), pytest.approx(s[0]))
    for errors in ("scaled", "inflate"):
        assert fit([150.0, 1400.0], [[100.0, 20.0]], [[10.0, 1.0]], errors=errors).values()["alpha"][1][0] == pytest.approx(s[0])
    assert np.isnan(r.p_value[0]) and np.isnan(r.chi2_red[0])


def test_york_2004_reference_data():
    """Pearson's data with York's weights: a = 5.47991022, b = -0.480533407."""
    x = np.array([0, .9, 1.8, 2.6, 3.3, 4.4, 5.2, 6.1, 6.5, 7.4])
    y = np.array([5.9, 5.4, 4.4, 4.6, 3.5, 3.7, 2.8, 2.8, 2.4, 1.5])
    wx = np.array([1000, 1000, 500, 800, 200, 80, 60, 20, 1.8, 1.0])
    wy = np.array([1, 1.8, 4, 8, 20, 20, 70, 70, 100, 500.0])
    nu, S = np.exp(x), np.exp(y)
    r = fit(nu, [S], [S / np.sqrt(wy)], nu0=1.0, nu_err=nu / np.sqrt(wx))
    assert r.theta[0, 0] == pytest.approx(5.47991022, abs=1e-7)
    assert r.theta[0, 1] == pytest.approx(-0.480533407, abs=1e-8)


def test_york_reduces_to_wls_and_matches_odr():
    S, e = fake("powerlaw", 6, 0.05, 3)
    a, b = fit(NU, S, e, nu0=NU0, space="log"), fit(NU, S, e, nu0=NU0, nu_err=NU * 0)
    np.testing.assert_allclose(a.theta, b.theta, rtol=1e-12)
    np.testing.assert_allclose(a.cov, b.cov, rtol=1e-10)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        odr = pytest.importorskip("scipy.odr")
        r = fit(NU, S, e, nu0=NU0, nu_err=NU * 0.03)
        for i in range(6):
            d = odr.RealData(np.log(NU / NU0), np.log(S[i]), sx=np.full(10, .03), sy=e[i] / S[i])
            o = odr.ODR(d, odr.Model(lambda B, x: B[0] + B[1] * x), beta0=r.theta[i] * 1.01, sstol=1e-15, partol=1e-15).run()
            np.testing.assert_allclose(r.theta[i], o.beta, rtol=1e-5)
            np.testing.assert_allclose(r.cov[i], o.cov_beta, rtol=0.03, atol=1e-6)
            assert r.chi2[i] == pytest.approx(o.sum_square, rel=1e-6)


@pytest.mark.parametrize("space,tol", [("log", 1e-9), ("flux", 1e-7)])
def test_reference_frequency_does_not_change_the_answer(space, tol):
    S, e = fake("curved", 20)
    a, b = fit(NU, S, e, "curved", 1000.0, space), fit(NU, S, e, "curved", 1.0, space)
    v = np.geomspace(80, 15000, 9)
    np.testing.assert_allclose(a.predict(v), b.predict(v), rtol=tol)
    np.testing.assert_allclose(a.band(v)[1], b.band(v)[1], rtol=100 * tol)
    np.testing.assert_allclose(a.chi2, b.chi2, rtol=1e-9)
    s, es = b.local_index(1000.0)
    np.testing.assert_allclose(s, a.values()["alpha"][0], rtol=10 * tol)
    np.testing.assert_allclose(es, a.values()["alpha"][1], rtol=1e-5)


def test_curved_peak():
    r = fit(NU, *fake("curved", 5, 0.01), "curved", NU0)
    nup, e, sp = r.peak()
    for i in range(5):
        v = np.geomspace(1, 1e5, 400001)
        f = evaluate("curved", v, r.theta[i], NU0)
        assert nup[i] == pytest.approx(v[f.argmax()], rel=1e-4)
        assert sp[i] == pytest.approx(f.max(), rel=1e-8)
    assert (e > 0).all()


@pytest.mark.parametrize("key,space", [("powerlaw", "log"), ("powerlaw", "flux"), ("curved", "flux"),
                                       ("freefree", "flux"), ("ffa_ext", "flux"), ("ssa", "flux"),
                                       ("syn_th", "flux"), ("cutoff", "flux"), ("ffa_int", "flux")])
def test_errors_are_honest(key, space):
    """20 000 simulated sources: 68.3 % must fall inside 1 sigma, and chi-square must
    follow its theoretical distribution."""
    n = 20000
    # log space has a known second-order bias (~1.5 sigma^2), so it is tested at high S/N
    S, e = fake(key, n, 0.005 if space == "log" else 0.02, 11)
    r = fit(NU, S, e, key, NU0, space)
    assert (r.flag == 0).mean() > 0.999
    g = r.flag == 0
    pull = (r.theta[g] - TRUE[key]) / np.sqrt(np.einsum("nii->ni", r.cov[g]))
    assert np.abs(pull.mean(0)).max() < 0.06
    np.testing.assert_allclose(pull.std(0), 1, atol=0.04)
    np.testing.assert_allclose((np.abs(pull) < 1).mean(0), 0.6827, atol=0.015)
    assert r.chi2[g].mean() == pytest.approx(len(NU) - MODELS[key].needs, rel=0.02)
    assert stats.kstest(r.p_value[g], "uniform").statistic < 0.02


def test_flux_space_is_the_less_biased_choice_at_low_snr():
    """Why "flux" is the default: at S/N = 5 the log-log fit overestimates S0."""
    S, e = fake("powerlaw", 20000, 0.2, 4)
    log = fit(NU, S, e, nu0=NU0, space="log").values()["S0"][0]
    flux = fit(NU, S, e, nu0=NU0, space="flux").values()["S0"][0]
    assert abs(np.median(flux) / 50 - 1) < 0.01
    assert np.median(log) / 50 - 1 > 0.04


def test_bad_input_is_flagged_never_guessed():
    n = np.nan
    S = np.array([[1, 2, n, n], [n, n, n, n], [5, -1, 3, 0], [4, 3, 2, 1.0]])
    r = fit([100.0, 200, 300, 400], S, S * 0 + 0.1, space="log")    # zero and negative fluxes have no logarithm
    assert list(r.flag) == [0, 1, 0, 0]
    assert list(r.n_used) == [2, 0, 2, 4]
    assert np.isnan(r.theta[1]).all()
    assert fit([100.0, 100.0], [[1.0, 2.0]], [[.1, .1]]).flag[0] == 2
    r = fit([100.0, 200, 400], [[8, 4, -0.1]], [[.1, .1, .5]], space="flux")
    assert r.n_used[0] == 3 and r.flag[0] == 0      # flux space keeps the negative point


def test_error_treatments():
    S, e = fake("powerlaw", 200, 0.05, 9)
    a, s, i = (fit(NU, S, e / 2, errors=k) for k in ("absolute", "scaled", "inflate"))
    c = a.chi2_red[:, None, None]
    np.testing.assert_allclose(s.cov, a.cov * c)
    np.testing.assert_allclose(i.cov, a.cov * np.maximum(c, 1))
    p, cov = curve_fit(INDEPENDENT["powerlaw"], NU, S[0], [50, -.7], e[0] / 2)     # scipy default = scaled
    assert fit(NU, S[:1], e[:1] / 2, space="flux", errors="scaled").values()["alpha"][1][0] == pytest.approx(cov[1, 1] ** .5, rel=1e-3)


@pytest.mark.parametrize("space,tol", [("log", 1e-10), ("flux", 1e-6)])
def test_missing_values_equal_a_smaller_table(space, tol):
    S, e = fake("curved", 30)
    S2 = S.copy()
    S2[:, [2, 5]] = np.nan
    k = [i for i in range(10) if i not in (2, 5)]
    a, b = fit(NU, S2, e, "curved", space=space), fit(NU[k], S[:, k], e[:, k], "curved", space=space)
    np.testing.assert_allclose(a.theta, b.theta, rtol=tol)
    np.testing.assert_allclose(a.cov, b.cov, rtol=tol)


def test_per_source_frequencies():
    S, e = fake("powerlaw", 8)
    nus = np.tile(NU, (8, 1))
    np.testing.assert_array_equal(fit(nus, S, e).theta, fit(NU, S, e).theta)


def test_default_is_flux_and_frequency_errors_use_log():
    S, e = fake("powerlaw", 3)
    assert fit(NU, S, e).space == "flux" and fit(NU, S, e, nu_err=NU * 0.01).space == "log"
