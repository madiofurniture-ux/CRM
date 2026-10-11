"""A backup can be taken, checked, and restored without losing or altering a record.

The CRM's whole business sits in one MongoDB database, and until now nothing in the repository
could take a copy of it. tools/db_backup.py writes one checksummed file; these tests prove, on an
in-memory database with the awkward types real data has (ObjectIds, dates, nested lists, unicode,
a unique index), that a restore gives back exactly what was backed up, that a damaged file is
caught before anything is loaded, and that a restore cannot silently overwrite data.

The real drill (against the actual database) is a step in docs/BACKUP_RESTORE.md, for the owner."""
import datetime as dt
import io
import json
import sys
import tarfile
from pathlib import Path

import mongomock
import pytest
from bson import ObjectId

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import db_backup as bk  # noqa: E402

WHEN = dt.datetime(2026, 10, 11, 9, 30, tzinfo=dt.timezone.utc)


def _seed(db):
    oid = ObjectId("65f0c0ffee00000000000001")
    db.leads.insert_many([
        {"_id": oid, "id": "l1", "tenant_id": "madio", "name": "Ravi Kumar", "phone": "9876543210",
         "created_at": dt.datetime(2026, 9, 1, 8, 15, 30, 123000), "log": [{"at": "2026-09-01", "text": "Wants a sofa — ₹1,20,000"}],
         "shortlist": [{"sku": "MV-0001", "qty": 2.5}], "nested": {"a": {"b": [1, 2, {"c": None}]}}},
        {"id": "l2", "tenant_id": "madio", "name": "मीरा", "phone": "9123456780", "value": 0, "flag": False}])
    db.users.insert_one({"id": "u1", "tenant_id": "madio", "username": "boss", "pin_hash": "$2b$12$abc", "role": "admin"})
    db.users.create_index("username", unique=True)
    db.quotes.insert_many([{"id": f"q{i}", "tenant_id": "madio", "quote_no": f"AF-{i}", "value": float(i)} for i in range(1200)])
    db.quotes.create_index([("tenant_id", 1), ("quote_no", 1)], name="by_no")
    db.empty_one.drop()


def _dump(db):
    return {n: sorted(db[n].find({}), key=lambda d: str(d.get("_id"))) for n in db.list_collection_names()
            if not n.startswith("system.")}


@pytest.fixture()
def source():
    db = mongomock.MongoClient()["madio_crm"]
    _seed(db)
    return db


def test_a_restore_gives_back_exactly_what_was_backed_up(source, tmp_path):
    out = tmp_path / "b.tar.gz"
    manifest = bk.backup(source, out, now=WHEN)
    assert manifest["created_at"] == WHEN.isoformat() and manifest["source_db"] == "madio_crm"
    assert {n: c["count"] for n, c in manifest["collections"].items()} == {"leads": 2, "users": 1, "quotes": 1200}
    assert bk.verify(out)["collections"]["leads"]["count"] == 2

    target = mongomock.MongoClient()["restored"]
    report = bk.restore(out, target)
    assert report == {"leads": 2, "users": 1, "quotes": 1200}
    assert _dump(target) == _dump(source)                                   # ids, dates, nested data, unicode: identical
    assert target.leads.find_one({"id": "l1"})["_id"] == ObjectId("65f0c0ffee00000000000001")
    assert target.leads.find_one({"id": "l2"})["name"] == "मीरा"


def test_indexes_come_back_including_the_unique_one(source, tmp_path):
    out = tmp_path / "b.tar.gz"
    bk.backup(source, out, now=WHEN)
    target = mongomock.MongoClient()["restored"]
    bk.restore(out, target)
    info = target.users.index_information()
    assert any(v.get("unique") and v["key"] == [("username", 1)] for v in info.values())
    assert "by_no" in target.quotes.index_information()
    with pytest.raises(Exception):
        target.users.insert_one({"id": "u2", "username": "boss"})           # the restored unique index still guards


def test_a_backup_of_the_same_data_has_the_same_checksums(source, tmp_path):
    a = bk.backup(source, tmp_path / "a.tar.gz", now=WHEN)
    b = bk.backup(source, tmp_path / "b.tar.gz", now=WHEN)
    assert {n: c["sha256"] for n, c in a["collections"].items()} == {n: c["sha256"] for n, c in b["collections"].items()}


