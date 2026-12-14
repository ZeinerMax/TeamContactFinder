"""App settings (API key, default model) kept in app_data/settings.json."""
from __future__ import annotations

import json
import os
from pathlib import Path

from app import models_catalog


class SettingsStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def api_key(self) -> str | None:
        env = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if env:
            return env
        return self.load().get("api_key") or None

    def model(self) -> str:
        m = self.load().get("model")
        return m if m and models_catalog.is_known(m) else models_catalog.DEFAULT_MODEL

    def update(self, api_key: str | None = None, model: str | None = None) -> None:
        if model is not None and not models_catalog.is_known(model):
            raise ValueError(f"Unknown model: {model}")
        data = self.load()
        if api_key is not None:
            data["api_key"] = api_key.strip()
        if model is not None:
            data["model"] = model
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")
