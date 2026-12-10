"""Drop-in for ``tqdm.notebook``: Jupyter widget bars that also report to ftst."""
from tqdm import notebook as _notebook

from ._mixin import make_ftst_class

__all__ = ["tqdm_notebook", "tnrange", "tqdm", "trange"]

tqdm_notebook = make_ftst_class(_notebook.tqdm_notebook, "tqdm_notebook")
tqdm = tqdm_notebook


def tnrange(*args, **kwargs):
    """Shortcut for ``tqdm.notebook.tqdm(range(*args), **kwargs)``."""
    return tqdm_notebook(range(*args), **kwargs)


trange = tnrange
