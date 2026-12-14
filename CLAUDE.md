# TeamContactFinder: project summary

Python CLI that finds sports teams via web search, crawls their sites, and writes contacts and sponsor info to an Excel file. Phase 1 is data collection only. It never sends anything. Details are in `README.md`.

## Run it
```
cd C:\VS\Claude\TeamContactFinder
venv\Scripts\python.exe main.py "<phrase>" --country <Country> --max-teams 30 --output <name>.xlsx [--regions "A,B,C"] [--seed-urls "url1,url2"] [--language de|en|cs] [--dry-run] [--resume] [--headless-browser]
```
Phrase, country and regions are given per run. Nothing is hardcoded to a sport or city. Tests: `venv\Scripts\python.exe -m pytest -q` (13 pass).

## Layout
- `main.py`: CLI, pipeline (queries, search, filter, crawl, extract, export), `build_contact_row`.
- `config.yaml`: every tunable: search settings, crawl keywords, role keywords, `blocklist_domains`, `directory_domains`, `sponsor_junk_terms`, `major_sponsor_brands`, country languages.
- `tcf/query_gen.py`: builds localized queries. Default regions per country are in `REGIONS`; `--regions` overrides them.
- `tcf/search/`: the search provider (ddgs by default; brave and serper are optional).
- `tcf/filter.py`: rejects blocklisted domains and bad URL paths; follows federation/directory sites one level.
- `tcf/crawl.py`: polite fetcher (robots.txt, delays, retries, cache).
- `tcf/extract.py`: managers, emails, socials, `extract_sponsors`, `assess_sponsors`, fit notes.
- `tcf/export.py`: Excel output (Contacts, Skipped, Run Log sheets). `checkpoint()` saves after every team.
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

## Run history
- `results.xlsx`: Austria mountainbike, 14 teams (older, no sponsor assessment columns).
- `switzerland_slalom.xlsx`: Switzerland slalom skiing, 6 rows, mostly regional associations and ski-mountaineering groups rather than race teams. Low yield; a re-run with club-oriented queries is the suggested next step.

## Ideas not yet done
- Club-oriented query vocabulary for Swiss and German ski racing.
- Drop 404 and empty-title pages in the filter.
- Make `fit_notes` wording configurable.

- `switzerland_slalom_funded_only.xlsx`: 6 Swiss ski clubs/regional associations that list sponsors (filtered by hand from `switzerland_slalom_funded.xlsx`). `--seed-urls` crawls given sites directly, skipping search. `--regions` and the sponsor-assessment wiring in `build_contact_row` were re-added to `main.py` on 2026-10-07 (they were documented but missing).
