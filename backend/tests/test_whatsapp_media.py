"""WhatsApp files: opening what a customer sends (fetched from WhatsApp, a copy kept in file storage),
attaching a file to a reply, and sending a quotation's PDF into a conversation.

Same approach as test_whatsapp_conversations.py: the real server.py route functions, server.db on
mongomock, and the Cloud API faked at notifications.requests. Synthetic data only."""
import asyncio
import hashlib
import hmac
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from starlette.datastructures import UploadFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import notifications as notif  # noqa: E402
import server  # noqa: E402
import storage  # noqa: E402
from models import WhatsAppQuotationSend  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "ZZ Admin", "role": "admin"}
OTHER = {"id": "u3", "tenant_id": "globex", "name": "ZZ Globex Admin", "role": "admin"}
SECRET = "app-secret-from-meta"
PHONE = "9000000011"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
JPEG = b"\xff\xd8\xff" + b"0" * 64
PDF = b"%PDF-1.4\n" + b"0" * 64
XLSX = b"PK\x03\x04" + b"0" * 64


@pytest.fixture(autouse=True)
def _setup(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["wa_media_test"])
    monkeypatch.setattr(server, "WHATSAPP_WEBHOOK_TENANT_ID", "acme")
    monkeypatch.setattr(server, "WHATSAPP_APP_SECRET", SECRET)
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path)
    for name in ("STORAGE_BACKEND", "RENDER", "REQUIRE_PERSISTENT_STORAGE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")
    # The webhook's background copy is tested on its own; a delivery in these tests never starts one.
    monkeypatch.setattr(server, "_whatsapp_keep_media_later", lambda tenant_id, message_id: None)
    yield


def run(c):
    return asyncio.run(c)


async def _ret(v):
    return v


def _delivery(message):
    raw = json.dumps({"entry": [{"changes": [{"value": {"messages": [message]}}]}]}).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return SimpleNamespace(body=lambda: _ret(raw), headers={"x-hub-signature-256": sig})


async def _receive(kind="image", media=None, msg_id="wamid.M1", phone=PHONE):
    media = media or {"id": "media-1", "mime_type": "image/png", "caption": "ZZ site photo"}
    await server.whatsapp_webhook_receive(_delivery({"from": phone, "id": msg_id, "type": kind, kind: media}))
    return await server.db.whatsapp_messages.find_one({"wa_message_id": msg_id}, {"_id": 0})


async def _hello(phone=PHONE):
    await server.whatsapp_webhook_receive(_delivery({"from": phone, "id": f"wamid.T{phone}", "text": {"body": "Hi"}}))
    return await server.db.whatsapp_conversations.find_one({"phone": phone}, {"_id": 0})


def _whatsapp_serves(monkeypatch, data=PNG, mime="image/png", info_status=200, size=None):
    """Fake the two reads of a customer's file: the media id's details, then the download itself."""
    calls = []

    def fake_get(url, headers=None, timeout=None, stream=False):
        calls.append(url)
        assert headers == {"Authorization": "Bearer fake-token"}
        if url.startswith(notif.GRAPH):
            return SimpleNamespace(status_code=info_status, json=lambda: {
                "url": "https://lookaside.example/whatsapp/file", "mime_type": mime,
                "file_size": len(data) if size is None else size})
        return SimpleNamespace(status_code=200, iter_content=lambda chunk_size=0: iter([data]))
    monkeypatch.setattr(notif.requests, "get", fake_get)
    return calls


