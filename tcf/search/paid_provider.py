"""Paid SearchProvider implementations. Not used by default (Phase 1 targets $0 spend).

Switching to one of these is a one-line config change (search.provider: brave|serper) plus
an API key -- no other code needs to change because both implement the same SearchProvider
interface as the free ddgs provider.
"""
from __future__ import annotations

import logging
import time

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from tcf.cache import Cache
from tcf.config import resolve_api_key
from tcf.models import SearchResult
from tcf.search.base import SearchProvider

logger = logging.getLogger(__name__)


class BraveSearchProvider(SearchProvider):
    ENDPOINT = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, cfg: dict, cache: Cache | None = None):
        super().__init__(cfg)
        self.cache = cache
        self.api_key = resolve_api_key(cfg, "brave")
        self.ttl_hours = cfg.get("search", {}).get("cache_ttl_hours", 168)
        if not self.api_key:
            raise RuntimeError("Brave search selected but no API key set (config.yaml or BRAVE_API_KEY env var)")

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        if self.cache is not None:
            cached = self.cache.get_search_results(query, self.ttl_hours)
            if cached is not None:
                return [SearchResult(query=query, **r) for r in cached]

        data = self._get(query, max_results)
        results = [
            SearchResult(query=query, url=r["url"], title=r.get("title", ""), snippet=r.get("description", ""))
            for r in data.get("web", {}).get("results", [])
        ]
        if self.cache is not None:
            self.cache.set_search_results(
                query, [{"url": r.url, "title": r.title, "snippet": r.snippet} for r in results]
            )
        return results

    @retry(reraise=True, stop=stop_after_attempt(4), wait=wait_exponential(multiplier=2, min=2, max=60))
    def _get(self, query: str, max_results: int) -> dict:
        resp = requests.get(
            self.ENDPOINT,
            headers={"X-Subscription-Token": self.api_key, "Accept": "application/json"},
            params={"q": query, "count": max_results},
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()


class SerperSearchProvider(SearchProvider):
    ENDPOINT = "https://google.serper.dev/search"

    def __init__(self, cfg: dict, cache: Cache | None = None):
        super().__init__(cfg)
        self.cache = cache
        self.api_key = resolve_api_key(cfg, "serper")
        self.ttl_hours = cfg.get("search", {}).get("cache_ttl_hours", 168)
        if not self.api_key:
            raise RuntimeError("Serper search selected but no API key set (config.yaml or SERPER_API_KEY env var)")

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        if self.cache is not None:
            cached = self.cache.get_search_results(query, self.ttl_hours)
            if cached is not None:
                return [SearchResult(query=query, **r) for r in cached]

        data = self._post(query, max_results)
        results = [
            SearchResult(query=query, url=r.get("link", ""), title=r.get("title", ""), snippet=r.get("snippet", ""))
            for r in data.get("organic", [])
        ]
        if self.cache is not None:
            self.cache.set_search_results(
                query, [{"url": r.url, "title": r.title, "snippet": r.snippet} for r in results]
            )
        return results

    @retry(reraise=True, stop=stop_after_attempt(4), wait=wait_exponential(multiplier=2, min=2, max=60))
    def _post(self, query: str, max_results: int) -> dict:
        resp = requests.post(
            self.ENDPOINT,
            headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
            json={"q": query, "num": max_results},
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()
