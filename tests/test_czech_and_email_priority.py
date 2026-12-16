from tcf.extract import (
    deobfuscate_text, extract_emails, extract_managers, rank_personal_emails,
)

ROLES = {"cs": ["předseda", "ředitel", "majitel", "jednatelka"]}
GENERIC = ["info", "klub"]


def test_czech_names_with_all_diacritics():
    html = "<p>Předseda: Řehoř Šťastný</p><p>Ředitelka týmu Žofie Čermáková-Ďurišová</p><p>Majitel Ondřej Ůlehla</p>"
    names = {p.name for p in extract_managers(html, {"cs": ["předseda", "ředitelka", "majitel"]})}
    assert {"Řehoř Šťastný", "Žofie Čermáková-Ďurišová", "Ondřej Ůlehla"} <= names


def test_czech_org_words_are_not_names():
    assert extract_managers("<p>Předseda Lyžařský klub</p>", ROLES) == []


def test_czech_obfuscated_email():
    assert "jan.novak@klub.cz" in deobfuscate_text("jan.novak (zavináč) klub (tečka) cz")


def test_personal_email_ranked_before_generic_and_by_name():
    html = '<a href="mailto:info@x.cz">i</a> <a href="mailto:petr@x.cz">p</a> <a href="mailto:jan.novak@x.cz">j</a>'
    ranked = rank_personal_emails(extract_emails(html, "u", GENERIC), "Jan Novák")
    assert [e.address for e in ranked] == ["jan.novak@x.cz", "petr@x.cz"]
