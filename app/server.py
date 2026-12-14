"""HTTP API and static front end for the TeamContactFinder app."""
from __future__ import annotations

import datetime as dt
import json
import time
import uuid
from pathlib import Path
from typing import Any, Callable

import anthropic
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import models_catalog
from app.history import HistoryEntry, HistoryStore, count_contacts
from app.interpreter import InterpretError, interpret
from app.runner import RunBusy, RunManager
from app.search_settings import SearchSettings, build_cli_args, safe_output_path
from app.settings_store import SettingsStore
from app.xlsx_reader import read_results

STATIC_DIR = Path(__file__).parent / "static"
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ConfigIn(BaseModel):
    api_key: str | None = None
    model: str | None = None


class InterpretIn(BaseModel):
    sentence: str
    model: str | None = None


class SearchIn(BaseModel):
    sentence: str
    model: str | None = None
    settings: SearchSettings
    dry_run: bool = False


def _default_client(key: str):
    return anthropic.Anthropic(api_key=key)


def create_app(project_dir: Path, data_dir: Path,
               client_factory: Callable[[str], Any] = _default_client,
               run_manager: RunManager | None = None) -> FastAPI:
    project_dir, data_dir = Path(project_dir), Path(data_dir)
    settings = SettingsStore(data_dir / "settings.json")
    history = HistoryStore(data_dir / "history.json", project_dir)
    history.mark_interrupted()
    history.import_existing_xlsx()
    runs = run_manager or RunManager(project_dir)

    def on_finish(run_id: str, exit_code: int, added: int) -> None:
        entry = history.get(run_id)
        if entry is None:  # preview runs have no history entry
            return
        path = project_dir / entry.output_file
        history.update(
            run_id,
            status="done" if exit_code == 0 else "failed",
            team_count=count_contacts(path) if path.exists() else added,
            error="" if exit_code == 0 else f"The finder stopped with an error (exit code {exit_code}).",
        )

    runs.on_finish = on_finish

    app = FastAPI(title="TeamContactFinder")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def config_out() -> dict:
        return {"has_api_key": bool(settings.api_key()), "model": settings.model(), "models": models_catalog.MODELS}

    def entry_or_404(id: str) -> HistoryEntry:
        entry = history.get(id)
        if entry is None:
            raise HTTPException(404, "Search not found")
        return entry

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/config")
    def get_config():
        return config_out()

    @app.post("/api/config")
    def set_config(body: ConfigIn):
        try:
            settings.update(api_key=body.api_key, model=body.model)
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        return config_out()

    @app.post("/api/interpret")
    def do_interpret(body: InterpretIn):
        key = settings.api_key()
        if not key:
            raise HTTPException(400, "Add your Anthropic API key in Settings first")
        model = body.model or settings.model()
        if not models_catalog.is_known(model):
            raise HTTPException(400, f"Unknown model: {model}")
        if not body.sentence.strip():
            raise HTTPException(400, "Describe which teams you are looking for")
        try:
            result = interpret(body.sentence.strip(), model, client_factory(key))
        except InterpretError as exc:
            raise HTTPException(502, str(exc))
        return {"settings": result.model_dump(), "model": model}

    @app.get("/api/history")
    def get_history():
        return [e.__dict__ for e in history.list()]

    @app.post("/api/searches")
    def start_search(body: SearchIn):
        if runs.is_running():
            raise HTTPException(409, "A search is already running")
        s = body.settings
        if body.dry_run:
            run_id = f"preview-{uuid.uuid4().hex[:8]}"
            output = safe_output_path(s.output_name, project_dir)
            entry = None
        else:
            run_id = uuid.uuid4().hex[:12]
            output = safe_output_path(s.output_name, project_dir)
            entry = HistoryEntry(
                id=run_id, sentence=body.sentence, model=body.model, settings=s.model_dump(),
                output_file=output.name, title=s.title, status="running",
                created=dt.datetime.now().isoformat(timespec="seconds"), team_count=0,
            )
            history.add(entry)
        try:
            runs.start(run_id, build_cli_args(s, Path(output.name), dry_run=body.dry_run), max_teams=s.max_teams)
        except RunBusy as exc:
            if entry:
                history.update(run_id, status="failed", error=str(exc))
            raise HTTPException(409, str(exc))
        return {"run_id": run_id, "entry": entry.__dict__ if entry else None}

    @app.get("/api/runs/{run_id}/events")
    def run_events(run_id: str):
        def stream():
            since = 0
            while True:
                events, done = runs.events(run_id, since)
                for e in events:
                    yield f"data: {json.dumps(e, ensure_ascii=False)}\n\n"
                since += len(events)
                if done:
                    if not events and since == 0:
                        yield 'data: {"type": "finished", "exit_code": -1, "added": 0}\n\n'
                    return
                time.sleep(0.5)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/api/searches/{id}/results")
    def results(id: str):
        entry = entry_or_404(id)
        try:
            return read_results(project_dir / entry.output_file)
        except FileNotFoundError:
            raise HTTPException(404, "The Excel file for this search is missing")

    @app.get("/api/searches/{id}/download")
    def download(id: str):
        entry = entry_or_404(id)
        path = project_dir / entry.output_file
        if not path.exists():
            raise HTTPException(404, "The Excel file for this search is missing")
        return FileResponse(path, media_type=XLSX_TYPE, filename=entry.output_file)

    return app
