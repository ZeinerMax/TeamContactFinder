from pathlib import Path

import pytest
from pydantic import ValidationError

from app.search_settings import SearchSettings, build_cli_args, safe_output_path


def make(**kw):
    base = dict(title="Ski Tirol", phrase="Skiclub Nachwuchs", country="Austria",
                regions=["Tirol", "Salzburg"], language="de", max_teams=25, output_name="ski")
    base.update(kw)
    return SearchSettings(**base)


def test_build_cli_args_full():
    path = Path("out/ski.xlsx")
    assert build_cli_args(make(), path, dry_run=False) == [
        "Skiclub Nachwuchs", "--country", "Austria", "--max-teams", "25", "--output", str(path),
        "--regions", "Tirol,Salzburg", "--language", "de",
    ]


def test_build_cli_args_minimal_dry_run():
    args = build_cli_args(make(regions=[], language=None), Path("x.xlsx"), dry_run=True)
    assert "--regions" not in args and "--language" not in args
    assert args[-1] == "--dry-run"


def test_safe_output_path_dedupes(tmp_path):
    (tmp_path / "ski.xlsx").write_bytes(b"")
    assert safe_output_path("ski", tmp_path).name == "ski_2.xlsx"
    assert safe_output_path("Ski / Tirol!", tmp_path).name == "Ski_Tirol.xlsx"
    assert safe_output_path("ski.xlsx", tmp_path).name == "ski_2.xlsx"


def test_max_teams_clamped_to_range():
    assert make(max_teams=500).max_teams == 200
    assert make(max_teams=0).max_teams == 1
    with pytest.raises(ValidationError):
        make(max_teams="many")
