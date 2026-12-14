# TeamContactFinder App: Design

Date: 2026-12-14
Status: approved and implemented 2026-12-14 (merged in PR #1, https://github.com/ZeinerMax/TeamContactFinder/pull/1)

## Intent

TeamContactFinder only runs as a command line tool from VS Code. To use it you have to remember the flags, and every result sits in its own Excel file with nothing listing them. The user wants a proper app:

- One big search box where they describe in plain words what teams they want.
- Claude (through their own Anthropic API key) turns that sentence into the finder's settings.
- The **existing finder** does the actual searching and crawling, unchanged.
- Past searches are listed on the left. Each one opens its results as tables in the app and can be downloaded as Excel.
- No VS Code is needed. The app starts with a double-click.

## Goals

- Plain-language search that is turned into settings the user can check and edit before a run starts.
- Live progress during a run, which takes several minutes.
- A history of every search, including the three Excel files that already exist.
- Results shown as tables: Contacts, Skipped, Run log. Download as the same `.xlsx` the CLI writes today.
- The CLI keeps working exactly as before.

## Non-goals

- Claude does **not** do the searching or crawling, and does not read team websites. The finder does that, as now.
- No outreach or sending. Phase 1 rules from the README still apply.
- No hosting online or multi-user access. It runs on this one computer.
- No editing contact rows inside the app. Use Excel for that.

## Anti-goals (a failure even if it works)

- Changing how the finder searches, filters or extracts, or what goes into the Excel file.
- Starting a multi-minute crawl without the user seeing and confirming the settings first.
- The API key ending up in a file that gets shared or committed.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | **Local web app.** A small Python server in the project folder, opened in the browser by a double-click shortcut. | Matches the approved mockup exactly. Uses the same Python and venv as the finder. Can later be wrapped in its own window (B) without a rewrite. |
| B | A wrapped in a desktop window (pywebview) | Looks more like "software", but adds a Windows-specific dependency. Deferred, easy to add later. |
| C | Streamlit dashboard | Quickest to build, but has its own look instead of the mockup, and handles long runs with a live log badly. |
| — | Hosted online | Not possible. The crawler must run locally and write local files. |

The user handed over the "how". A was my pick and they agreed by moving on to the build.

## The screens (approved mockup: `.superpowers/brainstorm/.../layout-v2.html`)

One window, sidebar on the left, work area in the middle.

**Sidebar:** a "+ New search" button and the list of past searches, newest first. Each entry shows a short title, its team count and date, plus a status dot (done, running, failed). Clicking one opens its results.

**1. Start screen:** a centred heading, the big search box with a Search button, and 3 example searches as clickable chips that fill the box.

**2. Settings check and run:**
- Your sentence is shown at the top.
- Below it is a card with the settings Claude chose, every field editable: search phrase, country, regions, language (de / en / cs / auto), max teams, output file name.
- Buttons: **Preview candidates only** (runs the finder with `--dry-run` and lists the candidate sites) and **Run search**.
- While a run is going: a progress bar showing "N of max teams", and a live list showing each team added (with its confidence) or skipped (with the reason).
- The sidebar entry shows "running".

**3. Results:**
- A title with the team count, and a **Download Excel** button.
- Tabs: Contacts (n), Skipped (n), Run log.
- The Contacts table shows Team, Region, Manager / role, Email, and **Sponsors**. The Sponsors column shows the first 3 sponsors as tags plus "+N" for the rest. The user asked for this instead of the Chance and Confidence columns.
- Clicking a row opens a detail panel with all 24 columns. Chance, confidence, socials, sources and fit notes live there.

Smaller states the builder must cover: no API key set yet (the search box points to Settings), Claude call failed, finder run failed (the error shown in the log area and the entry marked failed), and an empty history.

## How it works (decided)

- **Runs the existing CLI as a subprocess:** `venv\Scripts\python.exe main.py <phrase> --country ... --output <file>.xlsx [--regions] [--language] [--max-teams] [--dry-run]`, with the project folder as the working directory. This isolates the finder and keeps the CLI the single source of truth.
- **Progress** comes from the subprocess output. The finder doesn't log anything per team today, so add one log line per team (`Added <domain> (<confidence>)` / `Skipped <url>: <reason>`) in `main.py`. This is a logging-only change with no behaviour change. Progress = teams added / max teams.
- **Claude's job is one structured-output call:** the sentence goes in, settings JSON comes out (`phrase`, `country`, `regions[]`, `language` or null, `max_teams`, `output_name`, `title`). The prompt gives Claude the allowed languages, the countries that have default regions (`tcf/query_gen.py` REGIONS) and the vocabulary hints in CLAUDE.md (for example "Skiclub", "Rennteam", "Nachwuchs" work better than generic English). The output file name must be new, because the finder appends to an existing file and dedupes by domain. The app adds a suffix if the name already exists.
- **Model is switchable (user request):** the user wants to try models and compare. A model dropdown sits in the Settings dialog: Claude Opus 5.5 (`claude-opus-5-5`, default), Claude Sonnet 5.5 (`claude-sonnet-5-5`), Claude Haiku 5.5 (`claude-haiku-5-5`) and Claude Fable 5.2 (`claude-fable-5-2`), each shown with a rough cost note. The list lives in one place in the code so it's easy to extend. The settings card shows a small "set up by <model>" line, with a quick dropdown to re-ask with another model for this search, and the history entry stores which model was used, so the user can compare results across models. Same call for every model: the official `anthropic` Python SDK, `client.messages.parse()` with a Pydantic schema. Server-side refusal fallback (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`) only for the models that support it: Opus 5.5, Sonnet 5.5, Fable 5.2. Haiku 5.5 has none, so its refusal just shows an error.
- **API key:** read from `ANTHROPIC_API_KEY` if set. Otherwise the user pastes it once in a small Settings dialog and it's saved to `app_data/settings.json`. `app_data/` stays out of any sharing or commits (a `.gitignore` is added).
- **History:** `app_data/history.json`. One entry per search: id, sentence, model used, settings, output file, title, status, created date, team count. On first launch, the existing `results.xlsx`, `switzerland_slalom.xlsx`, `switzerland_slalom_funded.xlsx` and `switzerland_slalom_funded_only.xlsx` are imported as entries, titled from the file name and their Run Log sheet.
- **Results** are read straight from the `.xlsx` with openpyxl every time, so the Excel file stays the source of truth. Older files without the sponsor columns show an empty Sponsors column.
- **Server:** FastAPI + uvicorn, bound to `127.0.0.1` only. Front end is plain HTML/CSS/JS with no build step, served by the same server. Live progress via Server-Sent Events.
- **Launcher:** `Start TeamContactFinder.bat` in the project folder starts the server with the venv's Python and opens the browser. The user can put a shortcut on the desktop.
- New dependencies: `fastapi`, `uvicorn`, `anthropic`, `pydantic` (added to `requirements.txt`).

## Constraints

- Windows 11, Python 3.12, existing `venv`.
- The folder is not a git repo. The CLI must keep working and its 13 tests must keep passing.
- Only one run at a time. The finder is polite and slow on purpose, and parallel runs would share rate limits. A second Run click while one is going is refused with a message.
- If the app is closed mid-run, the run's history entry is marked "interrupted" on next launch. The Excel file keeps everything written up to that point, because the finder checkpoints after every team. (Correction found in review: the finder did not actually checkpoint; `main.py` now calls `exporter.checkpoint()` after every added team.)

## Left to the builder

- Exact file layout inside a new `app/` folder, the API route names and the CSS details (follow the mockup).
- The wording of Claude's system prompt and the example chips.
- Whether the detail panel is a side drawer or expands under the row.
- Tests: unit tests for the settings schema/naming, the history store, the xlsx reader and the CLI argument builder. Claude calls are mocked in tests.
