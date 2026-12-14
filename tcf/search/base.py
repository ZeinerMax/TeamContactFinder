"""SearchProvider interface -- swap free/paid search with only a config change."""
from __future__ import annotations

from abc import ABC, abstractmethod

from tcf.models import SearchResult


class SearchProvider(ABC):
    def __init__(self, cfg: dict):
        self.cfg = cfg

    @abstractmethod
    def search(self, query: str, max_results: int) -> list[SearchResult]:
        """Return search results for a single query. Implementations handle their own
        rate-limit backoff; callers handle caching."""
        raise NotImplementedError
