# TeamContactFinder: project summary

Python CLI that finds sports teams via web search, crawls their sites, and writes contacts and sponsor info to an Excel file. Since 2026-12-14 there is also a browser app on top of it (`app/`, see below). Phase 1 is data collection only. It never sends anything. Details are in `README.md`. Repo: `ZeinerMax/TeamContactFinder` (public), branch `master`.

## Run it
```
cd C:\VS\Claude\TeamContactFinder
venv\Scripts\python.exe main.py "<phrase>" --country <Country> --max-teams 30 --output <name>.xlsx [--regions "A,B,C"] [--seed-urls "url1,url2"] [--language de|en|cs] [--dry-run] [--resume] [--headless-browser]
```
Phrase, country and regions are given per run. Nothing is hardcoded to a sport or city. Tests: `venv\Scripts\python.exe -m pytest -q` (58 pass: 13 extractor tests + 45 app tests in `tests/test_app/`).

App: double-click `Start TeamContactFinder.bat` (or `venv\Scripts\python.exe -m app`). Opens `http://127.0.0.1:8765/` (next free port up to 8775).

## Layout
- `main.py`: CLI, pipeline (queries, search, filter, crawl, extract, export), `build_contact_row`.
- `config.yaml`: every tunable: search settings, crawl keywords, role keywords, `blocklist_domains`, `directory_domains`, `sponsor_junk_terms`, `major_sponsor_brands`, country languages.
- `tcf/query_gen.py`: builds localized queries. Default regions per country are in `REGIONS`; `--regions` overrides them.
- `tcf/search/`: the search provider (ddgs by default; brave and serper are optional).
- `tcf/filter.py`: rejects blocklisted domains and bad URL paths; follows federation/directory sites one level.
- `tcf/crawl.py`: polite fetcher (robots.txt, delays, retries, cache).
- `tcf/extract.py`: managers, emails, socials, `extract_sponsors`, `assess_sponsors`, fit notes.
- `tcf/export.py`: Excel output (Contacts, Skipped, Run Log sheets). `checkpoint()` saves the workbook; `main.py` calls it after every added team (since 2026-12-14; before that nothing was saved until the end of a run).
- `tcf/cache.py`: one `.cache_<output-name>.sqlite` per output file.
- `suppress.csv`: emails and domains to blank out.
- `app/`: browser app (`python -m app` or `Start TeamContactFinder.bat`). FastAPI on 127.0.0.1; Claude (`app/interpreter.py`) turns a sentence into settings, `app/runner.py` runs `main.py` as a subprocess and parses its `Added`/`Skipped` log lines, `app/xlsx_reader.py` reads results. Data in `app_data/` (settings incl. API key, history). Models listed in `app/models_catalog.py`. Tests in `tests/test_app/`.

## Output columns (Contacts)
Team, sport, country, region, level, website, manager/role, personal and generic email, best lead, socials, **Current Sponsors, Sponsor Count, Funding Tier (est.), Partnership Chance, Sponsor Assessment**, sources, date, confidence, fit notes, notes.

Sponsor logic (`assess_sponsors`): 0 sponsors gives tier Unknown and chance Medium. A major brand in `major_sponsor_brands`, or 8 or more sponsors, gives tier High and chance Low-Medium. 4 to 7 sponsors gives Medium and High. 1 to 3 sponsors gives Low and High. These are rough rule-based signals from public logos, not real budget data.

## Known behaviour and gotchas
- The `.xlsx` is only appended to, and existing domains are never overwritten. Use a new `--output` name for each search. Files from before the sponsor columns have the old header set.
- Search is the weak point: ddgs surfaces sponsor brand sites, resorts, news and government pages. Fix this by adding to `blocklist_domains` in `config.yaml` and by better query wording (for example "Skiclub", "Rennteam", "Nachwuchs").
- The `Windows` console shows mojibake for umlauts. The Excel files themselves are fine.
- Some sites block the crawler through robots.txt. That is respected on purpose.
- A 404 page can slip through as a "team" (seen as a row named "Seite konnte nicht gefunden werden"). Not fixed yet.
- `fit_notes` still says "matches your sensor's target use case" for ski and bike sports.

