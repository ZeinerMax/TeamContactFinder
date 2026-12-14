"""List of past searches, stored in app_data/history.json."""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import uuid
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Literal

import openpyxl

Status = Literal["running", "done", "failed", "interrupted", "imported"]


@dataclass
class HistoryEntry:
    id: str
    sentence: str
    model: str | None
    settings: dict | None
    output_file: str
    title: str
    status: Status
    created: str
    team_count: int
    error: str = ""


def count_contacts(path: Path) -> int:
    """Data rows in the Contacts sheet (or first sheet); 0 if unreadable."""
    try:
        wb = openpyxl.load_workbook(path, read_only=True)
    except Exception:
        return 0
    try:
        ws = wb["Contacts"] if "Contacts" in wb.sheetnames else wb.worksheets[0]
        return sum(1 for row in ws.iter_rows(min_row=2, values_only=True) if any(v not in (None, "") for v in row))
    finally:
        wb.close()


class HistoryStore:
    def __init__(self, path: Path, project_dir: Path):
        self.path = Path(path)
        self.project_dir = Path(project_dir)
        self._lock = threading.Lock()
        self._entries: list[HistoryEntry] = self._read()

    def _read(self) -> list[HistoryEntry]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8")).get("entries", [])
        except (OSError, json.JSONDecodeError):
            return []
        names = {f.name for f in fields(HistoryEntry)}
        return [HistoryEntry(**{k: v for k, v in e.items() if k in names}) for e in raw]

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"entries": [asdict(e) for e in self._entries]}, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def list(self) -> list[HistoryEntry]:
        with self._lock:
            return sorted(self._entries, key=lambda e: e.created, reverse=True)

    def get(self, id: str) -> HistoryEntry | None:
        with self._lock:
            return next((e for e in self._entries if e.id == id), None)

    def add(self, entry: HistoryEntry) -> None:
        with self._lock:
            self._entries.append(entry)
            self._write()

    def update(self, id: str, **changes) -> None:
        with self._lock:
            for e in self._entries:
                if e.id == id:
                    for k, v in changes.items():
                        setattr(e, k, v)
            self._write()

    def remove(self, id: str) -> None:
        with self._lock:
            self._entries = [e for e in self._entries if e.id != id]
            self._write()

    def mark_interrupted(self) -> None:
        with self._lock:
            changed = False
            for e in self._entries:
                if e.status == "running":
                    e.status = "interrupted"
                    changed = True
            if changed:
                self._write()

    def import_existing_xlsx(self) -> int:
        known = {e.output_file.lower() for e in self.list()}
        added = 0
        for path in sorted(self.project_dir.glob("*.xlsx")):
            if path.name.lower() in known or path.name.startswith("~$"):
                continue
            created = dt.datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds")
            self.add(HistoryEntry(
                id=uuid.uuid4().hex[:12], sentence="", model=None, settings=None, output_file=path.name,
                title=path.stem.replace("_", " "), status="imported", created=created,
                team_count=count_contacts(path),
            ))
            added += 1
        return added
