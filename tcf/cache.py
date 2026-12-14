"""SQLite cache for fetched pages and search results, plus resume bookkeeping.

One cache DB per output file (cache_<output_basename>.sqlite) so different runs/outputs
don't collide. Reruns reuse cached pages/search results instead of refetching, and
--resume uses the processed_domains table to skip domains already handled this run.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
    url TEXT PRIMARY KEY,
    html TEXT,
    status_code INTEGER,
    fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS search_results (
    query TEXT PRIMARY KEY,
    results_json TEXT,
    fetched_at TEXT
);

CREATE TABLE IF NOT EXISTS processed_domains (
    domain TEXT PRIMARY KEY,
    processed_at TEXT,
    outcome TEXT
);
"""


class Cache:
    def __init__(self, db_path: str):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def get_page(self, url: str, ttl_hours: float | None = None) -> str | None:
        row = self.conn.execute(
            "SELECT html, fetched_at FROM pages WHERE url = ?", (url,)
        ).fetchone()
        if not row:
            return None
        html, fetched_at = row
        if ttl_hours is not None and _expired(fetched_at, ttl_hours):
            return None
        return html

    def set_page(self, url: str, html: str, status_code: int) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO pages (url, html, status_code, fetched_at) VALUES (?, ?, ?, ?)",
            (url, html, status_code, _now()),
        )
        self.conn.commit()

    def get_search_results(self, query: str, ttl_hours: float) -> list[dict] | None:
        row = self.conn.execute(
            "SELECT results_json, fetched_at FROM search_results WHERE query = ?", (query,)
        ).fetchone()
        if not row:
            return None
        results_json, fetched_at = row
        if _expired(fetched_at, ttl_hours):
            return None
        return json.loads(results_json)

    def set_search_results(self, query: str, results: list[dict]) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO search_results (query, results_json, fetched_at) VALUES (?, ?, ?)",
            (query, json.dumps(results), _now()),
        )
        self.conn.commit()

    def is_domain_processed(self, domain: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM processed_domains WHERE domain = ?", (domain,)
        ).fetchone()
        return row is not None

    def mark_domain_processed(self, domain: str, outcome: str) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO processed_domains (domain, processed_at, outcome) VALUES (?, ?, ?)",
            (domain, _now(), outcome),
        )
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _expired(timestamp_iso: str, ttl_hours: float) -> bool:
    fetched_at = datetime.fromisoformat(timestamp_iso)
    return datetime.now(timezone.utc) - fetched_at > timedelta(hours=ttl_hours)


def cache_path_for_output(output_path: str) -> str:
    base = Path(output_path).stem
    return str(Path(output_path).parent / f".cache_{base}.sqlite")
