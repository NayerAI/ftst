"""``ftst serve``: receives progress reports and serves the live dashboard.

Standard library only: ``http.server`` for HTTP and ``sqlite3`` for storage, so
the server runs anywhere Python does with no extra dependencies.
"""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ._version import __version__

__all__ = ["Store", "make_server", "serve"]

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY = 2 * 1024 * 1024
MAX_BARS_PER_REPORT = 2000
STALE_AFTER = 30.0  # seconds without contact before a run counts as lost
_RUN_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_CUSTOM_KEY = re.compile(r"^[\x21-\x7e]{16,200}$")


def default_db_path():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "ftst", "ftst.db")


def hash_key(key):
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _clip(value, limit=500):
    value = "" if value is None else str(value)
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _num(value, default=None):
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)) and value == value and value not in (float("inf"), float("-inf")):
        return value
    return default


def clean_bar(raw):
    """Keep only known fields with sane types from a client-sent bar."""
    if not isinstance(raw, dict):
        return None
    bar_id = raw.get("id")
    if not isinstance(bar_id, str) or not _RUN_ID.match(bar_id):
        return None
    return {
        "id": bar_id,
        "desc": _clip(raw.get("desc"), 200),
        "n": _num(raw.get("n"), 0),
        "total": _num(raw.get("total")),
        "elapsed": _num(raw.get("elapsed"), 0.0),
        "rate": _num(raw.get("rate")),
        "unit": _clip(raw.get("unit") or "it", 40),
        "unit_scale": bool(raw.get("unit_scale")),
        "unit_divisor": _num(raw.get("unit_divisor"), 1000),
        "postfix": _clip(raw.get("postfix"), 300),
        "position": _num(raw.get("position"), 0),
        "leave": bool(raw.get("leave", True)),
        "closed": bool(raw.get("closed")),
        "created": _num(raw.get("created")),
        "order": _num(raw.get("order"), 0),
    }


