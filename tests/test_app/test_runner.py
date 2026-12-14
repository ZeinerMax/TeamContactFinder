import sys
import time

import pytest

from app.runner import RunBusy, RunManager, parse_line


def test_parse_line_variants():
    assert parse_line("2026-12-14 10:00:00,1 INFO tcf: Added sc-zell.at (High)") == {
        "type": "added", "domain": "sc-zell.at", "confidence": "High"}
    assert parse_line("2026-12-14 10:00:00,1 INFO tcf: Skipped https://x.at/: government site") == {
        "type": "skipped", "url": "https://x.at/", "reason": "government site"}
    assert parse_line("  - sc-zell.at  (https://sc-zell.at/)") == {
        "type": "candidate", "domain": "sc-zell.at", "url": "https://sc-zell.at/"}
    assert parse_line("") is None
    assert parse_line("   ") is None
    assert parse_line("Teams processed this run: 3") == {"type": "log", "text": "Teams processed this run: 3"}


def _wait(rm, run_id, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        events, done = rm.events(run_id)
        if done:
            return events
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_run_manager_streams_utf8_and_finishes(tmp_path):
    finished = []
    rm = RunManager(tmp_path, on_finish=lambda *a: finished.append(a))
    rm.cmd_prefix = [sys.executable, "-c", "print('x tcf: Added bäckerei.at (Medium)'); print('done')"]
    rm.start("r1", [], max_teams=5)
    events = _wait(rm, "r1")
    added = [e for e in events if e["type"] == "added"]
    assert added[0]["domain"] == "bäckerei.at" and added[0]["progress"] == [1, 5]
    assert events[-1] == {"type": "finished", "exit_code": 0, "added": 1}
    assert finished == [("r1", 0, 1)]
    assert not rm.is_running()


def test_events_since_index(tmp_path):
    rm = RunManager(tmp_path)
    rm.cmd_prefix = [sys.executable, "-c", "print('a'); print('b')"]
    rm.start("r2", [], max_teams=1)
    all_events = _wait(rm, "r2")
    later, done = rm.events("r2", since=1)
    assert later == all_events[1:] and done


def test_second_start_raises_busy(tmp_path):
    rm = RunManager(tmp_path)
    rm.cmd_prefix = [sys.executable, "-c", "import time; time.sleep(2)"]
    rm.start("r3", [], max_teams=1)
    with pytest.raises(RunBusy, match="A search is already running"):
        rm.start("r4", [], max_teams=1)
    _wait(rm, "r3")
