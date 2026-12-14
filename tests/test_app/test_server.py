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
