"""Spectral models, written once and used for one source or for millions.

Convention everywhere:  S_nu  ∝  nu^(+alpha)   (steep synchrotron has alpha ≈ -0.7)

Every model is a function of frequency ``nu`` and a parameter vector ``theta``.
Amplitudes and turnover frequencies are fitted as natural logarithms, so they
can never become negative.  Each model returns the flux ``f``, its derivatives
``df/dtheta`` and the local slope ``dlnf/dlnnu``.  All of them are analytic, and
the test-suite checks each one against finite differences.

Shapes: ``nu`` is (n, m) - n sources, m measurements.  ``theta`` is (n, k).

References
----------
C15  Callingham et al. 2015, ApJ 809, 168  (arXiv:1507.04819), Eqs. 5, 7, 9
C17  Callingham et al. 2017, ApJ 836, 174  (arXiv:1701.02771), Eqs. 1, 2
CR16 Condon & Ransom 2016, Essential Radio Astronomy, ch. 4 (free-free emission)
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

TAU_INDEX = -2.1  # free-free optical depth: tau ∝ nu^-2.1
MAX_EXP = 700.0


def _exp(x):
    return np.exp(np.clip(x, -MAX_EXP, MAX_EXP))


def _t_over_expm1(t):
    """t / (e^t - 1), exact at t -> 0 (=1) and t -> inf (=0)."""
    t = np.asarray(t, float)
    safe = np.where(t == 0, 1.0, np.minimum(t, MAX_EXP))
    return np.where(t == 0, 1.0, safe / np.expm1(safe))


def _ln_escape(t):
    """ln[(1 - e^-t)/t], the escape factor of a mixed emitting/absorbing slab."""
    t = np.asarray(t, float)
    safe = np.where(t < 1e-12, 1.0, t)
    return np.where(t < 1e-12, -t / 2.0, np.log(-np.expm1(-safe)) - np.log(safe))


@dataclass(frozen=True)
class Model:
    key: str
    name: str
    short: str
    formula: str            # plain text, for tables and scripts
    latex: str              # matplotlib mathtext / LaTeX
    params: tuple           # output names, after un-logging
    logged: tuple           # which entries of theta are natural logs
    needs: int              # number of free parameters
    use: str                # one line: when to use it
    reference: str
    evaluate: Callable      # (nu, theta, nu0) -> f, df
    slope: Callable         # (nu, theta, nu0) -> dlnf/dlnnu
    has_alpha: bool = True


# ---------------------------------------------------------------- power law
def _pl(nu, th, nu0):
    L = np.log(nu / nu0)
    f = _exp(th[:, :1] + th[:, 1:2] * L)
    return f, np.stack([f, f * L], axis=-1)


def _pl_s(nu, th, nu0):
    return np.broadcast_to(th[:, 1:2], np.broadcast_shapes(nu.shape, (len(th), 1))).copy()


# ---------------------------------------------------------------- curved
def _cpl(nu, th, nu0):
    L = np.log(nu / nu0)
    f = _exp(th[:, :1] + th[:, 1:2] * L + th[:, 2:3] * L * L)
    return f, np.stack([f, f * L, f * L * L], axis=-1)


def _cpl_s(nu, th, nu0):
    return th[:, 1:2] + 2 * th[:, 2:3] * np.log(nu / nu0)


# ---------------------------------------------------------------- free-free emission
# S = A (nu/nut)^2 (1 - e^-tau) = A (nu/nut)^-0.1 (1 - e^-tau)/tau
def _ff(nu, th, nu0):
    lt = np.log(nu) - th[:, 1:2]
    tau = _exp(TAU_INDEX * lt)
    f = _exp(th[:, :1] - 0.1 * lt + _ln_escape(tau))
    return f, np.stack([f, -f * (2.0 + TAU_INDEX * _t_over_expm1(tau))], axis=-1)


def _ff_s(nu, th, nu0):
    tau = _exp(TAU_INDEX * (np.log(nu) - th[:, 1:2]))
    return 2.0 + TAU_INDEX * _t_over_expm1(tau)


# ---------------------------------------------------------------- external free-free screen
def _effa(nu, th, nu0):
    L = np.log(nu / nu0)
    tau = _exp(TAU_INDEX * (np.log(nu) - th[:, 2:3]))
    f = _exp(th[:, :1] + th[:, 1:2] * L - tau)
    return f, np.stack([f, f * L, f * TAU_INDEX * tau], axis=-1)


def _effa_s(nu, th, nu0):
    tau = _exp(TAU_INDEX * (np.log(nu) - th[:, 2:3]))
    return th[:, 1:2] - TAU_INDEX * tau


# ---------------------------------------------------------------- internal free-free absorption
def _iffa(nu, th, nu0):
    L = np.log(nu / nu0)
    tau = _exp(TAU_INDEX * (np.log(nu) - th[:, 2:3]))
    f = _exp(th[:, :1] + th[:, 1:2] * L + _ln_escape(tau))
    return f, np.stack([f, f * L, -f * TAU_INDEX * (_t_over_expm1(tau) - 1.0)], axis=-1)


def _iffa_s(nu, th, nu0):
    tau = _exp(TAU_INDEX * (np.log(nu) - th[:, 2:3]))
    return th[:, 1:2] + TAU_INDEX * (_t_over_expm1(tau) - 1.0)


# ---------------------------------------------------------------- synchrotron self-absorption
# tau = (nu/nut)^(alpha - 2.5);  C15 Eq. 9 with alpha = -(beta - 1)/2
def _ssa(nu, th, nu0):
    L = np.log(nu / nu0)
    a = th[:, 1:2]
    lt = np.log(nu) - th[:, 2:3]
    tau = _exp((a - 2.5) * lt)
    g = _t_over_expm1(tau) - 1.0            # dln(escape)/dln(tau)
    f = _exp(th[:, :1] + a * L + _ln_escape(tau))
    return f, np.stack([f, f * (L + g * lt), f * g * (2.5 - a)], axis=-1)


def _ssa_s(nu, th, nu0):
    a = th[:, 1:2]
    tau = _exp((a - 2.5) * (np.log(nu) - th[:, 2:3]))
    return a + (a - 2.5) * (_t_over_expm1(tau) - 1.0)


# ---------------------------------------------------------------- synchrotron + thermal
# the thermal part is fitted linearly: it may scatter below zero, so its error is honest
def _st(nu, th, nu0):
    L = np.log(nu / nu0)
    s = _exp(th[:, :1] + th[:, 1:2] * L)
    t = _exp(-0.1 * L)
    return s + th[:, 2:3] * t, np.stack([s, s * L, np.broadcast_to(t, s.shape)], axis=-1)


def _st_s(nu, th, nu0):
    L = np.log(nu / nu0)
    s = _exp(th[:, :1] + th[:, 1:2] * L)
    t = th[:, 2:3] * _exp(-0.1 * L)
    return (th[:, 1:2] * s - 0.1 * t) / (s + t)


# ---------------------------------------------------------------- exponential cut-off
def _cut(nu, th, nu0):
    L = np.log(nu / nu0)
    r = _exp(np.log(nu) - th[:, 2:3])
    f = _exp(th[:, :1] + th[:, 1:2] * L - r)
    return f, np.stack([f, f * L, f * r], axis=-1)


def _cut_s(nu, th, nu0):
    return th[:, 1:2] - _exp(np.log(nu) - th[:, 2:3])


MODELS = {m.key: m for m in [
    Model("powerlaw", "Power law", "PL",
          "S = S0 (nu/nu0)^alpha",
          r"S_\nu = S_0\,(\nu/\nu_0)^{\alpha}",
          ("S0", "alpha"), (True, False), 2,
          "The standard spectral index. Works from 2 frequencies.",
          "Callingham et al. 2017, Eq. 1", _pl, _pl_s),
    Model("curved", "Curved power law", "CPL",
          "S = S0 (nu/nu0)^alpha exp[q ln^2(nu/nu0)]",
          r"S_\nu = S_0\,(\nu/\nu_0)^{\alpha}\,e^{q\,\ln^2(\nu/\nu_0)}",
          ("S0", "alpha", "q"), (True, False, False), 3,
          "Smooth curvature or a broad peak. |q| > 0.2 is significant curvature.",
          "Callingham et al. 2017, Eq. 2", _cpl, _cpl_s),
    Model("freefree", "Free-free emission", "FF",
          "S = A (nu/nut)^2 (1 - e^-tau), tau = (nu/nut)^-2.1",
          r"S_\nu = A\,(\nu/\nu_t)^{2}\,(1-e^{-\tau}),\ \tau=(\nu/\nu_t)^{-2.1}",
          ("A", "nu_t"), (True, True), 2,
          "Thermal sources: planetary nebulae and H II regions.",
          "Condon & Ransom 2016, ch. 4", _ff, _ff_s, False),
    Model("ffa_ext", "Power law behind a free-free screen", "FFA ext",
          "S = S0 (nu/nu0)^alpha e^-tau, tau = (nu/nut)^-2.1",
          r"S_\nu = S_0\,(\nu/\nu_0)^{\alpha}\,e^{-\tau},\ \tau=(\nu/\nu_t)^{-2.1}",
          ("S0", "alpha", "nu_t"), (True, False, True), 3,
          "Synchrotron absorbed by ionised gas in front of the source.",
          "Callingham et al. 2015, Eq. 5", _effa, _effa_s),
    Model("ffa_int", "Power law with internal free-free absorption", "FFA int",
          "S = S0 (nu/nu0)^alpha (1 - e^-tau)/tau, tau = (nu/nut)^-2.1",
          r"S_\nu = S_0\,(\nu/\nu_0)^{\alpha}\,(1-e^{-\tau})/\tau,\ \tau=(\nu/\nu_t)^{-2.1}",
          ("S0", "alpha", "nu_t"), (True, False, True), 3,
          "Ionised gas mixed with the synchrotron plasma.",
          "Callingham et al. 2015, Eq. 7", _iffa, _iffa_s),
    Model("ssa", "Synchrotron self-absorption", "SSA",
          "S = S0 (nu/nu0)^alpha (1 - e^-tau)/tau, tau = (nu/nut)^(alpha-2.5)",
          r"S_\nu = S_0\,(\nu/\nu_0)^{\alpha}\,(1-e^{-\tau})/\tau,\ \tau=(\nu/\nu_t)^{\alpha-2.5}",
          ("S0", "alpha", "nu_t"), (True, False, True), 3,
          "Compact peaked-spectrum sources. Rises as ν²·⁵ below the turnover.",
          "Callingham et al. 2015, Eq. 9", _ssa, _ssa_s),
    Model("syn_th", "Synchrotron + thermal", "SYN+TH",
          "S = Ssyn (nu/nu0)^alpha + Sth (nu/nu0)^-0.1",
          r"S_\nu = S_{syn}(\nu/\nu_0)^{\alpha} + S_{th}(\nu/\nu_0)^{-0.1}",
          ("S_syn", "alpha", "S_th"), (True, False, False), 3,
          "Star-forming galaxies. Gives the thermal fraction.",
          "Condon 1992, ARA&A 30, 575", _st, _st_s),
    Model("cutoff", "Power law with exponential cut-off", "PL cut",
          "S = S0 (nu/nu0)^alpha exp(-nu/nub)",
          r"S_\nu = S_0\,(\nu/\nu_0)^{\alpha}\,e^{-\nu/\nu_b}",
          ("S0", "alpha", "nu_b"), (True, False, True), 3,
          "Aged synchrotron that steepens at high frequency.",
          "Exponential break, as in Callingham et al. 2015", _cut, _cut_s),
]}


def evaluate(key, nu, theta, nu0):
    """Flux of model ``key``. ``nu`` (m,) or (n, m); ``theta`` (k,) or (n, k)."""
    th = np.atleast_2d(np.asarray(theta, float))
    x = np.atleast_2d(np.asarray(nu, float))
    f, _ = MODELS[key].evaluate(x, th, float(nu0))
    return f[0] if np.ndim(theta) == 1 else f
