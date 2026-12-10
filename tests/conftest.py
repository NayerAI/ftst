import threading

import pytest

from ftst import _reporter
from ftst.server import Store, make_server


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("FTST_HOST", "FTST_USER", "FTST_PASSWORD", "FTST_API", "FTST_NAME", "FTST_INTERVAL", "_FTST_WARNED"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("FTST_QUIET", "1")
    _reporter._reset_for_tests()
    yield
    _reporter._reset_for_tests()


@pytest.fixture
def server():
    """A live ftst server on a free port with basic auth user/pw."""
    store = Store(":memory:")
    srv = make_server("127.0.0.1", 0, store=store, user="user", password="pw", quiet=True)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    srv.base = "http://127.0.0.1:{}".format(srv.server_address[1])
    srv.store_ = store
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def connected(server, monkeypatch):
    """Environment pointing ftst bars at the live server, with a fresh dashboard key."""
    key = server.store_.create_dashboard()
    monkeypatch.setenv("FTST_HOST", server.base)
    monkeypatch.setenv("FTST_USER", "user")
    monkeypatch.setenv("FTST_PASSWORD", "pw")
    monkeypatch.setenv("FTST_API", key)
    monkeypatch.setenv("FTST_INTERVAL", "0.1")
    server.key = key
    return server
