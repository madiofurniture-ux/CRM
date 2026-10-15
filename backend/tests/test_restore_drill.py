"""The restore drill proves a copy is exact, and refuses to touch anything that could be live."""
import sys
from pathlib import Path

import mongomock
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import db_backup as bk  # noqa: E402
import restore_drill as rd  # noqa: E402
from test_db_backup import _seed  # noqa: E402


@pytest.fixture()
def client():
    c = mongomock.MongoClient()
    _seed(c["madio_crm"])
    return c


def test_a_good_restore_passes_and_leaves_the_source_untouched(client, tmp_path):
    before = {n: rd.fingerprint(client["madio_crm"][n]) for n in bk._collections(client["madio_crm"])}
    report = rd.run_drill(client["madio_crm"], client["madio_crm_restore_drill"], tmp_path / "d.tar.gz")
    assert report["ok"] is True and report["records"] == 1203
    assert all(c["ok"] and c["records_identical"] and c["indexes_identical"] for c in report["collections"].values())
    assert set(report["seconds"]) == {"backup", "verify", "restore"} and report["file_bytes"] > 0
    assert before == {n: rd.fingerprint(client["madio_crm"][n]) for n in bk._collections(client["madio_crm"])}
    assert bk._collections(client["madio_crm_restore_drill"]) == [] and report["drill_database_emptied"] is True


def test_keep_leaves_the_restored_copy_for_inspection(client, tmp_path):
    rd.run_drill(client["madio_crm"], client["madio_crm_drill"], tmp_path / "d.tar.gz", keep=True)
    assert client["madio_crm_drill"].quotes.count_documents({}) == 1200


def test_a_restore_that_loses_a_record_is_reported_as_a_failure(client, tmp_path, monkeypatch):
    real = bk.restore

    def lossy(path, target, **kw):
        out = real(path, target, **kw)
        target.leads.delete_one({"id": "l2"})              # a record goes missing on the way
        return out

    monkeypatch.setattr(bk, "restore", lossy)
    report = rd.run_drill(client["madio_crm"], client["madio_crm_drill"], tmp_path / "d.tar.gz", keep=True)
    assert report["ok"] is False and report["collections"]["leads"]["ok"] is False
    assert report["collections"]["quotes"]["ok"] is True


def test_a_changed_record_with_the_same_count_is_caught(client, tmp_path, monkeypatch):
    real = bk.restore

    def tampered(path, target, **kw):
        out = real(path, target, **kw)
        target.leads.update_one({"id": "l1"}, {"$set": {"phone": "0000000000"}})
        return out

    monkeypatch.setattr(bk, "restore", tampered)
    report = rd.run_drill(client["madio_crm"], client["madio_crm_drill"], tmp_path / "d.tar.gz", keep=True)
    assert report["ok"] is False and report["collections"]["leads"]["records_identical"] is False


@pytest.mark.parametrize("drill", ["madio_crm", "madio_crm_live", "production"])
def test_it_refuses_a_name_that_could_be_a_live_database(client, tmp_path, drill):
    with pytest.raises(rd.DrillRefused):
        rd.run_drill(client["madio_crm"], client[drill], tmp_path / "d.tar.gz")
    assert not (tmp_path / "d.tar.gz").exists()


def test_it_refuses_a_drill_database_that_already_has_data(client, tmp_path):
    client["madio_crm_drill"].leads.insert_one({"id": "keep"})
    with pytest.raises(rd.DrillRefused):
        rd.run_drill(client["madio_crm"], client["madio_crm_drill"], tmp_path / "d.tar.gz")
    assert client["madio_crm_drill"].leads.count_documents({}) == 1


def test_the_command_line_refuses_before_connecting(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("MONGO_URL", "mongodb://unused")
    assert rd.main(["--source-db", "madio_crm", "--drill-db", "madio_crm", "--out", str(tmp_path / "x")]) == 2
    assert rd.main(["--source-db", "madio_crm", "--drill-db", "madio_crm_live", "--out", str(tmp_path / "x")]) == 2
    assert "REFUSED" in capsys.readouterr().err


def test_it_refuses_to_restore_a_database_over_itself_even_if_its_name_says_drill(tmp_path):
    c = mongomock.MongoClient()
    _seed(c["madio_drill"])
    with pytest.raises(rd.DrillRefused):
        rd.run_drill(c["madio_drill"], c["madio_drill"], tmp_path / "d.tar.gz")
    assert c["madio_drill"].quotes.count_documents({}) == 1200