class Store:
    """SQLite-backed storage of dashboards, runs and bars."""

    def __init__(self, path=":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        if path != ":memory:":
            self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS dashboards (
                key_hash TEXT PRIMARY KEY,
                created REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                dashboard TEXT NOT NULL,
                id TEXT NOT NULL,
                info TEXT NOT NULL,
                first_seen REAL NOT NULL,
                last_seen REAL NOT NULL,
                exited INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (dashboard, id)
            );
            CREATE TABLE IF NOT EXISTS bars (
                dashboard TEXT NOT NULL,
                run_id TEXT NOT NULL,
                id TEXT NOT NULL,
                state TEXT NOT NULL,
                updated REAL NOT NULL,
                PRIMARY KEY (dashboard, run_id, id)
            );
            """
        )
        self._db.commit()

    def close(self):
        with self._lock:
            self._db.close()

    # -- dashboards ------------------------------------------------------
    def create_dashboard(self):
        key = "ftst_" + secrets.token_urlsafe(24)
        with self._lock:
            self._db.execute("INSERT INTO dashboards VALUES (?, ?)", (hash_key(key), time.time()))
            self._db.commit()
        return key

    def register_dashboard(self, key):
        """Create a dashboard with a key chosen by the caller.

        Lets another tool (e.g. SysHealth) use its own API key for ftst too.
        Idempotent: returns True if the dashboard was created, False if it
        already existed.
        """
        if not isinstance(key, str) or not _CUSTOM_KEY.match(key):
            raise ValueError("key must be 16-200 printable characters without spaces")
        with self._lock:
            cur = self._db.execute("INSERT OR IGNORE INTO dashboards VALUES (?, ?)", (hash_key(key), time.time()))
            self._db.commit()
        return cur.rowcount > 0

    def dashboard_exists(self, key):
        if not key:
            return False
        with self._lock:
            row = self._db.execute("SELECT 1 FROM dashboards WHERE key_hash = ?", (hash_key(key),)).fetchone()
        return row is not None

    # -- reports ---------------------------------------------------------
    def report(self, key, payload, now=None):
        """Store a client report. Returns False if the key is unknown."""
        now = time.time() if now is None else now
        dash = hash_key(key or "")
        run = payload.get("run") if isinstance(payload, dict) else None
        if not isinstance(run, dict) or not isinstance(run.get("id"), str) or not _RUN_ID.match(run["id"]):
            raise ValueError("report needs a run with a valid id")
        bars = payload.get("bars") or []
        if not isinstance(bars, list):
            raise ValueError("bars must be a list")
        bars = [b for b in (clean_bar(b) for b in bars[:MAX_BARS_PER_REPORT]) if b is not None]
        info = {
            "host": _clip(run.get("host"), 120),
            "pid": _num(run.get("pid")),
            "argv": _clip(run.get("argv"), 400),
            "name": _clip(run.get("name"), 120) if run.get("name") else None,
            "started": _num(run.get("started")),
        }
        exited = 1 if run.get("exited") else 0
        with self._lock:
            if self._db.execute("SELECT 1 FROM dashboards WHERE key_hash = ?", (dash,)).fetchone() is None:
                return False
            self._db.execute(
                """INSERT INTO runs (dashboard, id, info, first_seen, last_seen, exited)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (dashboard, id) DO UPDATE SET
                     info = excluded.info, last_seen = excluded.last_seen,
                     exited = MAX(runs.exited, excluded.exited)""",
                (dash, run["id"], json.dumps(info), now, now, exited),
            )
            self._db.executemany(
                """INSERT INTO bars (dashboard, run_id, id, state, updated) VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT (dashboard, run_id, id) DO UPDATE SET
                     state = excluded.state, updated = excluded.updated""",
                [(dash, run["id"], b["id"], json.dumps(b), now) for b in bars],
            )
            self._db.commit()
        return True

    def dashboard(self, key, now=None, limit=200):
        """Return the runs (with bars) of a dashboard, newest first, or None."""
        now = time.time() if now is None else now
        dash = hash_key(key or "")
        with self._lock:
            row = self._db.execute("SELECT created FROM dashboards WHERE key_hash = ?", (dash,)).fetchone()
            if row is None:
                return None
            runs = self._db.execute(
                "SELECT id, info, first_seen, last_seen, exited FROM runs WHERE dashboard = ? "
                "ORDER BY first_seen DESC LIMIT ?",
                (dash, limit),
            ).fetchall()
            ids = [r[0] for r in runs]
            bars = {}
            if ids:
                marks = ",".join("?" * len(ids))
                for run_id, state, updated in self._db.execute(
                    "SELECT run_id, state, updated FROM bars WHERE dashboard = ? AND run_id IN ({})".format(marks),
                    [dash] + ids,
                ):
                    bar = json.loads(state)
                    bar["updated"] = updated
                    bars.setdefault(run_id, []).append(bar)
        out = []
        for run_id, info, first_seen, last_seen, exited in runs:
            run_bars = sorted(bars.get(run_id, []), key=lambda b: (b.get("order") or 0))
            if exited:
                status = "finished" if all(b["closed"] for b in run_bars) else "stopped"
            elif now - last_seen > STALE_AFTER:
                status = "lost"
            elif run_bars and all(b["closed"] for b in run_bars):
                status = "idle"
            else:
                status = "running"
            item = json.loads(info)
            item.update(id=run_id, first_seen=first_seen, last_seen=last_seen,
                        exited=bool(exited), status=status, bars=run_bars)
            out.append(item)
        return {"created": row[0], "now": now, "runs": out}

    def delete_run(self, key, run_id):
        dash = hash_key(key or "")
        with self._lock:
            cur = self._db.execute("DELETE FROM runs WHERE dashboard = ? AND id = ?", (dash, run_id))
            self._db.execute("DELETE FROM bars WHERE dashboard = ? AND run_id = ?", (dash, run_id))
            self._db.commit()
        return cur.rowcount > 0

    def clear_finished(self, key, now=None):
        """Delete every run that is no longer running. Returns how many."""
        now = time.time() if now is None else now
        data = self.dashboard(key, now=now, limit=100000)
        if data is None:
            return 0
        done = [r["id"] for r in data["runs"] if r["status"] in ("finished", "stopped", "lost")]
        for run_id in done:
            self.delete_run(key, run_id)
        return len(done)

    def prune(self, older_than):
        """Delete runs not heard from since the timestamp ``older_than``."""
        with self._lock:
            self._db.execute(
                "DELETE FROM bars WHERE (dashboard, run_id) IN "
                "(SELECT dashboard, id FROM runs WHERE last_seen < ?)", (older_than,))
            cur = self._db.execute("DELETE FROM runs WHERE last_seen < ?", (older_than,))
            self._db.commit()
        return cur.rowcount


class Handler(BaseHTTPRequestHandler):
    server_version = "ftst/" + __version__
    protocol_version = "HTTP/1.1"

    # set by make_server
    store = None
    quiet = False

    # -- helpers ---------------------------------------------------------
    def log_message(self, fmt, *args):
        if not self.quiet:
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, body=b"", content_type="application/json", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if content_type.startswith("application/json"):
            self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _error(self, code, message):
        self._send(code, {"error": message})

    def _key(self):
        return (self.headers.get("X-FTST-API") or "").strip()

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            raise ValueError("body too large")
        raw = self.rfile.read(length) if length else b""
        return json.loads(raw.decode("utf-8")) if raw else {}

    # -- routing ---------------------------------------------------------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/healthz":
            return self._send(200, {"ok": True, "version": __version__})
        if path in ("/", "/index.html"):
            page = (STATIC_DIR / "index.html").read_bytes()
            return self._send(200, page, "text/html; charset=utf-8", headers={
                "Cache-Control": "no-cache",
                "Content-Security-Policy": (
                    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"),
            })
        if path == "/api/dashboard":
            data = self.store.dashboard(self._key())
            if data is None:
                return self._error(404, "unknown dashboard key")
            data["version"] = __version__
            return self._send(200, data)
        return self._error(404, "not found")

    def do_POST(self):
        path = urlsplit(self.path).path
        try:
            body = self._body()
        except (ValueError, UnicodeDecodeError):
            return self._error(400, "invalid JSON body")
        if path == "/api/report":
            try:
                ok = self.store.report(self._key(), body)
            except ValueError as error:
                return self._error(400, str(error))
            if not ok:
                return self._error(404, "unknown dashboard key")
            return self._send(200, {"ok": True})
        if path == "/api/dashboards":
            wanted = body.get("key") if isinstance(body, dict) else None
            if wanted is None:
                return self._send(201, {"key": self.store.create_dashboard()})
            try:
                created = self.store.register_dashboard(wanted)
            except ValueError as error:
                return self._error(400, str(error))
            return self._send(201 if created else 200, {"key": wanted})
        if path == "/api/dashboards/check":
            if self.store.dashboard_exists(self._key()):
                return self._send(200, {"ok": True})
            return self._error(404, "unknown dashboard key")
        return self._error(404, "not found")

    def do_DELETE(self):
        parts = urlsplit(self.path)
        key = self._key()
        if not self.store.dashboard_exists(key):
            return self._error(404, "unknown dashboard key")
        if parts.path == "/api/runs":
            if parse_qs(parts.query).get("finished") == ["1"]:
                return self._send(200, {"deleted": self.store.clear_finished(key)})
            return self._error(400, "only ?finished=1 is supported")
        if parts.path.startswith("/api/runs/"):
            run_id = parts.path[len("/api/runs/"):]
            if not _RUN_ID.match(run_id):
                return self._error(400, "invalid run id")
            if self.store.delete_run(key, run_id):
                return self._send(200, {"ok": True})
            return self._error(404, "unknown run")
        return self._error(404, "not found")


def make_server(host="127.0.0.1", port=8765, store=None, quiet=False):
    """Create (but do not start) a threaded HTTP server for ftst.

    The server does no authentication itself: put it behind a reverse proxy
    (e.g. Caddy with ``basic_auth``) that checks FTST_USER / FTST_PASSWORD.
    """
    handler = type("FtstHandler", (Handler,), {
        "store": store if store is not None else Store(),
        "quiet": quiet,
    })
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def _pruner(store, retention, stop):
    while not stop.wait(600):
        try:
            store.prune(time.time() - retention)
        except Exception:  # pragma: no cover
            pass


def serve(host="0.0.0.0", port=8765, db=None, retention_days=7.0, quiet=False):
    """Run the ftst server until interrupted."""
    store = Store(db or default_db_path())
    retention = max(0.0, retention_days) * 86400
    if retention:
        store.prune(time.time() - retention)
    server = make_server(host, port, store=store, quiet=quiet)
    stop = threading.Event()
    if retention:
        threading.Thread(target=_pruner, args=(store, retention, stop), daemon=True).start()
    shown = "localhost" if host in ("0.0.0.0", "::", "") else host
    print("ftst {} serving the dashboard on http://{}:{}/".format(__version__, shown, server.server_address[1]))
    print("  database: {}".format(store.path))
    print("  no built-in auth: put a reverse proxy with basic auth (e.g. Caddy) in front of it")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
        store.close()