def _whatsapp_accepts(monkeypatch, refuse=None):
    """Fake the two posts of a send: the upload (returns a media id), then the message that points at it."""
    posts = []

    def fake_post(url, headers=None, json=None, data=None, files=None, timeout=None):
        posts.append({"url": url, "json": json, "data": data, "files": files})
        if refuse:
            return SimpleNamespace(status_code=400, text="refused", json=lambda: refuse)
        if url.endswith("/media"):
            return SimpleNamespace(status_code=200, text="", json=lambda: {"id": "up-1"})
        return SimpleNamespace(status_code=200, text="", json=lambda: {"messages": [{"id": "wamid.OUT9"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)
    return posts


def _upload(name, data):
    return UploadFile(file=io.BytesIO(data), filename=name)


def _body(resp):
    return Path(resp.path).read_bytes() if hasattr(resp, "path") else resp.body


# ── what a customer sends ──────────────────────────────────────────────────
def test_the_thread_says_there_is_a_file_but_never_where_it_is_kept(monkeypatch):
    async def go():
        msg = await _receive("document", {"id": "media-2", "mime_type": "application/pdf",
                                          "filename": "../ZZ plan: v2.pdf"})
        assert msg["media_file_name"] == "ZZ plan_ v2.pdf"           # no folders, no odd characters
        _whatsapp_serves(monkeypatch, PDF, "application/pdf")
        await server.whatsapp_message_media(msg["id"], user=ADMIN)
        assert (await server.db.whatsapp_messages.find_one({"id": msg["id"]}))["media_file_url"].startswith("/uploads/acme/whatsapp/")
        thread = await server.get_whatsapp_conversation(msg["conversation_id"], user=ADMIN)
        shown = thread["messages"][0]
        assert shown["has_file"] is True and "media_file_url" not in shown
        journey = [m for m in (await server.db.whatsapp_messages.find({}, {"_id": 0}).to_list(5))]
        assert "media_file_url" not in server._whatsapp_message_view(journey[0])
    run(go())


def test_opening_a_customers_photo_fetches_it_once_and_keeps_a_copy(monkeypatch):
    async def go():
        msg = await _receive()
        calls = _whatsapp_serves(monkeypatch)
        first = await server.whatsapp_message_media(msg["id"], user=ADMIN)
        assert _body(first) == PNG and first.media_type == "image/png"
        assert first.headers["content-disposition"].startswith("inline") and first.headers["x-content-type-options"] == "nosniff"
        assert calls == [f"{notif.GRAPH}/media-1", "https://lookaside.example/whatsapp/file"]
        again = await server.whatsapp_message_media(msg["id"], user=ADMIN)
        assert _body(again) == PNG and len(calls) == 2              # the copy, not WhatsApp, the second time
        assert again.headers["content-disposition"] == 'inline; filename="image-%s.png"' % msg["created_at"][:10]
    run(go())


def test_a_photo_still_opens_when_file_storage_cannot_keep_it(monkeypatch):
    def refuse(*a, **k):
        raise storage.StorageNotPersistent("File storage isn't set up")
    monkeypatch.setattr(storage, "save", refuse)

    async def go():
        msg = await _receive()
        calls = _whatsapp_serves(monkeypatch)
        resp = await server.whatsapp_message_media(msg["id"], user=ADMIN)
        assert resp.body == PNG
        assert "media_file_url" not in await server.db.whatsapp_messages.find_one({"id": msg["id"]})
        await server.whatsapp_message_media(msg["id"], user=ADMIN)
        assert len(calls) == 4                                       # no copy: fetched from WhatsApp each time
    run(go())


def test_a_file_that_is_not_what_it_claims_is_only_ever_a_download(monkeypatch):
    async def go():
        msg = await _receive()                                       # says image/png
        _whatsapp_serves(monkeypatch, b"<html><script>alert(1)</script></html>", "image/png")
        for _ in range(2):                                           # straight from WhatsApp, then from the copy
            resp = await server.whatsapp_message_media(msg["id"], user=ADMIN)
            assert resp.media_type == "application/octet-stream"
            assert resp.headers["content-disposition"].startswith("attachment")
    run(go())


def test_a_voice_note_is_a_download_with_a_sensible_name(monkeypatch):
    async def go():
        msg = await _receive("audio", {"id": "media-3", "mime_type": "audio/ogg; codecs=opus"})
        _whatsapp_serves(monkeypatch, b"OggS" + b"0" * 32, "audio/ogg")
        resp = await server.whatsapp_message_media(msg["id"], user=ADMIN)
        assert resp.body.startswith(b"OggS") and resp.media_type == "application/octet-stream"
        assert resp.headers["content-disposition"] == 'attachment; filename="audio-%s.ogg"' % msg["created_at"][:10]
        thread = await server.get_whatsapp_conversation(msg["conversation_id"], user=ADMIN)
        assert thread["messages"][0]["media_mime_type"] == "audio/ogg; codecs=opus"   # the screen plays it from this
    run(go())


def test_a_file_whatsapp_no_longer_has_says_so(monkeypatch):
    async def go():
        msg = await _receive()
        _whatsapp_serves(monkeypatch, info_status=404)
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_message_media(msg["id"], user=ADMIN)
        assert e.value.status_code == 502 and "no longer has this file" in e.value.detail
    run(go())


def test_a_file_too_large_or_from_an_odd_address_is_refused(monkeypatch):
    _whatsapp_serves(monkeypatch, size=50 * 1024 * 1024)
    with pytest.raises(notif.WhatsAppMediaError, match="too large"):
        notif.fetch_whatsapp_media("media-1", 20 * 1024 * 1024)
    _whatsapp_serves(monkeypatch, PNG * 100, size=10)                # the details understate it
    with pytest.raises(notif.WhatsAppMediaError, match="too large"):
        notif.fetch_whatsapp_media("media-1", 100)
    with pytest.raises(notif.WhatsAppMediaError, match="no file"):
        notif.fetch_whatsapp_media("../../me/accounts", 100)
    monkeypatch.setattr(notif.requests, "get", lambda url, **k: SimpleNamespace(
        status_code=200, json=lambda: {"url": "http://plain.example/file", "mime_type": "image/png"}))
    with pytest.raises(notif.WhatsAppMediaError, match="download address"):
        notif.fetch_whatsapp_media("media-1", 100)


def test_another_company_or_a_role_without_the_inbox_cannot_open_a_file(monkeypatch):
    async def go():
        msg = await _receive()
        calls = _whatsapp_serves(monkeypatch)
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_message_media(msg["id"], user=OTHER)
        assert e.value.status_code == 404
        await server.db.roles.insert_one({"id": "r1", "tenant_id": "acme", "permissions": [
            {"module": "leads", "view": True}]})
        no_inbox = {"id": "u7", "tenant_id": "acme", "name": "ZZ Leads Only", "role": "user", "role_id": "r1"}
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_message_media(msg["id"], user=no_inbox)
        assert e.value.status_code == 403 and calls == []
        text = await server.db.whatsapp_messages.find_one({"wa_message_id": "wamid.M1"})
        await _hello("9000000012")
        plain = await server.db.whatsapp_messages.find_one({"phone": "9000000012"})
        with pytest.raises(HTTPException) as e:                      # a text message has no file
            await server.whatsapp_message_media(plain["id"], user=ADMIN)
        assert e.value.status_code == 404 and text
    run(go())


def test_the_copy_is_made_in_the_background_when_a_file_arrives(monkeypatch):
    async def go():
        msg = await _receive()
        calls = _whatsapp_serves(monkeypatch)
        await server._whatsapp_keep_media("acme", msg["id"])
        kept = await server.db.whatsapp_messages.find_one({"id": msg["id"]})
        assert kept["media_file_url"].startswith("/uploads/acme/whatsapp/") and kept["media_size"] == len(PNG)
        await server._whatsapp_keep_media("acme", msg["id"])         # a second run has nothing left to do
        assert len(calls) == 2
        await server._whatsapp_keep_media("globex", msg["id"])       # another company's id: nothing found
        _whatsapp_serves(monkeypatch, info_status=404)
        other = await _receive(msg_id="wamid.M2", media={"id": "media-9", "mime_type": "image/png"})
        await server._whatsapp_keep_media("acme", other["id"])       # never raises: opening it retries later
        assert "media_file_url" not in await server.db.whatsapp_messages.find_one({"id": other["id"]})
    run(go())


def test_a_delivery_starts_the_copy_only_for_a_file_and_only_when_connected(monkeypatch):
    started = []
    monkeypatch.setattr(server, "_whatsapp_keep_media_later", lambda tenant_id, message_id: started.append((tenant_id, message_id)))

    async def go():
        await _hello()
        assert started == []                                         # a text message has nothing to copy
        msg = await _receive()
        assert started == [("acme", msg["id"])]
    run(go())


def test_no_background_copy_without_whatsapp_or_file_storage(monkeypatch):
    monkeypatch.undo()                                               # the real _whatsapp_keep_media_later
    ran = []

    async def fake_keep(tenant_id, message_id):
        ran.append(message_id)
    monkeypatch.setattr(server, "_whatsapp_keep_media", fake_keep)

    async def go():
        monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
        monkeypatch.delenv("RENDER", raising=False)
        server._whatsapp_keep_media_later("acme", "m1")              # WhatsApp not connected
        monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
        monkeypatch.setenv("RENDER", "true")                         # a disk that is wiped on restart
        monkeypatch.delenv("STORAGE_BACKEND", raising=False)
        monkeypatch.delenv("STORAGE_LOCAL_IS_PERSISTENT", raising=False)
        server._whatsapp_keep_media_later("acme", "m2")
        monkeypatch.delenv("RENDER", raising=False)
        server._whatsapp_keep_media_later("acme", "m3")
        await asyncio.sleep(0)
        await asyncio.gather(*server._WA_MEDIA_TASKS)
    run(go())
    assert ran == ["m3"]


# ── what staff send ────────────────────────────────────────────────────────
def test_attaching_a_pdf_uploads_it_then_sends_it_as_a_document(monkeypatch):
    posts = _whatsapp_accepts(monkeypatch)

    async def go():
        conv = await _hello()
        sent = await server.send_whatsapp_media(conv["id"], file=_upload("ZZ invoice 12.pdf", PDF),
                                                caption="  Your invoice  ", user=ADMIN)
        upload, message = posts
        assert upload["url"] == f"{notif.GRAPH}/12345/media"
        assert upload["data"] == {"messaging_product": "whatsapp", "type": "application/pdf"}
        assert upload["files"]["file"] == ("ZZ invoice 12.pdf", PDF, "application/pdf")
        assert message["json"] == {"messaging_product": "whatsapp", "to": "91" + PHONE, "type": "document",
                                   "document": {"id": "up-1", "caption": "Your invoice", "filename": "ZZ invoice 12.pdf"}}
        assert sent["direction"] == "outbound" and sent["media_type"] == "document" and sent["has_file"] is True
        assert sent["wa_message_id"] == "wamid.OUT9" and sent["by_user"] == "ZZ Admin" and "media_file_url" not in sent
        assert (await server.db.whatsapp_conversations.find_one({"id": conv["id"]}))["last_message_text"] == "📎 ZZ invoice 12.pdf"
        copy = await server.whatsapp_message_media(sent["id"], user=ADMIN)   # exactly what went out
        assert _body(copy) == PDF and copy.media_type == "application/pdf"
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_message_media(sent["id"], user=OTHER)
        assert e.value.status_code == 404
    run(go())


def test_a_picture_goes_as_a_picture_and_an_excel_file_as_a_download(monkeypatch):
    posts = _whatsapp_accepts(monkeypatch)

    async def go():
        conv = await _hello()
        pic = await server.send_whatsapp_media(conv["id"], file=_upload("ZZ sofa.JPG", JPEG), caption="", user=ADMIN)
        assert pic["media_type"] == "image" and posts[1]["json"]["image"] == {"id": "up-1"}
        sheet = await server.send_whatsapp_media(conv["id"], file=_upload("ZZ estimate.xlsx", XLSX), caption="", user=ADMIN)
        assert sheet["media_type"] == "document"
        resp = await server.whatsapp_message_media(sheet["id"], user=ADMIN)
        assert resp.media_type == "application/octet-stream" and resp.headers["content-disposition"].startswith("attachment")
    run(go())


def test_files_whatsapp_or_the_crm_should_not_send_are_refused_before_anything_leaves(monkeypatch):
    posts = _whatsapp_accepts(monkeypatch)

    async def go():
        conv = await _hello()
        for name, data in (("ZZ tool.exe", b"MZ" + b"0" * 32), ("ZZ fake.pdf", b"<html></html>"),
                           ("ZZ empty.pdf", b""), ("ZZ big.pdf", PDF + b"0" * server.MAX_DOCUMENT_BYTES)):
            with pytest.raises(HTTPException) as e:
                await server.send_whatsapp_media(conv["id"], file=_upload(name, data), caption="", user=ADMIN)
            assert e.value.status_code == 400
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_media(conv["id"], file=_upload("ZZ a.pdf", PDF), caption="", user=OTHER)
        assert e.value.status_code == 404
        await server.db.roles.insert_one({"id": "r2", "tenant_id": "acme", "permissions": [
            {"module": "whatsapp", "view": True}]})
        reader = {"id": "u8", "tenant_id": "acme", "name": "ZZ Reader", "role": "user", "role_id": "r2"}
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_media(conv["id"], file=_upload("ZZ a.pdf", PDF), caption="", user=reader)
        assert e.value.status_code == 403
        assert posts == [] and await server.db.whatsapp_messages.count_documents({"direction": "outbound"}) == 0
    run(go())


def test_a_refused_send_records_nothing_and_explains_the_24_hour_rule(monkeypatch):
    async def go():
        conv = await _hello()
        _whatsapp_accepts(monkeypatch, refuse={"error": {"code": 131047, "message": "Re-engagement message"}})
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_media(conv["id"], file=_upload("ZZ a.pdf", PDF), caption="", user=ADMIN)
        assert e.value.status_code == 502 and "more than 24 hours" in e.value.detail
        assert await server.db.whatsapp_messages.count_documents({"direction": "outbound"}) == 0
        monkeypatch.delenv("WHATSAPP_TOKEN")
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_media(conv["id"], file=_upload("ZZ a.pdf", PDF), caption="", user=ADMIN)
        assert e.value.status_code == 502 and "isn't connected" in e.value.detail
    run(go())


# ── sending a quotation ────────────────────────────────────────────────────
async def _quote(qid="q1", user=ADMIN, **fields):
    doc = {"quote_no": f"ZZ-{qid}", "date": "2026-11-01", "customer": "ZZ Customer", "division": "Furniture",
           "by_user": user["name"], **fields}
    await server.normalize_quote_template(doc, None, user)
    # A fixed number to assert on (a real save auto-numbers it).
    doc.update(quote_no=f"ZZ-{qid}", id=qid, version=1, created_at=f"2026-11-01T00:00:0{len(qid)}")
    stamp(doc, "quotes", user)
    await server.db.quotes.insert_one(dict(doc))
    await server.db.quote_lines.insert_one({"id": f"l-{qid}", "tenant_id": user["tenant_id"], "quote_id": qid,
                                            "version": 1, "description": "ZZ Sofa", "qty": 1, "rate": 50000})
    return doc


def test_a_quotation_goes_to_its_own_customer_as_a_pdf_and_shows_on_its_timeline(monkeypatch):
    posts = _whatsapp_accepts(monkeypatch)

    async def go():
        conv = await _hello()
        await _quote("q1", phone=PHONE)
        sent = await server.send_whatsapp_quotation(conv["id"], WhatsAppQuotationSend(quote_id="q1", caption="As discussed"),
                                                    user=ADMIN)
        name, pdf, mime = posts[0]["files"]["file"]
        assert name == "Quotation ZZ-q1.pdf" and pdf.startswith(b"%PDF") and mime == "application/pdf"
        assert posts[1]["json"]["document"] == {"id": "up-1", "caption": "As discussed", "filename": "Quotation ZZ-q1.pdf"}
        assert sent["ref_type"] == "quote" and sent["ref_id"] == "q1" and sent["media_file_name"] == "Quotation ZZ-q1.pdf"
        log = (await server.db.quotes.find_one({"id": "q1"}))["log"]
        assert log[-1]["kind"] == "whatsapp" and log[-1]["text"] == f"Quotation ZZ-q1 sent on WhatsApp to {PHONE}"
        copy = await server.whatsapp_message_media(sent["id"], user=ADMIN)
        assert _body(copy) == pdf
    run(go())


def test_a_quotation_made_for_someone_else_is_never_sent_to_this_number(monkeypatch):
    posts = _whatsapp_accepts(monkeypatch)

    async def go():
        conv = await _hello()
        await _quote("q2", phone="9000000099", customer_id="c-else")
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_quotation(conv["id"], WhatsAppQuotationSend(quote_id="q2"), user=ADMIN)
        assert e.value.status_code == 400 and "someone else" in e.value.detail
        with pytest.raises(HTTPException) as e:                      # another company's quotation: not found
            await server.send_whatsapp_quotation(conv["id"], WhatsAppQuotationSend(quote_id="q2"), user=OTHER)
        assert e.value.status_code == 404
        assert posts == [] and "log" not in await server.db.quotes.find_one({"id": "q2"})
        # Linking the conversation to that customer is what makes it theirs.
        await server.db.whatsapp_conversations.update_one({"id": conv["id"]}, {"$set": {"customer_id": "c-else"}})
        await server.send_whatsapp_quotation(conv["id"], WhatsAppQuotationSend(quote_id="q2"), user=ADMIN)
        assert len(posts) == 2
    run(go())


def test_the_quotations_offered_are_this_persons_and_only_ones_the_caller_may_open():
    async def go():
        conv = await _hello()
        await server.db.whatsapp_conversations.update_one({"id": conv["id"]}, {"$set": {"lead_id": "lead-1"}})
        await _quote("q1", phone="91" + PHONE)                       # same number, written with the country code
        await _quote("q22", lead_id="lead-1", by_user="ZZ Someone Else")
        await _quote("q333", phone="9000000099")                     # another customer's
        await _quote("q4444", user=OTHER, phone=PHONE)               # another company's
        rows = await server.whatsapp_conversation_quotations(conv["id"], user=ADMIN)
        assert [r["id"] for r in rows] == ["q22", "q1"]              # newest first
        assert rows[0]["display_no"] == "ZZ-q22" and rows[0]["division"] == "Furniture"
        await server.db.roles.insert_one({"id": "r3", "tenant_id": "acme", "permissions": [
            {"module": "whatsapp", "view": True, "create": True, "scope": "all"},
            {"module": "quotes", "view": True, "scope": "own"}]})
        own = {"id": "u5", "tenant_id": "acme", "name": "ZZ Admin", "role": "user", "role_id": "r3"}
        assert [r["id"] for r in await server.whatsapp_conversation_quotations(conv["id"], user=own)] == ["q1"]
        with pytest.raises(HTTPException) as e:                      # outside their own scope reads as not found
            await server.send_whatsapp_quotation(conv["id"], WhatsAppQuotationSend(quote_id="q22"), user=own)
        assert e.value.status_code == 404
        await server.db.roles.insert_one({"id": "r4", "tenant_id": "acme", "permissions": [
            {"module": "whatsapp", "view": True, "create": True, "scope": "all"}]})
        inbox_only = {"id": "u6", "tenant_id": "acme", "name": "ZZ Inbox", "role": "user", "role_id": "r4"}
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_conversation_quotations(conv["id"], user=inbox_only)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_conversation_quotations(conv["id"], user=OTHER)
        assert e.value.status_code == 404
    run(go())
