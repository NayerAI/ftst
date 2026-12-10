"""Drop-in for ``tqdm.gui`` (matplotlib bars, experimental in tqdm too)."""
import warnings

from tqdm import TqdmExperimentalWarning

with warnings.catch_warnings():
    warnings.simplefilter("ignore", category=TqdmExperimentalWarning)
    from tqdm import gui as _gui

from ._mixin import make_ftst_class

__all__ = ["tqdm_gui", "tgrange", "tqdm", "trange"]

tqdm_gui = make_ftst_class(_gui.tqdm_gui, "tqdm_gui")
tqdm = tqdm_gui


def tgrange(*args, **kwargs):
    """Shortcut for ``tqdm.gui.tqdm(range(*args), **kwargs)``."""
    return tqdm_gui(range(*args), **kwargs)


trange = tgrange
