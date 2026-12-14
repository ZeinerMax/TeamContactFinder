import pytest

from app import models_catalog
from app.settings_store import SettingsStore


def test_env_key_wins(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    SettingsStore(path).update(api_key="file-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "env-key")
    assert SettingsStore(path).api_key() == "env-key"


def test_file_key_used_without_env(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    path = tmp_path / "sub" / "settings.json"
    SettingsStore(path).update(api_key="k1")
    assert SettingsStore(path).api_key() == "k1"


def test_no_key_anywhere_is_none(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert SettingsStore(tmp_path / "settings.json").api_key() is None


def test_model_defaults_and_rejects_unknown(tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    assert store.model() == "claude-opus-5-5"
    store.update(model="claude-haiku-5-5")
    assert SettingsStore(tmp_path / "settings.json").model() == "claude-haiku-5-5"
    with pytest.raises(ValueError):
        store.update(model="gpt-x")


def test_fallback_flags():
    assert models_catalog.supports_fallback("claude-haiku-5-5") is False
    for m in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2"):
        assert models_catalog.supports_fallback(m) is True
    assert models_catalog.DEFAULT_MODEL == "claude-opus-5-5"
    assert models_catalog.is_known("claude-fable-5-2") and not models_catalog.is_known("x")
