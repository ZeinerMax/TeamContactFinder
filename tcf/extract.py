"""Rule-based extraction: manager/owner names, emails, socials, sponsors, confidence.

No LLM calls here by default -- see llm_extract.py for the optional Phase-2-ready hook.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from tcf.models import Confidence, EmailAddress, Person

# Letter classes cover German, Czech, Slovak, Polish and Hungarian diacritics (Č Š Ž Ř Ě Ů Ď Ť Ň ...).
_UP = "A-ZÀ-ÖØ-ÞČĎĚŇŘŠŤŮŽĽĹŔŁŚŹŻĄĘĆŃŐŰ"
_LOW = "a-zß-öø-ÿčďěňřšťůžľĺŕłśźżąęćńőű"
NAME_RE = re.compile(
    rf"(?<![{_UP}{_LOW}])([{_UP}][{_LOW}]+(?:-[{_UP}][{_LOW}]+)?\s"
    rf"[{_UP}][{_LOW}]+(?:-[{_UP}][{_LOW}]+)?)(?![{_UP}{_LOW}])"
)

EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+")

OBFUSCATED_EMAIL_RE = re.compile(
    r"(?P<local>[a-zA-Z0-9_.+-]+)"
    r"\s*(?:\[at\]|\(at\)|\{at\}|\[zavináč\]|\(zavináč\)|\[zavinac\]|\(zavinac\)|\bat\b|\bzavináč\b|\bzavinac\b)\s*"
    r"(?P<domain>[a-zA-Z0-9-]+(?:\s*(?:\[dot\]|\(dot\)|\{dot\}|\[tečka\]|\(tečka\)|\btečka\b|\btecka\b|\bdot\b)\s*[a-zA-Z0-9-]+)+)",
    re.IGNORECASE,
)

DOT_SEPARATOR_RE = re.compile(r"\s*(?:\[dot\]|\(dot\)|\{dot\}|\[tečka\]|\(tečka\)|\btečka\b|\btecka\b|\bdot\b)\s*", re.IGNORECASE)

COMPETITIVE_LEVEL_KEYWORDS = [
    "bundesliga", "nationalteam", "national team", "continental", "world cup",
    "weltcup", "pro team", "elite", "extraliga", "1. liga", "2. liga",
]

SPORT_KEYWORDS = {
    "ski": "Skiing", "skiing": "Skiing", "mountainbike": "Mountain Biking", "mtb": "Mountain Biking",
    "rad": "Cycling", "radsport": "Cycling", "cycling": "Cycling", "bike": "Cycling",
    "lyže": "Skiing", "lyžování": "Skiing", "kolo": "Cycling", "cyklistika": "Cycling",
}


def deobfuscate_text(text: str) -> str:
    def repl(m: re.Match) -> str:
        local = m.group("local")
        domain_parts = [p.strip() for p in DOT_SEPARATOR_RE.split(m.group("domain")) if p.strip()]
        return f"{local}@{'.'.join(domain_parts)}"

    return OBFUSCATED_EMAIL_RE.sub(repl, text)


def extract_emails(html: str, url: str, generic_prefixes: list[str]) -> list[EmailAddress]:
    soup = BeautifulSoup(html, "lxml")
    found: dict[str, None] = {}  # insertion-ordered dedupe -- plain set() iteration order is
    # unstable across runs/processes, which made "which personal email gets picked" nondeterministic

    for a in soup.find_all("a", href=True):
        if a["href"].lower().startswith("mailto:"):
            addr = a["href"][7:].split("?")[0].strip()
            if addr:
                found.setdefault(addr, None)

    visible_text = deobfuscate_text(soup.get_text(separator=" "))
    for m in EMAIL_RE.finditer(visible_text):
        found.setdefault(m.group(0), None)

    results = []
    for addr in found:
        local_part = addr.split("@")[0].lower()
        is_generic = any(local_part == p or local_part.startswith(p) for p in generic_prefixes)
        results.append(EmailAddress(address=addr, is_generic=is_generic, found_on_url=url))
    return results


def _ascii(text: str) -> str:
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def rank_personal_emails(emails: list[EmailAddress], manager_name: str = "", manager_url: str = "") -> list[EmailAddress]:
    """Personal (non-generic) addresses, best first: an address that contains the manager's
    name (jan.novak@ for Jan Novák, diacritics ignored), then one found on the manager's page,
    then the rest in the order they were found."""
    parts = [p for p in re.split(r"[\s-]+", _ascii(manager_name)) if len(p) > 1]

    def score(e: EmailAddress) -> int:
        local = _ascii(e.address.split("@")[0])
        name_hits = sum(1 for p in parts if p in local)
        return -(2 * name_hits + (1 if manager_url and e.found_on_url == manager_url else 0))

    return sorted((e for e in emails if not e.is_generic), key=score)  # sorted() is stable


# Words that show up in NAME_RE matches but are never part of a real person's name --
# organization nouns, titles, and common German pronoun/article pairs that happen to be
# capitalized at the start of a sentence. Catches false positives like "Warme Kontakte"
# (org blurb), "Den Vorsitz" ("the chair"), "Österreichischer Radsport-Verband" (org name).
NAME_STOPWORDS = [
    "verband", "verein", "vereinsobmann", "gmbh", "gesmbh", "gesellschaft", "kontakte",
    "radsport", "mountainbike", "racing", "bike", "skiclub", "sportunion",
    "club", "vorsitz", "generalsekretär", "geschäftsführer", "obmann", "präsident",
    "sportdirektor", "coach", "trainer", "warme", "schriftlich", "beschlussfassung",
    "satzung", "statuten", "versammlung", "protokoll", "mitglieder",
    # Czech / Slovak organisation words and job titles (never part of a person's name)
    "klub", "spolek", "sdružení", "sdruzeni", "svaz", "lyžařsk", "cyklistick", "kontakt",
    "předseda", "predseda", "místopředseda", "ředitel", "reditel", "majitel", "jednatel",
    "manažer", "manazer", "trenér", "trener", "vedoucí", "vedouci", "sportovní", "sportovni",
]
NAME_STOPWORDS_EXACT = {"den", "der", "die", "das", "team", "tým", "pro", "ve", "na"}


def _is_plausible_person_name(name: str) -> bool:
    words = name.lower().split()
    if any(w in NAME_STOPWORDS_EXACT for w in words):
        return False
    return not any(sw in w for w in words for sw in NAME_STOPWORDS)


def extract_managers(html: str, role_keywords: dict[str, list[str]]) -> list[Person]:
    soup = BeautifulSoup(html, "lxml")
    text = soup.get_text(separator="\n")
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]

    found: dict[str, Person] = {}
    all_keywords = [(kw, lang) for lang, kws in role_keywords.items() for kw in kws]
    # longer keywords first so "geschäftsführerin" matches before a shorter overlapping term
    all_keywords.sort(key=lambda pair: len(pair[0]), reverse=True)

    for line in lines:
        line_lower = line.lower()
        for kw, _lang in all_keywords:
            idx = line_lower.find(kw)
            if idx == -1:
                continue
            before = line[max(0, idx - 40):idx]
            after = line[idx + len(kw):idx + len(kw) + 60]
            candidates = [n for n in (NAME_RE.findall(before) or NAME_RE.findall(after)) if _is_plausible_person_name(n)]
            if candidates:
                name = candidates[0]
                if name not in found:
                    found[name] = Person(name=name, role=kw.title())
            break
    return list(found.values())


def extract_social_links(html: str) -> dict[str, str]:
    soup = BeautifulSoup(html, "lxml")
    socials = {"instagram": "", "facebook": "", "linkedin": ""}
    for a in soup.find_all("a", href=True):
        href = a["href"]
        href_lower = href.lower()
        if "instagram.com" in href_lower and not socials["instagram"]:
            socials["instagram"] = href
        elif "facebook.com" in href_lower and not socials["facebook"]:
            socials["facebook"] = href
        elif "linkedin.com" in href_lower and not socials["linkedin"]:
            socials["linkedin"] = href
    return socials


def extract_sponsors(
    html: str, sponsor_keywords: list[str], max_sponsors: int = 15, junk_terms: list[str] | None = None
) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    sponsors: set[str] = set()
    junk = {j.lower() for j in (junk_terms or [])}

    def keep(txt: str) -> bool:
        low = txt.lower().strip()
        return bool(low) and len(low) < 60 and low not in junk and not low.startswith(("http", "www"))

    def harvest(container) -> None:
        for img in container.find_all("img", alt=True):
            alt = img["alt"].strip()
            if keep(alt):
                sponsors.add(alt)
        for a in container.find_all("a"):
            txt = a.get_text(strip=True)
            if keep(txt):
                sponsors.add(txt)

    for el in soup.find_all(attrs={"class": True}):
        classes = " ".join(el.get("class", [])).lower()
        if any(kw in classes for kw in sponsor_keywords):
            harvest(el)
    for el in soup.find_all(attrs={"id": True}):
        if any(kw in el.get("id", "").lower() for kw in sponsor_keywords):
            harvest(el)
    for heading in soup.find_all(["h1", "h2", "h3", "h4"]):
        if any(kw in heading.get_text(strip=True).lower() for kw in sponsor_keywords):
            sib = heading.find_next_sibling()
            if sib:
                harvest(sib)

    return sorted(sponsors)[:max_sponsors]


def _match_sport_keyword(text: str) -> str | None:
    text_lower = text.lower()
    for kw, sport in SPORT_KEYWORDS.items():
        if kw in text_lower:
            return sport
    return None


def detect_sport(phrase_hint: str, page_text: str) -> str:
    """Your search phrase is a more reliable signal than an incidental substring match
    somewhere on the crawled page, so it takes priority; page text is only a fallback."""
    return _match_sport_keyword(phrase_hint) or _match_sport_keyword(page_text) or phrase_hint


def compute_confidence(manager_found: bool, personal_email_found: bool) -> Confidence:
    if manager_found and personal_email_found:
        return Confidence.HIGH
    if manager_found:
        return Confidence.MEDIUM
    return Confidence.LOW


def assess_sponsors(sponsors: list[str], major_brands: list[str]) -> tuple[str, str, str]:
    """Rough, rule-based funding/partnership indicator from the sponsors a team lists.

    Returns (funding_tier, partnership_chance, explanation). This is an inference from
    public sponsor logos only -- not real budget data -- so treat it as a triage signal.
    """
    count = len(sponsors)
    majors = [s for s in sponsors if any(b.lower() in s.lower() for b in major_brands)]

    if count == 0:
        return (
            "Unknown",
            "Medium",
            "No sponsors listed on site: either self-funded/club-funded (open to a first partner) or sponsors not published.",
        )
    if majors or count >= 8:
        tier, chance = "High", "Low-Medium"
        why = f"{count} sponsors" + (f", incl. major brand(s): {', '.join(majors)}" if majors else "")
        why += ". Well funded, but categories are likely taken and title sponsor locked in -- pitch a niche/tech angle."
    elif count >= 4:
        tier, chance = "Medium", "High"
        why = f"{count} sponsors: sponsor-experienced with a mid-size budget and probably room for another partner."
    else:
        tier, chance = "Low", "High"
        why = f"{count} sponsor(s): small budget, but used to partnerships; value-for-product deals (e.g. equipment/tech) may fit best."
    return tier, chance, why


def compute_fit_notes(sport: str, page_text: str, sponsor_count: int) -> str:
    notes = []
    if sport in ("Skiing", "Mountain Biking", "Cycling"):
        notes.append(f"Sport ({sport}) matches your sensor's target use case.")
    text_lower = page_text.lower()
    if any(kw in text_lower for kw in COMPETITIVE_LEVEL_KEYWORDS):
        notes.append("Competitive/elite level team -- likely higher performance focus.")
    if sponsor_count > 0:
        notes.append(f"Already lists {sponsor_count} sponsor(s) -- experienced working with sponsors.")
    else:
        notes.append("No sponsors found on site -- may be open to new partnerships, or less sponsor-active.")
    return " ".join(notes)
