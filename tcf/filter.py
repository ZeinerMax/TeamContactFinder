"""Turn raw search results into deduplicated crawl candidates.

Official team/club sites are kept. News, results pages, shops, aggregators and generic
directories are rejected outright. Federation/league directory pages are kept but flagged
as `is_directory=True` so the crawler follows them one level to find individual team sites,
instead of treating the federation page itself as a contact source.
"""
from __future__ import annotations

import logging

import tldextract

from tcf.models import Candidate, SearchResult

logger = logging.getLogger(__name__)


def registered_domain(url: str) -> str:
    ext = tldextract.extract(url)
    return f"{ext.domain}.{ext.suffix}" if ext.suffix else ext.domain


def classify_and_dedupe(
    results: list[SearchResult], cfg: dict
) -> tuple[list[Candidate], list[tuple[str, str]]]:
    """Returns (candidates, skipped) where skipped is [(url, reason), ...]."""
    filter_cfg = cfg.get("filter", {})
    blocklist = set(filter_cfg.get("blocklist_domains", []))
    reject_paths = filter_cfg.get("reject_path_keywords", [])
    directory_domains = set(filter_cfg.get("directory_domains", []))

    seen_domains: dict[str, Candidate] = {}
    skipped: list[tuple[str, str]] = []

    for r in results:
        if not r.url or not r.url.startswith("http"):
            skipped.append((r.url, "not a valid http(s) URL"))
            continue

        domain = registered_domain(r.url)
        if not domain:
            skipped.append((r.url, "could not resolve domain"))
            continue

        if domain in blocklist:
            skipped.append((r.url, f"blocklisted domain ({domain})"))
            continue

        path_lower = r.url.lower()
        rejected_path = next((kw for kw in reject_paths if kw in path_lower), None)
        if rejected_path:
            skipped.append((r.url, f"rejected path pattern ({rejected_path})"))
            continue

        is_directory = domain in directory_domains

        if domain in seen_domains:
            seen_domains[domain].source_queries.append(r.query)
            continue

        seen_domains[domain] = Candidate(
            domain=domain,
            url=r.url,
            title=r.title,
            source_queries=[r.query],
            is_directory=is_directory,
        )

    return list(seen_domains.values()), skipped
