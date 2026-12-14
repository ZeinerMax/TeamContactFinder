"""Optional LLM-assisted extraction for pages the rule-based extractor can't parse.

OFF by default (extraction.use_llm_extraction: false in config.yaml) so the tool runs
free, with zero API calls, out of the box. This module is a clean seam for Phase 2:
wire in a real client here without touching crawl.py / extract.py / main.py.
"""
from __future__ import annotations

from tcf.models import Person


class LLMExtractor:
    """Stub. No API calls are made -- enabling use_llm_extraction without implementing
    `extract_manager` below will raise, so it can't silently no-op in production."""

    def __init__(self, cfg: dict):
        self.cfg = cfg

    def extract_manager(self, html: str, url: str) -> Person | None:
        raise NotImplementedError(
            "LLM extraction is not implemented in Phase 1. Set extraction.use_llm_extraction "
            "to false in config.yaml, or implement this method with your chosen provider."
        )
