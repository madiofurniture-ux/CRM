"""Who may attach, list, open and delete a file, and what a browser is told it is.

Two gaps, both closed here:

1. One `documents` grant used to open every file in the company, whatever record it
   hung off: a Role that could not open payments could still open a payment proof,
   and a rep limited to their own leads could read or attach files on anyone's. A file
   now follows its record: you need the documents grant *and* the module of the record
   it belongs to (and the record has to be inside your own / team / all scope).
2. Files were served with whatever content type the uploader declared, and
   AttachmentPanel opens them in a new tab through a blob URL, which takes the
   app's own origin. An uploaded .html or .svg therefore ran script next to the sign-in
   token. Only PDFs and images are shown in the browser now; everything else downloads
   as an opaque attachment, and the uploader's declared type is never echoed back.

HTTP-level, real app, in-memory database, files in a temp directory, synthetic data."""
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
OTHER_TENANT = "other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


FULL_DOCS = ("view", "create", "edit", "delete")
ROLES = {
    # Can use documents, but holds no module that any record belongs to.
    "docs-only": [grant("documents", *FULL_DOCS)],
    "leads": [grant("documents", *FULL_DOCS), grant("leads", "view", "edit")],
    "rep-own": [grant("documents", *FULL_DOCS), grant("leads", "view", "edit", scope="own"),
                grant("quotes", "view", "edit", scope="own")],
    "accounts": [grant("documents", *FULL_DOCS), grant("invoice-gen", "view", "create", "edit")],
    # Can open records but has no documents grant at all.
    "no-docs": [grant("leads", "view", "edit")],
}
ALWAYS = ("boss", "legacy")


