"""Drop-in for ``tqdm.autonotebook``: notebook widgets in Jupyter, terminal bars elsewhere."""
import warnings

from tqdm import TqdmExperimentalWarning

with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=TqdmExperimentalWarning)
    from tqdm.autonotebook import tqdm as _base

from ._mixin import make_ftst_class

__all__ = ["tqdm", "trange"]

tqdm = make_ftst_class(_base, "tqdm")


def trange(*args, **kwargs):
    """Shortcut for ``tqdm(range(*args), **kwargs)``."""
    return tqdm(range(*args), **kwargs)
