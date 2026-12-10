"""Bars report to a live ftst server, and failures never affect the program."""
import io
import socket
import threading
import time

from ftst import _reporter, tqdm


def wait_for(predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        value = predicate()
        if value:
            return value
        time.sleep(0.05)
    return predicate()


def test_bars_reach_the_dashboard(connected):
    with tqdm(total=10, desc="training", unit="img", file=io.StringIO()) as bar:
        bar.update(4)
        bar.set_postfix(loss=0.25)

        def seen():
            data = connected.store_.dashboard(connected.key)
            return data["runs"] and data["runs"][0]["bars"] and data["runs"][0]["bars"][0]["n"] == 4 and data

        data = wait_for(seen)
        assert data, "bar never arrived"
        run = data["runs"][0]
        assert run["status"] == "running"
        b = run["bars"][0]
        assert b["desc"] == "training" and b["total"] == 10 and b["unit"] == "img"
        assert b["postfix"] == "loss=0.25" and not b["closed"]
        bar.update(6)

    assert bar._ftst_reporter.flush(force=True)
    b = connected.store_.dashboard(connected.key)["runs"][0]["bars"][0]
    assert b["closed"] and b["n"] == 10

    bar._ftst_reporter.at_exit()
    assert connected.store_.dashboard(connected.key)["runs"][0]["status"] == "finished"


def test_iterating_bar_reports_final_state(connected):
    for _ in tqdm(range(50), file=io.StringIO(), desc="loop"):
        pass
    reporter = _reporter.get_reporter()
    assert reporter.flush(force=True)
    bars = connected.store_.dashboard(connected.key)["runs"][0]["bars"]
    assert bars[0]["n"] == 50 and bars[0]["closed"]


def test_nested_bars_keep_order(connected):
    for _ in tqdm(range(2), desc="outer", file=io.StringIO()):
        for _ in tqdm(range(2), desc="inner", leave=False, file=io.StringIO()):
            pass
    _reporter.get_reporter().flush(force=True)
    bars = connected.store_.dashboard(connected.key)["runs"][0]["bars"]
    assert [b["desc"] for b in bars] == ["outer", "inner", "inner"]
    assert bars[1]["leave"] is False


def test_client_sends_basic_auth_for_the_proxy(monkeypatch):
    """FTST_USER / FTST_PASSWORD go out as basic auth, for a proxy such as Caddy."""
    import base64
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen = []

    class Proxy(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.headers.get("Authorization"), self.headers.get("X-FTST-API")))
            self.rfile.read(int(self.headers["Content-Length"]))
            ok = self.headers.get("Authorization") == "Basic " + base64.b64encode(b"user:pw").decode()
            self.send_response(200 if ok else 401)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    proxy = HTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("FTST_HOST", "127.0.0.1:{}".format(proxy.server_address[1]))
        monkeypatch.setenv("FTST_API", "ftst_key")
        monkeypatch.setenv("FTST_USER", "user")
        monkeypatch.setenv("FTST_PASSWORD", "pw")
        with tqdm(total=1, file=io.StringIO()) as bar:
            bar.update()
        assert bar._ftst_reporter.flush(force=True) is True
        assert seen[-1] == ("Basic " + base64.b64encode(b"user:pw").decode(), "ftst_key")

        _reporter._reset_for_tests()
        monkeypatch.setenv("FTST_PASSWORD", "wrong")
        with tqdm(total=1, file=io.StringIO()) as bar:  # a 401 from the proxy never raises
            bar.update()
        assert bar._ftst_reporter.flush(force=True) is False
    finally:
        proxy.shutdown()
        proxy.server_close()


def test_unknown_api_key_never_raises(connected, monkeypatch):
    monkeypatch.setenv("FTST_API", "ftst_nope")
    with tqdm(total=3, file=io.StringIO()) as bar:
        bar.update(3)
    assert bar._ftst_reporter.flush(force=True) is False


