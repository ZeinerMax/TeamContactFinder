from pathlib import Path

import pytest

from tcf.config import load_config
from tcf.extract import (
    compute_confidence,
    deobfuscate_text,
    extract_emails,
    extract_managers,
    extract_social_links,
    extract_sponsors,
)
from tcf.models import Confidence

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def load_fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_extract_manager_obmann(cfg):
    html = load_fixture("impressum_de_obmann.html")
    managers = extract_managers(html, cfg["extraction"]["role_keywords"])
    names = [m.name for m in managers]
    assert "Hans Gruber" in names


def test_extract_manager_geschaeftsfuehrer(cfg):
    html = load_fixture("impressum_de_geschaeftsfuehrer.html")
    managers = extract_managers(html, cfg["extraction"]["role_keywords"])
    names = [m.name for m in managers]
    assert "Markus Steiner" in names


def test_extract_manager_english_team_manager(cfg):
    html = load_fixture("contact_obfuscated_email.html")
    managers = extract_managers(html, cfg["extraction"]["role_keywords"])
    names = [m.name for m in managers]
    assert "John Smith" in names


def test_no_manager_found_returns_empty(cfg):
    html = load_fixture("no_manager_found.html")
    managers = extract_managers(html, cfg["extraction"]["role_keywords"])
    assert managers == []


def test_deobfuscate_bracket_at_dot():
    text = "contact john [at] alpineracing [dot] com [dot] au for details"
    result = deobfuscate_text(text)
    assert "john@alpineracing.com.au" in result


def test_deobfuscate_paren_at_dot():
    text = "write to team (at) alpineracing (dot) com"
    result = deobfuscate_text(text)
    assert "team@alpineracing.com" in result


def test_extract_emails_mailto_and_obfuscated(cfg):
    html = load_fixture("contact_obfuscated_email.html")
    generic_prefixes = cfg["extraction"]["generic_email_prefixes"]
    emails = extract_emails(html, "https://example.com/contact", generic_prefixes)
    addresses = {e.address for e in emails}
    assert "john@alpineracing.com.au" in addresses
    assert "team@alpineracing.com" in addresses


def test_email_classification_generic_vs_personal(cfg):
    html = load_fixture("impressum_de_obmann.html")
    generic_prefixes = cfg["extraction"]["generic_email_prefixes"]
    emails = extract_emails(html, "https://example.com/impressum", generic_prefixes)
    by_address = {e.address: e for e in emails}
    assert by_address["office@skiclub-innsbruck.at"].is_generic is True
    assert by_address["hans.gruber@skiclub-innsbruck.at"].is_generic is False


def test_extract_sponsors_from_section(cfg):
    html = load_fixture("homepage_with_sponsors.html")
    sponsors = extract_sponsors(html, cfg["extraction"]["sponsor_section_keywords"])
    assert "AlpineGear" in sponsors
    assert "Bikeshop Innsbruck" in sponsors
    assert "Tirol Bank" in sponsors


def test_extract_social_links(cfg):
    html = load_fixture("homepage_with_sponsors.html")
    socials = extract_social_links(html)
    assert socials["instagram"] == "https://instagram.com/radsportteamtirol"
    assert socials["facebook"] == "https://facebook.com/radsportteamtirol"
    assert socials["linkedin"] == ""


def test_confidence_high_when_manager_and_personal_email():
    assert compute_confidence(manager_found=True, personal_email_found=True) == Confidence.HIGH


def test_confidence_medium_when_manager_only():
    assert compute_confidence(manager_found=True, personal_email_found=False) == Confidence.MEDIUM


def test_confidence_low_when_no_manager():
    assert compute_confidence(manager_found=False, personal_email_found=False) == Confidence.LOW
