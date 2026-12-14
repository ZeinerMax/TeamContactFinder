"""Search settings Claude fills in, and how they become CLI arguments for main.py."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class SearchSettings(BaseModel):
    title: str = Field(description="3-6 word label for the history sidebar")
    phrase: str = Field(description="Search phrase passed to the finder")
    country: str = Field(description="Country to search in, in English, e.g. Austria")
    regions: list[str] = Field(default_factory=list, description="Regions/cities to widen queries; empty for country defaults")
    language: Literal["de", "en", "cs"] | None = Field(default=None, description="Query language, or null for the country's default")
    max_teams: int = Field(default=30, ge=1, le=200, description="Max new teams to add")
    output_name: str = Field(description="Short snake_case file name without extension")

    @field_validator("max_teams", mode="before")
    @classmethod
    def _clamp_max_teams(cls, v):
        # Claude may ask for more than the finder allows; clamp instead of failing the whole request.
        if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().isdigit()):
            return max(1, min(200, int(v)))
        return v


def safe_output_path(output_name: str, project_dir: Path) -> Path:
    stem = output_name.strip()
    if stem.lower().endswith(".xlsx"):
        stem = stem[:-5]
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_") or "search"
    candidate = Path(project_dir) / f"{stem}.xlsx"
    n = 2
    while candidate.exists():
        candidate = Path(project_dir) / f"{stem}_{n}.xlsx"
        n += 1
    return candidate


def build_cli_args(s: SearchSettings, output_path: Path, dry_run: bool) -> list[str]:
    args = [s.phrase, "--country", s.country, "--max-teams", str(s.max_teams), "--output", str(output_path)]
    regions = [r.strip() for r in s.regions if r.strip()]
    if regions:
        args += ["--regions", ",".join(regions)]
    if s.language:
        args += ["--language", s.language]
    if dry_run:
        args.append("--dry-run")
    return args
