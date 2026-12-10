"""Drop-in for ``tqdm.contrib.logging``: route log records through ftst bars."""
from tqdm.contrib import logging as _logging

from ..std import tqdm as _std_tqdm

__all__ = ["logging_redirect_tqdm", "tqdm_logging_redirect"]


def logging_redirect_tqdm(loggers=None, tqdm_class=_std_tqdm):
    """Context manager redirecting console logging to ``tqdm.write()``."""
    return _logging.logging_redirect_tqdm(loggers=loggers, tqdm_class=tqdm_class)


def tqdm_logging_redirect(*args, **kwargs):
    """Convenience shortcut for ``with tqdm(...) as bar, logging_redirect_tqdm():``."""
    kwargs.setdefault("tqdm_class", _std_tqdm)
    return _logging.tqdm_logging_redirect(*args, **kwargs)
