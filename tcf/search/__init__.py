from tcf.search.base import SearchProvider
from tcf.search.ddgs_provider import DdgsSearchProvider


def get_search_provider(cfg: dict, cache=None) -> SearchProvider:
    provider_name = cfg.get("search", {}).get("provider", "ddgs")
    if provider_name == "ddgs":
        return DdgsSearchProvider(cfg, cache=cache)
    if provider_name in ("brave", "serper"):
        from tcf.search.paid_provider import BraveSearchProvider, SerperSearchProvider

        return (
            BraveSearchProvider(cfg, cache=cache)
            if provider_name == "brave"
            else SerperSearchProvider(cfg, cache=cache)
        )
    raise ValueError(f"Unknown search provider: {provider_name}")


__all__ = ["SearchProvider", "get_search_provider"]
