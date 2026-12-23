"""Spectral Index Studio: spectral index fitting for one source or for millions.

Author: Omar K. Khattab, ORCID https://orcid.org/0009-0003-9157-7904
"""
__version__ = "1.0.1"
AUTHOR = "Omar K. Khattab"
ORCID = "0009-0003-9157-7904"
ORCID_URL = "https://orcid.org/" + ORCID
REPO_URL = "https://github.com/AstroKhattab/spectral-index-studio"
CITATION = f"{AUTHOR} (ORCID {ORCID_URL}), Spectral Index Studio, version {__version__}, {REPO_URL}"

from .catalogue import Catalogue, FitConfig, demo  # noqa: E402
from .fitting import fit, two_point  # noqa: E402
from .models import MODELS, evaluate  # noqa: E402

__all__ = ["Catalogue", "FitConfig", "demo", "fit", "two_point", "MODELS", "evaluate", "CITATION", "ORCID"]