def _tampered(src, dst, edit):
    """Copy the archive `src` to `dst` after `edit(members)` changed its {name: bytes}."""
    with tarfile.open(src, "r:gz") as tar:
        members = {m.name: tar.extractfile(m).read() for m in tar.getmembers()}
    edit(members)
    with tarfile.open(dst, "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return dst


def test_a_damaged_file_is_refused_before_anything_is_loaded(source, tmp_path):
    out = tmp_path / "b.tar.gz"
    bk.backup(source, out, now=WHEN)
    # change one record inside the archive, leaving the manifest alone
    bad = _tampered(out, tmp_path / "bad.tar.gz",
                    lambda m: m.update({"data/leads.jsonl": m["data/leads.jsonl"].replace(b"Ravi Kumar", b"Ravi Kumaar")}))
    with pytest.raises(bk.BackupError, match="checksum"):
        bk.verify(bad)
    target = mongomock.MongoClient()["restored"]
    with pytest.raises(bk.BackupError):
        bk.restore(bad, target)
    assert target.list_collection_names() == []                             # nothing half-loaded


def test_a_manifest_that_disagrees_with_the_data_is_refused(source, tmp_path):
    out = tmp_path / "b.tar.gz"
    bk.backup(source, out, now=WHEN)

    def lie_about_the_count(m):                                              # the data and its checksum are intact
        manifest = json.loads(m["manifest.json"])
        manifest["collections"]["leads"]["count"] = 3
        m["manifest.json"] = json.dumps(manifest).encode()

    def smuggle_a_file(m):                                                   # a collection the manifest never listed
        m["data/stray.jsonl"] = b'{"id": "x"}\n'

    for name, edit, message in (("count", lie_about_the_count, "wrong number"), ("stray", smuggle_a_file, "Unexpected files")):
        bad = _tampered(out, tmp_path / f"{name}.tar.gz", edit)
        with pytest.raises(bk.BackupError, match=message):
            bk.verify(bad)
        target = mongomock.MongoClient()[f"restored_{name}"]
        with pytest.raises(bk.BackupError, match=message):
            bk.restore(bad, target)
        assert target.list_collection_names() == []


def test_things_that_are_not_backups_are_refused(tmp_path):
    junk = tmp_path / "junk.tar.gz"
    junk.write_bytes(b"not an archive")
    with pytest.raises(bk.BackupError):
        bk.verify(junk)
    with pytest.raises(bk.BackupError):
        bk.verify(tmp_path / "missing.tar.gz")


def test_restore_never_overwrites_data_unless_told_to(source, tmp_path):
    out = tmp_path / "b.tar.gz"
    bk.backup(source, out, now=WHEN)
    live = mongomock.MongoClient()["live"]
    live.leads.insert_one({"id": "keep-me", "name": "Existing record"})
    with pytest.raises(bk.BackupError, match="already holds data"):
        bk.restore(out, live)
    assert live.leads.count_documents({}) == 1 and live.leads.find_one({})["id"] == "keep-me"
    bk.restore(out, live, replace=True)                                     # explicit, and the old data is gone
    assert live.leads.count_documents({"id": "keep-me"}) == 0 and live.leads.count_documents({}) == 2


def test_the_file_is_written_whole_or_not_at_all_and_not_world_readable(source, tmp_path):
    out = tmp_path / "nested" / "dir" / "b.tar.gz"
    bk.backup(source, out, now=WHEN)
    assert out.exists() and not list(out.parent.glob("*.partial"))
    assert (out.stat().st_mode & 0o077) == 0                                # it holds every customer record


def test_the_command_line_refuses_to_overwrite_production_by_accident(source, tmp_path, monkeypatch, capsys):
    out = tmp_path / "b.tar.gz"
    bk.backup(source, out, now=WHEN)
    monkeypatch.setenv("DB_NAME", "madio_crm")
    monkeypatch.setenv("MONGO_URL", "mongodb://unused")
    # naming the production database without the confirmation is refused before any connection is made
    with pytest.raises(SystemExit) as e:
        bk.main(["restore", str(out), "--into-db", "madio_crm", "--replace"])
    assert "production" in str(e.value)
    with pytest.raises(SystemExit):
        bk.main(["restore", str(out), "--into-db", "madio_crm"])
    assert bk.main(["verify", str(out)]) == 0
    assert "OK: 1203 records in 3 collections" in capsys.readouterr().out
