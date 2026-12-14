"""Turns a plain-language request into SearchSettings with one Claude call."""
from __future__ import annotations

import anthropic
import pydantic

from app import models_catalog
from app.search_settings import SearchSettings
from tcf.query_gen import REGIONS


class InterpretError(Exception):
    """Message is safe to show to the user."""


def _regions_text() -> str:
    return "\n".join(f"- {country.title()}: {', '.join(regions)}" for country, regions in REGIONS.items())


SYSTEM_PROMPT = f"""You set up searches for TeamContactFinder, a tool that finds sports teams and clubs \
on the web, crawls their own websites, and records publicly listed manager contacts and sponsors.

The user describes in plain words which teams they want. Turn that into the tool's settings:

- phrase: the search phrase the tool expands into several web queries. Write it the way the teams \
describe themselves, in the local language: club words such as "Skiclub", "Rennteam", "Nachwuchs", \
"Verein", "Sportverein", "klub" work much better than generic English. Avoid wording that mainly \
surfaces brand shops, resorts, news or government pages. Keep it to a few words.
- country: the country in English (e.g. "Austria", "Switzerland", "Germany", "Czechia").
- regions: regions or cities the user named, spelled as locals write them (e.g. "Tirol", "Graubünden"). \
Leave empty to use the tool's defaults for the country. Countries with defaults:
{_regions_text()}
- language: one of "de", "en", "cs" for the generated queries, or null to use the country's main language. \
Only set it when the user asks for a language or the country's default would be wrong.
- max_teams: the number of teams the user asked for; 30 if they gave none.
- output_name: a short snake_case file name without extension, naming country, sport and any qualifier \
(e.g. "austria_youth_ski_tirol_salzburg").
- title: a 3-6 word label for the search history (e.g. "Youth ski racing, Tirol + Salzburg").

If the request leaves something open, pick the most sensible value; the user reviews and can edit every \
field before the search runs."""


def interpret(sentence: str, model: str, client) -> SearchSettings:
    kwargs = dict(
        model=model,
        max_tokens=8000,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": sentence}],
        output_format=SearchSettings,
    )
    if models_catalog.supports_fallback(model):
        kwargs["betas"] = ["server-side-fallback-2026-07-01"]
        kwargs["fallbacks"] = "default"
    try:
        response = client.beta.messages.parse(**kwargs)
    except anthropic.RateLimitError:
        raise InterpretError("Claude is busy, try again in a minute.")
    except anthropic.AuthenticationError:
        raise InterpretError("Your Anthropic API key was rejected. Check it in Settings.")
    except anthropic.APIConnectionError:
        raise InterpretError("Could not reach Claude. Check your internet connection.")
    except anthropic.APIStatusError as exc:
        raise InterpretError(f"Claude returned an error (status {exc.status_code}).")
    except pydantic.ValidationError:
        # parse() validates inside the SDK call: a refusal or cut-off answer lands here.
        raise InterpretError("Claude's answer could not be read (it may have declined). Try rewording it or another model.")
    except anthropic.AnthropicError:
        raise InterpretError("Something went wrong talking to Claude. Try again.")

    if response.stop_reason == "refusal":
        raise InterpretError("Claude declined this request. Try rewording it.")
    if response.parsed_output is None:
        raise InterpretError("Claude's answer could not be read. Try again or pick another model.")
    return response.parsed_output
