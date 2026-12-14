"""Shared data structures passed between pipeline stages."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Confidence(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


@dataclass
class SearchResult:
    query: str
    url: str
    title: str
    snippet: str


@dataclass
class Candidate:
    """A deduplicated site that search/filter decided is worth crawling."""
    domain: str
    url: str
    title: str = ""
    source_queries: list[str] = field(default_factory=list)
    is_directory: bool = False  # federation/league page: follow, don't extract contacts from it


@dataclass
class Person:
    name: str
    role: str


@dataclass
class EmailAddress:
    address: str
    is_generic: bool
    found_on_url: str


@dataclass
class ContactRow:
    team_name: str
    sport: str
    country: str
    city_region: str
    level_league: str
    website: str
    manager_name: str
    role_title: str
    personal_email: str
    generic_email: str
    best_lead: str
    instagram: str
    facebook: str
    linkedin: str
    sponsors: str
    source_urls: str
    date_collected: str
    confidence: Confidence
    fit_notes: str
    notes: str
    sponsor_count: int = 0
    sponsor_tier: str = ""
    partnership_chance: str = ""
    sponsor_assessment: str = ""


@dataclass
class SkippedEntry:
    url: str
    reason: str
    date_collected: str


@dataclass
class RunLogEntry:
    query: str
    date: str
    candidates_found: int
    teams_added: int
    errors: str
