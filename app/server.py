"""HTTP API and static front end for the TeamContactFinder app."""
from __future__ import annotations

import datetime as dt
import json
import math
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable

import anthropic

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import auth, models_catalog
from app.hostcheck import is_allowed_host, same_origin
from app.history import HistoryEntry, HistoryStore, count_contacts
from app.interpreter import InterpretError, interpret
from app.runner import RunBusy, RunManager
from app.search_settings import SearchSettings, build_cli_args, safe_output_path
from app.settings_store import SettingsStore
from app.xlsx_reader import read_results

STATIC_DIR = Path(__file__).parent / "static"
SESSION_COOKIE = "tcf_session"
SESSION_DAYS = 30
PUBLIC_PATHS = {"/login", "/api/login", "/api/logout"}
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ConfigIn(BaseModel):
    api_key: str | None = None
    model: str | None = None


class LoginIn(BaseModel):
    password: str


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
               run_manager: RunManager | None = None,
               allowed_hosts: Iterable[str] = ()) -> FastAPI:
    project_dir, data_dir = Path(project_dir), Path(data_dir)
    settings = SettingsStore(data_dir / "settings.json")
    history = HistoryStore(data_dir / "history.json", project_dir)
    history.mark_interrupted()
    history.import_existing_xlsx()
    runs = run_manager or RunManager(project_dir)
    extra_hosts = list(allowed_hosts)
    throttle = auth.LoginThrottle()
    login_lock = threading.Lock()  # check, verify and record as one step, so parallel guesses cannot beat the limit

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
    app.state.runs = runs

    @app.exception_handler(RequestValidationError)
    async def readable_validation_error(request: Request, exc: RequestValidationError):
        parts = []
        for err in exc.errors():
            field = str(err.get("loc", ["?"])[-1]).replace("_", " ")
            parts.append(f"{field}: {err.get('msg', 'invalid value')}")
        return JSONResponse({"detail": "Please check the settings. " + "; ".join(parts)}, status_code=422)

    def is_logged_in(request: Request) -> bool:
        return auth.verify_token(settings.session_key(), request.cookies.get(SESSION_COOKIE, ""))

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        # 1. Host header: stops DNS rebinding (a foreign name pointing at this machine).
        if not is_allowed_host(host, extra_hosts):
            return JSONResponse({"detail": "Host not allowed"}, status_code=400)
        # 2. Origin: other websites open in the browser must not change settings or start runs.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and not same_origin(origin, host):
            return JSONResponse({"detail": "Cross-site request blocked"}, status_code=403)
        # 3. Shared password (only when one is set).
        path = request.url.path
        if settings.has_password() and path not in PUBLIC_PATHS and not path.startswith("/static/"):
            if not is_logged_in(request):
                if path.startswith("/api/"):
                    return JSONResponse({"detail": "Please log in"}, status_code=401)
                return RedirectResponse("/login", status_code=302)
        return await call_next(request)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def config_out() -> dict:
        return {"has_api_key": bool(settings.api_key()), "model": settings.model(), "models": models_catalog.MODELS,
                "auth_enabled": settings.has_password()}

    def entry_or_404(id: str) -> HistoryEntry:
        entry = history.get(id)
        if entry is None:
            raise HTTPException(404, "Search not found")
        return entry

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/login")
    def login_page():
        return FileResponse(STATIC_DIR / "login.html")

    @app.post("/api/login")
    def do_login(body: LoginIn, request: Request):
        client = request.client.host if request.client else "unknown"
        with login_lock:
            wait = throttle.blocked_for(client)
            if wait:
                minutes = max(1, math.ceil(wait / 60))
                raise HTTPException(429, f"Too many attempts. Try again in {minutes} minute{'s' if minutes != 1 else ''}.")
            if not settings.has_password():
                return {"ok": True}
            if not settings.check_password(body.password):
                throttle.record_failure(client)
                raise HTTPException(401, "Wrong password")
            throttle.reset(client)
        response = JSONResponse({"ok": True})
        response.set_cookie(
            SESSION_COOKIE, auth.make_token(settings.session_key(), time.time() + SESSION_DAYS * 86400),
            max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
            secure=request.url.scheme == "https",
        )
        return response

    @app.post("/api/logout")
    def do_logout():
        response = JSONResponse({"ok": True})
        response.delete_cookie(SESSION_COOKIE)
        return response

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
            app.state.runs.start(run_id, build_cli_args(s, Path(output.name), dry_run=body.dry_run), max_teams=s.max_teams)
        except RunBusy as exc:
            if entry:
                history.remove(run_id)  # lost a double-click race: leave no trace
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
