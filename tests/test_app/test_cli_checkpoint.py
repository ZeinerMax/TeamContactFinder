"""An interrupted CLI run must keep the teams collected so far on disk."""
from pathlib import Path

import openpyxl
import pytest

import main as cli

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "impressum_de_obmann.html"


def test_rows_saved_before_finalize(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    html = FIXTURE.read_text(encoding="utf-8")
    monkeypatch.setattr(cli, "crawl_site", lambda fetcher, cand, cfg: {cand.url: html})

    def killed(self):
        raise KeyboardInterrupt("window closed")
    monkeypatch.setattr(cli.ExcelExporter, "finalize", killed)

    out = tmp_path / "partial.xlsx"
    with pytest.raises(KeyboardInterrupt):
        cli.main(["ski", "--country", "Austria", "--output", str(out),
                  "--seed-urls", "https://www.sc-test-one.at/,https://www.sc-test-two.at/"])
    assert out.exists()
    wb = openpyxl.load_workbook(out, read_only=True)
    rows = list(wb["Contacts"].iter_rows(min_row=2, values_only=True))
    wb.close()
    assert len(rows) == 2
