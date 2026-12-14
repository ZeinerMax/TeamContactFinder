import json
import sys

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.history import HistoryEntry, HistoryStore
from app.interpreter import InterpretError
from app.runner import RunManager
from app.search_settings import SearchSettings
from app import server

SETTINGS = dict(title="Ski Vorarlberg", phrase="Skiclub", country="Austria", regions=["Vorarlberg"],
                language="de", max_teams=3, output_name="austria_ski")


@pytest.fixture(autouse=True)
def no_env_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def make(tmp_path, script="print('x tcf: Added sc-a.at (High)')", interpret=None, monkeypatch=None):
    project = tmp_path / "proj"
    project.mkdir(exist_ok=True)
    rm = RunManager(project)
    rm.cmd_prefix = [sys.executable, "-c", script]
    app = server.create_app(project, tmp_path / "data", client_factory=lambda key: object(), run_manager=rm)
    return TestClient(app, base_url="http://127.0.0.1:8765"), project


def read_sse(client, run_id):
    events = []
    with client.stream("GET", f"/api/runs/{run_id}/events") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
                if events[-1]["type"] == "finished":
                    break
    return events


def test_index_served(tmp_path):
    c, _ = make(tmp_path)
    assert c.get("/").status_code == 200


def test_config_never_returns_key(tmp_path):
    c, _ = make(tmp_path)
    r = c.post("/api/config", json={"api_key": "secret-123", "model": "claude-haiku-5-5"})
    assert r.status_code == 200
    body = c.get("/api/config").text
    assert "secret-123" not in body
    data = json.loads(body)
    assert data["has_api_key"] is True and data["model"] == "claude-haiku-5-5"
    assert len(data["models"]) == 4
    assert c.post("/api/config", json={"model": "gpt-x"}).status_code == 400


def test_interpret_without_key_400(tmp_path):
    c, _ = make(tmp_path)
    r = c.post("/api/interpret", json={"sentence": "ski clubs"})
    assert r.status_code == 400 and "API key" in r.json()["detail"]


def test_interpret_ok_and_error(tmp_path, monkeypatch):
    c, _ = make(tmp_path)
    c.post("/api/config", json={"api_key": "k"})
    monkeypatch.setattr(server, "interpret", lambda s, m, cl: SearchSettings(**SETTINGS))
    r = c.post("/api/interpret", json={"sentence": "ski", "model": "claude-sonnet-5-5"})
    assert r.status_code == 200 and r.json()["model"] == "claude-sonnet-5-5"
    assert r.json()["settings"]["country"] == "Austria"

    def boom(*a):
        raise InterpretError("Could not reach Claude")
    monkeypatch.setattr(server, "interpret", boom)
    r = c.post("/api/interpret", json={"sentence": "ski"})
    assert r.status_code == 502 and r.json()["detail"] == "Could not reach Claude"


def test_full_run_flow(tmp_path):
    c, project = make(tmp_path)
    r = c.post("/api/searches", json={"sentence": "ski", "model": "claude-opus-5-5", "settings": SETTINGS, "dry_run": False})
    assert r.status_code == 200
    run_id, entry = r.json()["run_id"], r.json()["entry"]
    assert entry["status"] == "running" and entry["model"] == "claude-opus-5-5"
    assert entry["output_file"] == "austria_ski.xlsx"
    events = read_sse(c, run_id)
    assert any(e["type"] == "added" for e in events) and events[-1]["type"] == "finished"
    hist = c.get("/api/history").json()
    assert hist[0]["status"] == "done"

    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Contacts"
    ws.append(["Team Name", "Current Sponsors"]); ws.append(["A", "X, Y"])
    wb.save(project / entry["output_file"])
    res = c.get(f"/api/searches/{entry['id']}/results")
    assert res.status_code == 200 and res.json()["contacts"]["rows"][0]["sponsor_list"] == ["X", "Y"]
    dl = c.get(f"/api/searches/{entry['id']}/download")
    assert dl.status_code == 200 and "austria_ski.xlsx" in dl.headers["content-disposition"]


def test_failed_run_marked_failed(tmp_path):
    c, _ = make(tmp_path, script="import sys; sys.exit(2)")
    r = c.post("/api/searches", json={"sentence": "s", "model": "claude-opus-5-5", "settings": SETTINGS, "dry_run": False})
    read_sse(c, r.json()["run_id"])
    assert c.get("/api/history").json()[0]["status"] == "failed"


