"""Background reporting of progress bars to an ``ftst serve`` instance.

Everything in here is best effort: no exception raised while talking to the
server may ever reach the user's program, and the program must never wait on
the network for more than a short, bounded time (only once, at exit).
"""
import atexit
import base64
import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import weakref

__all__ = ["Config", "Reporter", "get_reporter", "register", "unregister"]

_PROTOCOL = 1
_MAX_ARGV = 400


def _env_float(name, default):
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


class Config:
    """Settings read from ``FTST_*`` environment variables."""

    def __init__(self, host, api_key, user=None, password=None, interval=1.0,
                 timeout=3.0, name=None, quiet=False):
        self.host = host
        self.api_key = api_key
        self.user = user
        self.password = password
        self.interval = max(0.05, interval)
        self.timeout = max(0.1, timeout)
        self.name = name
        self.quiet = quiet

    @property
    def url(self):
        host = self.host.strip().rstrip("/")
        if "://" not in host:
            host = "http://" + host
        return host + "/api/report"

    @classmethod
    def from_env(cls, environ=None):
        env = os.environ if environ is None else environ
        host = (env.get("FTST_HOST") or "").strip()
        if not host:
            return None
        return cls(
            host=host,
            api_key=(env.get("FTST_API") or "").strip(),
            user=env.get("FTST_USER") or None,
            password=env.get("FTST_PASSWORD") or None,
            interval=_env_float("FTST_INTERVAL", 1.0),
            timeout=_env_float("FTST_TIMEOUT", 3.0),
            name=env.get("FTST_NAME") or None,
            quiet=(env.get("FTST_QUIET") or "").lower() in ("1", "true", "yes"),
        )


def _run_info(config):
    argv = " ".join(sys.argv) if sys.argv else ""
    if len(argv) > _MAX_ARGV:
        argv = argv[: _MAX_ARGV - 1] + "…"
    try:
        host = socket.gethostname()
    except Exception:  # pragma: no cover
        host = "unknown"
    return {
        "id": uuid.uuid4().hex,
        "host": host,
        "pid": os.getpid(),
        "argv": argv,
        "name": config.name,
        "started": time.time(),
    }


def _title(prefix):
    """tqdm stores set_description("x") as "x: "; show just "x" in the dashboard."""
    text = str(prefix or "").strip()
    return text[:-1].rstrip() if text.endswith(":") else text


def snapshot(bar):
    """Return a JSON-friendly dict describing the current state of ``bar``."""
    d = bar.format_dict
    n = d.get("n") or 0
    elapsed = d.get("elapsed") or 0.0
    rate = d.get("rate")
    initial = d.get("initial") or 0
    if rate is None and elapsed > 0:
        rate = (n - initial) / elapsed
    postfix = d.get("postfix")
    if postfix:
        postfix = str(postfix).lstrip(", ")
    return {
        "id": bar._ftst_id,
        "desc": _title(d.get("prefix")),
        "n": n,
        "total": d.get("total"),
        "elapsed": elapsed,
        "rate": rate,
        "unit": str(d.get("unit") or "it"),
        "unit_scale": bool(d.get("unit_scale")),
        "unit_divisor": d.get("unit_divisor") or 1000,
        "postfix": postfix or "",
        "position": getattr(bar, "pos", 0),
        "leave": bool(getattr(bar, "leave", True)),
        "closed": bool(getattr(bar, "_ftst_closed", False)),
        "created": getattr(bar, "_ftst_created", None),
        "order": getattr(bar, "_ftst_order", 0),
    }


def _key(snap):
    """What counts as a change worth sending (elapsed time ticks by itself)."""
    if snap is None:
        return None
    return {k: v for k, v in snap.items() if k != "elapsed"}