def _user(uid, username, role="user", tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username,
            "name": "Own Rep" if username == "rep-own" else username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": None, "created_at": NOW, **extra}


async def _seed(db):
    await db.users.insert_many(
        [_user("u-boss", "boss", "admin"), _user("u-legacy", "legacy"),
         _user("u-outsider", "outsider", "admin", tenant=OTHER_TENANT)]
        + [_user(f"u-{r}", r, role_id=f"role-{r}") for r in ROLES])
    await db.roles.insert_many([{"id": f"role-{r}", "tenant_id": TENANT, "name": r, "permissions": p}
                                for r, p in ROLES.items()])
    lead = {"tenant_id": TENANT, "name": "Ravi", "date": "2026-10-01", "stage": "New", "created_at": NOW}
    await db.leads.insert_many([{**lead, "id": "l1", "phone": "9876543210", "assigned_to": "Own Rep"},
                                {**lead, "id": "l2", "phone": "9123456780", "assigned_to": "Someone Else"}])
    await db.quotes.insert_one({"id": "q1", "tenant_id": TENANT, "quote_no": "AF-1", "date": "2026-10-01",
                                "customer": "Acme", "by_user": "Someone Else", "created_at": NOW})
    await db.payments.insert_one({"id": "pm1", "tenant_id": TENANT, "payment_id": "PAY-1", "date": "2026-10-01",
                                  "amount": 100.0, "created_at": NOW})


@pytest.fixture()
def world(monkeypatch, tmp_path):
    db = AsyncMongoMockClient()["document_access"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "uploads")
    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _h(who):
    uid = {"boss": "u-boss", "legacy": "u-legacy", "outsider": "u-outsider"}.get(who, f"u-{who}")
    return {"Authorization": "Bearer " + auth.create_token(uid, who, "admin" if who in ("boss", "outsider") else "user")}


def _upload(client, who, entity_type="lead", entity_id="l1", name="photo.png", ctype="image/png", data=b"\x89PNG\r\n\x1a\n"):
    return client.post("/api/documents", headers=_h(who), data={"entity_type": entity_type, "entity_id": entity_id},
                       files={"file": (name, data, ctype)})


def _put_file(db, doc_id, entity_type, entity_id, name, ctype, data=b"x", tenant=TENANT):
    """A document row (and its file on disk) as an earlier upload would have left it."""
    url = storage.save(tenant, entity_type, f"{doc_id}_{name}", data)
    asyncio.run(db.documents.insert_one({
        "id": doc_id, "tenant_id": tenant, "entity_type": entity_type, "entity_id": entity_id, "file_name": name,
        "file_url": url, "content_type": ctype, "size_bytes": len(data), "uploaded_by": "x", "uploaded_at": NOW,
        "category": "Other"}))


# --- a file follows its record ----------------------------------------------------------

def test_attaching_needs_the_documents_grant_and_the_records_module(world):
    client, _ = world
    assert _upload(client, "leads").status_code == 200
    assert _upload(client, "docs-only").status_code == 403           # may use documents, may not open leads
    assert _upload(client, "no-docs").status_code == 403             # may open leads, has no documents grant
    assert _upload(client, "accounts").status_code == 403            # money modules only
    for who in ALWAYS:
        assert _upload(client, who).status_code == 200, who


def test_a_rep_limited_to_their_own_records_only_attaches_to_their_own(world):
    client, _ = world
    assert _upload(client, "rep-own", "lead", "l1").status_code == 200
    assert _upload(client, "rep-own", "lead", "l2").status_code == 404      # someone else's lead: looks absent
    assert _upload(client, "rep-own", "quote", "q1").status_code == 404     # someone else's quote
    assert _upload(client, "leads", "lead", "l2").status_code == 200        # an all-records grant covers it


def test_listing_and_opening_follow_the_record_too(world):
    client, db = world
    _put_file(db, "d-lead", "lead", "l2", "brief.pdf", "application/pdf", b"%PDF-1.4")
    _put_file(db, "d-pay", "payment", "pm1", "proof.png", "image/png", b"\x89PNG\r\n\x1a\n")
    q = {"entity_type": "lead", "entity_id": "l2"}
    # list
    assert [d["id"] for d in client.get("/api/documents", params=q, headers=_h("leads")).json()] == ["d-lead"]
    assert client.get("/api/documents", params=q, headers=_h("docs-only")).status_code == 403
    assert client.get("/api/documents", params=q, headers=_h("rep-own")).json() == []     # not theirs: nothing to see
    assert client.get("/api/documents", params=q, headers=_h("no-docs")).status_code == 403
    # open
    assert client.get("/api/documents/d-lead/file", headers=_h("leads")).status_code == 200
    assert client.get("/api/documents/d-lead/file", headers=_h("rep-own")).status_code == 404
    assert client.get("/api/documents/d-lead/file", headers=_h("docs-only")).status_code == 403
    # a payment proof is the money modules' to open, not the leads team's
    assert client.get("/api/documents/d-pay/file", headers=_h("accounts")).status_code == 200
    assert client.get("/api/documents/d-pay/file", headers=_h("leads")).status_code == 403
    for who in ALWAYS:
        assert client.get("/api/documents/d-pay/file", headers=_h(who)).status_code == 200, who


def test_deleting_follows_the_record_and_needs_the_delete_grant(world):
    client, db = world
    _put_file(db, "d1", "lead", "l2", "a.png", "image/png")
    _put_file(db, "d2", "lead", "l2", "b.png", "image/png")
    assert client.delete("/api/documents/d1", headers=_h("rep-own")).status_code == 404
    assert client.delete("/api/documents/d1", headers=_h("docs-only")).status_code == 403
    assert client.delete("/api/documents/d1", headers=_h("no-docs")).status_code == 403
    assert asyncio.run(db.documents.count_documents({})) == 2
    assert client.delete("/api/documents/d1", headers=_h("leads")).status_code == 200
    assert client.delete("/api/documents/d2", headers=_h("legacy")).status_code == 200
    assert asyncio.run(db.documents.count_documents({})) == 0


def test_another_companys_file_is_not_found(world):
    client, db = world
    _put_file(db, "d-theirs", "lead", "l9", "secret.pdf", "application/pdf", b"%PDF", tenant=OTHER_TENANT)
    for who in ("boss", "leads", "legacy"):
        assert client.get("/api/documents/d-theirs/file", headers=_h(who)).status_code == 404, who
        assert client.delete("/api/documents/d-theirs", headers=_h(who)).status_code == 404, who


def test_a_crafted_file_url_cannot_leave_the_upload_folder(world):
    client, db = world
    asyncio.run(db.documents.insert_one({
        "id": "d-evil", "tenant_id": TENANT, "entity_type": "lead", "entity_id": "l1", "file_name": "passwd",
        "file_url": "/uploads/../../../../../etc/passwd", "content_type": "text/plain", "size_bytes": 1,
        "uploaded_by": "x", "uploaded_at": NOW, "category": "Other"}))
    assert client.get("/api/documents/d-evil/file", headers=_h("boss")).status_code == 404


# --- what a browser is told the file is -------------------------------------------------

RISKY = [("page.html", "text/html"), ("image.svg", "image/svg+xml"), ("data.xml", "application/xml"),
         ("run.js", "application/javascript"), ("note.txt", "text/plain"), ("sheet.xlsx", "application/vnd.ms-excel"),
         ("anything.bin", "application/x-whatever"), ("sneaky.png", "text/html")]      # a lie about the type
SAFE = [("brief.pdf", "application/pdf", b"%PDF-1.4\n"), ("photo.png", "image/png", b"\x89PNG\r\n\x1a\n"),
        ("photo.jpg", "image/jpeg", b"\xff\xd8\xff\xe0"), ("photo.webp", "image/webp", b"RIFF\x00\x00\x00\x00WEBPVP8 "),
        ("photo.gif", "image/gif", b"GIF89a")]


@pytest.mark.parametrize("name,ctype", RISKY)
def test_anything_that_could_run_in_a_page_is_served_as_a_download(world, name, ctype):
    client, db = world
    up = _upload(client, "leads", name=name, ctype=ctype, data=b"<script>alert(document.domain)</script>")
    assert up.status_code == 200, up.text
    r = client.get(f"/api/documents/{up.json()['id']}/file", headers=_h("leads"))
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0] == "application/octet-stream", r.headers["content-type"]
    assert r.headers["content-disposition"].startswith("attachment"), r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "private, no-store"
    assert b"<script>" in r.content            # the bytes are unchanged; only how they are presented


