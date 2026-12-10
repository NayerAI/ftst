"""Drop-in for ``tqdm.contrib.concurrent``: ``thread_map`` and ``process_map``."""
from tqdm.contrib import concurrent as _concurrent

from ..auto import tqdm as _auto_tqdm

__all__ = ["thread_map", "process_map"]


def thread_map(fn, *iterables, **tqdm_kwargs):
    """``ThreadPoolExecutor.map`` with an ftst bar; see ``tqdm.contrib.concurrent``."""
    tqdm_kwargs.setdefault("tqdm_class", _auto_tqdm)
    return _concurrent.thread_map(fn, *iterables, **tqdm_kwargs)


def process_map(fn, *iterables, **tqdm_kwargs):
    """``ProcessPoolExecutor.map`` with an ftst bar; see ``tqdm.contrib.concurrent``."""
    tqdm_kwargs.setdefault("tqdm_class", _auto_tqdm)
    return _concurrent.process_map(fn, *iterables, **tqdm_kwargs)
