<p align="center"><img src="docs/images/hero.png" alt="Spectral Index Studio: a wall of fitted radio spectra, and one source with its fit, style and download panels"></p>

<h1 align="center">Spectral Index Studio</h1>

<p align="center"><b>Fit the spectral index of one radio source, or of millions.</b><br>
Eight spectral models. Honest errors. Missing readings handled. Every figure drawn in Python, with the script to prove it.</p>

<p align="center">
<a href="https://github.com/AstroKhattab/spectral-index-studio/actions/workflows/tests.yml"><img src="https://github.com/AstroKhattab/spectral-index-studio/actions/workflows/tests.yml/badge.svg" alt="tests"></a>
<img src="https://img.shields.io/badge/python-3.10%2B-1f6fd1" alt="Python 3.10 or newer">
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT%20%2B%20citation-1f6fd1" alt="MIT licence with citation requirement"></a>
<a href="https://orcid.org/0009-0003-9157-7904"><img src="https://img.shields.io/badge/ORCID-0009--0003--9157--7904-a6ce39?logo=orcid&logoColor=white" alt="ORCID 0009-0003-9157-7904"></a>
</p>

<p align="center"><a href="#start">Start</a> · <a href="#what-it-does">What it does</a> · <a href="#can-you-trust-the-numbers">Can you trust the numbers?</a> · <a href="#without-the-app">Python and command line</a> · <a href="#cite">Cite</a></p>

---

## Start

It runs on your own computer. Your data is not uploaded anywhere.