@pytest.mark.parametrize("name,ctype,data", SAFE)
def test_pdfs_and_images_still_open_in_the_browser(world, name, ctype, data):
    client, _ = world
    up = _upload(client, "leads", name=name, ctype=ctype, data=data)
    r = client.get(f"/api/documents/{up.json()['id']}/file", headers=_h("leads"))
    assert r.status_code == 200
    assert r.headers["content-type"].split(";")[0] == ctype
    assert r.headers["content-disposition"].startswith("inline")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_an_unauthenticated_request_gets_no_file(world):
    client, db = world
    _put_file(db, "d1", "lead", "l1", "a.png", "image/png")
    assert client.get("/api/documents/d1/file").status_code == 401
    assert client.get("/uploads/madio/lead/d1_a.png").status_code in (404, 405)     # no public static mount


def test_a_declared_image_that_is_not_one_is_stored_as_a_download(world):
    client, db = world
    up = _upload(client, "leads", name="photo.png", ctype="image/png", data=b"<html><script>alert(1)</script></html>")
    assert up.status_code == 200
    assert up.json()["content_type"] == "application/octet-stream"
    assert asyncio.run(db.documents.find_one({"id": up.json()["id"]}))["content_type"] == "application/octet-stream"
    r = client.get(f"/api/documents/{up.json()['id']}/file", headers=_h("leads"))
    assert r.headers["content-type"].split(";")[0] == "application/octet-stream"
    assert r.headers["content-disposition"].startswith("attachment")
    # a real PNG keeps its type
    good = _upload(client, "leads", name="photo.png", ctype="image/png; charset=binary", data=b"\x89PNG\r\n\x1a\n....")
    assert good.json()["content_type"] == "image/png"
