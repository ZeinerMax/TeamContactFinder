# TeamContactFinder App Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status:** Executed 2026-12-14 (all 7 tasks, plus a fix pass after the final review), merged in PR #1. Deviations are listed in the PR and in `CLAUDE.md` (App gotchas, Ideas not yet done). Checkboxes below were not ticked during execution.

**Goal:** A local browser app where the user types a plain-language request, Claude turns it into finder settings, the existing CLI runs, and past searches and their results can be browsed and downloaded.

**Architecture:** A FastAPI server in a new `app/` package, bound to 127.0.0.1. It calls Claude once per search for structured settings, runs `main.py` as a subprocess, streams its per-team log lines to the browser over Server-Sent Events, and reads results straight from the `.xlsx`. The front end is plain HTML/CSS/JS with no build step, laid out like the approved mockup.

**Tech Stack:** Python 3.12, FastAPI, uvicorn, anthropic SDK, pydantic, openpyxl (existing), pytest + httpx (FastAPI TestClient).

**Spec:** `docs/superpowers/specs/2026-12-14-desktop-app-design.md`. Mockup: `.superpowers/brainstorm/1387-1797258082/content/layout-v2.html`

## Global Constraints

- The CLI keeps working, and its existing 13 tests in `tests/test_extract.py` keep passing. The only change to `main.py` is added log lines.
- The server binds `127.0.0.1` only.
- Only one finder run at a time. A second start returns HTTP 409.
- Every search writes a **new** `.xlsx`. If the name exists, append `_2`, `_3`, and so on.
- The API key is read from `ANTHROPIC_API_KEY` first, then from `app_data/settings.json`. It is never sent to the browser. The browser only sees `has_api_key: bool`.
- Models (one list in `app/models_catalog.py`): `claude-opus-5-5` (default), `claude-sonnet-5-5`, `claude-haiku-5-5`, `claude-fable-5-2`. Refusal fallback (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`) only for Opus 5.5, Sonnet 5.5 and Fable 5.2.
- Languages allowed: `de`, `en`, `cs`, or none (auto).
- The subprocess is run with `venv\Scripts\python.exe` (that is, `sys.executable`), cwd = project root, env `PYTHONIOENCODING=utf-8`.
- `app_data/`, `venv/`, `*.sqlite`, `*.xlsx`, `.superpowers/` and `run.log` go in `.gitignore`. Result files hold contact data.

## Review Focus

1. **Older or partial workbooks:** a file has only a `Contacts` sheet, or no sponsor columns (`switzerland_slalom_funded_only.xlsx`, `results.xlsx`). Expected: tabs that don't exist show empty, and the Sponsors column is blank. No crash. Test in Task 4.
2. **Umlauts in subprocess output and sponsor names** (for example "Gebrüder Brawand AG"). Expected: shown correctly, not mojibake. Test in Task 5 (UTF-8 decode) and Task 4.
3. **Claude returns an unusable result** (refusal, or the call fails because of a bad key or no network). Expected: a readable error on the settings screen, and no run starts. Test in Task 3.
4. **The app is closed mid-run.** Expected: on next launch the entry shows "interrupted", and its partial results are still viewable. Test in Task 2.
5. **Run clicked twice, or a preview started while a run is going.** Expected: 409 with the message "A search is already running". Test in Task 5.

---

### Task 1: Project setup, model catalog, settings store

**Files:**
- Create: `.gitignore`, `app/__init__.py`, `app/models_catalog.py`, `app/settings_store.py`, `tests/app/__init__.py`, `tests/app/test_settings_store.py`
- Modify: `requirements.txt` (add `fastapi>=0.115`, `uvicorn>=0.30`, `anthropic>=0.70`, `pydantic>=2.7`, `httpx>=0.27`)

**Interfaces:**
- Produces:
  - `models_catalog.MODELS: list[dict]`, each `{"id": str, "label": str, "cost_note": str, "fallback": bool}`
  - `models_catalog.DEFAULT_MODEL = "claude-opus-5-5"`
  - `models_catalog.is_known(model_id: str) -> bool`
  - `models_catalog.supports_fallback(model_id: str) -> bool`
  - `settings_store.SettingsStore(path: Path)` with `.load() -> dict`, `.api_key() -> str | None` (env first), `.model() -> str` (default if unset or unknown), `.update(api_key: str | None = None, model: str | None = None) -> None`

- [ ] **Step 1:** `git init` in the project root, write `.gitignore` per Global Constraints, `pip install -r requirements.txt` into the venv, then commit the existing code: `git add -A && git commit -m "Baseline before app"`. Check `git status` first, so that no `.xlsx`, `.sqlite` or `venv` file is staged.
- [ ] **Step 2: Write the failing tests** in `tests/app/test_settings_store.py`:
  - `test_env_key_wins`: with monkeypatched `ANTHROPIC_API_KEY="env-key"` and the file holding `"file-key"`, `api_key() == "env-key"`
  - `test_file_key_used_without_env`: the env var is deleted, `update(api_key="k1")` is called, then `SettingsStore(path).api_key() == "k1"` on a fresh instance
  - `test_model_defaults_and_rejects_unknown`: `model() == "claude-opus-5-5"`. After `update(model="claude-haiku-5-5")` it is `"claude-haiku-5-5"`. `update(model="gpt-x")` raises `ValueError`
  - `test_fallback_flags`: `supports_fallback("claude-haiku-5-5") is False`, and it is True for opus, sonnet and fable
- [ ] **Step 3:** Run `venv\Scripts\python.exe -m pytest tests/app -q`. Expected: FAIL (ImportError).
- [ ] **Step 4:** Implement both modules. `update` writes JSON with `indent=2` and creates the parent dir. Cost notes are rough: Opus "~2–3¢ per search", Sonnet "~1¢", Haiku "<0.1¢", Fable "~5¢".
- [ ] **Step 5:** Run `venv\Scripts\python.exe -m pytest -q`. Expected: all pass, including the 13 existing tests.
- [ ] **Step 6:** Commit: `git add .gitignore requirements.txt app tests/app && git commit -m "App scaffolding: model catalog and settings store"`

### Task 2: Search settings, CLI arguments, history store

**Files:**
- Create: `app/search_settings.py`, `app/history.py`, `tests/app/test_search_settings.py`, `tests/app/test_history.py`

**Interfaces:**
- Produces:
  - `search_settings.SearchSettings(BaseModel)`: `title: str`, `phrase: str`, `country: str`, `regions: list[str]`, `language: Literal["de","en","cs"] | None`, `max_teams: int` (1–200), `output_name: str`
  - `search_settings.safe_output_path(output_name: str, project_dir: Path) -> Path`: makes the name filename-safe (letters, digits, `_`, `-`), adds `.xlsx`, and appends `_2`, `_3` and so on while the file exists
  - `search_settings.build_cli_args(s: SearchSettings, output_path: Path, dry_run: bool) -> list[str]`: everything after `main.py`
  - `history.HistoryEntry` (dataclass): `id: str`, `sentence: str`, `model: str | None`, `settings: dict | None`, `output_file: str`, `title: str`, `status: Literal["running","done","failed","interrupted","imported"]`, `created: str` (ISO date), `team_count: int`, `error: str = ""`
  - `history.HistoryStore(path: Path, project_dir: Path)` with `.list() -> list[HistoryEntry]` (newest first), `.get(id) -> HistoryEntry | None`, `.add(entry) -> None`, `.update(id, **fields) -> None`, `.import_existing_xlsx() -> int` (adds `imported` entries for project-root `*.xlsx` not yet in history, title from the file stem with `_` replaced by spaces, `team_count` = Contacts rows − 1, `created` = file mtime date; returns the count added), `.mark_interrupted() -> None` (every `running` becomes `interrupted`)

- [ ] **Step 1: Write the failing tests:**
  - `test_build_cli_args_full`: settings with regions `["Tirol","Salzburg"]`, language `"de"`, max 25, dry_run False → `["Skiclub Nachwuchs", "--country", "Austria", "--max-teams", "25", "--output", str(path), "--regions", "Tirol,Salzburg", "--language", "de"]`
  - `test_build_cli_args_minimal_dry_run`: no regions, language None, dry_run True → no `--regions` and no `--language`, ends with `"--dry-run"`
  - `test_safe_output_path_dedupes`: with `tmp/ski.xlsx` already present, `safe_output_path("ski", tmp).name == "ski_2.xlsx"`. Also `safe_output_path("Ski / Tirol!", tmp).name == "Ski_Tirol.xlsx"`
  - `test_max_teams_bounds`: `max_teams=0` raises `ValidationError`
  - `test_history_roundtrip_newest_first`: add two entries, the newer `created` comes first in `.list()` on a fresh store
  - `test_mark_interrupted`: a `running` entry becomes `interrupted` after `mark_interrupted()`, and a `done` entry is unchanged
  - `test_import_existing_xlsx`: create `tmp/switzerland_slalom.xlsx` with an openpyxl `Contacts` sheet (header + 2 rows). Import returns 1, the entry title is `"switzerland slalom"`, `team_count == 2`, status `imported`. A second import returns 0
- [ ] **Step 2:** Run `venv\Scripts\python.exe -m pytest tests/app -q`. Expected: the new tests FAIL.
- [ ] **Step 3:** Implement. The history file is JSON: `{"entries": [...]}`, written atomically (write to `.tmp`, then `os.replace`).
- [ ] **Step 4:** Run `venv\Scripts\python.exe -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git add app tests/app && git commit -m "Search settings, CLI args and history store"`

### Task 3: Claude interpreter

**Files:**
- Create: `app/interpreter.py`, `tests/app/test_interpreter.py`

**Interfaces:**
- Consumes: `SearchSettings`, `models_catalog.supports_fallback`
- Produces:
  - `interpreter.InterpretError(Exception)`: its message is safe to show the user
  - `interpreter.interpret(sentence: str, model: str, client) -> SearchSettings`: `client` is an `anthropic.Anthropic` (injected so tests can pass a fake)
  - `interpreter.SYSTEM_PROMPT: str`

- [ ] **Step 1: Write the failing tests** with a fake client object whose `beta.messages.parse(**kwargs)` records its kwargs and returns a stub with `stop_reason` and `parsed_output`:
  - `test_returns_parsed_settings`: the stub returns `stop_reason="end_turn"` and a valid `SearchSettings`, which `interpret` returns unchanged
  - `test_fallback_only_for_supported_models`: for `claude-opus-5-5` the kwargs include `fallbacks="default"` and `"server-side-fallback-2026-07-01"` in `betas`. For `claude-haiku-5-5` neither key is present
  - `test_refusal_raises`: `stop_reason="refusal"` → `InterpretError` with a message containing "declined"
  - `test_api_error_raises`: the fake raises `anthropic.APIConnectionError(request=httpx.Request("POST","https://x"))` → `InterpretError` containing "Could not reach Claude". An `anthropic.AuthenticationError` gives "API key was rejected"
  - `test_sentence_and_context_in_prompt`: the user message contains the sentence, and `SYSTEM_PROMPT` mentions `de`, `en`, `cs` and each country in `tcf.query_gen.REGIONS`
- [ ] **Step 2:** Run `venv\Scripts\python.exe -m pytest tests/app/test_interpreter.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. Call `client.beta.messages.parse(model=model, max_tokens=4000, system=SYSTEM_PROMPT, messages=[{"role":"user","content":sentence}], output_format=SearchSettings, **fallback_kwargs)`. First run `venv\Scripts\python.exe -c "import anthropic; print(anthropic.Client().beta.messages.parse)"` to confirm that the installed SDK has `beta.messages.parse`. If it doesn't, upgrade `anthropic`. The system prompt tells Claude its job (turn the request into TeamContactFinder settings); lists the allowed languages and the countries with default regions; gives the search-wording hints from CLAUDE.md (local-language club words like "Skiclub", "Rennteam", "Nachwuchs", "Verein"; avoid wording that surfaces brand sites and news); says max_teams defaults to 30 unless the user gives a number; says output_name is short snake_case naming country + sport + qualifier; and says title is a 3–6 word sidebar label. Catch `RateLimitError` → "Claude is busy, try again in a minute", then `AuthenticationError`, then `APIConnectionError`, then `APIStatusError` → "Claude returned an error (status N)".
- [ ] **Step 4:** Run `venv\Scripts\python.exe -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git add app tests/app && git commit -m "Claude interpreter for plain-language searches"`

### Task 4: Workbook reader

**Files:**
- Create: `app/xlsx_reader.py`, `tests/app/test_xlsx_reader.py`

**Interfaces:**
- Produces: `xlsx_reader.read_results(path: Path) -> dict` returning `{"contacts": {"headers": list[str], "rows": list[dict]}, "skipped": {...same shape}, "run_log": {...same shape}}`. A missing sheet gives `{"headers": [], "rows": []}`. Each contacts row also gets `"sponsor_list": list[str]` (from `Current Sponsors`, split on `", "`, stripped, empties dropped; `[]` if the column is missing). Cell values are converted to `str`, with `None` becoming `""`. The file is opened with `read_only=True, data_only=True` and closed after reading.

- [ ] **Step 1: Write the failing tests** (build the workbooks with openpyxl in `tmp_path`):
  - `test_reads_all_three_sheets`: a full workbook with the `Contacts` (using `tcf.export.CONTACTS_HEADERS`), `Skipped` and `Run Log` sheets → the row counts match, and `rows[0]["Team Name"]` is correct
  - `test_sponsor_list_split_with_umlauts`: `Current Sponsors = "Gebrüder Brawand AG, Intersport, "` → `sponsor_list == ["Gebrüder Brawand AG", "Intersport"]`
  - `test_contacts_only_old_headers`: only a `Contacts` sheet without a `Current Sponsors` column → `skipped` and `run_log` empty, `sponsor_list == []`
  - `test_missing_file_raises_filenotfound`
- [ ] **Step 2:** Run `venv\Scripts\python.exe -m pytest tests/app/test_xlsx_reader.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. Sheet names come from `tcf.export` (`contacts_sheet_name` and the others are config-driven, so read `config.yaml` via `tcf.config.load_config()["export"]` if those keys are there, otherwise fall back to `"Contacts"`, `"Skipped"` and `"Run Log"`).
- [ ] **Step 4:** Run `venv\Scripts\python.exe -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git add app tests/app && git commit -m "Workbook reader for results tables"`

### Task 5: Per-team log lines and run manager

**Files:**
- Modify: `main.py` (logging only)
- Create: `app/runner.py`, `tests/app/test_runner.py`

**Interfaces:**
- Produces:
  - Log lines in `main.py`, exact text: `logger.info("Added %s (%s)", candidate.domain, row.confidence)` after `exporter.add_contact_row`, and `logger.info("Skipped %s: %s", url, reason)` wherever a `SkippedEntry` is added (the filter loop, unreachable, error). `row.confidence` is an enum, so log its `.value` if `str()` would print the class name.
  - `runner.parse_line(line: str) -> dict | None`: `{"type":"added","domain":..,"confidence":..}`, `{"type":"skipped","url":..,"reason":..}`, `{"type":"candidate","domain":..,"url":..}` for dry-run lines `  - domain  (url)`, `{"type":"log","text":..}` for other non-empty lines. Matching is on the message part after `tcf: `, so the timestamp prefix doesn't matter.
  - `runner.RunBusy(Exception)`
  - `runner.RunManager(project_dir: Path, python_exe: str = sys.executable, on_finish: Callable[[str, int, int], None] | None = None)` with `.start(run_id: str, cli_args: list[str], max_teams: int) -> None` (raises `RunBusy`), `.is_running() -> bool`, `.events(run_id: str, since: int = 0) -> tuple[list[dict], bool]` (events from index `since`, and whether it's finished), `.cmd_prefix: list[str]` (default `[python_exe, "main.py"]`, overridable in tests). It reads the process output on a background thread. When the process ends it appends `{"type":"finished","exit_code":n,"added":k}` and calls `on_finish(run_id, exit_code, added)`. `added` events carry `"progress": [k, max_teams]`.

- [ ] **Step 1: Write the failing tests:**
  - `test_parse_line_variants`: `"2026-12-14 10:00:00 INFO tcf: Added sc-zell.at (High)"` → added/sc-zell.at/High. `"... tcf: Skipped https://x.at/: government site"` → skipped. `"  - sc-zell.at  (https://sc-zell.at/)"` → candidate. `""` → None
  - `test_run_manager_streams_utf8_and_finishes`: `cmd_prefix = [sys.executable, "-c", "print('x tcf: Added bäckerei.at (Medium)'); print('done')"]`, then start, then poll `events` until finished (timeout 10s) → it contains an added event with domain `bäckerei.at` and `progress == [1, 5]`, and the final event has `exit_code == 0`. `on_finish` was called with `(run_id, 0, 1)`
  - `test_second_start_raises_busy`: `cmd_prefix` runs `import time; time.sleep(2)`. A second `start` raises `RunBusy("A search is already running")`
  - `test_existing_cli_tests_still_pass`: no new test needed; this is Step 4's full run
- [ ] **Step 2:** Run `venv\Scripts\python.exe -m pytest tests/app/test_runner.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. Use `subprocess.Popen(cmd_prefix + cli_args, cwd=project_dir, stdout=PIPE, stderr=STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, encoding="utf-8", errors="replace", bufsize=1)`. Split tqdm's `\r` updates by treating `\r` as a line break. Guard the event list with a lock. Add the log lines to `main.py`.
- [ ] **Step 4:** Run `venv\Scripts\python.exe -m pytest -q`. Expected: all pass, including the 13 original tests.
- [ ] **Step 5:** Commit: `git add main.py app tests/app && git commit -m "Per-team progress log lines and run manager"`

### Task 6: HTTP API

**Files:**
- Create: `app/server.py`, `tests/app/test_server.py`

**Interfaces:**
- Consumes: everything above
- Produces: `server.create_app(project_dir: Path, data_dir: Path, client_factory: Callable[[str], Any] = anthropic.Anthropic-by-key, run_manager: RunManager | None = None) -> FastAPI`. At startup it calls `history.mark_interrupted()` and `history.import_existing_xlsx()`. Routes:
  - `GET /` → `app/static/index.html`. Static files are served at `/static`
  - `GET /api/config` → `{"has_api_key": bool, "model": str, "models": MODELS}`
  - `POST /api/config` body `{"api_key"?: str, "model"?: str}` → same as GET. 400 on an unknown model
  - `POST /api/interpret` body `{"sentence": str, "model"?: str}` → `{"settings": SearchSettings, "model": str}`. 400 `{"detail": "Add your Anthropic API key in Settings first"}` if there's no key. 502 with the `InterpretError` message on failure
  - `GET /api/history` → `[HistoryEntry...]`
  - `POST /api/searches` body `{"sentence", "model", "settings", "dry_run": bool}` → `{"run_id", "entry"|null}`. A real run creates a `running` history entry (output path from `safe_output_path`). A dry run uses `run_id = "preview-<uuid>"` and creates no entry. 409 `{"detail": "A search is already running"}` on `RunBusy`. `on_finish` sets the status to `done` (exit 0) or `failed`, with `team_count` from the reader
  - `GET /api/runs/{run_id}/events` → `text/event-stream`. Each event is `data: <json>\n\n`. It polls `events()` every 0.5 s and ends after `finished`
  - `GET /api/searches/{id}/results` → `read_results(...)`. 404 if the file is missing
  - `GET /api/searches/{id}/download` → `FileResponse` with the xlsx media type and the filename = the output file name

- [ ] **Step 1: Write the failing tests** using `fastapi.testclient.TestClient`, with tmp dirs, a fake client factory and a `RunManager` whose `cmd_prefix` prints one `Added` line:
  - `test_config_never_returns_key`: after POSTing `api_key="secret"`, the GET body has no `"secret"` anywhere and `has_api_key` is true
  - `test_interpret_without_key_400` (env var unset)
  - `test_interpret_error_502`: the fake raises `InterpretError("Could not reach Claude")` → 502 with that detail
  - `test_full_run_flow`: POST /api/searches (not a dry run) → read the SSE stream until `finished` → history shows `done`. Results 200 once the test has created the xlsx with openpyxl at the entry's `output_file` before polling, and download returns 200 with the right filename
  - `test_dry_run_creates_no_history_entry`
  - `test_second_run_409`
  - `test_startup_marks_interrupted_and_imports`: pre-seed `history.json` with a `running` entry and put an xlsx in project_dir → `/api/history` shows `interrupted` plus an `imported` entry
- [ ] **Step 2:** Run `venv\Scripts\python.exe -m pytest tests/app/test_server.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. Keep route handlers thin. The default `client_factory` is `lambda key: anthropic.Anthropic(api_key=key)`.
- [ ] **Step 4:** Run `venv\Scripts\python.exe -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git add app tests/app && git commit -m "HTTP API for the app"`

### Task 7: Front end and launcher

**Files:**
- Create: `app/static/index.html`, `app/static/app.css`, `app/static/app.js`, `app/__main__.py`, `Start TeamContactFinder.bat`
- Modify: `README.md` (short "Using the app" section), `CLAUDE.md` (layout line for `app/`)

**Interfaces:**
- Consumes: the Task 6 routes
- Produces: `python -m app` starts uvicorn on `127.0.0.1:8765`. If that port is taken it tries 8766–8775, then opens the browser at that URL via `webbrowser.open`. The `.bat` file: `cd /d "%~dp0"` then `venv\Scripts\python.exe -m app`

- [ ] **Step 1:** Build the three views from the mockup (`layout-v2.html`), with its colours and spacing:
  - **Sidebar:** + New search; history list with status dots (green done/imported, amber running, red failed, grey interrupted), title, "N teams · date"; a ⚙ Settings link at the bottom.
  - **Start view:** heading "What teams are you looking for?", the big search box (Enter submits), 3 example chips. If `has_api_key` is false, the box is disabled with the note "Add your Anthropic API key in Settings to start".
  - **Settings view:** the sentence; an editable card for every `SearchSettings` field (regions as comma text); "Set up by <model label>" with a dropdown that re-calls `/api/interpret` with the chosen model; buttons Preview candidates only / Run search; the progress bar (`progress[0]/progress[1]`) and the live list (✓ added with confidence, ✗ skipped with reason, candidates for a preview); errors (502/409) shown in a red box on this card.
  - **Results view:** title + "N teams" + Download Excel; tabs Contacts (n) / Skipped (n) / Run log; the Contacts table columns Team, Region, Manager / role, Email (personal, else generic, else Best Lead), Sponsors (first 3 `sponsor_list` items as tags + "+N"); a row click expands a detail panel listing all headers and their values below the row.
  - **Settings dialog:** API key field (password type; it only shows "saved" status, never the key) and a model dropdown with cost notes.
  - Clicking a running history entry opens the settings view with the live progress. When the run finishes it switches to results.
- [ ] **Step 2:** Start `venv\Scripts\python.exe -m app`. In the browser, check: the 4 existing files appear in history; one of them opens and shows its tabs, sponsor tags and the detail panel; Download returns the file; Settings saves a key and switches the model.
- [ ] **Step 3:** With a real key, run a small end-to-end search: "ski clubs in Vorarlberg, max 3 teams". Check that the settings appear, Preview lists candidates, Run shows live progress, the result opens, and the history entry shows the model. Try the model dropdown with Haiku on the same sentence.
- [ ] **Step 4:** Run `venv\Scripts\python.exe -m pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit: `git add app "Start TeamContactFinder.bat" README.md CLAUDE.md && git commit -m "App front end and launcher"`
