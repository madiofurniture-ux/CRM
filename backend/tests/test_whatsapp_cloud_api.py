"""Tests for Phase 4: real WhatsApp Cloud API send (credential-gated,
mocked HTTP) and the inbound webhook. Same approach as test_documents.py.
"""
import asyncio
import hashlib
import hmac
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import notifications as notif  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}


@pytest.fixture(autouse=True)
def _mongomock_db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["wa_cloud_test"])
    yield


def test_send_whatsapp_says_so_when_it_is_not_connected(monkeypatch):
    # Nothing leaves the CRM without credentials, so the log must not say "Sent".
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_ID", raising=False)
    status, error = notif._send_whatsapp("919999999999", "hi")
    assert status == "Not sent"
    assert "isn't connected" in error and "WHATSAPP_TOKEN" in error


def test_sms_and_email_are_not_connected_and_say_so():
    for send in (notif._send_sms, notif._send_email):
        status, error = send("919999999999", "hi")
        assert status == "Not sent" and "isn't connected" in error


def test_the_log_records_what_really_happened(monkeypatch):
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_ID", raising=False)

    async def run():
        await notif.notify(server.db, ADMIN, "quote_created", to="9876543210", customer_name="Asha",
                           ref_type="quote", ref_id="Q-1")
        await notif.notify(server.db, ADMIN, "quote_created", to="9876543210", customer_name="Asha",
                           ref_type="quote", ref_id="Q-1", channel="sms")
        await notif.notify(server.db, ADMIN, "quote_created", to="9876543210", customer_name="Asha",
                           ref_type="quote", ref_id="Q-1", channel="carrier-pigeon")
        rows = await server.db.notification_logs.find({}, {"_id": 0}).to_list(10)
        by_channel = {r["channel"]: r for r in rows}
        assert by_channel["whatsapp"]["status"] == "Not sent" and by_channel["whatsapp"]["error"]
        assert by_channel["sms"]["status"] == "Not sent" and by_channel["sms"]["error"]
        # an unknown channel is not quietly sent by WhatsApp under the wrong name
        assert by_channel["carrier-pigeon"]["status"] == "Failed" and "channel" in by_channel["carrier-pigeon"]["error"]
    asyncio.run(run())


@pytest.mark.parametrize("stored,sent_to", [
    ("9876543210", "919876543210"),            # how the CRM stores an Indian mobile: bare 10 digits
    ("+91 98765 43210", "919876543210"),
    ("919876543210", "919876543210"),
    ("+44 7911 123456", "447911123456"),       # another country's number is passed through untouched
])
def test_the_number_is_sent_with_its_country_code(monkeypatch, stored, sent_to):
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")
    seen = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen["json"] = json
        return SimpleNamespace(status_code=200, text="{}")

    monkeypatch.setattr(notif.requests, "post", fake_post)
    assert notif._send_whatsapp(stored, "hi") == ("Sent", "")
    assert seen["json"]["to"] == sent_to


def test_a_request_that_raises_is_reported_failed(monkeypatch):
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")

    def boom(*a, **k):
        raise TimeoutError("timed out")

    monkeypatch.setattr(notif.requests, "post", boom)
    status, error = notif._send_whatsapp("9876543210", "hi")
    assert status == "Failed" and "timed out" in error


def test_send_whatsapp_calls_graph_api_when_configured(monkeypatch):
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")
    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return SimpleNamespace(status_code=200, text="")

    monkeypatch.setattr(notif.requests, "post", fake_post)
    status, error = notif._send_whatsapp("919999999999", "hi there")
    assert status == "Sent"
    assert "12345" in captured["url"]
    assert captured["headers"]["Authorization"] == "Bearer fake-token"
    assert captured["json"]["to"] == "919999999999"


def test_send_whatsapp_reports_failure_on_error_status(monkeypatch):
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")
    monkeypatch.setattr(notif.requests, "post",
                         lambda *a, **k: SimpleNamespace(status_code=401, text="bad token"))
    status, error = notif._send_whatsapp("919999999999", "hi")
    assert status == "Failed"
    assert "bad token" in error


def test_webhook_verification_echoes_challenge_on_matching_token(monkeypatch):
    monkeypatch.setattr(server, "WHATSAPP_VERIFY_TOKEN", "secret123")

    async def run():
        req = SimpleNamespace(query_params={"hub.verify_token": "secret123", "hub.challenge": "42"})
        resp = await server.whatsapp_webhook_verify(req)
        assert resp.body == b"42"
    asyncio.run(run())


