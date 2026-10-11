"""The migration report is read-only and says plainly where a Role would reach beyond an account's screens."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import role_migration_report as rr  # noqa: E402


def test_the_seeded_accounts_report_names_each_account_and_what_it_would_get():
    md = rr.render(rr.seeded_plan(False), "T")
    for who in ("mf", "map", "mdw", "accounting", "reception"):
        assert f"### `{who}`" in md
    assert "`promoter`" not in md and "`admin`" not in md                  # administrators need no Role
    assert "Nothing in this report has been applied." in md
    assert "all records" in md and "(mapped)" in md
    assert "can delete records in:" in md                                  # the default keeps the old delete


def test_without_delete_removes_delete_from_the_report():
    md = rr.render(rr.seeded_plan(True))
    assert "can delete records in:" not in md and "(no delete)" in md
    assert not [ln for ln in md.splitlines() if "on all records" in ln and "delete" in ln]
    assert [ln for ln in rr.render(rr.seeded_plan(False)).splitlines() if "on all records" in ln and "delete" in ln]


def test_a_saved_preview_renders_and_the_cli_prints_it(tmp_path, capsys):
    f = tmp_path / "preview.json"
    f.write_text(json.dumps(rr.seeded_plan(False)))
    assert rr.main([str(f)]) == 0
    assert "Role migration preview" in capsys.readouterr().out
    assert rr.main(["--seeded"]) == 0
