"""ftst: a drop-in replacement for tqdm with a live, self-hosted dashboard.

Replace ``from tqdm import tqdm`` with ``from ftst import tqdm``. Bars render in
the terminal exactly like tqdm. If ``FTST_HOST`` is set, they are also streamed
to an ``ftst serve`` instance (see ``FTST_USER``, ``FTST_PASSWORD``, ``FTST_API``).
"""
from tqdm import (  # noqa: F401 - re-exported for drop-in compatibility
    TqdmDeprecationWarning, TqdmExperimentalWarning, TqdmKeyError,
    TqdmMonitorWarning, TqdmSynchronisationWarning, TqdmTypeError, TqdmWarning)
from tqdm import TMonitor, tqdm_pandas  # noqa: F401

from ._version import __version__
from .std import tqdm, trange

__all__ = ["tqdm", "trange", "tqdm_notebook", "tnrange", "tqdm_gui", "tgrange",
           "tqdm_pandas", "TMonitor", "TqdmTypeError", "TqdmKeyError", "TqdmWarning",
           "TqdmDeprecationWarning", "TqdmExperimentalWarning", "TqdmMonitorWarning",
           "TqdmSynchronisationWarning", "__version__"]


def tqdm_notebook(*args, **kwargs):  # pragma: no cover - needs Jupyter
    """See ``ftst.notebook.tqdm``."""
    from .notebook import tqdm as _tqdm_notebook

    return _tqdm_notebook(*args, **kwargs)


def tnrange(*args, **kwargs):  # pragma: no cover - needs Jupyter
    """Shortcut for ``ftst.notebook.tqdm(range(*args), **kwargs)``."""
    from .notebook import tnrange as _tnrange

    return _tnrange(*args, **kwargs)


def tqdm_gui(*args, **kwargs):  # pragma: no cover - needs matplotlib
    """See ``ftst.gui.tqdm``."""
    from .gui import tqdm as _tqdm_gui

    return _tqdm_gui(*args, **kwargs)


def tgrange(*args, **kwargs):  # pragma: no cover - needs matplotlib
    """Shortcut for ``ftst.gui.tqdm(range(*args), **kwargs)``."""
    from .gui import tgrange as _tgrange

    return _tgrange(*args, **kwargs)
