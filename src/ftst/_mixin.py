"""The mixin that turns any tqdm class into an ftst class."""
from . import _reporter

__all__ = ["FtstMixin", "make_ftst_class"]


class FtstMixin(object):
    """Adds dashboard reporting to a tqdm class.

    Rendering, arguments and behaviour are untouched: the bar is still drawn
    by tqdm itself. When ``FTST_HOST`` is set, a daemon thread periodically
    reads each live bar's ``format_dict`` and sends it to ``ftst serve``.
    The hot path (``update`` / iteration) does no extra work at all.
    """

    def __init__(self, *args, **kwargs):
        super(FtstMixin, self).__init__(*args, **kwargs)
        _reporter.register(self)

    def close(self):
        try:
            super(FtstMixin, self).close()
        finally:
            _reporter.unregister(self)

    def reset(self, total=None):
        super(FtstMixin, self).reset(total=total)
        # a reset bar is live again (tqdm allows reset after close in notebooks)
        if getattr(self, "_ftst_closed", False) and not self.disable:
            _reporter.register(self)


def make_ftst_class(base, name=None):
    """Return a subclass of the tqdm class ``base`` that reports to ftst."""
    cls = type(name or base.__name__, (FtstMixin, base), {
        "__module__": base.__module__.replace("tqdm", "ftst", 1),
        "__doc__": base.__doc__,
    })
    return cls
