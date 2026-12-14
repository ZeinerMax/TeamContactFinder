"""Turn a user search phrase + country into a small set of localized search queries."""
from __future__ import annotations

# Regions used to widen broad phrases. Kept short on purpose -- these are combined with the
# base phrase, not multiplied against every keyword, so they don't blow up query_count.
REGIONS = {
    "austria": ["Tirol", "Innsbruck", "Salzburg", "Vorarlberg", "Steiermark"],
    "germany": ["Bayern", "München", "Baden-Württemberg", "Nordrhein-Westfalen"],
    "switzerland": ["Graubünden", "Wallis", "Zürich"],
    "czechia": ["Praha", "Brno", "Ostrava"],
    "czech republic": ["Praha", "Brno", "Ostrava"],
    "slovakia": ["Bratislava", "Košice"],
}

CONTACT_SUFFIXES = {
    "de": ["Impressum", "Kontakt"],
    "en": ["contact", "about us"],
    "cs": ["kontakty", "o nás"],
}

# Simple phrase translation hints so the base English phrase gets a local-language sibling too.
# Not a full translator -- just enough to cover the sport/club vocabulary this tool targets.
WORD_HINTS = {
    "de": {
        "team": "Team", "teams": "Teams", "club": "Verein", "clubs": "Vereine",
        "sponsored": "gesponsert", "sponsor": "Sponsor", "skiing": "Ski", "ski": "Ski",
        "mountainbike": "Mountainbike", "mountain bike": "Mountainbike", "cycling": "Radsport",
        "bike": "Rad",
    },
    "cs": {
        "team": "tým", "teams": "týmy", "club": "klub", "clubs": "kluby",
        "sponsored": "sponzorovaný", "sponsor": "sponzor", "skiing": "lyžování", "ski": "lyžařský",
        "mountainbike": "horské kolo", "mountain bike": "horské kolo", "cycling": "cyklistika",
        "bike": "kolo",
    },
}


def _localize_phrase(phrase: str, lang: str) -> str:
    if lang == "en":
        return phrase
    hints = WORD_HINTS.get(lang, {})
    words = phrase.lower().split()
    translated = [hints.get(w, w) for w in words]
    localized = " ".join(translated)
    return localized if localized != phrase.lower() else phrase


def generate_queries(
    phrase: str,
    country: str,
    language: str | None = None,
    max_variants: int = 6,
    regions: list[str] | None = None,
) -> list[str]:
    """Build up to max_variants query strings in the local language and English.

    Always includes: base phrase + country, a localized phrase + country, and a couple of
    Impressum/Kontakt-style variants. Fills remaining slots with regional variants if the
    phrase looks broad (no city/region already mentioned).
    """
    country_key = country.strip().lower()
    local_lang = language or _default_language(country_key)

    queries: list[str] = []

    def add(q: str) -> None:
        q = q.strip()
        if q and q not in queries:
            queries.append(q)

    add(f"{phrase} {country}")
    if local_lang != "en":
        localized = _localize_phrase(phrase, local_lang)
        add(f"{localized} {country}")

    for suffix in CONTACT_SUFFIXES.get(local_lang, []):
        add(f"{phrase} {country} {suffix}")
    for suffix in CONTACT_SUFFIXES.get("de", []) if local_lang != "de" else []:
        pass  # avoid duplicate-language noise when already de

    region_list = regions if regions is not None else REGIONS.get(country_key, [])
    phrase_mentions_region = any(region.lower() in phrase.lower() for region in region_list)
    if not phrase_mentions_region:
        for region in region_list:
            if len(queries) >= max_variants:
                break
            localized_phrase = _localize_phrase(phrase, local_lang) if local_lang != "en" else phrase
            add(f"{localized_phrase} {region}")

    if len(queries) < max_variants:
        add(f"{phrase} {country} official website")

    return queries[:max_variants]


def _default_language(country_key: str) -> str:
    from tcf.config import load_config

    cfg = load_config()
    return cfg.get("country_languages", {}).get(country_key, "en")
