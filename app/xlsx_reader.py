"""Reads a finder workbook into plain tables for the app."""
from __future__ import annotations

from pathlib import Path

import openpyxl

from tcf.config import load_config


def _sheet_names() -> dict[str, str]:
    try:
        export = load_config().get("export", {})
    except Exception:
        export = {}
    return {
        "contacts": export.get("output_sheet", "Contacts"),
        "skipped": export.get("skipped_sheet", "Skipped"),
        "run_log": export.get("run_log_sheet", "Run Log"),
    }


def _cell(v) -> str:
    return "" if v is None else str(v)


def _read_sheet(ws) -> dict:
    rows = ws.iter_rows(values_only=True)
    header_row = next(rows, None)
    if not header_row:
        return {"headers": [], "rows": []}
    headers = [_cell(h) for h in header_row]
    out = []
    for row in rows:
        if not any(v not in (None, "") for v in row):
            continue
        out.append({h: _cell(row[i] if i < len(row) else None) for i, h in enumerate(headers) if h})
    return {"headers": [h for h in headers if h], "rows": out}


def read_results(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        result = {}
        for key, name in _sheet_names().items():
            result[key] = _read_sheet(wb[name]) if name in wb.sheetnames else {"headers": [], "rows": []}
    finally:
        wb.close()
    for row in result["contacts"]["rows"]:
        raw = row.get("Current Sponsors", "")
        row["sponsor_list"] = [s.strip() for s in raw.split(",") if s.strip()]
    return result
