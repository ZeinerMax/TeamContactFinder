from types import SimpleNamespace

import anthropic
import httpx
import pytest

from app import interpreter
from app.interpreter import InterpretError, interpret
from app.search_settings import SearchSettings
from tcf.query_gen import REGIONS

GOOD = SearchSettings(title="Ski Vorarlberg", phrase="Skiclub Vorarlberg", country="Austria",
                      regions=["Vorarlberg"], language="de", max_teams=3, output_name="austria_ski_vorarlberg")


class FakeClient:
    def __init__(self, result=None, exc=None):
        self.calls = []
        outer = self

        class _Messages:
            def parse(self, **kwargs):
                outer.calls.append(kwargs)
                if exc:
                    raise exc
                return result

        self.beta = SimpleNamespace(messages=_Messages())


def ok(stop="end_turn", parsed=GOOD):
    return SimpleNamespace(stop_reason=stop, parsed_output=parsed)


def test_returns_parsed_settings():
    assert interpret("ski clubs in Vorarlberg", "claude-opus-5-5", FakeClient(ok())) == GOOD


def test_fallback_only_for_supported_models():
    c = FakeClient(ok())
    interpret("x", "claude-opus-5-5", c)
    assert c.calls[0]["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in c.calls[0]["betas"]
    assert c.calls[0]["model"] == "claude-opus-5-5"
    c = FakeClient(ok())
    interpret("x", "claude-haiku-5-5", c)
    assert "fallbacks" not in c.calls[0] and "betas" not in c.calls[0]


def test_refusal_raises():
    with pytest.raises(InterpretError, match="declined"):
        interpret("x", "claude-opus-5-5", FakeClient(ok(stop="refusal", parsed=None)))


def test_missing_parsed_output_raises():
    with pytest.raises(InterpretError):
        interpret("x", "claude-opus-5-5", FakeClient(ok(stop="max_tokens", parsed=None)))


def _req():
    return httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def test_api_error_raises():
    with pytest.raises(InterpretError, match="Could not reach Claude"):
        interpret("x", "claude-opus-5-5", FakeClient(exc=anthropic.APIConnectionError(request=_req())))
    auth = anthropic.AuthenticationError("bad", response=httpx.Response(401, request=_req()), body=None)
    with pytest.raises(InterpretError, match="API key was rejected"):
        interpret("x", "claude-opus-5-5", FakeClient(exc=auth))


def test_sentence_and_context_in_prompt():
    c = FakeClient(ok())
    interpret("youth ski racing in Tyrol", "claude-opus-5-5", c)
    assert "youth ski racing in Tyrol" in str(c.calls[0]["messages"])
    for word in ("de", "en", "cs"):
        assert f'"{word}"' in interpreter.SYSTEM_PROMPT
    for country in REGIONS:
        assert country.lower() in interpreter.SYSTEM_PROMPT.lower()


def test_unreadable_or_refused_output_raises_interpret_error():
    import pydantic
    try:
        SearchSettings.model_validate_json("I can't help with that.")
    except pydantic.ValidationError as exc:
        err = exc
    with pytest.raises(InterpretError, match="could not be read"):
        interpret("x", "claude-opus-5-5", FakeClient(exc=err))


def test_any_other_sdk_error_raises_interpret_error():
    with pytest.raises(InterpretError):
        interpret("x", "claude-opus-5-5", FakeClient(exc=anthropic.AnthropicError("boom")))
