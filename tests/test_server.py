"""HTTP API of ftst serve."""
import base64
import json
import urllib.error
import urllib.request

import pytest

from ftst.server import Store



def call(server, method, path, body=None, key=None, auth=None):
    headers = {"Content-Type": "application/json"}
    if auth:
        headers["Authorization"] = auth
    if key:
        headers["X-FTST-API"] = key
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(server.base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, (json.loads(raw) if "json" in ctype else raw.decode())
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read() or b"{}")


def report(run_id="r1", bars=None, exited=False):
    return {"run": {"id": run_id, "host": "box", "pid": 1, "argv": "python train.py", "exited": exited},
            "bars": bars if bars is not None else [{"id": "b1", "desc": "x", "n": 1, "total": 2}]}


def test_server_has_no_auth_of_its_own(server):
    """Basic auth is the reverse proxy's job; the client's header is simply ignored."""
    assert call(server, "POST", "/api/dashboards", {}, auth=None)[0] == 201
    assert call(server, "POST", "/api/dashboards", {}, auth="Basic " + base64.b64encode(b"x:y").decode())[0] == 201
    assert call(server, "GET", "/", auth=None)[0] == 200
    assert call(server, "GET", "/healthz", auth=None)[0] == 200


def test_index_page_served(server):
    status, page = call(server, "GET", "/")
    assert status == 200 and "Create new dashboard" in page and "Join dashboard" in page


def test_create_report_and_read(server):
    status, body = call(server, "POST", "/api/dashboards", {})
    assert status == 201 and body["key"].startswith("ftst_")
    key = body["key"]
    assert call(server, "POST", "/api/dashboards/check", {}, key=key)[0] == 200
    assert call(server, "POST", "/api/dashboards/check", {}, key="ftst_bad")[0] == 404
    assert call(server, "POST", "/api/report", report(), key=key)[0] == 200
    status, data = call(server, "GET", "/api/dashboard", key=key)
    assert status == 200
    (run,) = data["runs"]
    assert run["host"] == "box" and run["status"] == "running"
    assert run["bars"][0]["n"] == 1 and run["bars"][0]["total"] == 2


def test_dashboards_are_isolated(server):
    a = call(server, "POST", "/api/dashboards", {})[1]["key"]
    b = call(server, "POST", "/api/dashboards", {})[1]["key"]
    call(server, "POST", "/api/report", report(), key=a)
    assert len(call(server, "GET", "/api/dashboard", key=a)[1]["runs"]) == 1
    assert call(server, "GET", "/api/dashboard", key=b)[1]["runs"] == []


def test_report_errors(server):
    key = call(server, "POST", "/api/dashboards", {})[1]["key"]
    assert call(server, "POST", "/api/report", report(), key="ftst_unknown")[0] == 404
    assert call(server, "POST", "/api/report", {"run": {"id": "bad id!"}}, key=key)[0] == 400
    assert call(server, "POST", "/api/report", {"bars": []}, key=key)[0] == 400
    assert call(server, "GET", "/api/dashboard", key="nope")[0] == 404


def test_delete_and_clear(server):
    key = call(server, "POST", "/api/dashboards", {})[1]["key"]
    call(server, "POST", "/api/report", report("r1"), key=key)
    call(server, "POST", "/api/report", report("r2", [{"id": "b1", "n": 2, "total": 2, "closed": True}], exited=True), key=key)
    assert call(server, "DELETE", "/api/runs?finished=1", key=key)[1]["deleted"] == 1
    assert [r["id"] for r in call(server, "GET", "/api/dashboard", key=key)[1]["runs"]] == ["r1"]
    assert call(server, "DELETE", "/api/runs/r1", key=key)[0] == 200
    assert call(server, "DELETE", "/api/runs/r1", key=key)[0] == 404


def test_statuses():
    store = Store(":memory:")
    key = store.create_dashboard()
    store.report(key, report("run"), now=100)
    assert store.dashboard(key, now=101)["runs"][0]["status"] == "running"
    assert store.dashboard(key, now=200)["runs"][0]["status"] == "lost"
    store.report(key, report("run", [{"id": "b1", "n": 1, "total": 2, "closed": True}]), now=201)
    assert store.dashboard(key, now=202)["runs"][0]["status"] == "idle"
    store.report(key, report("ok", [{"id": "b1", "n": 2, "total": 2, "closed": True}], exited=True), now=203)
    store.report(key, report("crash", [{"id": "b1", "n": 1, "total": 2}], exited=True), now=203)
    statuses = {r["id"]: r["status"] for r in store.dashboard(key, now=204)["runs"]}
    assert statuses["ok"] == "finished" and statuses["crash"] == "stopped"


def test_sanitizes_bars():
    store = Store(":memory:")
    key = store.create_dashboard()
    store.report(key, report("r", [{"id": "b1", "n": "lots", "total": float("inf"), "desc": "x" * 1000,
                                    "evil": "<script>"}, {"id": "../etc"}, "garbage"]))
    (bar,) = store.dashboard(key)["runs"][0]["bars"]
    assert bar["n"] == 0 and bar["total"] is None and len(bar["desc"]) == 200 and "evil" not in bar


def test_keys_are_stored_hashed(tmp_path):
    store = Store(str(tmp_path / "db.sqlite"))
    key = store.create_dashboard()
    store.close()
    assert key.encode() not in (tmp_path / "db.sqlite").read_bytes()
    assert Store(str(tmp_path / "db.sqlite")).dashboard_exists(key)


def test_prune():
    store = Store(":memory:")
    key = store.create_dashboard()
    store.report(key, report("old"), now=10)
    store.report(key, report("new"), now=1000)
    assert store.prune(500) == 1
    assert [r["id"] for r in store.dashboard(key, now=1000)["runs"]] == ["new"]


@pytest.mark.parametrize("argv", [["--version"], ["serve", "--help"]])
def test_cli(argv, capsys):
    from ftst.cli import main

    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 0
    assert "ftst" in capsys.readouterr().out


def test_register_dashboard_with_own_key(server):
    """Another tool (SysHealth) can use its own API key as the dashboard key."""
    key = "sh_" + "a" * 32
    assert call(server, "POST", "/api/dashboards/check", {}, key=key)[0] == 404
    status, body = call(server, "POST", "/api/dashboards", {"key": key})
    assert status == 201 and body["key"] == key
    assert call(server, "POST", "/api/dashboards", {"key": key})[0] == 200  # idempotent
    assert call(server, "POST", "/api/report", report(), key=key)[0] == 200
    status, data = call(server, "GET", "/api/dashboard", key=key)
    assert status == 200 and len(data["runs"]) == 1
    assert call(server, "POST", "/api/dashboards", {"key": "short"})[0] == 400
    assert call(server, "POST", "/api/dashboards", {"key": "has spaces in the key!!"})[0] == 400
