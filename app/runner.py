"""Runs main.py as a subprocess, one run at a time, and turns its output into events."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable

_ADDED = re.compile(r"tcf: Added (\S+) \((\w+)\)\s*$")
_SKIPPED = re.compile(r"tcf: Skipped (\S+?): (.*)$")
_CANDIDATE = re.compile(r"^\s+- (\S+)\s+\((\S+)\)\s*$")


def parse_line(line: str) -> dict | None:
    text = line.rstrip()
    if not text.strip():
        return None
    if m := _ADDED.search(text):
        return {"type": "added", "domain": m.group(1), "confidence": m.group(2)}
    if m := _SKIPPED.search(text):
        return {"type": "skipped", "url": m.group(1), "reason": m.group(2)}
    if m := _CANDIDATE.match(text):
        return {"type": "candidate", "domain": m.group(1), "url": m.group(2)}
    return {"type": "log", "text": text.strip()}


class RunBusy(Exception):
    pass


class _Run:
    def __init__(self, max_teams: int):
        self.max_teams = max_teams
        self.events: list[dict] = []
        self.added = 0
        self.done = False


class RunManager:
    def __init__(self, project_dir: Path, python_exe: str = sys.executable,
                 on_finish: Callable[[str, int, int], None] | None = None):
        self.project_dir = Path(project_dir)
        self.cmd_prefix = [python_exe, "main.py"]
        self.on_finish = on_finish
        self._lock = threading.Lock()
        self._runs: dict[str, _Run] = {}
        self._current: str | None = None

    def is_running(self) -> bool:
        with self._lock:
            return self._current is not None

    def start(self, run_id: str, cli_args: list[str], max_teams: int) -> None:
        with self._lock:
            if self._current is not None:
                raise RunBusy("A search is already running")
            run = _Run(max_teams)
            self._runs[run_id] = run
            self._current = run_id
        try:
            proc = subprocess.Popen(
                self.cmd_prefix + cli_args, cwd=self.project_dir,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"},
                encoding="utf-8", errors="replace", bufsize=1,
            )
        except OSError as exc:
            self._finish(run_id, run, -1, f"Could not start the finder: {exc}")
            return
        threading.Thread(target=self._pump, args=(run_id, run, proc), daemon=True).start()

    def _append(self, run: _Run, event: dict) -> None:
        with self._lock:
            run.events.append(event)

    def _pump(self, run_id: str, run: _Run, proc: subprocess.Popen) -> None:
        for chunk in proc.stdout:
            for line in chunk.split("\r"):  # tqdm redraws with \r
                event = parse_line(line)
                if event is None:
                    continue
                if event["type"] == "added":
                    run.added += 1
                    event["progress"] = [run.added, run.max_teams]
                self._append(run, event)
        self._finish(run_id, run, proc.wait())

    def _finish(self, run_id: str, run: _Run, exit_code: int, error: str = "") -> None:
        if error:
            self._append(run, {"type": "log", "text": error})
        if self.on_finish:
            try:
                self.on_finish(run_id, exit_code, run.added)
            except Exception as exc:  # never leave the run stuck as "running"
                self._append(run, {"type": "log", "text": f"Could not save the result: {exc}"})
        with self._lock:
            run.events.append({"type": "finished", "exit_code": exit_code, "added": run.added})
            run.done = True
            self._current = None

    def events(self, run_id: str, since: int = 0) -> tuple[list[dict], bool]:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return [], True
            return list(run.events[since:]), run.done
