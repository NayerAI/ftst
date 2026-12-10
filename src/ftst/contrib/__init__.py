"""Drop-ins for ``tqdm.contrib``: helpers default to ftst bars."""
from tqdm import contrib as _contrib

from ..auto import tqdm as _auto_tqdm

__all__ = ["tenumerate", "tzip", "tmap", "DummyTqdmFile"]

DummyTqdmFile = _contrib.DummyTqdmFile


def tenumerate(iterable, start=0, total=None, tqdm_class=_auto_tqdm, **tqdm_kwargs):
    """Equivalent of ``ftst.tqdm(enumerate(...))``; see ``tqdm.contrib.tenumerate``."""
    return _contrib.tenumerate(iterable, start=start, total=total, tqdm_class=tqdm_class, **tqdm_kwargs)


def tzip(iter1, *iter2plus, **tqdm_kwargs):
    """Equivalent of ``zip`` with a progress bar on the first iterable."""
    tqdm_kwargs.setdefault("tqdm_class", _auto_tqdm)
    return _contrib.tzip(iter1, *iter2plus, **tqdm_kwargs)


def tmap(function, *sequences, **tqdm_kwargs):
    """Equivalent of ``map`` with a progress bar."""
    tqdm_kwargs.setdefault("tqdm_class", _auto_tqdm)
    return _contrib.tmap(function, *sequences, **tqdm_kwargs)