**On a Mac:** [**download the app**](https://ozmosoft.com/downloads/spectral-index-studio/SpectralIndexStudio-1.0.1-arm64.dmg) (155 MB, Apple silicon, macOS 13 or newer).
Drag it to Applications and open it. Python is inside, so there is nothing else to install.

**On Windows, Linux or any other computer**, it opens in your browser. Pick one of the ways below.

**With [uv](https://docs.astral.sh/uv/)**, one line:

```bash
uvx --from git+https://github.com/AstroKhattab/spectral-index-studio spectral-index-studio
```

**With pip**, Python 3.10 or newer:

```bash
pip install git+https://github.com/AstroKhattab/spectral-index-studio
spectral-index-studio
```

**Without a terminal:** press the green **Code** button, then **Download ZIP**, and unpack it.
Double-click `Start on Windows.bat` or `Start on Mac or Linux.command`. You need [Python](https://www.python.org/downloads/) installed.
A Mac may block the file the first time. Allow it in System Settings, Privacy & Security, **Open Anyway**.

No data at hand? Press **Example** or **Open the simulation**.

## What it does

### One source

<img src="docs/images/single.png" alt="Single source page: readings on the left, the fitted spectrum in the middle, style and download on the right">

- Type the readings, paste them from Excel or a paper, or open a file.
- All eight models are fitted at once and compared by BIC.
- Click a point to leave it out. The fit updates at once.
- Change the header, title, subtitle, axis titles, footer, fonts, colours, limits, markers and size.
- Download PNG, PDF, SVG, EPS, TIFF or JPG, a LaTeX table, and **the Python script that draws the same figure**.

### A whole catalogue

<img src="docs/images/match.png" alt="Match columns page: each flux column with its error, frequency and unit, and a count of who has which reading">

- Open CSV, TSV, text, Excel, OpenDocument, FITS, VOTable, ECSV or Parquet. Or give a link or a VizieR table name.
- Flux columns, errors, frequencies and units are found for you. You check them.
- One row per source works. So does one row per reading.
- **Not every source needs every reading.** Each one is fitted on what it has, and you see what is missing.

<img src="docs/images/explore.png" alt="Explore page: histogram on top, a wall of fitted spectra, and the chosen source on the right">

- Every fit is previewed. Search, sort and filter by class, number of readings or value.
- Results are **new columns** in your own table: `alpha`, `e_alpha`, `chi2_red`, `n_freq`, `spectral_class`, `fit_status` and more. Your columns stay untouched.
- Export to CSV, TSV, Excel, FITS, VOTable, ECSV or Parquet, or every fit as a PDF.

### The population

<img src="docs/images/statistics.png" alt="Statistics page: spectral index histogram with bins, Gaussian and median">

| | |
|---|---|
| **Histogram** | Number of bins, bin width or an automatic rule. Gaussian, smooth curve, median, split by group. Click a bar to see its sources. |
| **Scatter** | Any column against any other, with density for large catalogues. |
| **Colour-colour** | Low-frequency index against high-frequency index. |
| **Sky map** | Equatorial or Galactic. |
| **Classes and readings** | Ultra-steep, steep, flat, inverted. Who has which frequency. |

<table><tr>
<td><img src="docs/images/dashboard.png" alt="Dashboard with histogram, classes, coverage and sky map"></td>
<td><img src="docs/images/colour.png" alt="Radio colour-colour plot with side histograms"></td>
</tr></table>

<sub>All pictures above show simulated sources.</sub>

## The models

The sign convention is $S_\nu \propto \nu^{+\alpha}$. Steep synchrotron emission has $\alpha \approx -0.7$.

| Model | Flux density | Use it for |
|---|---|---|
| Power law | $S_0(\nu/\nu_0)^{\alpha}$ | The standard index, from 2 frequencies |
| Curved power law | $S_0(\nu/\nu_0)^{\alpha}e^{q\ln^2(\nu/\nu_0)}$ | Smooth curvature, broad peaks |
| Free-free emission | $A(\nu/\nu_t)^{2}(1-e^{-\tau})$ | Planetary nebulae, H II regions |
| Free-free screen | $S_0(\nu/\nu_0)^{\alpha}e^{-\tau}$ | Ionised gas in front of the source |
| Internal free-free | $S_0(\nu/\nu_0)^{\alpha}(1-e^{-\tau})/\tau$ | Ionised gas mixed with the plasma |
| Synchrotron self-absorption | the same, $\tau=(\nu/\nu_t)^{\alpha-2.5}$ | Compact peaked sources |
| Synchrotron + thermal | $S_{syn}(\nu/\nu_0)^{\alpha}+S_{th}(\nu/\nu_0)^{-0.1}$ | Star-forming galaxies |
| Exponential cut-off | $S_0(\nu/\nu_0)^{\alpha}e^{-\nu/\nu_b}$ | Aged synchrotron |

References, error formulas and limits are in [docs/FORMULAS.md](docs/FORMULAS.md).

## Can you trust the numbers?

Check for yourself. GLEAM publishes a spectral index for its sources. We fitted 5,142 of them again from the published fluxes.

<img src="docs/images/validation_gleam.png" alt="Our spectral index against the published GLEAM index, and the histogram of the differences">

| Compared with the published values | |
|---|---|
| Median difference in α | −0.000002 |
| 99% of sources agree within | 0.0014 |
| Ratio of the errors | 1.0000 |
| Ratio of the reduced χ² | 1.0000 |

- Every model is checked against its published equation and against SciPy.
- With 20,000 simulated sources per model, the 1σ error holds the truth 68% of the time.
- The downloaded script is run in the tests. It must draw the same pixels as the app.
- Run `python tools/validate_gleam.py` to repeat the comparison.

## Speed

Measured on an 18-core Mac, with 9 frequencies and many missing readings.

| | 1 million sources | 5 million sources |
|---|---|---|
| Open the CSV | 0.1 s | 0.6 s |
| Fit a power law to all | 4 s | 30 s |
| Sort and show a page | 0.1 s | 0.9 s |
| Draw the histogram | 0.2 s | 0.7 s |
| Memory at the peak | 3.6 GB | 8.4 GB |

Excel itself stops at 1,048,576 rows. Use FITS, Parquet or CSV above that.

## Without the app

**Command line**

```bash
spectral-index-studio fit catalogue.fits -o with_alpha.fits --model auto --cal 3
```

**Python**

```python
from spectral_index_studio import Catalogue, fit

c = Catalogue.open("catalogue.csv").map()     # finds the columns
c.fit(model="auto")                           # best model for each source
c.export("with_alpha.fits")

r = fit([150, 1400, 3000], [[120, 21, 11]], [[12, 0.7, 0.6]], nu0=1400)   # MHz, flux, error
alpha, error = r.values()["alpha"]
```

## Cite

**The licence requires a citation.** If a paper, thesis, talk, figure or product uses this software, cite the author by name and ORCID iD:

> Omar K. Khattab (ORCID [0009-0003-9157-7904](https://orcid.org/0009-0003-9157-7904)), *Spectral Index Studio*, version 1.0.1, https://github.com/AstroKhattab/spectral-index-studio

```bibtex
@software{khattab_spectral_index_studio,
  author  = {Khattab, Omar K.},
  title   = {Spectral Index Studio},
  version = {1.0.1},
  year    = {2026},
  url     = {https://github.com/AstroKhattab/spectral-index-studio},
  note    = {ORCID: https://orcid.org/0009-0003-9157-7904}
}
```

Please also cite the paper behind the model you used. They are listed in [docs/FORMULAS.md](docs/FORMULAS.md#references).

## Licence

[MIT with a citation requirement](LICENSE). Free to use, change and share, also commercially, as long as you cite as above.
The packages it is built on are listed in [CREDITS.md](CREDITS.md).

## Help and changes

Found a problem? [Open an issue](https://github.com/AstroKhattab/spectral-index-studio/issues) with a few rows that show it.
To work on the code: `pip install -e ".[dev]"`, then `pytest`. To build the Mac app: `mac/build.sh`.

<p align="center"><br>Powered by<br>
<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/ozmosoft-white.png"><img src="docs/images/ozmosoft.png" width="150" alt="Ozmosoft"></picture></p>