SECRET = "app-secret-from-meta"
INBOUND = {"entry": [{"changes": [{"value": {"messages": [
    {"from": "919999999999", "id": "wamid.1", "text": {"body": "Hello"}}]}}]}]}


def _signed(payload, secret=SECRET, signature=None):
    """A webhook delivery as Meta sends it: the raw body plus X-Hub-Signature-256."""
    raw = json.dumps(payload).encode() if not isinstance(payload, bytes) else payload
    sig = signature if signature is not None else "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return SimpleNamespace(body=lambda: _async_ret(raw), headers={"x-hub-signature-256": sig})


def _configured(monkeypatch, tenant="acme", secret=SECRET):
    monkeypatch.setattr(server, "WHATSAPP_WEBHOOK_TENANT_ID", tenant)
    monkeypatch.setattr(server, "WHATSAPP_APP_SECRET", secret)


def _stored():
    return asyncio.run(server.db.whatsapp_messages.count_documents({}))


def test_webhook_stores_inbound_message(monkeypatch):
    _configured(monkeypatch)

    async def run():
        result = await server.whatsapp_webhook_receive(_signed(INBOUND))
        assert result == {"ok": True}
        stored = await server.db.whatsapp_messages.find_one({"phone": "919999999999"})
        assert stored["text"] == "Hello"
        assert stored["tenant_id"] == "acme"
    asyncio.run(run())


def test_webhook_refuses_an_unsigned_or_wrongly_signed_delivery(monkeypatch):
    # Anyone on the internet can POST to this URL: only Meta's signature proves who sent it.
    _configured(monkeypatch)
    bad = [_signed(INBOUND, signature=""), _signed(INBOUND, signature="sha256=" + "0" * 64),
           _signed(INBOUND, secret="someone-elses-secret"), _signed(INBOUND, signature="not-a-signature")]
    for req in bad:
        with pytest.raises(HTTPException) as e:
            asyncio.run(server.whatsapp_webhook_receive(req))
        assert e.value.status_code == 401
    # a signature over a different body is no good for this one
    other = json.dumps({"entry": []}).encode()
    forged = _signed(INBOUND, signature="sha256=" + hmac.new(SECRET.encode(), other, hashlib.sha256).hexdigest())
    with pytest.raises(HTTPException) as e:
        asyncio.run(server.whatsapp_webhook_receive(forged))
    assert e.value.status_code == 401
    assert _stored() == 0


def test_webhook_is_off_until_the_app_secret_and_tenant_are_set(monkeypatch):
    # No secret means nothing can be verified, so nothing is accepted (fail closed).
    for tenant, secret in (("acme", ""), ("", SECRET), ("", "")):
        _configured(monkeypatch, tenant=tenant, secret=secret)
        with pytest.raises(HTTPException) as e:
            asyncio.run(server.whatsapp_webhook_receive(_signed(INBOUND)))
        assert e.value.status_code == 503, (tenant, secret)
    assert _stored() == 0


def test_webhook_rejects_oversize_and_malformed_bodies(monkeypatch):
    _configured(monkeypatch)
    big = b'{"entry": [], "pad": "' + b"x" * (server.MAX_WEBHOOK_BYTES + 1) + b'"}'
    with pytest.raises(HTTPException) as e:
        asyncio.run(server.whatsapp_webhook_receive(_signed(big)))
    assert e.value.status_code == 413
    with pytest.raises(HTTPException) as e:
        asyncio.run(server.whatsapp_webhook_receive(_signed(b"{not json")))
    assert e.value.status_code == 400
    assert _stored() == 0


def test_webhook_verification_refuses_a_wrong_or_missing_token(monkeypatch):
    monkeypatch.setattr(server, "WHATSAPP_VERIFY_TOKEN", "secret123")
    for params in ({"hub.verify_token": "nope", "hub.challenge": "42"}, {"hub.challenge": "42"}):
        with pytest.raises(HTTPException) as e:
            asyncio.run(server.whatsapp_webhook_verify(SimpleNamespace(query_params=params)))
        assert e.value.status_code == 403
    monkeypatch.setattr(server, "WHATSAPP_VERIFY_TOKEN", "")      # unset: never matches an empty token
    with pytest.raises(HTTPException):
        asyncio.run(server.whatsapp_webhook_verify(SimpleNamespace(query_params={"hub.verify_token": "", "hub.challenge": "1"})))


async def _async_ret(value):
    return value


# ------- Phase 1 extensions: outbound write-back, dedup, media, statuses,
# multi-tenant routing, and the whatsapp_numbers admin CRUD. -------

