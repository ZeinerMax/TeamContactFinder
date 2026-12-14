import openpyxl
import pytest

from app.xlsx_reader import read_results
from tcf.export import CONTACTS_HEADERS, RUN_LOG_HEADERS, SKIPPED_HEADERS


def _row(**vals):
    return [vals.get(h, "") for h in CONTACTS_HEADERS]


def test_reads_all_three_sheets(tmp_path):
    wb = openpyxl.Workbook()
    c = wb.active
    c.title = "Contacts"
    c.append(CONTACTS_HEADERS)
    c.append(_row(**{"Team Name": "SC Zell"}))
    s = wb.create_sheet("Skipped"); s.append(SKIPPED_HEADERS); s.append(["https://x.at", "gov", "2026-12-14"])
    r = wb.create_sheet("Run Log"); r.append(RUN_LOG_HEADERS)
    wb.save(tmp_path / "a.xlsx")
    res = read_results(tmp_path / "a.xlsx")
    assert res["contacts"]["rows"][0]["Team Name"] == "SC Zell"
    assert len(res["skipped"]["rows"]) == 1 and res["run_log"]["rows"] == []


def test_sponsor_list_split_with_umlauts(tmp_path):
    wb = openpyxl.Workbook(); c = wb.active; c.title = "Contacts"
    c.append(CONTACTS_HEADERS)
    c.append(_row(**{"Current Sponsors": "Gebrüder Brawand AG, Intersport, "}))
    wb.save(tmp_path / "b.xlsx")
    assert read_results(tmp_path / "b.xlsx")["contacts"]["rows"][0]["sponsor_list"] == ["Gebrüder Brawand AG", "Intersport"]


def test_contacts_only_old_headers(tmp_path):
    wb = openpyxl.Workbook(); c = wb.active; c.title = "Contacts"
    c.append(["Team Name", "Website"]); c.append(["A", None])
    wb.save(tmp_path / "c.xlsx")
    res = read_results(tmp_path / "c.xlsx")
    assert res["skipped"] == {"headers": [], "rows": []} and res["run_log"]["rows"] == []
    assert res["contacts"]["rows"][0] == {"Team Name": "A", "Website": "", "sponsor_list": []}


def test_missing_file_raises_filenotfound(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_results(tmp_path / "nope.xlsx")
