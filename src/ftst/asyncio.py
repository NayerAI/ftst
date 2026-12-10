"""Drop-in for ``tqdm.asyncio``: async iteration, ``as_completed`` and ``gather``."""
from tqdm import asyncio as _asyncio

from ._mixin import make_ftst_class
from .std import tqdm as _std_tqdm  # noqa: F401 - ensure std is importable

__all__ = ["tqdm_asyncio", "tarange", "tqdm", "trange"]

tqdm_asyncio = make_ftst_class(_asyncio.tqdm_asyncio, "tqdm_asyncio")
tqdm = tqdm_asyncio


def tarange(*args, **kwargs):
    """A variant of ``tqdm.asyncio.tqdm`` with ``range`` built in."""
    return tqdm_asyncio(range(*args), **kwargs)


trange = tarange
