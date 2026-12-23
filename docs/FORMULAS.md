# Formulas, errors and tests

Everything the app calculates is on this page. The code is in
[`models.py`](../src/spectral_index_studio/models.py) and
[`fitting.py`](../src/spectral_index_studio/fitting.py).

**Sign convention.** $S_\nu \propto \nu^{+\alpha}$ everywhere. Steep synchrotron emission has $\alpha \approx -0.7$.
Papers that write $S_\nu \propto \nu^{-\alpha}$ have the opposite sign.

## 1. The eight models

$\nu_0$ is the reference frequency you choose. $\nu_t$ is the frequency where the optical depth is 1.
For free-free opacity, $\tau = (\nu/\nu_t)^{-2.1}$.

| Model | Flux density $S_\nu$ | Free | Below the turnover | Above it | Source |
|---|---|---|---|---|---|
| Power law | $S_0\,(\nu/\nu_0)^{\alpha}$ | 2 | $\alpha$ | $\alpha$ | C17, Eq. 1 |
| Curved power law | $S_0\,(\nu/\nu_0)^{\alpha}\,e^{q\ln^2(\nu/\nu_0)}$ | 3 | | | C17, Eq. 2 |
| Free-free emission | $A\,(\nu/\nu_t)^{2}\,(1-e^{-\tau})$ | 2 | $+2$ | $-0.1$ | CR16, ch. 4 |
| Behind a free-free screen | $S_0\,(\nu/\nu_0)^{\alpha}\,e^{-\tau}$ | 3 | exponential | $\alpha$ | C15, Eq. 5 |
| Internal free-free absorption | $S_0\,(\nu/\nu_0)^{\alpha}\,(1-e^{-\tau})/\tau$ | 3 | $\alpha+2.1$ | $\alpha$ | C15, Eq. 7 |
| Synchrotron self-absorption | $S_0\,(\nu/\nu_0)^{\alpha}\,(1-e^{-\tau})/\tau,\ \ \tau=(\nu/\nu_t)^{\alpha-2.5}$ | 3 | $+2.5$ | $\alpha$ | C15, Eq. 9 |
| Synchrotron + thermal | $S_{syn}(\nu/\nu_0)^{\alpha} + S_{th}(\nu/\nu_0)^{-0.1}$ | 3 | | | C92 |
| Exponential cut-off | $S_0\,(\nu/\nu_0)^{\alpha}\,e^{-\nu/\nu_b}$ | 3 | $\alpha$ | exponential | C15, exponential break |

For the curved power law, the peak is at $\nu_p = \nu_0\,e^{-\alpha/2q}$ when $q<0$, and the slope at $\nu$ is $\alpha + 2q\ln(\nu/\nu_0)$.
$\alpha$ is therefore the slope *at the reference frequency*.

Amplitudes and turnover frequencies are fitted as logarithms, so they cannot become negative.
The thermal part of *synchrotron + thermal* is fitted linearly. It may scatter below zero, which keeps its error honest.

## 2. What is minimised

**In flux (the default)**

```math
\chi^2 = \sum_i \frac{(S_i - f(\nu_i))^2}{\sigma_i^2}
```

**In log space**

```math
\chi^2 = \sum_i \frac{(\ln S_i - \ln f(\nu_i))^2}{(\sigma_i/S_i)^2}
```

The log version turns a power law into a straight line with an exact solution. It is what many catalogues use, GLEAM included.
At low signal-to-noise, flux errors are not symmetric in the logarithm, so the log version is biased. That is why flux is the default.
The two agree when the signal-to-noise is high.

**How the minimum is found.** Power law and curved power law in log space: exact weighted least squares, solved in centred and scaled coordinates.
Everything else: Levenberg-Marquardt with analytic derivatives. The turnover models start from a grid search over the whole turnover range,
so a bad starting value cannot trap them. A source counts as converged when a full step would lower $\chi^2$ by less than $10^{-14}$.

**Two readings.** The power law passes through both points:

```math
\alpha = \frac{\ln(S_1/S_2)}{\ln(\nu_1/\nu_2)}, \qquad
\sigma_\alpha = \frac{\sqrt{(\sigma_1/S_1)^2 + (\sigma_2/S_2)^2}}{|\ln(\nu_1/\nu_2)|}
```

The error is the propagated flux error. It is never zero.

**Frequency errors.** A power law with errors on both axes uses York et al. (2004). It always works in log space.

## 3. Errors

Parameter errors are $1\sigma$, from the covariance matrix $(J^T W J)^{-1}$. Three choices:

| Choice | Meaning |
|---|---|
| As given (default) | Your flux errors are taken at face value |
| Scaled | The covariance is multiplied by $\chi^2/\mathrm{dof}$ |
| Inflate only | The same, but only when $\chi^2/\mathrm{dof} > 1$ |

A calibration error in percent can be added in quadrature: $\sigma^2 = \sigma_{fit}^2 + (c\,S)^2$.
The shaded band is the $1\sigma$ error of the curve, from the full covariance matrix.

## 4. Readings that are missing

- A source is fitted on the readings it has. An empty cell is never replaced by a number.
- The column `n_freq` says how many readings were used. `nu_min_MHz` and `nu_max_MHz` say which range.
- A source with fewer different frequencies than the model has parameters gets no value, and `fit_status` says why.
- Upper limits (`<0.5`) are drawn as arrows and are not fitted.
- A flux without an error gets the percentage you choose. The app counts how often that happened.

## 5. Which model is best

```math
\mathrm{BIC} = \chi^2 + k \ln n
```

with $k$ free parameters and $n$ readings. The lowest BIC wins. In a catalogue, "Best model for each source" starts from the power law
and leaves it only when another model lowers the BIC by at least the amount you set (2 by default; 6 is strong evidence).
A better BIC is not proof of a physical mechanism. With few readings, several models often fit equally well.

## 6. How it is tested

Run `pytest`. The same tests run on Linux, macOS and Windows for every change.

| Test | Result required |
|---|---|
| Each model against its published equation, coded a second time | agree to $10^{-9}$ |
| Analytic derivatives and slopes against finite differences | agree |
| Physical limits: $+2$, $-0.1$, $+2.5$, $\alpha + 2.1$ | reached |
| Every model against SciPy `least_squares`, in both spaces | same minimum and errors |
| Power law against `curve_fit` and `polyfit` | same |
| York regression against the 2004 reference data and SciPy ODR | same |
| 20,000 simulated sources per model | the $1\sigma$ error contains the truth 68% of the time |
| A table with missing values against each source fitted alone | same |
| The downloaded script (separate SciPy code) against the app | same numbers, and the same pixels |

### Against a published catalogue

GLEAM (Hurley-Walker et al. 2017) publishes $\alpha$ for its sources, fitted over 20 sub-bands from 76 to 227 MHz.
[`tools/validate_gleam.py`](../tools/validate_gleam.py) downloads the fluxes from VizieR, fits them again and compares.

![Our index against the published one](images/validation_gleam.png)

| 5,142 GLEAM sources | |
|---|---|
| Median difference in $\alpha$ | −0.000002 |
| 99% of sources agree within | 0.0014 |
| Our error / published error | 1.0000 |
| Our reduced $\chi^2$ / published | 1.0000 |
| Our $S_{200}$ / published $S_{200}$ | 1.00000 |

This comparison uses the log-space fit, because GLEAM did. The small scatter is the rounding of the published fluxes.

## References

- **C15** Callingham et al. 2015, ApJ 809, 168, [arXiv:1507.04819](https://arxiv.org/abs/1507.04819)
- **C17** Callingham et al. 2017, ApJ 836, 174, [arXiv:1701.02771](https://arxiv.org/abs/1701.02771)
- **C92** Condon 1992, ARA&A 30, 575
- **CR16** Condon & Ransom 2016, *Essential Radio Astronomy*, [chapter 4](https://www.cv.nrao.edu/~sransom/web/Ch4.html)
- York et al. 2004, Am. J. Phys. 72, 367
- Hurley-Walker et al. 2017, MNRAS 464, 1146
