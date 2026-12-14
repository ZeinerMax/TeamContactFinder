import json

import openpyxl

from app.history import HistoryEntry, HistoryStore


def entry(id_, created, status="done"):
    return HistoryEntry(id=id_, sentence="s", model="claude-opus-5-5", settings=None,
                        output_file=f"{id_}.xlsx", title=id_, status=status, created=created, team_count=0)


def test_history_roundtrip_newest_first(tmp_path):
    store = HistoryStore(tmp_path / "data" / "history.json", tmp_path)
    store.add(entry("old", "2026-10-01"))
    store.add(entry("new", "2026-12-14"))
    fresh = HistoryStore(tmp_path / "data" / "history.json", tmp_path)
    assert [e.id for e in fresh.list()] == ["new", "old"]
    assert fresh.get("old").output_file == "old.xlsx"
    assert fresh.get("missing") is None


def test_update_fields(tmp_path):
    store = HistoryStore(tmp_path / "history.json", tmp_path)
    store.add(entry("a", "2026-12-14", status="running"))
    store.update("a", status="done", team_count=4)
    e = HistoryStore(tmp_path / "history.json", tmp_path).get("a")
    assert (e.status, e.team_count) == ("done", 4)


def test_mark_interrupted(tmp_path):
    store = HistoryStore(tmp_path / "history.json", tmp_path)
    store.add(entry("r", "2026-12-14", status="running"))
    store.add(entry("d", "2026-12-13", status="done"))
    store.mark_interrupted()
    assert store.get("r").status == "interrupted"
    assert store.get("d").status == "done"


def test_import_existing_xlsx(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Contacts"
    ws.append(["Team Name"])
    ws.append(["A"])
    ws.append(["B"])
    wb.save(tmp_path / "switzerland_slalom.xlsx")
    store = HistoryStore(tmp_path / "data" / "history.json", tmp_path)
    assert store.import_existing_xlsx() == 1
    (e,) = store.list()
    assert (e.title, e.team_count, e.status, e.output_file) == ("switzerland slalom", 2, "imported", "switzerland_slalom.xlsx")
    assert store.import_existing_xlsx() == 0


def test_remove(tmp_path):
    store = HistoryStore(tmp_path / "history.json", tmp_path)
    store.add(entry("a", "2026-12-14"))
    store.remove("a")
    assert HistoryStore(tmp_path / "history.json", tmp_path).list() == []