class Reporter:
    """Collects bars of this process and ships their state in a daemon thread."""

    def __init__(self, config):
        self.config = config
        self.run = _run_info(config)
        self._lock = threading.Lock()
        self._bars = {}  # id -> weakref to bar
        self._finals = {}  # id -> last snapshot of closed / collected bars
        self._last_sent = {}  # id -> snapshot that was last delivered
        self._wake = threading.Event()
        self._stop = False
        self._counter = 0
        self._failures = 0
        self._next_try = 0.0
        self._last_contact = 0.0
        self._warned = False
        self._exited = False
        self._send_lock = threading.Lock()
        self._thread = None
        auth = None
        if config.user is not None or config.password is not None:
            raw = "{}:{}".format(config.user or "", config.password or "").encode()
            auth = "Basic " + base64.b64encode(raw).decode("ascii")
        self._auth = auth

    # -- bar bookkeeping -------------------------------------------------
    def add(self, bar):
        with self._lock:
            self._counter += 1
            bar._ftst_id = "b{}".format(self._counter)
            bar._ftst_order = self._counter
            bar._ftst_created = time.time()
            bar._ftst_closed = False
            self._bars[bar._ftst_id] = weakref.ref(bar)
        self._ensure_thread()
        self._wake.set()

    def finish(self, bar):
        bar_id = getattr(bar, "_ftst_id", None)
        if bar_id is None:
            return
        bar._ftst_closed = True
        try:
            snap = snapshot(bar)
        except Exception:
            snap = None
        with self._lock:
            self._bars.pop(bar_id, None)
            if snap is not None:
                self._finals[bar_id] = snap
        self._wake.set()

    # -- sending ---------------------------------------------------------
    def _ensure_thread(self):
        if self._thread is not None and self._thread.is_alive():
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._loop, name="ftst-reporter", daemon=True)
            self._thread.start()

    def _collect(self):
        snaps = []
        with self._lock:
            refs = list(self._bars.items())
            finals = dict(self._finals)
        for bar_id, ref in refs:
            bar = ref()
            if bar is None:
                continue
            try:
                snaps.append(snapshot(bar))
            except Exception:
                pass
        snaps.extend(finals.values())
        return snaps, finals

    def _payload(self, bars, exited=False):
        return {
            "protocol": _PROTOCOL,
            "run": dict(self.run, exited=exited),
            "bars": bars,
        }

    def flush(self, exited=False, force=False, timeout=None):
        """Send pending state. Returns True on success. Never raises."""
        try:
            if not self._send_lock.acquire(timeout=timeout or self.config.timeout):
                return False
        except Exception:  # pragma: no cover
            return False
        try:
            now = time.time()
            if not force and now < self._next_try:
                return False
            snaps, finals = self._collect()
            changed = [s for s in snaps if _key(self._last_sent.get(s["id"])) != _key(s)]
            heartbeat_due = now - self._last_contact > 10
            if not changed and not heartbeat_due and not exited:
                return True
            ok = self._post(self._payload(changed, exited=exited), timeout)
            if ok:
                self._failures = 0
                self._next_try = 0.0
                self._last_contact = now
                for s in changed:
                    self._last_sent[s["id"]] = s
                with self._lock:
                    for bar_id in finals:
                        if self._finals.get(bar_id) is finals[bar_id]:
                            del self._finals[bar_id]
                # forget closed bars we no longer need to diff against
                for bar_id in finals:
                    self._last_sent.pop(bar_id, None)
            else:
                self._failures += 1
                self._next_try = now + min(30.0, self.config.interval * 2 ** min(self._failures, 6))
            return ok
        except Exception:  # pragma: no cover - defensive, must never raise
            return False
        finally:
            self._send_lock.release()

    def _post(self, payload, timeout=None):
        data = json.dumps(payload, default=str).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-FTST-API": self.config.api_key,
            "User-Agent": "ftst-client",
        }
        if self._auth:
            headers["Authorization"] = self._auth
        request = urllib.request.Request(self.config.url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.config.timeout) as response:
                response.read()
            return True
        except urllib.error.HTTPError as error:
            reason = {
                401: "wrong FTST_USER / FTST_PASSWORD",
                404: "unknown FTST_API key (create a dashboard first)",
            }.get(error.code, "HTTP {}".format(error.code))
            self._warn(reason)
            return False
        except Exception as error:
            self._warn(repr(error))
            return False

    def _warn(self, reason):
        if self._warned or self.config.quiet or os.environ.get("_FTST_WARNED"):
            return
        self._warned = True
        # child processes started after this inherit the flag: one warning per program
        os.environ["_FTST_WARNED"] = "1"
        try:
            msg = "ftst: cannot report progress to {} ({}); continuing without the dashboard.\n".format(
                self.config.host, reason)
            from tqdm import tqdm as _tqdm  # writes without breaking open bars

            _tqdm.write(msg, file=sys.stderr, end="")
        except Exception:
            pass

    def _loop(self):
        while not self._stop:
            self._wake.wait(self.config.interval)
            self._wake.clear()
            if self._stop:
                break
            # give a burst of updates a moment to settle before sending
            time.sleep(min(0.05, self.config.interval))
            self.flush()
            with self._lock:
                idle = not self._bars and not self._finals
            if idle:
                # nothing to report; sleep until the next bar shows up
                self._wake.wait()

    def at_exit(self):
        if self._exited:
            return
        self._exited = True
        self._stop = True
        self._wake.set()
        if self._failures >= 3:
            return  # server is unreachable; do not delay interpreter shutdown
        self.flush(exited=True, force=True, timeout=min(self.config.timeout, 2.0))


_reporter = None
_reporter_pid = None
_init_lock = threading.Lock()
_disabled = False


def get_reporter():
    """Return this process's reporter, or None when FTST_HOST is not set."""
    global _reporter, _reporter_pid, _disabled
    if _disabled:
        return None
    pid = os.getpid()
    if _reporter is not None and _reporter_pid == pid:
        return _reporter
    with _init_lock:
        if _reporter is not None and _reporter_pid == pid:
            return _reporter
        try:
            config = Config.from_env()
        except Exception:
            config = None
        if config is None:
            return None
        _reporter = Reporter(config)
        _reporter_pid = pid
        atexit.register(_reporter.at_exit)
        return _reporter


def register(bar):
    try:
        if getattr(bar, "disable", False):
            return
        reporter = get_reporter()
        if reporter is not None:
            reporter.add(bar)
            bar._ftst_reporter = reporter
    except Exception:
        pass


def unregister(bar):
    try:
        reporter = getattr(bar, "_ftst_reporter", None)
        if reporter is not None:
            reporter.finish(bar)
    except Exception:
        pass


def _reset_after_fork():
    # A forked child is a new process: it gets its own run and thread lazily.
    global _reporter, _reporter_pid
    global _init_lock
    _reporter = None
    _reporter_pid = None
    _init_lock = threading.Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_after_fork)


def _reset_for_tests():
    global _reporter, _reporter_pid
    if _reporter is not None:
        _reporter._stop = True
        _reporter._wake.set()
    _reporter = None
    _reporter_pid = None