def test_a_successful_send_is_recorded_in_whatsapp_messages_with_its_id(monkeypatch):
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")

    def fake_post(url, headers=None, json=None, timeout=None):
        return SimpleNamespace(status_code=200, text="",
                                json=lambda: {"messages": [{"id": "wamid.OUT1"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)

    async def run():
        await notif.notify(server.db, ADMIN, "quote_created", to="9876543210", customer_name="Asha",
                           ref_type="quote", ref_id="Q-1")
        row = await server.db.whatsapp_messages.find_one({"phone": "9876543210"}, {"_id": 0})
        assert row["direction"] == "outbound"
        assert row["wa_message_id"] == "wamid.OUT1"
        assert row["status"] == "sent"
        assert "Asha" in row["text"]
    asyncio.run(run())


def test_a_crm_outbound_notification_attaches_to_an_existing_conversation(monkeypatch):
    # A quote/payment notify() call for a number that already has an Inbox thread
    # must land in that thread (conversation_id + last_message_at/text), not only
    # in GET /journey/{phone} via notification_logs.
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")

    def fake_post(url, headers=None, json=None, timeout=None):
        return SimpleNamespace(status_code=200, text="",
                                json=lambda: {"messages": [{"id": "wamid.OUT2"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)

    async def run():
        conv = {"id": "conv-1", "tenant_id": "acme", "phone": "9876543210",
                "contact_name": "Asha", "status": "open", "last_message_at": "2026-01-01T00:00:00Z",
                "last_message_text": "hi"}
        await server.db.whatsapp_conversations.insert_one(dict(conv))
        await notif.notify(server.db, ADMIN, "quote_created", to="9876543210", customer_name="Asha",
                           ref_type="quote", ref_id="Q-1")
        row = await server.db.whatsapp_messages.find_one({"phone": "9876543210"}, {"_id": 0})
        assert row["conversation_id"] == "conv-1"
        updated = await server.db.whatsapp_conversations.find_one({"id": "conv-1"}, {"_id": 0})
        assert updated["last_message_text"] == row["text"]
        assert updated["last_message_at"] == row["created_at"]
    asyncio.run(run())


def test_a_crm_outbound_notification_never_creates_a_new_conversation(monkeypatch):
    # No existing thread for this number — a CRM notification must not fabricate
    # one; it's just an outbound send with no conversation_id, same as before.
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")

    def fake_post(url, headers=None, json=None, timeout=None):
        return SimpleNamespace(status_code=200, text="",
                                json=lambda: {"messages": [{"id": "wamid.OUT3"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)

    async def run():
        await notif.notify(server.db, ADMIN, "quote_created", to="9876500000", customer_name="Priya",
                           ref_type="quote", ref_id="Q-2")
        row = await server.db.whatsapp_messages.find_one({"phone": "9876500000"}, {"_id": 0})
        assert "conversation_id" not in row
        assert await server.db.whatsapp_conversations.count_documents({}) == 0
    asyncio.run(run())


def test_an_unsent_message_is_not_recorded_in_whatsapp_messages(monkeypatch):
    # No credentials: notify() still logs to notification_logs ("Not sent"), but
    # nothing actually went out, so the raw thread must not gain a phantom row.
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_ID", raising=False)

    async def run():
        await notif.notify(server.db, ADMIN, "quote_created", to="9876543210", customer_name="Asha",
                           ref_type="quote", ref_id="Q-1")
        assert await server.db.whatsapp_messages.count_documents({}) == 0
    asyncio.run(run())


def test_webhook_redelivery_of_the_same_message_is_not_duplicated(monkeypatch):
    _configured(monkeypatch)

    async def run():
        await server.db.whatsapp_messages.create_index(
            [("tenant_id", 1), ("wa_message_id", 1)], unique=True,
            partialFilterExpression={"wa_message_id": {"$type": "string", "$gt": ""}})
        first = await server.whatsapp_webhook_receive(_signed(INBOUND))
        second = await server.whatsapp_webhook_receive(_signed(INBOUND))     # Meta's own retry
        assert first == {"ok": True} and second == {"ok": True}
        assert await server.db.whatsapp_messages.count_documents({}) == 1
    asyncio.run(run())


def test_webhook_stores_an_inbound_image(monkeypatch):
    _configured(monkeypatch)
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"from": "919999999999", "id": "wamid.img1", "type": "image",
         "image": {"id": "media-1", "mime_type": "image/jpeg", "caption": "site photo"}}]}}]}]}

    async def run():
        await server.whatsapp_webhook_receive(_signed(payload))
        row = await server.db.whatsapp_messages.find_one({"wa_message_id": "wamid.img1"}, {"_id": 0})
        assert row["media_type"] == "image"
        assert row["media_id"] == "media-1"
        assert row["media_mime_type"] == "image/jpeg"
        assert row["media_caption"] == "site photo"
        assert row["text"] == ""
    asyncio.run(run())


def test_webhook_applies_a_delivery_status_to_the_matching_outbound_message(monkeypatch):
    _configured(monkeypatch)
    statuses = {"entry": [{"changes": [{"value": {"statuses": [
        {"id": "wamid.OUT1", "status": "delivered", "timestamp": "1700000000"}]}}]}]}

    async def run():
        await server.db.whatsapp_messages.insert_one({
            "id": "m1", "tenant_id": "acme", "phone": "9876543210", "direction": "outbound",
            "text": "hi", "wa_message_id": "wamid.OUT1", "status": "sent", "created_at": "2026-01-01T00:00:00Z"})
        await server.whatsapp_webhook_receive(_signed(statuses))
        row = await server.db.whatsapp_messages.find_one({"wa_message_id": "wamid.OUT1"}, {"_id": 0})
        assert row["status"] == "delivered"
    asyncio.run(run())


def test_webhook_routes_to_a_registered_number_s_own_tenant(monkeypatch):
    # The default tenant is "acme"; this number belongs to a second tenant, so
    # its messages must never land under the default.
    _configured(monkeypatch, tenant="acme")
    payload = {"entry": [{"changes": [{"value": {
        "metadata": {"phone_number_id": "pnid-2"},
        "messages": [{"from": "919999999999", "id": "wamid.t2", "text": {"body": "hi"}}]}}]}]}

    async def run():
        await server.db.whatsapp_numbers.insert_one(
            {"id": "n1", "tenant_id": "globex", "phone_number_id": "pnid-2"})
        await server.whatsapp_webhook_receive(_signed(payload))
        row = await server.db.whatsapp_messages.find_one({"wa_message_id": "wamid.t2"}, {"_id": 0})
        assert row["tenant_id"] == "globex"
    asyncio.run(run())


def test_whatsapp_numbers_routes_are_admin_only():
    for path, method in (("/api/whatsapp/numbers", "GET"), ("/api/whatsapp/numbers", "POST"),
                         ("/api/whatsapp/numbers/{number_id}", "DELETE")):
        route = next(r for r in server.api.routes if getattr(r, "path", "") == path and method in r.methods)
        assert any(d.call is server.require_admin for d in route.dependant.dependencies)


def test_add_list_and_remove_whatsapp_number():
    from models import WhatsAppNumberCreate

    async def run():
        added = await server.add_whatsapp_number(
            WhatsAppNumberCreate(phone_number_id="pnid-9", display_phone="+91 90000 00000", label="Showroom"),
            user=ADMIN)
        assert added["phone_number_id"] == "pnid-9" and added["tenant_id"] == "acme"
        rows = await server.list_whatsapp_numbers(user=ADMIN)
        assert len(rows) == 1 and rows[0]["id"] == added["id"]
        result = await server.remove_whatsapp_number(added["id"], user=ADMIN)
        assert result == {"ok": True}
        assert await server.list_whatsapp_numbers(user=ADMIN) == []
    asyncio.run(run())


def test_cannot_register_the_same_phone_number_id_twice():
    from models import WhatsAppNumberCreate
    OTHER_TENANT_ADMIN = {"id": "u9", "tenant_id": "globex", "name": "Globex Admin", "role": "admin"}

    async def run():
        await server.add_whatsapp_number(WhatsAppNumberCreate(phone_number_id="pnid-dup"), user=ADMIN)
        # Even a different tenant can't claim an already-registered number — the
        # webhook has to resolve one unambiguous owner for it.
        with pytest.raises(HTTPException) as e:
            await server.add_whatsapp_number(WhatsAppNumberCreate(phone_number_id="pnid-dup"), user=OTHER_TENANT_ADMIN)
        assert e.value.status_code == 400
    asyncio.run(run())


def test_whatsapp_numbers_are_tenant_scoped():
    from models import WhatsAppNumberCreate
    OTHER_TENANT_ADMIN = {"id": "u9", "tenant_id": "globex", "name": "Globex Admin", "role": "admin"}

    async def run():
        await server.add_whatsapp_number(WhatsAppNumberCreate(phone_number_id="pnid-a"), user=ADMIN)
        await server.add_whatsapp_number(WhatsAppNumberCreate(phone_number_id="pnid-b"), user=OTHER_TENANT_ADMIN)
        assert len(await server.list_whatsapp_numbers(user=ADMIN)) == 1
        assert len(await server.list_whatsapp_numbers(user=OTHER_TENANT_ADMIN)) == 1
    asyncio.run(run())
