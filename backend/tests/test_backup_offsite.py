"""Off-site backup: retention planning, refusing unencrypted files, and the SharePoint calls (mocked; no network)."""
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import backup_offsite as bo  # noqa: E402
import storage  # noqa: E402


def names(days, start=date(2026, 12, 31)):
    return [f"madio-crm-{(start - timedelta(days=i)).isoformat()}.tar.gz.enc" for i in range(days)]


def test_keeps_recent_days_and_one_per_month_and_ignores_foreign_files():
    all_ = names(400) + ["notes.txt", "madio-crm-2026-12-31.tar.gz"]          # foreign / unencrypted names untouched
    doomed = set(bo.plan_retention(all_, date(2026, 12, 31), keep_daily=14, keep_monthly=12))
    kept = [n for n in names(400) if n not in doomed]
    assert set(names(14)) <= set(kept)                                           # last 14 days
    months = {n[10:17] for n in kept}
    assert len(months) == 12 and "2026-01" in months and "2025-12" not in months
    assert "madio-crm-2026-11-30.tar.gz.enc" in kept                             # newest of November
    assert "madio-crm-2026-11-29.tar.gz.enc" in doomed
    assert "notes.txt" not in doomed and "madio-crm-2026-12-31.tar.gz" not in doomed
    assert len(kept) == 14 + 11                                                  # December is inside the 14 days


def test_nothing_is_deleted_when_there_is_little_history():
    assert bo.plan_retention(names(5), date(2026, 12, 31)) == []


def test_upload_refuses_plain_and_oddly_named_files(tmp_path):
    plain = tmp_path / "madio-crm-2026-10-18.tar.gz"
    plain.write_bytes(b"x")
    with pytest.raises(SystemExit, match="unencrypted"):
        bo.upload(str(plain))
    odd = tmp_path / "dump.enc"
    odd.write_bytes(b"x")
    with pytest.raises(SystemExit, match="Unexpected"):
        bo.upload(str(odd))


def test_upload_and_prune_use_a_separate_backup_folder(tmp_path, monkeypatch):
    f = tmp_path / "madio-crm-2026-10-18.tar.gz.enc"
    f.write_bytes(b"secret-bytes")
    calls = {}
    monkeypatch.setattr(storage, "sharepoint_missing", lambda: [])
    monkeypatch.setattr(storage, "sharepoint_save", lambda t, e, n, d: calls.setdefault("save", (t, e, n, d)) and "sharepoint:d/i")
    monkeypatch.delenv("BACKUP_SHAREPOINT_FOLDER", raising=False)
    bo.upload(str(f))
    assert calls["save"] == ("madio", "db", f.name, b"secret-bytes")
    import os
    assert os.environ["SHAREPOINT_FOLDER"] == "CRM Backups"                     # never the CRM's file folder
    listing = [{"name": n, "ref": f"sharepoint:d/{i}"} for i, n in enumerate(names(30))]
    monkeypatch.setattr(storage, "sharepoint_list_folder", lambda sub: calls.setdefault("sub", sub) and listing)
    deleted = []
    monkeypatch.setattr(storage, "sharepoint_delete", lambda ref: deleted.append(ref))
    gone = bo.prune(14, 12, today=date(2026, 12, 31))
    assert calls["sub"] == "madio/db" and len(deleted) == len(gone) == 30 - 14   # December's newest is within the 14 days


def test_upload_needs_sharepoint(tmp_path, monkeypatch):
    f = tmp_path / "madio-crm-2026-10-18.tar.gz.enc"
    f.write_bytes(b"x")
    monkeypatch.setattr(storage, "sharepoint_missing", lambda: ["SHAREPOINT_CLIENT_SECRET"])
    with pytest.raises(SystemExit, match="not configured"):
        bo.upload(str(f))
