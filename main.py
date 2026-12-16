"""TeamContactFinder CLI.

Example:
    python main.py "sponsored mountainbike teams" --country Austria --max-teams 25 --output results.xlsx

Phase 1 is data collection only -- this tool never sends anything. See README.md for
Phase 2 notes (automated outreach) and legal considerations before building that.
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from urllib.parse import urlparse

from tqdm import tqdm

from tcf.cache import Cache, cache_path_for_output
from tcf.config import load_config
from tcf.crawl import PoliteFetcher
from tcf.export import ExcelExporter, load_suppress_list
from tcf.extract import (
    compute_confidence,
    compute_fit_notes,
    detect_sport,
    extract_emails,
    extract_managers,
    extract_social_links,
    extract_sponsors,
    assess_sponsors,
    rank_personal_emails,
)
from tcf.filter import classify_and_dedupe
from tcf.models import Candidate, ContactRow, RunLogEntry, SkippedEntry
from tcf.query_gen import generate_queries
from tcf.search import get_search_provider

logger = logging.getLogger("tcf")

PAGE_PRIORITY = ["impressum", "contact", "about", "team", "sponsors"]


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="TeamContactFinder")
    p.add_argument("phrase", help='Search phrase, e.g. "sponsored mountainbike teams"')
    p.add_argument("--country", required=True, help="Country to search in, e.g. Austria")
    p.add_argument("--max-teams", type=int, default=30, help="Max number of new teams to add")
    p.add_argument("--output", default="results.xlsx", help="Output .xlsx file path")
    p.add_argument("--language", choices=["de", "en", "cs"], default=None,
                   help="Language for generated search queries (default: main language of the country)")
    p.add_argument("--regions", default=None, help="Comma-separated regions to widen queries, overriding defaults")
    p.add_argument("--seed-urls", default=None, help="Comma-separated team site URLs to crawl directly, skipping search")
    p.add_argument("--resume", action="store_true", help="Resume an interrupted run, skipping already-processed domains")
    p.add_argument("--headless-browser", action="store_true",
                   help="Enable Playwright fallback for JS-heavy sites (requires `pip install playwright` + `playwright install chromium`)")
    p.add_argument("--dry-run", action="store_true",
                   help="Run query generation + search + filtering only; print candidate teams, crawl/extract/write nothing")
    p.add_argument("--config", default=None, help="Path to config.yaml (default: bundled config.yaml)")
    return p.parse_args(argv)


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler("run.log", encoding="utf-8")],
    )


def homepage_url(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}/"


def crawl_site(fetcher: PoliteFetcher, candidate: Candidate, cfg: dict) -> dict[str, str]:
    """Returns {url: html} for homepage + a handful of priority pages, in crawl order."""
    page_keywords = cfg["crawl"]["page_keywords"]
    max_pages = cfg["crawl"]["max_pages_per_site"]

    home = homepage_url(candidate.url)
    html, _ = fetcher.fetch(home)
    if html is None:
        html, _ = fetcher.fetch(candidate.url)
        home = candidate.url
    if html is None:
        return {}

    fetched: dict[str, str] = {home: html}
    link_order: list[str] = []
    for key in PAGE_PRIORITY:
        for link in fetcher.discover_links(html, home, page_keywords.get(key, [])):
            if link not in link_order and link not in fetched:
                link_order.append(link)

    for link in link_order:
        if len(fetched) >= max_pages:
            break
        page_html, _ = fetcher.fetch(link)
        if page_html:
            fetched[link] = page_html

    # No personal email yet? Look harder before settling for info@: fetch more team/contact/
    # about pages (up to extra_pages_for_personal_email beyond the normal limit).
    extra = cfg["crawl"].get("extra_pages_for_personal_email", 6)
    generic_prefixes = cfg["extraction"]["generic_email_prefixes"]

    def has_personal() -> bool:
        return any(not e.is_generic for h in fetched.values() for e in extract_emails(h, "", generic_prefixes))

    if extra > 0 and not has_personal():
        extra_keys = ["team", "contact", "about", "impressum"]
        candidates = []
        for page in list(fetched.values()):
            for key in extra_keys:
                for link in fetcher.discover_links(page, home, page_keywords.get(key, [])):
                    if link not in fetched and link not in candidates:
                        candidates.append(link)
        for link in candidates[:extra]:
            page_html, _ = fetcher.fetch(link)
            if page_html:
                fetched[link] = page_html
                if has_personal():
                    break

    return fetched


def build_contact_row(
    candidate: Candidate, fetched: dict[str, str], cfg: dict, country: str, sport_hint: str
) -> ContactRow:
    extraction_cfg = cfg["extraction"]
    role_keywords = extraction_cfg["role_keywords"]
    generic_prefixes = extraction_cfg["generic_email_prefixes"]
    sponsor_keywords = extraction_cfg["sponsor_section_keywords"]
    region_list = cfg.get("regions_by_country", {})

    manager_name, role_title, manager_page_url = "", "", ""
    personal_email, generic_email = "", ""
    socials = {"instagram": "", "facebook": "", "linkedin": ""}
    sponsors: set[str] = set()
    all_text = ""
    personal_on_manager_page = False
    all_emails: list = []

    # Impressum/Kontakt are legally reliable for naming the responsible person; About/Team
    # pages sometimes contain full bylaws text where role words appear in unrelated
    # procedural sentences. Check pages in that trust order, not raw fetch order, so a
    # coincidental match on the homepage/About page can't pre-empt a real Impressum hit.
    page_keywords = cfg["crawl"]["page_keywords"]

    def page_rank(url: str) -> int:
        for rank, key in enumerate(PAGE_PRIORITY):
            if any(kw in url.lower() for kw in page_keywords.get(key, [])):
                return rank
        return len(PAGE_PRIORITY)

    for url, html in sorted(fetched.items(), key=lambda kv: page_rank(kv[0])):
        if not manager_name:
            managers = extract_managers(html, role_keywords)
            if managers:
                manager_name, role_title, manager_page_url = managers[0].name, managers[0].role, url

    for url, html in fetched.items():
        all_text += " " + html

        emails = extract_emails(html, url, generic_prefixes)
        all_emails.extend(emails)
        for e in emails:
            if e.is_generic and not generic_email:
                generic_email = e.address
            if not e.is_generic and url == manager_page_url:
                personal_on_manager_page = True

        for platform, link in extract_social_links(html).items():
            if link and not socials[platform]:
                socials[platform] = link

        sponsors.update(extract_sponsors(html, sponsor_keywords))

    # A personal address always wins over info@: prefer one matching the manager's name.
    ranked = rank_personal_emails(all_emails, manager_name, manager_page_url)
    if ranked:
        personal_email = ranked[0].address

    from bs4 import BeautifulSoup

    plain_text = BeautifulSoup(all_text, "lxml").get_text(" ")
    sport = detect_sport(sport_hint, plain_text)

    city_region = ""
    for region in region_list.get(country.lower(), []):
        if region.lower() in plain_text.lower():
            city_region = region
            break

    level_league = ""
    from tcf.extract import COMPETITIVE_LEVEL_KEYWORDS

    for kw in COMPETITIVE_LEVEL_KEYWORDS:
        if kw in plain_text.lower():
            level_league = kw.title()
            break

    best_lead = ""
    if not personal_email and not generic_email:
        contact_url = next((u for u in fetched if "kontakt" in u.lower() or "contact" in u.lower()), None)
        best_lead = contact_url or next((s for s in socials.values() if s), "") or homepage_url(candidate.url)

    manager_found = bool(manager_name)
    confidence = compute_confidence(manager_found, personal_on_manager_page)

    team_name = _guess_team_name(fetched, candidate.title)
    fit_notes = compute_fit_notes(sport, plain_text, len(sponsors))
    tier, chance, assessment = assess_sponsors(sorted(sponsors), extraction_cfg.get("major_sponsor_brands", []))

    return ContactRow(
        team_name=team_name,
        sport=sport,
        country=country,
        city_region=city_region,
        level_league=level_league,
        website=homepage_url(candidate.url),
        manager_name=manager_name,
        role_title=role_title,
        personal_email=personal_email,
        generic_email=generic_email,
        best_lead=best_lead,
        instagram=socials["instagram"],
        facebook=socials["facebook"],
        linkedin=socials["linkedin"],
        sponsors=", ".join(sorted(sponsors)),
        sponsor_count=len(sponsors),
        sponsor_tier=tier,
        partnership_chance=chance,
        sponsor_assessment=assessment,
        source_urls="; ".join(fetched.keys()),
        date_collected=dt.date.today().isoformat(),
        confidence=confidence,
        fit_notes=fit_notes,
        notes="",
    )


def _guess_team_name(fetched: dict[str, str], fallback: str) -> str:
    from bs4 import BeautifulSoup

    for html in fetched.values():
        soup = BeautifulSoup(html, "lxml")
        og = soup.find("meta", attrs={"property": "og:site_name"})
        if og and og.get("content"):
            return og["content"].strip()
        if soup.title and soup.title.string:
            return soup.title.string.strip()[:80]
        break
    return fallback or "Unknown"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    setup_logging()
    cfg = load_config(args.config) if args.config else load_config()
    # regions_by_country lives in query_gen for query generation; reuse here for city/region detection.
    from tcf.query_gen import REGIONS

    cfg["regions_by_country"] = REGIONS

    cache = Cache(cache_path_for_output(args.output))
    search_provider = get_search_provider(cfg, cache=cache)
    fetcher = PoliteFetcher(cfg, cache=cache, use_playwright=args.headless_browser)

    search_cfg = cfg.get("search", {})
    queries = generate_queries(
        args.phrase, args.country, args.language, max_variants=search_cfg.get("max_query_variants", 6),
        regions=[r.strip() for r in args.regions.split(",") if r.strip()] if args.regions else None,
    )
    logger.info("Generated %d queries: %s", len(queries), queries)

    all_results = []
    run_log_entries = []
    if args.seed_urls:
        from urllib.parse import urlparse
        from tcf.models import SearchResult
        for u in [x.strip() for x in args.seed_urls.split(",") if x.strip()]:
            all_results.append(SearchResult(query="seed", url=u, title="", snippet=""))
        queries = []
    for query in tqdm(queries, desc="Searching"):
        try:
            results = search_provider.search(query, max_results=search_cfg.get("max_results_per_query", 10))
            all_results.extend(results)
            run_log_entries.append(RunLogEntry(query, dt.date.today().isoformat(), len(results), 0, ""))
        except Exception as exc:
            logger.error("Search failed for query %r: %s", query, exc)
            run_log_entries.append(RunLogEntry(query, dt.date.today().isoformat(), 0, 0, str(exc)))

    candidates, skipped = classify_and_dedupe(all_results, cfg)

    directory_candidates = [c for c in candidates if c.is_directory]
    team_candidates = [c for c in candidates if not c.is_directory]
    for d in directory_candidates:
        html, _ = fetcher.fetch(d.url)
        if not html:
            continue
        external_links = fetcher.discover_external_links(html, d.url)
        from tcf.models import SearchResult

        synthetic = [SearchResult(query=f"directory:{d.domain}", url=link, title="", snippet="") for link in external_links]
        extra_candidates, extra_skipped = classify_and_dedupe(synthetic, cfg)
        team_candidates.extend(c for c in extra_candidates if not c.is_directory)
        skipped.extend(extra_skipped)

    # dedupe across directory-followed candidates too
    seen_domains: dict[str, Candidate] = {}
    for c in team_candidates:
        seen_domains.setdefault(c.domain, c)
    team_candidates = list(seen_domains.values())

    logger.info("Found %d candidate team sites after filtering (%d rejected)", len(team_candidates), len(skipped))

    if args.dry_run:
        print(f"\n[DRY RUN] {len(team_candidates)} candidate team sites found:\n")
        for c in team_candidates:
            print(f"  - {c.domain}  ({c.url})")
        print(f"\n{len(skipped)} rejected URLs (see Run Log reasons in logs/console above).")
        return 0

    exporter = ExcelExporter(args.output, cfg)
    suppress_emails, suppress_domains = load_suppress_list(cfg["export"]["suppress_list_file"])

    for url, reason in skipped:
        exporter.add_skipped(SkippedEntry(url, reason, dt.date.today().isoformat()))
        logger.info("Skipped %s: %s", url, reason)

    stats = {"processed": 0, "with_manager": 0, "with_email": 0, "skipped_existing": 0, "skipped_resume": 0}

    for candidate in tqdm(team_candidates, desc="Crawling teams"):
        if stats["processed"] >= args.max_teams:
            break
        if exporter.domain_already_recorded(candidate.domain):
            stats["skipped_existing"] += 1
            continue
        if args.resume and cache.is_domain_processed(candidate.domain):
            stats["skipped_resume"] += 1
            continue

        try:
            fetched = crawl_site(fetcher, candidate, cfg)
            if not fetched:
                exporter.add_skipped(SkippedEntry(candidate.url, "site unreachable", dt.date.today().isoformat()))
                logger.info("Skipped %s: %s", candidate.url, "site unreachable")
                cache.mark_domain_processed(candidate.domain, "unreachable")
                continue

            row = build_contact_row(candidate, fetched, cfg, args.country, args.phrase)

            if row.personal_email.lower() in suppress_emails or candidate.domain in suppress_domains:
                row.personal_email = ""
            if row.generic_email.lower() in suppress_emails:
                row.generic_email = ""

            exporter.add_contact_row(row)
            logger.info("Added %s (%s)", candidate.domain, getattr(row.confidence, "value", row.confidence))
            exporter.checkpoint()  # keep collected teams if the run is interrupted
            cache.mark_domain_processed(candidate.domain, "added")

            stats["processed"] += 1
            if row.manager_name:
                stats["with_manager"] += 1
            if row.personal_email or row.generic_email:
                stats["with_email"] += 1
        except Exception as exc:
            logger.error("Failed processing %s: %s", candidate.url, exc)
            exporter.add_skipped(SkippedEntry(candidate.url, f"error: {exc}", dt.date.today().isoformat()))
            logger.info("Skipped %s: %s", candidate.url, f"error: {exc}")
            cache.mark_domain_processed(candidate.domain, "error")

    for entry in run_log_entries:
        exporter.add_run_log(entry)
    exporter.finalize()
    cache.close()

    print("\n--- Run summary ---")
    print(f"Teams processed this run: {stats['processed']}")
    print(f"  with named manager/owner: {stats['with_manager']}")
    print(f"  with any email (personal or generic): {stats['with_email']}")
    print(f"Skipped (domain already in {args.output}): {stats['skipped_existing']}")
    if args.resume:
        print(f"Skipped (already processed, --resume): {stats['skipped_resume']}")
    print(f"Output written to: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
