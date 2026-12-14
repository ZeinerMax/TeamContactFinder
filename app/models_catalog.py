"""The Claude models the app can use. Edit this one list to add or remove models."""
from __future__ import annotations

MODELS: list[dict] = [
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5", "cost_note": "~2-3¢ per search (default)", "fallback": True},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "cost_note": "~1¢ per search", "fallback": True},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5", "cost_note": "<0.1¢ per search, fastest", "fallback": False},
    {"id": "claude-fable-5-2", "label": "Claude Fable 5.2", "cost_note": "~5¢ per search, most capable", "fallback": True},
]

DEFAULT_MODEL = "claude-opus-5-5"


def _find(model_id: str) -> dict | None:
    return next((m for m in MODELS if m["id"] == model_id), None)


def is_known(model_id: str) -> bool:
    return _find(model_id) is not None


def supports_fallback(model_id: str) -> bool:
    m = _find(model_id)
    return bool(m and m["fallback"])


def label(model_id: str) -> str:
    m = _find(model_id)
    return m["label"] if m else model_id
