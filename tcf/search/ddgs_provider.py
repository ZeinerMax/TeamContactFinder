"""Free default search provider, backed by the `ddgs` (DuckDuckGo) library."""
from __future__ import annotations

import logging
import time

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from tcf.cache import Cache
from tcf.models import SearchResult
from tcf.search.base import SearchProvider

logger = logging.getLogger(__name__)


class DdgsSearchProvider(SearchProvider):
    def __init__(self, cfg: dict, cache: Cache | None = None):
        super().__init__(cfg)
        self.cache = cache
        self.delay = cfg.get("search", {}).get("request_delay_seconds", 2.0)
        self.ttl_hours = cfg.get("search", {}).get("cache_ttl_hours", 168)

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        if self.cache is not None:
            cached = self.cache.get_search_results(query, self.ttl_hours)
            if cached is not None:
                logger.debug("Cache hit for query: %s", query)
                return [SearchResult(query=query, **r) for r in cached]

        raw_results = self._search_with_backoff(query, max_results)
        results = [
            SearchResult(
                query=query,
                url=r.get("href", r.get("url", "")),
                title=r.get("title", ""),
                snippet=r.get("body", r.get("description", "")),
            )
            for r in raw_results
        ]

        if self.cache is not None:
            self.cache.set_search_results(
                query,
                [{"url": r.url, "title": r.title, "snippet": r.snippet} for r in results],
            )

        time.sleep(self.delay)
        return results

    @retry(
        reraise=True,
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=2, min=2, max=60),
        retry=retry_if_exception_type(Exception),
    )
    def _search_with_backoff(self, query: str, max_results: int) -> list[dict]:
        from ddgs import DDGS
        from ddgs.exceptions import DDGSException

        try:
            with DDGS() as ddgs:
                return list(ddgs.text(query, max_results=max_results))
        except DDGSException as exc:
            logger.warning("ddgs error for query %r: %s -- retrying with backoff", query, exc)
            raise