def test_dry_run_creates_no_history_entry(tmp_path):
    c, _ = make(tmp_path, script="print('  - sc-a.at  (https://sc-a.at/)')")
    r = c.post("/api/searches", json={"sentence": "s", "model": "claude-opus-5-5", "settings": SETTINGS, "dry_run": True})
    assert r.json()["entry"] is None and r.json()["run_id"].startswith("preview-")
    events = read_sse(c, r.json()["run_id"])
    assert events[0] == {"type": "candidate", "domain": "sc-a.at", "url": "https://sc-a.at/"}
    assert c.get("/api/history").json() == []


def test_second_run_409(tmp_path):
    c, _ = make(tmp_path, script="import time; time.sleep(2)")
    body = {"sentence": "s", "model": "claude-opus-5-5", "settings": SETTINGS, "dry_run": False}
    first = c.post("/api/searches", json=body)
    r = c.post("/api/searches", json={**body, "dry_run": True})
    assert r.status_code == 409 and r.json()["detail"] == "A search is already running"
    read_sse(c, first.json()["run_id"])


def test_results_404_when_file_missing(tmp_path):
    c, _ = make(tmp_path)
    assert c.get("/api/searches/nope/results").status_code == 404


def test_startup_marks_interrupted_and_imports(tmp_path):
    project = tmp_path / "proj"; project.mkdir()
    store = HistoryStore(tmp_path / "data" / "history.json", project)
    store.add(HistoryEntry(id="r", sentence="s", model=None, settings=None, output_file="r.xlsx", title="r",
                           status="running", created="2026-12-01T10:00:00", team_count=0))
    wb = openpyxl.Workbook(); wb.active.title = "Contacts"; wb.save(project / "old_results.xlsx")
    c = TestClient(server.create_app(project, tmp_path / "data", client_factory=lambda k: object()), base_url="http://127.0.0.1")
    statuses = {e["title"]: e["status"] for e in c.get("/api/history").json()}
    assert statuses == {"r": "interrupted", "old results": "imported"}


def test_foreign_host_header_rejected(tmp_path):
    # DNS rebinding: an attacker's hostname pointing at 127.0.0.1 must not read data
    c, _ = make(tmp_path)
    assert c.get("/api/history", headers={"host": "evil.example"}).status_code == 400
    assert c.get("/api/history", headers={"host": "localhost:8765"}).status_code == 200


