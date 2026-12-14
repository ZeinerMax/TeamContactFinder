# TeamContactFinder

Finds sports teams/clubs and collects **publicly listed** business contact details for
their team manager or owner, then writes the results to an Excel file.

**Phase 1 (this tool, now): data collection only.** It never sends anything. Outreach is
done by you, manually, using the Excel output. See [Phase 2](#phase-2-not-built-yet) below.

## Setup

Requires Python 3.10+.

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1          # PowerShell
pip install -r requirements.txt
```

Optional: JS-heavy site fallback (off by default, see `--headless-browser`):

```powershell
pip install playwright
playwright install chromium
```

## Using the app (no VS Code needed)

Double-click **`Start TeamContactFinder.bat`** in this folder (put a shortcut on your desktop if you like).
It opens the app in your browser; close the black window to stop it.

1. On first start, paste your Anthropic API key in **Settings** (or set `ANTHROPIC_API_KEY`). It is saved in
   `app_data/settings.json` -- don't share that folder. Pick the default Claude model there too.
2. Type what you're looking for in plain words, e.g. *youth ski racing clubs in Tirol with sponsors, 20 max*.
   Claude turns it into the finder's settings (phrase, country, regions, language, max teams, file name).
3. Check or edit the settings. **Preview candidates only** runs a dry run; **Run search** runs the finder.
   The "Set up by" dropdown re-asks a different Claude model, so you can compare them.
4. Results open as tables (Contacts, Skipped, Run log). Click a row for all columns. **Download Excel**
   gives you the same `.xlsx` the command line writes. Every search gets its own new file.

Past searches, including Excel files already in this folder, are listed on the left. The command line
below still works exactly as before. Install the app's extra packages once with `pip install -r requirements.txt`.

### Running it on a server for a few people

To let a small team use it over Tailscale from an always-on Windows computer (shared password, starts at boot), follow
[`docs/deploy-windows-laptop.md`](docs/deploy-windows-laptop.md). It is not meant for Vercel or other serverless hosting:
a search runs for minutes and the app keeps its history and Excel files on disk.

## Usage

```bash
python main.py "sponsored mountainbike teams" --country Austria --max-teams 30 --output results.xlsx
```

Flags:

| Flag | Default | Meaning |
|---|---|---|
| `--country` | *(required)* | Country to search in, e.g. `Austria` |
| `--max-teams` | 30 | Max number of **new** teams added this run |
| `--output` | `results.xlsx` | Output workbook. Reruns append + dedupe into it, never overwrite |
| `--language` | auto by country | Force query language: `de`, `en`, or `cs` |
| `--resume` | off | Skip domains already processed in a previous (interrupted) run |
| `--headless-browser` | off | Enable Playwright fallback for JS-heavy sites (needs `pip install playwright` + `playwright install chromium`) |
| `--dry-run` | off | Generate queries + search + filter only. Prints candidate team sites, crawls/extracts/writes nothing |

Use `--dry-run` first on a new search phrase/country to sanity-check query yield cheaply
before spending time crawling.

## What it does (pipeline)

1. **Query generation** (`tcf/query_gen.py`) -- turns your phrase into a handful of
   localized query variants (local language + English, plus Impressum/Kontakt and
   regional/city variants for broad phrases). Count is controlled by
   `search.max_query_variants` in `config.yaml` (default **6**, kept low on purpose for
   low-risk test runs -- raise it once yield looks good for your use case).
2. **Search** (`tcf/search/`) -- free DuckDuckGo search (`ddgs`) by default, behind a
   `SearchProvider` interface. Switch to Brave or Serper by changing one line in
   `config.yaml` (`search.provider: brave`) and setting an API key -- see
   [Switching search provider](#switching-search-provider).
3. **Filtering** (`tcf/filter.py`) -- rejects known non-team domains (social media,
   Wikipedia, shops, etc.) and news/results/shop URL paths, dedupes by registered domain.
   Federation/league directory domains (configured in `filter.directory_domains`) are
   followed one level to find individual team sites, not treated as contact sources
   themselves.
4. **Crawl** (`tcf/crawl.py`) -- polite fetcher: robots.txt respected, clear User-Agent,
   randomized 1-3s delay per domain, retries with backoff, request timeouts. Crawls up to
   `crawl.max_pages_per_site` pages per site (default 8), **Impressum/legal-notice pages
   first** (legally required in Austria/Germany to name the responsible person), then
   contact, about, team, sponsor pages.
5. **Extraction** (`tcf/extract.py`) -- rule-based, no paid API calls:
   - Manager/owner name + role, matched against DE/EN/CS role keywords
     (`config.yaml` -> `extraction.role_keywords`)
   - Emails: `mailto:` links, visible text, and common obfuscations
     (`name [at] domain [dot] tld`, `(at)`/`(dot)`, HTML entities). Classified as
     personal (likely belongs to a named person) vs. generic (`info@`, `office@`, etc.)
   - Social links (Instagram/Facebook/LinkedIn) -- **URLs only**, never scraped or logged in to
   - Current sponsors, from sponsor/partner sections and logo alt text
6. **Confidence scoring** per row: High (named manager + personal email on the same
   page), Medium (named manager, only a generic email or none), Low (team confirmed, no
   named manager).
7. **Export** (`tcf/export.py`) -- writes/appends to the `.xlsx` file described below.

Emails are **never guessed or constructed** -- only what's actually published is recorded.
If a manager is found with no email, the row's "Best Lead" column gets the most useful
public pointer instead (contact page URL, contact form URL, or a social profile link).

## Excel output

- **Contacts** sheet: one row per team-manager pair, with the columns specified in the
  project brief (Team Name, Sport, Country, ..., Confidence, Fit Notes, Notes). Frozen
  header row, column filters, clickable hyperlinks, wrapped Notes/Fit Notes.
- **Skipped** sheet: rejected URLs and why.
- **Run Log** sheet: query, date, result counts, errors.

The workbook is saved after every team, so an interrupted run keeps what it collected so far.

Reruns **append** new teams and **dedupe by registered domain** -- a domain already in
the workbook is never overwritten, even if this run finds additional details for it.
To refresh a specific team's row, delete it from the Contacts sheet and rerun.

## Switching search provider

Default is free `ddgs` (DuckDuckGo). To use a paid API instead:

1. In `config.yaml`, set `search.provider` to `brave` or `serper`.
2. Set the API key either in `config.yaml` (`search.api_keys.brave` / `.serper`) or as
   an environment variable (`BRAVE_API_KEY` / `SERPER_API_KEY` -- preferred, keeps the
   key out of the file).

No other code changes needed -- `tcf/search/base.py` defines the `SearchProvider`
interface both the free and paid implementations satisfy.

## Compliance / data handling

- Only business-context data **published by the team itself** is collected: name, role,
  work email. No private addresses, no personal phone numbers, nothing from behind a login.
- Instagram/Facebook/LinkedIn are **never scraped or logged into** -- only profile URLs
  found on the team's own public pages or in search results are recorded.
- Every row stores its source URL(s) and collection date.
- `suppress.csv`: list any email or domain here (one per line, `email,<address>` or
  `domain,<domain>`) and it will never be written to the output, even if found.

## Testing

```powershell
.\venv\Scripts\python.exe -m pytest tests/ -v
```

Tests cover the extractors against saved HTML fixtures in `tests/fixtures/`, including
German Impressum samples (Obmann, Geschäftsführer) and an obfuscated-email sample.
`tests/test_app/` covers the app: settings and history storage, the Claude call (with a fake
client, no real API calls), the workbook reader, the run manager and the HTTP API.

## Known limitations (Phase 1)

- Free `ddgs` search occasionally rate-limits or returns inconsistent results for
  non-English queries; caching + retry/backoff reduce but don't eliminate this.
- Filtering is domain/path-pattern based, not content-based -- some non-team sites that
  don't match the blocklist (niche magazines, directory/listing sites) can slip through
  as candidates and get crawled before extraction finds nothing useful there.
- Impressum/contact page structures vary a lot; the rule-based role-keyword matcher will
  miss unusual phrasing. This is exactly what the optional LLM extraction hook
  (`tcf/llm_extract.py`, off by default) is for in a later phase.
- Image-embedded emails (as opposed to text-obfuscated emails) are not read.
- JS-heavy sites are skipped unless `--headless-browser` is passed (requires installing
  Playwright separately).

## Phase 2 (not built yet)

Phase 2 would add automated outreach to the people found here. **This is explicitly out
of scope right now** -- `tcf/llm_extract.py` and the modular pipeline are structured so a
`send` module could be added later without restructuring, but no sending code exists.

Before building that: automated/cold email to named individuals in Austria likely
requires legal review -- unsolicited electronic communication rules (Austrian
Telecommunications Act §174 TKG) and GDPR (lawful basis for contacting individuals,
opt-out handling, data retention). Get that reviewed before Phase 2, not after.