def test_unreachable_host_is_harmless(monkeypatch):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()  # nothing listens here now
    monkeypatch.setenv("FTST_HOST", "127.0.0.1:{}".format(port))
    monkeypatch.setenv("FTST_API", "k")
    monkeypatch.setenv("FTST_INTERVAL", "0.05")
    start = time.time()
    with tqdm(total=1000, file=io.StringIO()) as bar:
        for _ in range(1000):
            bar.update()
    assert bar.n == 1000
    reporter = bar._ftst_reporter
    assert reporter.flush(force=True) is False
    reporter.at_exit()
    assert time.time() - start < 5


def test_hanging_server_does_not_block(monkeypatch):
    """A server that accepts but never answers must not stall the program."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    monkeypatch.setenv("FTST_HOST", "http://127.0.0.1:{}".format(sock.getsockname()[1]))
    monkeypatch.setenv("FTST_API", "k")
    monkeypatch.setenv("FTST_TIMEOUT", "0.5")
    try:
        start = time.time()
        with tqdm(total=100, file=io.StringIO()) as bar:
            for _ in range(100):
                bar.update()
        loop_time = time.time() - start
        assert loop_time < 0.5  # the hot path never waits on the network
        t0 = time.time()
        bar._ftst_reporter.at_exit()
        assert time.time() - t0 < 2.5
    finally:
        sock.close()


def test_reporter_thread_is_daemon(connected):
    with tqdm(total=1, file=io.StringIO()) as bar:
        bar.update()
    threads = [t for t in threading.enumerate() if t.name == "ftst-reporter"]
    assert threads and all(t.daemon for t in threads)


def test_config_from_env():
    cfg = _reporter.Config.from_env({"FTST_HOST": "example.org:8765/", "FTST_API": " k ",
                                     "FTST_USER": "u", "FTST_PASSWORD": "p"})
    assert cfg.url == "http://example.org:8765/api/report"
    assert cfg.api_key == "k" and cfg.user == "u" and cfg.password == "p"
    assert _reporter.Config.from_env({"FTST_HOST": "https://x.dev"}).url == "https://x.dev/api/report"
    assert _reporter.Config.from_env({}) is None
    assert _reporter.Config.from_env({"FTST_HOST": "x", "FTST_INTERVAL": "nan?"}).interval == 1.0


def test_only_one_warning_when_server_is_down(monkeypatch, capsys):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.delenv("FTST_QUIET")
    monkeypatch.setenv("FTST_HOST", "127.0.0.1:{}".format(port))
    monkeypatch.setenv("FTST_API", "k")
    for _ in range(3):
        with tqdm(total=2, file=io.StringIO()) as bar:
            bar.update(2)
        for _ in range(3):
            bar._ftst_reporter.flush(force=True)
    _reporter._reset_for_tests()
    with tqdm(total=1, file=io.StringIO()) as bar:  # a new reporter, e.g. in a child process
        bar.update()
    bar._ftst_reporter.flush(force=True)
    err = capsys.readouterr().err
    assert err.count("ftst: cannot report progress") == 1


def test_plain_tqdm_without_env():
    with tqdm(total=3, file=io.StringIO()) as bar:
        bar.update(3)
    assert _reporter.get_reporter() is None
    assert not hasattr(bar, "_ftst_reporter")


def test_titles_and_set_description_reach_the_dashboard(connected):
    with tqdm(total=3, desc="download", file=io.StringIO()) as bar:
        reporter = bar._ftst_reporter
        reporter.flush(force=True)
        assert connected.store_.dashboard(connected.key)["runs"][0]["bars"][0]["desc"] == "download"
        bar.set_description("unpack")
        reporter.flush(force=True)
        assert connected.store_.dashboard(connected.key)["runs"][0]["bars"][0]["desc"] == "unpack"
        bar.set_description_str("step 3/3")
        reporter.flush(force=True)
        assert connected.store_.dashboard(connected.key)["runs"][0]["bars"][0]["desc"] == "step 3/3"
