"""Tests for Phase 2: the whatsapp_conversations thread — matching an inbound
number to an existing customer/lead or opening a Visitor, the conversations
list/detail/update/link/unlink API, and sending a reply. Same approach as
test_whatsapp_cloud_api.py: call the real server.py route functions directly
with server.db monkeypatched to mongomock.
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
from models import (  # noqa: E402
    WhatsAppConversationUpdate, WhatsAppConversationLink, WhatsAppReplyCreate,
    WhatsAppConvertToLead, WhatsAppTaskCreate,
)
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
SECRET = "app-secret-from-meta"


@pytest.fixture(autouse=True)
def _mongomock_db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["wa_conv_test"])
    monkeypatch.setattr(server, "WHATSAPP_WEBHOOK_TENANT_ID", "acme")
    monkeypatch.setattr(server, "WHATSAPP_APP_SECRET", SECRET)
    yield


def _inbound(phone, text="Hello", msg_id="wamid.1"):
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"from": phone, "id": msg_id, "text": {"body": text}}]}}]}]}
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
    return SimpleNamespace(body=lambda: _ret(raw), headers={"x-hub-signature-256": sig})


async def _ret(v):
    return v


async def _make_customer(phone="9876543210", name="Asha Rao", cid="c1"):
    doc = {"id": cid, "name": name, "phone": phone, "code": f"C-{cid}"}
    stamp(doc, "customers", ADMIN)
    await server.db.customers.insert_one(dict(doc))
    return doc


async def _make_lead(phone="9876543211", name="Vijay Kumar", lid="l1"):
    doc = {"id": lid, "name": name, "phone": phone, "created_at": "2026-01-01T00:00:00+00:00"}
    stamp(doc, "leads", ADMIN)
    await server.db.leads.insert_one(dict(doc))
    return doc


async def _conv(phone):
    return await server.db.whatsapp_conversations.find_one({"phone": phone}, {"_id": 0})


# ------- matching on the first inbound message -------

def test_inbound_message_matches_an_existing_customer():
    async def run():
        await _make_customer()
        await server.whatsapp_webhook_receive(_inbound("9876543210"))
        conv = await _conv("9876543210")
        assert conv["customer_id"] == "c1" and conv["contact_name"] == "Asha Rao"
        assert conv["lead_id"] == "" and conv["visitor_id"] == ""
        msg = await server.db.whatsapp_messages.find_one({"wa_message_id": "wamid.1"}, {"_id": 0})
        assert msg["conversation_id"] == conv["id"]
    asyncio.run(run())


def test_inbound_message_matches_a_lead_when_no_customer_matches():
    async def run():
        await _make_lead()
        await server.whatsapp_webhook_receive(_inbound("9876543211"))
        conv = await _conv("9876543211")
        assert conv["lead_id"] == "l1" and conv["contact_name"] == "Vijay Kumar"
        assert conv["customer_id"] == "" and conv["visitor_id"] == ""
    asyncio.run(run())


def test_unmatched_number_opens_a_visitor_not_a_lead():
    async def run():
        await server.whatsapp_webhook_receive(_inbound("9999999999"))
        conv = await _conv("9999999999")
        assert conv["visitor_id"] and conv["customer_id"] == "" and conv["lead_id"] == ""
        visitor = await server.db.visitors.find_one({"id": conv["visitor_id"]}, {"_id": 0})
        assert visitor["phone"] == "9999999999"
        assert visitor["source"] == "WhatsApp"
        assert visitor["division"] == ""           # never guessed
        assert conv["contact_name"] == visitor["name"]
    asyncio.run(run())


def test_a_second_message_reuses_the_conversation_and_does_not_rematch():
    async def run():
        await _make_customer()
        await server.whatsapp_webhook_receive(_inbound("9876543210", msg_id="wamid.1"))
        # A human re-links it to a lead instead; the next message must not undo that.
        conv = await _conv("9876543210")
        await server.db.whatsapp_conversations.update_one({"id": conv["id"]}, {"$set": {"customer_id": "", "lead_id": "manual-l9"}})
        await server.whatsapp_webhook_receive(_inbound("9876543210", text="Second message", msg_id="wamid.2"))
        conv = await _conv("9876543210")
        assert conv["lead_id"] == "manual-l9" and conv["customer_id"] == ""
        assert conv["last_message_text"] == "Second message"
        assert conv["unread_count"] == 2
        assert await server.db.whatsapp_messages.count_documents({}) == 2
    asyncio.run(run())


def test_media_message_summarises_as_last_message_text():
    async def run():
        payload = {"entry": [{"changes": [{"value": {"messages": [
            {"from": "9888888888", "id": "wamid.m1", "type": "image",
             "image": {"id": "media-1", "mime_type": "image/jpeg"}}]}}]}]}
        raw = json.dumps(payload).encode()
        sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()
        await server.whatsapp_webhook_receive(SimpleNamespace(body=lambda: _ret(raw), headers={"x-hub-signature-256": sig}))
        conv = await _conv("9888888888")
        assert conv["last_message_text"] == "📎 image"
    asyncio.run(run())


def test_a_tenant_s_conversations_are_invisible_to_another_tenant():
    OTHER_TENANT_ADMIN = {"id": "u3", "tenant_id": "globex", "name": "Globex Admin", "role": "admin"}

    async def run():
        await server.whatsapp_webhook_receive(_inbound("9111111111"))
        rows = await server.list_whatsapp_conversations(user=OTHER_TENANT_ADMIN)
        assert rows == []
        acme_rows = await server.list_whatsapp_conversations(user=ADMIN)
        assert len(acme_rows) == 1
    asyncio.run(run())


# ------- list / detail / update / link / unlink / reply -------

def test_list_filters_by_status_assigned_to_division_and_search():
    async def run():
        await _make_customer()
        await server.whatsapp_webhook_receive(_inbound("9876543210"))
        await server.whatsapp_webhook_receive(_inbound("9222222222", msg_id="wamid.x"))
        conv2 = await _conv("9222222222")
        await server.update_whatsapp_conversation(
            conv2["id"], WhatsAppConversationUpdate(status="resolved", assigned_to="Ramesh", division="MAP"), user=ADMIN)
        assert len(await server.list_whatsapp_conversations(status="resolved", user=ADMIN)) == 1
        assert len(await server.list_whatsapp_conversations(assigned_to="Ramesh", user=ADMIN)) == 1
        assert len(await server.list_whatsapp_conversations(division="MAP", user=ADMIN)) == 1
        assert len(await server.list_whatsapp_conversations(search="Asha", user=ADMIN)) == 1
        assert len(await server.list_whatsapp_conversations(search="9222222222", user=ADMIN)) == 1
        assert len(await server.list_whatsapp_conversations(user=ADMIN)) == 2
    asyncio.run(run())


def test_get_detail_marks_the_conversation_read():
    async def run():
        await server.whatsapp_webhook_receive(_inbound("9333333333"))
        await server.whatsapp_webhook_receive(_inbound("9333333333", text="again", msg_id="wamid.2"))
        conv = await _conv("9333333333")
        assert conv["unread_count"] == 2
        out = await server.get_whatsapp_conversation(conv["id"], user=ADMIN)
        assert len(out["messages"]) == 2
        assert out["conversation"]["unread_count"] == 0
        assert (await _conv("9333333333"))["unread_count"] == 0
    asyncio.run(run())


def test_update_rejects_an_unknown_status():
    async def run():
        await server.whatsapp_webhook_receive(_inbound("9444444444"))
        conv = await _conv("9444444444")
        with pytest.raises(HTTPException) as e:
            await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(status="archived"), user=ADMIN)
        assert e.value.status_code == 400
    asyncio.run(run())


def test_manual_link_overrides_the_automatic_match_and_unlink_clears_it():
    async def run():
        c2 = await _make_customer(phone="9555555555", name="Second Customer", cid="c2")
        await server.whatsapp_webhook_receive(_inbound("9666666666"))     # opens as a Visitor, no match
        conv = await _conv("9666666666")
        linked = await server.link_whatsapp_conversation(conv["id"], WhatsAppConversationLink(customer_id="c2"), user=ADMIN)
        assert linked["customer_id"] == "c2" and linked["contact_name"] == "Second Customer"
        unlinked = await server.unlink_whatsapp_conversation(conv["id"], user=ADMIN)
        assert unlinked["customer_id"] == "" and unlinked["contact_name"] == "9666666666"
    asyncio.run(run())


def test_manual_link_to_a_lead_updates_the_display_name_too():
    # Regression: contact_name only ever followed a linked customer, so linking
    # a conversation to a lead instead left the stale Visitor-derived name showing.
    async def run():
        await _make_lead(phone="9123456780", name="Deepa Iyer", lid="l9")
        await server.whatsapp_webhook_receive(_inbound("9222333444"))   # opens as a Visitor, no match
        conv = await _conv("9222333444")
        assert conv["contact_name"] == "WhatsApp 3444"
        linked = await server.link_whatsapp_conversation(conv["id"], WhatsAppConversationLink(lead_id="l9"), user=ADMIN)
        assert linked["lead_id"] == "l9" and linked["contact_name"] == "Deepa Iyer"
    asyncio.run(run())


def test_link_refuses_a_customer_from_another_tenant():
    OTHER_TENANT_ADMIN = {"id": "u3", "tenant_id": "globex", "name": "Globex Admin", "role": "admin"}

    async def run():
        await server.db.customers.insert_one(stamp({"id": "gx1", "name": "Globex Co", "phone": "9000000000"},
                                                    "customers", OTHER_TENANT_ADMIN))
        await server.whatsapp_webhook_receive(_inbound("9777777777"))
        conv = await _conv("9777777777")
        with pytest.raises(HTTPException) as e:
            await server.link_whatsapp_conversation(conv["id"], WhatsAppConversationLink(customer_id="gx1"), user=ADMIN)
        assert e.value.status_code == 400
    asyncio.run(run())


def test_send_reply_records_an_outbound_message_and_updates_the_conversation(monkeypatch):
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")

    def fake_post(url, headers=None, json=None, timeout=None):
        return SimpleNamespace(status_code=200, text="", json=lambda: {"messages": [{"id": "wamid.OUT1"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)

    async def run():
        await server.whatsapp_webhook_receive(_inbound("9888800000"))
        conv = await _conv("9888800000")
        sent = await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(text="On our way!"), user=ADMIN)
        assert sent["direction"] == "outbound" and sent["wa_message_id"] == "wamid.OUT1"
        updated = await _conv("9888800000")
        assert updated["last_message_text"] == "On our way!"
        assert await server.db.whatsapp_messages.count_documents({"conversation_id": conv["id"]}) == 2
    asyncio.run(run())


def test_send_reply_fails_when_whatsapp_is_not_connected(monkeypatch):
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    monkeypatch.delenv("WHATSAPP_PHONE_ID", raising=False)

    async def run():
        await server.whatsapp_webhook_receive(_inbound("9888811111"))
        conv = await _conv("9888811111")
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(text="hi"), user=ADMIN)
        assert e.value.status_code == 502
    asyncio.run(run())


def test_send_reply_rejects_a_blank_message():
    async def run():
        await server.whatsapp_webhook_receive(_inbound("9888822222"))
        conv = await _conv("9888822222")
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(text="   "), user=ADMIN)
        assert e.value.status_code == 400
    asyncio.run(run())


# ------- permission gating: a Role without the whatsapp grant is refused -------

def test_conversation_routes_require_the_whatsapp_module_grant():
    async def run():
        await server.db.roles.insert_one({"id": "r1", "tenant_id": "acme", "permissions": [
            {"module": "documents", "view": True}]})
        viewer = {"id": "u9", "tenant_id": "acme", "name": "No Grant", "role": "user", "role_id": "r1"}
        await server.whatsapp_webhook_receive(_inbound("9888833333"))
        conv = await _conv("9888833333")
        with pytest.raises(HTTPException) as e:
            await server.list_whatsapp_conversations(user=viewer)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:
            await server.get_whatsapp_conversation(conv["id"], user=viewer)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:
            await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(status="pending"), user=viewer)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(text="hi"), user=viewer)
        assert e.value.status_code == 403
    asyncio.run(run())


# ------- actions from a conversation: convert to a lead, make a follow-up task -------

def test_convert_turns_the_visitor_into_a_lead_once_and_links_the_conversation():
    async def run():
        await server.whatsapp_webhook_receive(_inbound("9444400001"))     # unknown number: a Visitor
        conv = await _conv("9444400001")
        out = await server.whatsapp_conversation_to_lead(conv["id"], WhatsAppConvertToLead(name="Meera Nair"), user=ADMIN)
        lead = out["lead"]
        assert lead["name"] == "Meera Nair" and lead["phone"] == "9444400001" and lead["source"] == "WhatsApp"
        assert lead["visitor_id"] == conv["visitor_id"]
        assert out["conversation"]["lead_id"] == lead["id"]
        assert out["conversation"]["contact_name"] == "Meera Nair"
        assert out["conversation"]["phone"] == "9444400001"            # the thread's own number never moves
        visitor = await server.db.visitors.find_one({"id": conv["visitor_id"]}, {"_id": 0})
        assert visitor["stage"] == "Qualified" and visitor["converted_lead_id"] == lead["id"]
        assert visitor["name"] == "Meera Nair"
        # a second press (double-tap, retry) adopts the same lead
        again = await server.whatsapp_conversation_to_lead(conv["id"], WhatsAppConvertToLead(), user=ADMIN)
        assert again["lead"]["id"] == lead["id"]
        assert await server.db.leads.count_documents({}) == 1
    asyncio.run(run())


def test_convert_for_a_known_customer_makes_a_lead_on_that_customer():
    async def run():
        await _make_customer(phone="9444400002", name="Asha Rao", cid="c7")
        await server.whatsapp_webhook_receive(_inbound("9444400002"))
        conv = await _conv("9444400002")
        assert conv["customer_id"] == "c7" and not conv["visitor_id"]
        out = await server.whatsapp_conversation_to_lead(conv["id"], WhatsAppConvertToLead(), user=ADMIN)
        assert out["lead"]["customer_id"] == "c7" and out["lead"]["name"] == "Asha Rao"
        assert out["conversation"]["lead_id"] == out["lead"]["id"]
        assert out["conversation"]["customer_id"] == "c7" and out["conversation"]["contact_name"] == "Asha Rao"
        assert await server.db.customers.count_documents({}) == 1       # no second customer card
    asyncio.run(run())


def test_convert_adopts_the_lead_already_on_this_number_after_an_unlink():
    async def run():
        await _make_lead(phone="9444400003", name="Vijay Kumar", lid="l3")
        await server.whatsapp_webhook_receive(_inbound("9444400003"))
        conv = await _conv("9444400003")
        await server.unlink_whatsapp_conversation(conv["id"], user=ADMIN)
        out = await server.whatsapp_conversation_to_lead(conv["id"], WhatsAppConvertToLead(), user=ADMIN)
        assert out["lead"]["id"] == "l3" and out["conversation"]["lead_id"] == "l3"
        assert await server.db.leads.count_documents({}) == 1
    asyncio.run(run())


def test_follow_up_task_carries_the_conversations_links():
    async def run():
        await _make_lead(phone="9444400004", name="Deepa Iyer", lid="l4")
        await server.whatsapp_webhook_receive(_inbound("9444400004"))
        conv = await _conv("9444400004")
        await server.update_whatsapp_conversation(
            conv["id"], WhatsAppConversationUpdate(assigned_to="Ravi", division="Furniture"), user=ADMIN)
        task = await server.whatsapp_conversation_task(
            conv["id"], WhatsAppTaskCreate(title="  Send the sofa catalogue  ", due_date="2026-11-12", due_time="11:00",
                                           remind_minutes=15), user=ADMIN)
        assert task["title"] == "Send the sofa catalogue" and task["due_date"] == "2026-11-12"
        assert task["ref_type"] == "lead" and task["ref"] == "l4"
        assert task["assigned_to"] == "Ravi" and task["division"] == "Furniture"
        assert task["whatsapp_conversation_id"] == conv["id"]
        assert task["status"] == "Pending" and task["done"] is False and task["remind_minutes"] == 15
        assert task["category"] != "Follow-up"          # never the lead's own single follow-up task
        assert task["tenant_id"] == "acme" and task["created_by"] == "Admin"
        stored = await server.db.tasks.find_one({"id": task["id"]}, {"_id": 0})
        assert stored["linked_entity_name"] == "Deepa Iyer"
    asyncio.run(run())


def test_follow_up_task_needs_a_title_and_a_real_time():
    async def run():
        await server.whatsapp_webhook_receive(_inbound("9444400005"))
        conv = await _conv("9444400005")
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_conversation_task(conv["id"], WhatsAppTaskCreate(title="   "), user=ADMIN)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_conversation_task(
                conv["id"], WhatsAppTaskCreate(title="Call back", due_time="half past"), user=ADMIN)
        assert e.value.status_code == 400
        assert await server.db.tasks.count_documents({}) == 0
    asyncio.run(run())


def test_conversation_actions_stay_inside_the_tenant_and_the_role():
    OTHER = {"id": "u3", "tenant_id": "globex", "name": "Globex Admin", "role": "admin"}

    async def run():
        await server.whatsapp_webhook_receive(_inbound("9444400006"))
        conv = await _conv("9444400006")
        for call in (server.whatsapp_conversation_to_lead(conv["id"], WhatsAppConvertToLead(), user=OTHER),
                     server.whatsapp_conversation_task(conv["id"], WhatsAppTaskCreate(title="x"), user=OTHER)):
            with pytest.raises(HTTPException) as e:
                await call
            assert e.value.status_code == 404
        # whatsapp alone is not enough: making a lead or a task needs that module's own create grant
        await server.db.roles.insert_one({"id": "r2", "tenant_id": "acme", "permissions": [
            {"module": "whatsapp", "view": True, "create": True, "edit": True, "scope": "all"}]})
        inbox_only = {"id": "u8", "tenant_id": "acme", "name": "Inbox Only", "role": "user", "role_id": "r2"}
        for call in (server.whatsapp_conversation_to_lead(conv["id"], WhatsAppConvertToLead(), user=inbox_only),
                     server.whatsapp_conversation_task(conv["id"], WhatsAppTaskCreate(title="x"), user=inbox_only)):
            with pytest.raises(HTTPException) as e:
                await call
            assert e.value.status_code == 403
        assert await server.db.leads.count_documents({}) == 0 and await server.db.tasks.count_documents({}) == 0
    asyncio.run(run())