def test_cross_site_post_rejected(tmp_path):
    c, _ = make(tmp_path)
    r = c.post("/api/config", json={"api_key": "attacker"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    assert c.get("/api/config").json()["has_api_key"] is False
    ok = c.post("/api/config", json={"model": "claude-haiku-5-5"}, headers={"origin": "http://127.0.0.1:8765"})
    assert ok.status_code == 200


def test_lost_race_leaves_no_history_entry(tmp_path):
    # Two clicks can both pass the is_running() check; the loser must not leave a "failed" entry.
    from app.runner import RunBusy
    c, _ = make(tmp_path)

    def busy(*a, **k):
        raise RunBusy("A search is already running")
    c.app.state.runs.start = busy
    r = c.post("/api/searches", json={"sentence": "s", "model": "claude-opus-5-5", "settings": SETTINGS, "dry_run": False})
    assert r.status_code == 409
    assert c.get("/api/history").json() == []


def test_validation_error_detail_is_readable_text(tmp_path):
    c, _ = make(tmp_path)
    bad = {**SETTINGS, "country": None}
    r = c.post("/api/searches", json={"sentence": "s", "model": "claude-opus-5-5", "settings": bad, "dry_run": True})
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert isinstance(detail, str) and "country" in detail


# ---------------- server mode: shared password, hosts, origin ----------------
from app.settings_store import SettingsStore

PASSWORD = "correct horse"


def make_auth(tmp_path, allowed_hosts=(), password=PASSWORD):
    if password:
        SettingsStore(tmp_path / "data" / "settings.json").set_password(password)
    project = tmp_path / "proj"
    project.mkdir(exist_ok=True)
    rm = RunManager(project)
    rm.cmd_prefix = [sys.executable, "-c", "print('x')"]
    app = server.create_app(project, tmp_path / "data", client_factory=lambda k: object(),
                            run_manager=rm, allowed_hosts=allowed_hosts)
    return TestClient(app, base_url="http://127.0.0.1:8765", follow_redirects=False)


def login(c, password=PASSWORD):
    return c.post("/api/login", json={"password": password})


def test_unauthenticated_requests_refused(tmp_path):
    c = make_auth(tmp_path)
    r = c.get("/")
    assert r.status_code == 302 and r.headers["location"] == "/login"
    for path in ("/api/history", "/api/config", "/api/searches/x/results",
                 "/api/searches/x/download", "/api/runs/x/events"):
        assert c.get(path).status_code == 401, path
    assert c.post("/api/config", json={"model": "claude-haiku-5-5"}).status_code == 401
    assert c.post("/api/interpret", json={"sentence": "x"}).status_code == 401
    assert c.get("/login").status_code == 200
    assert c.get("/static/app.js").status_code == 200


def test_login_flow_and_logout(tmp_path):
    c = make_auth(tmp_path)
    r = login(c, "wrong password")
    assert r.status_code == 401 and r.json()["detail"] == "Wrong password"
    assert PASSWORD not in r.text and "wrong password" not in r.text
    ok = login(c)
    assert ok.status_code == 200 and ok.json() == {"ok": True}
    cookie = ok.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert c.get("/api/history").status_code == 200
    assert c.get("/").status_code == 200
    assert c.post("/api/logout").status_code == 200
    assert c.get("/api/history").status_code == 401


def test_lockout_after_five_wrong_passwords(tmp_path):
    c = make_auth(tmp_path)
    for _ in range(5):
        assert login(c, "nope nope nope").status_code == 401
    r = login(c)  # even the right password is refused while locked
    assert r.status_code == 429 and "Try again in" in r.json()["detail"]


def test_tampered_or_old_cookie_rejected(tmp_path):
    c = make_auth(tmp_path)
    login(c)
    token = c.cookies.get("tcf_session")
    assert token
    c.cookies.clear()
    c.cookies.set("tcf_session", token[:-1] + ("0" if token[-1] != "0" else "1"))
    assert c.get("/api/history").status_code == 401
    # a cookie signed before the password changed stops working
    c.cookies.clear()
    c.cookies.set("tcf_session", token)
    assert c.get("/api/history").status_code == 200
    SettingsStore(tmp_path / "data" / "settings.json").set_password("a brand new password")
    assert c.get("/api/history").status_code == 401


def test_no_password_means_no_login_needed(tmp_path):
    c = make_auth(tmp_path, password=None)
    assert c.get("/api/history").status_code == 200
    assert c.get("/api/config").json()["auth_enabled"] is False


def test_config_reports_auth_enabled(tmp_path):
    c = make_auth(tmp_path)
    login(c)
    assert c.get("/api/config").json()["auth_enabled"] is True


def test_tailscale_hosts_allowed_and_foreign_rejected(tmp_path):
    c = make_auth(tmp_path, password=None)
    assert c.get("/api/history", headers={"host": "100.101.102.103:8765"}).status_code == 200
    assert c.get("/api/history", headers={"host": "laptop.tail1234.ts.net:8765"}).status_code == 200
    assert c.get("/api/history", headers={"host": "evil.example"}).status_code == 400
    assert c.get("/api/history", headers={"host": "100.64.0.1.evil.example"}).status_code == 400
    assert c.get("/api/history", headers={"host": "thinkpad:8765"}).status_code == 400


def test_configured_host_name_allowed(tmp_path):
    c = make_auth(tmp_path, allowed_hosts=["thinkpad"], password=None)
    assert c.get("/api/history", headers={"host": "thinkpad:8765"}).status_code == 200


def test_origin_must_match_host(tmp_path):
    c = make_auth(tmp_path, allowed_hosts=["thinkpad"], password=None)
    body = {"model": "claude-haiku-5-5"}
    assert c.post("/api/config", json=body, headers={"host": "thinkpad:8765", "origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/config", json=body, headers={"host": "thinkpad:8765", "origin": "http://thinkpad:8765"}).status_code == 200
    assert c.post("/api/config", json=body).status_code == 200  # no Origin header (scripts, curl)


def test_parallel_wrong_logins_cannot_exceed_the_limit(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    c = make_auth(tmp_path)
    with ThreadPoolExecutor(max_workers=12) as pool:
        codes = list(pool.map(lambda _: login(c, "wrong password").status_code, range(24)))
    assert codes.count(401) == 5 and codes.count(429) == 19
