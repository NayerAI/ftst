"""Drop-in for ``tqdm.std`` / ``tqdm``: terminal bars that also report to ftst."""
from tqdm import std as _std
from tqdm import (  # noqa: F401 - re-exported for drop-in compatibility
    TqdmDeprecationWarning, TqdmExperimentalWarning, TqdmKeyError,
    TqdmMonitorWarning, TqdmSynchronisationWarning, TqdmTypeError, TqdmWarning)

from ._mixin import make_ftst_class

__all__ = ["tqdm", "trange", "TqdmTypeError", "TqdmKeyError", "TqdmWarning",
           "TqdmExperimentalWarning", "TqdmDeprecationWarning", "TqdmMonitorWarning",
           "TqdmSynchronisationWarning"]

tqdm = make_ftst_class(_std.tqdm, "tqdm")


def trange(*args, **kwargs):
    """Shortcut for ``tqdm(range(*args), **kwargs)``."""
    return tqdm(range(*args), **kwargs)
