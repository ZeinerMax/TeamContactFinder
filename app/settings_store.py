"""App settings (API key, default model, shared password) kept in app_data/settings.json."""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

from app import auth, models_catalog

MIN_PASSWORD_LENGTH = 8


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

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)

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
        self._save(data)

    # --- shared password ---
    def has_password(self) -> bool:
        return bool(self.load().get("password_hash"))

    def set_password(self, password: str) -> None:
        if len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"The password must be at least {MIN_PASSWORD_LENGTH} characters long.")
        if len(password) > auth.MAX_PASSWORD_LENGTH:
            raise ValueError(f"The password can be at most {auth.MAX_PASSWORD_LENGTH} characters long.")
        data = self.load()
        data["password_hash"] = auth.hash_password(password)
        data.setdefault("session_secret", secrets.token_hex(32))
        self._save(data)

    def check_password(self, password: str) -> bool:
        stored = self.load().get("password_hash")
        return bool(stored) and auth.verify_password(password, stored)

    def session_key(self) -> bytes:
        """Signing key for session cookies; changes when the password changes."""
        data = self.load()
        return (data.get("session_secret", "") + data.get("password_hash", "")).encode("utf-8")