## App (`app/`)
- `models_catalog.py`: the Claude models offered (Opus 5.5 default, Sonnet 5.5, Haiku 5.5, Fable 5.2) and which support the server-side refusal fallback (all but Haiku). Edit this one list to add models.
- `interpreter.py`: one `client.beta.messages.parse()` call turns the sentence into `SearchSettings` (`search_settings.py`). System prompt holds the query-wording hints and the countries with default regions.
- `runner.py`: runs `main.py` as a subprocess (one at a time) and parses its `Added <domain> (<confidence>)` / `Skipped <url>: <reason>` log lines and dry-run candidate lines into events.
- `server.py`: FastAPI routes, SSE progress, results from the `.xlsx` (`xlsx_reader.py`), history (`history.py`). Accepts only Host `127.0.0.1`/`localhost` and blocks cross-site POSTs.
- `static/`: plain HTML/CSS/JS front end (no build step). The open search is kept in the page address (`#s=<id>`).
- Data in `app_data/` (git-ignored): `settings.json` (API key, default model) and `history.json`. `ANTHROPIC_API_KEY` env var wins over the saved key.
- Every app search writes a new `.xlsx` in the project root (name gets `_2`, `_3` if taken). `.xlsx` files already in the root are imported into the history on start.
- Design and plan: `docs/superpowers/specs/2026-12-14-desktop-app-design.md`, `docs/superpowers/plans/2026-12-14-desktop-app.md`.

### Server mode (added 2026-12-14)
- `python -m app set-password` stores a scrypt hash + session secret in `app_data/settings.json`; login is enforced whenever a password is set (`app/auth.py`, cookie `tcf_session`, 5 wrong tries lock an address for 15 min). `python -m app --host 0.0.0.0 --port 8765 --no-browser --allowed-host <name>` refuses to start without a password.
- `app/hostcheck.py`: allowed Host headers are localhost, 127.0.0.1, `*.ts.net`, Tailscale IPs (100.64.0.0/10) and `--allowed-host`/`TCF_ALLOWED_HOSTS` names; Origin of non-GET requests must equal Host.
- `deploy/windows/`: `install-service.ps1` (restricts the folder's permissions because the task runs as SYSTEM, scheduled task at boot, firewall rule for the Tailscale adapter/range only, power settings; `run-server.bat` loops and restarts the app after a crash), `run-server.bat`, `update.bat`, `uninstall-service.ps1`. Checklist: `docs/deploy-windows-laptop.md`. The scripts were only syntax-checked on the dev PC; first real run is on the laptop.
- Design/plan: `docs/superpowers/specs/2026-12-14-server-mode-design.md`, `docs/superpowers/plans/2026-12-14-server-mode.md`.

### App gotchas
- The installed `anthropic` SDK is 2.x and uses `httpx2`, not `httpx` (an `httpx.Client` passed as `http_client` is rejected). Mock with `httpx2.MockTransport`.
- `parse()` validates inside the SDK call, so a refusal or cut-off answer raises `pydantic.ValidationError`; `interpreter.py` maps it to a readable message.
- Tests must use `TestClient(app, base_url="http://127.0.0.1:8765")`, because the default host `testserver` is rejected by the host check. When testing cookies, `c.cookies.clear()` before `c.cookies.set(...)`, or two cookies with the same name are sent.
- Keep files LF: the repo has `core.autocrlf=false`; Python writes on Windows default to CRLF and then the whole file shows as changed.
- The real Claude call had not been run against the live API at merge time (no key on the machine); the request shape was checked with a mock transport.

## Run history
- `results.xlsx`: Austria mountainbike, 14 teams (older, no sponsor assessment columns).
- `switzerland_slalom.xlsx`: Switzerland slalom skiing, 6 rows, mostly regional associations and ski-mountaineering groups rather than race teams. Low yield; a re-run with club-oriented queries is the suggested next step.
- `switzerland_slalom_funded.xlsx`: 72 rows, the wider Swiss run the next file was filtered from.
- `switzerland_slalom_funded_only.xlsx`: 6 Swiss ski clubs/regional associations that list sponsors (filtered by hand from `switzerland_slalom_funded.xlsx`). `--seed-urls` crawls given sites directly, skipping search. `--regions` and the sponsor-assessment wiring in `build_contact_row` were re-added to `main.py` on 2026-10-07 (they were documented but missing).

## Ideas not yet done
- Club-oriented query vocabulary for Swiss and German ski racing.
- Drop 404 and empty-title pages in the filter.
- Make `fit_notes` wording configurable.
- App, deferred from the 2026-12-14 review: a search phrase starting with `-` is read as an option by argparse (put `--` before the phrase); Preview still creates `.cache_<name>.sqlite` and appends to `run.log`; a damaged `history.json` entry stops the app from starting and `settings.json` is not written atomically; if the app is killed from Task Manager the finder subprocess keeps running.
- Optional: wrap the app in its own desktop window (pywebview), which the design left for later.
