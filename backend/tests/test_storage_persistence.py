"""Uploads are refused rather than saved somewhere they will disappear.

On Render's free plan the server's own disk is wiped on every deploy and restart. With
STORAGE_BACKEND unset the CRM used to accept the upload, show the file, and lose it at
the next restart, leaving a document row that points at nothing. Now, on a host whose
disk is not persistent (Render sets RENDER=true), saving to the local disk is refused
with an explanation until SharePoint (or S3) is connected. Running anywhere else
(laptop, CI) is unchanged, and a Render service with a real disk mounted at the upload
folder can say so with STORAGE_LOCAL_IS_PERSISTENT=1.

Over HTTP where a route is involved, real app, in-memory database, files in a temp folder."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import storage  # noqa: E402

TENANT = server.DEFAULT_TENANT
NOW = "2026-10-01T00:00:00+00:00"


@pytest.fixture()
def world(monkeypatch, tmp_path):
    db = AsyncMongoMockClient()["storage_persistence"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "uploads")
    for var in ("STORAGE_BACKEND", "RENDER", "STORAGE_LOCAL_IS_PERSISTENT", "REQUIRE_PERSISTENT_STORAGE"):
        monkeypatch.delenv(var, raising=False)
    asyncio.run(db.users.insert_one({"id": "u-boss", "tenant_id": TENANT, "username": "boss", "name": "Boss", "role": "admin",
                                     "pin_hash": "x", "icon": "XX", "color": "#333", "pages": None, "created_at": NOW}))
    asyncio.run(db.leads.insert_one({"id": "l1", "tenant_id": TENANT, "name": "Ravi", "phone": "9876543210",
                                     "date": "2026-10-01", "stage": "New", "created_at": NOW}))
    return TestClient(server.app), db, tmp_path / "uploads"


def _boss():
    return {"Authorization": "Bearer " + auth.create_token("u-boss", "boss", "admin")}


def _files(root):
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


def test_a_host_with_a_wiped_disk_refuses_to_save_locally(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(storage.StorageNotPersistent) as e:
        storage.save("madio", "lead", "a.png", b"data")
    assert "SharePoint" in str(e.value) and "lost" in str(e.value)
    assert _files(tmp_path / "uploads") == []
    st = storage.status()
    assert st["persistent"] is False and st["uploads_blocked"] is True and st["problem"]


def test_it_is_a_storage_error_so_callers_that_handle_those_still_catch_it():
    assert issubclass(storage.StorageNotPersistent, storage.SharePointError)


@pytest.mark.parametrize("env", [{}, {"STORAGE_LOCAL_IS_PERSISTENT": "1", "RENDER": "true"}, {"RENDER": "true", "STORAGE_BACKEND": "local",
                                                                                              "STORAGE_LOCAL_IS_PERSISTENT": "true"}])
def test_everywhere_else_saving_locally_works_as_before(monkeypatch, tmp_path, env):
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "uploads")
    for var in ("STORAGE_BACKEND", "RENDER", "STORAGE_LOCAL_IS_PERSISTENT", "REQUIRE_PERSISTENT_STORAGE"):
        monkeypatch.delenv(var, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    url = storage.save("madio", "lead", "a.png", b"data")
    assert url == "/uploads/madio/lead/a.png" and len(_files(tmp_path / "uploads")) == 1


def test_it_can_be_demanded_anywhere(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    monkeypatch.setenv("REQUIRE_PERSISTENT_STORAGE", "1")
    with pytest.raises(storage.StorageNotPersistent):
        storage.save("madio", "lead", "a.png", b"data")


def test_a_connected_sharepoint_is_not_affected_by_the_local_disk_rule(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("STORAGE_BACKEND", "sharepoint")
    saved = {}
    monkeypatch.setattr(storage, "sharepoint_save", lambda *a: saved.setdefault("args", a) and "sharepoint:d/i")
    assert storage.save("madio", "lead", "a.png", b"data") == "sharepoint:d/i"
    assert storage.status()["persistent"] is True


def test_the_upload_route_says_why_and_leaves_nothing_behind(world, monkeypatch):
    client, db, root = world
    monkeypatch.setenv("RENDER", "true")
    r = client.post("/api/documents", headers=_boss(), data={"entity_type": "lead", "entity_id": "l1"},
                    files={"file": ("a.png", b"\x89PNG\r\n\x1a\n", "image/png")})
    assert r.status_code == 503
    assert "SharePoint" in r.json()["detail"]
    assert asyncio.run(db.documents.count_documents({})) == 0
    assert _files(root) == []


def test_the_catalogue_upload_is_refused_the_same_way(world, monkeypatch):
    client, db, root = world
    monkeypatch.setenv("RENDER", "true")
    r = client.post("/api/catalogues", headers=_boss(), data={"title": "Price list", "kind": "Price list", "audience": "internal", "division": "All"},
                    files={"file": ("list.pdf", b"%PDF-1.4\n", "application/pdf")})
    assert r.status_code == 503, r.text
    assert asyncio.run(db.catalogues.count_documents({})) == 0
    assert _files(root) == []


def test_the_health_check_reports_where_files_go_without_failing(world, monkeypatch):
    client, _, _ = world
    monkeypatch.setenv("RENDER", "true")
    # The storage/roleless_access/commit fields are a fingerprinting aid on an otherwise
    # unauthenticated route, so they only show up with the right token (test_role_required
    # covers the gate itself; this test just needs to see the fields it's checking).
    monkeypatch.setattr(server, "READY_TOKEN", "t-secret")
    h = {"X-Ready-Token": "t-secret"}
    r = client.get("/api/ready", headers=h)
    body = r.json()
    assert r.status_code == 200 and body["status"] == "ok"
    assert body["storage"] == {"backend": "local", "persistent": False}
    monkeypatch.setenv("STORAGE_LOCAL_IS_PERSISTENT", "1")
    assert client.get("/api/ready", headers=h).json()["storage"] == {"backend": "local", "persistent": True}


# --- S3 -------------------------------------------------------------------------------
# STORAGE_BACKEND=s3 wrote the file to a bucket and stored a public-style URL, but nothing
# could read it back (the download route only serves local and SharePoint files), and boto3
# is not in requirements-prod.txt, so on the real server it crashed on import. Until it is
# built properly it is refused with a reason rather than accepted and lost.

def test_s3_is_refused_with_a_reason_until_it_is_supported(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("AWS_S3_BUCKET", "some-bucket")
    with pytest.raises(storage.StorageNotPersistent) as e:
        storage.save("madio", "lead", "a.png", b"data")
    assert "s3" in str(e.value).lower() and "sharepoint" in str(e.value).lower()
    assert storage.persistent() is False
    st = storage.status()
    assert st["backend"] == "s3" and st["persistent"] is False and st["uploads_blocked"] is True and st["problem"]


def test_the_upload_route_refuses_s3_too(world, monkeypatch):
    client, db, root = world
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    r = client.post("/api/documents", headers=_boss(), data={"entity_type": "lead", "entity_id": "l1"},
                    files={"file": ("a.png", b"\x89PNG\r\n\x1a\n", "image/png")})
    assert r.status_code == 503 and "SharePoint" in r.json()["detail"]
    assert asyncio.run(db.documents.count_documents({})) == 0


def test_a_mistyped_backend_is_refused_not_quietly_treated_as_the_local_disk(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.setenv("STORAGE_BACKEND", "sharepoit")
    with pytest.raises(storage.StorageNotPersistent) as e:
        storage.save("madio", "lead", "a.png", b"data")
    assert "sharepoit" in str(e.value)
    assert _files(tmp_path / "uploads") == []
    monkeypatch.setenv("STORAGE_BACKEND", " SharePoint ")            # case and spaces are forgiven
    assert storage._backend() == "sharepoint"
