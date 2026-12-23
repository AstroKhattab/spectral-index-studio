# Credits

Spectral Index Studio is written by Omar K. Khattab
([ORCID 0009-0003-9157-7904](https://orcid.org/0009-0003-9157-7904)). Powered by Ozmosoft.

No third-party source code is copied into this repository. It stands on these packages,
installed separately, with thanks to their authors. The Mac app carries them, and Python itself
(PSF licence), inside; every licence text is in its `site-packages` folder:

| Package | Licence | Used for |
|---|---|---|
| NumPy, SciPy | BSD-3-Clause | arrays, statistics, optimisation |
| Matplotlib | Matplotlib licence (PSF-based, BSD compatible) | every figure |
| Astropy | BSD-3-Clause | FITS, VOTable, ECSV |
| Polars, fastexcel | MIT | large tables, Excel reading |
| XlsxWriter | BSD-2-Clause | Excel writing |
| Starlette, Uvicorn | BSD-3-Clause | the local web app |

## Papers behind the formulas

- Callingham et al. 2015, ApJ 809, 168: absorption models
- Callingham et al. 2017, ApJ 836, 174: power law and curved power law
- Condon 1992, ARA&A 30, 575: synchrotron plus thermal emission
- Condon & Ransom 2016, *Essential Radio Astronomy*: free-free emission
- York et al. 2004, Am. J. Phys. 72, 367: straight lines with errors on both axes
- Hurley-Walker et al. 2017, MNRAS 464, 1146: the GLEAM catalogue, used as a test

The survey names in the example and in the simulation only label simulated numbers.
