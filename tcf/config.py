"""Loads config.yaml once and caches it."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

import yaml

DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.yaml")


@lru_cache(maxsize=4)
def load_config(path: str = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def resolve_api_key(cfg: dict[str, Any], provider: str) -> str:
    """API keys can come from config.yaml or an env var; env var wins."""
    env_var = f"{provider.upper()}_API_KEY"
    if os.environ.get(env_var):
        return os.environ[env_var]
    return cfg.get("search", {}).get("api_keys", {}).get(provider, "") or ""
