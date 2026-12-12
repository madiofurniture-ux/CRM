"""WhatsApp → leads (wa_lead_capture.py + server.py "WhatsApp → leads"): every new chat, the lead tag, and contact
cards shared by staff. Same set-up as test_whatsapp_campaigns.py."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import wa_lead_capture as wlc  # noqa: E402
from models import WhatsAppConversationUpdate  # noqa: E402
from tenancy import stamp  # noqa: E402
from test_whatsapp_campaigns import ADMIN, OTHER, _conv, _env, _inbound, _lead, _signed  # noqa: E402,F401


def _card(sender, cards, msg_id="wamid.card1"):
    msg = {"from": sender, "id": msg_id, "type": "contacts", "contacts": cards}
    return _signed({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]})


async def _settings(**over):
    return await server.whatsapp_lead_capture_save({"tag": "lead", **over}, user=ADMIN)


async def _leads(phone_digits):
    return await server.db.leads.find({"phone": {"$regex": phone_digits[-10:]}}, {"_id": 0}).to_list(50)


def test_settings_are_checked():
    s = wlc.clean_settings({"new_chats": True, "forwarders": [{"name": "Ravi", "phone": "98480 12345"}]})
    assert s["forwarders"] == [{"name": "Ravi", "phone": "919848012345"}] and s["tag"] == "lead"
    with pytest.raises(wlc.CaptureError):
        wlc.clean_settings({"forwarders": [{"name": "Ravi", "phone": "12"}]})
    with pytest.raises(wlc.CaptureError):
        wlc.clean_settings({"forwarders": [{"name": "A", "phone": "9848012345"}, {"name": "B", "phone": "+91 98480 12345"}]})
    assert wlc.settings_or_default({}) ["new_chats"] is False


def test_contact_cards_are_read_from_the_message():
    cards = wlc.contact_cards({"contacts": [
        {"name": {"formatted_name": "Asha Rao"}, "phones": [{"phone": "+91 98480 11111", "wa_id": "919848011111"}]},
        {"name": {"first_name": "Omar"}, "phones": [{"phone": "+971 50 123 4567"}]},
        {"name": {"formatted_name": "No number"}, "phones": []}]})
    assert cards == [{"name": "Asha Rao", "phones": ["919848011111"]}, {"name": "Omar", "phones": ["971501234567"]}]
    assert "📇 Asha Rao: +919848011111" in wlc.cards_text(cards)


def test_every_new_chat_becomes_one_lead_only_for_unknown_numbers(_env):
    async def run():
        await _settings(new_chats=True, division="Furniture", assign_to="Ravi")
        await server.whatsapp_webhook_receive(_inbound("919811200001", "Hi, sofa price?", "wamid.n1"))
        conv = await _conv("919811200001")
        assert conv["lead_id"]
        lead = await server.db.leads.find_one({"id": conv["lead_id"]}, {"_id": 0})
        assert lead["source"] == "WhatsApp" and lead["assigned_to"] == "Ravi" and lead["division"] == "Furniture"
        assert any("WhatsApp chat" in e.get("text", "") for e in lead.get("log") or [])
        await server.whatsapp_webhook_receive(_inbound("919811200001", "Hello again", "wamid.n2"))
        assert len(await _leads("919811200001")) == 1                           # second message: no second lead
        # A number with an open lead already: the chat joins it, nothing new.
        await _lead("l-old", "9811200002")
        await server.whatsapp_webhook_receive(_inbound("919811200002", "Hi", "wamid.n3"))
        assert (await _conv("919811200002"))["lead_id"] == "l-old" and len(await _leads("9811200002")) == 1
    asyncio.run(run())


def test_new_chats_off_makes_no_lead(_env):
    async def run():
        await server.whatsapp_webhook_receive(_inbound("919811200003", "Hi", "wamid.o1"))
        assert not (await _conv("919811200003"))["lead_id"] and not await _leads("9811200003")
    asyncio.run(run())


def test_the_lead_tag_makes_the_lead(_env):
    async def run():
        await _settings()
        await server.whatsapp_webhook_receive(_inbound("919811200004", "Need a wardrobe", "wamid.t1"))
        conv = await _conv("919811200004")
        out = await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(tags=["Lead"]), user=ADMIN)
        assert out["lead_id"]
        lead = await server.db.leads.find_one({"id": out["lead_id"]}, {"_id": 0})
        assert any("tagged #lead by Admin" in e.get("text", "") for e in lead.get("log") or [])
        again = await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(tags=["Lead", "hot"]), user=ADMIN)
        assert again["lead_id"] == out["lead_id"] and len(await _leads("9811200004")) == 1
    asyncio.run(run())


def test_an_auto_reply_that_tags_lead_makes_the_lead(_env):
    async def run():
        await _settings()
        await server.whatsapp_auto_replies_save({"enabled": True, "rules": [
            {"kind": "keyword", "keywords": ["price"], "reply": "Our team will send prices.", "tag": "lead"}]}, user=ADMIN)
        await server.whatsapp_webhook_receive(_inbound("919811200005", "What is the price of this sofa?", "wamid.k1"))
        assert (await _conv("919811200005"))["lead_id"]
    asyncio.run(run())


def test_staff_contact_card_makes_leads_and_answers_the_staff_member(_env):
    async def run():
        await _settings(forwarders=[{"name": "Ravi", "phone": "9848000001"}], division="MAP")
        await _lead("l-open", "9848011112", name="Kiran")
        await server.whatsapp_webhook_receive(_card("919848000001", [
            {"name": {"formatted_name": "Asha Rao"}, "phones": [{"wa_id": "919848011111"}]},
            {"name": {"formatted_name": "Kiran"}, "phones": [{"wa_id": "919848011112"}]}]))
        new = await _leads("9848011111")
        assert len(new) == 1 and new[0]["name"] == "Asha Rao" and new[0]["assigned_to"] == "Ravi"
        assert new[0]["phone"] == "9848011111" and new[0]["phone_country_code"] == "+91" and new[0]["division"] == "MAP"
        assert new[0]["source"] == "WhatsApp" and "shared on WhatsApp by Ravi" in new[0]["remarks"]
        old = await server.db.leads.find_one({"id": "l-open"}, {"_id": 0})
        assert len(await _leads("9848011112")) == 1 and "again" in old["log"][-1]["text"]
        reply = _env[-1]["json"]["text"]["body"]
        assert "Asha Rao" in reply and "new lead" in reply and "already has an open lead" in reply
        staff_conv = await _conv("919848000001")
        assert not staff_conv["lead_id"]                                          # the staff member's own chat isn't a lead
        assert not await _leads("9848000001")
        # The same card again (Meta redelivers): nothing doubles.
        await server.whatsapp_webhook_receive(_card("919848000001", [
            {"name": {"formatted_name": "Asha Rao"}, "phones": [{"wa_id": "919848011111"}]}]))
        assert len(await _leads("9848011111")) == 1
    asyncio.run(run())


def test_a_card_from_someone_not_on_the_list_is_just_a_message(_env):
    async def run():
        await _settings(forwarders=[{"name": "Ravi", "phone": "9848000001"}])
        await server.whatsapp_webhook_receive(_card("919811299999", [
            {"name": {"formatted_name": "Asha"}, "phones": [{"wa_id": "919848011113"}]}]))
        assert not await _leads("9848011113")
        msg = await server.db.whatsapp_messages.find_one({"phone": "919811299999"}, {"_id": 0})
        assert msg["text"].startswith("📇 Asha")
    asyncio.run(run())


def test_settings_are_admin_only_and_per_company(_env):
    async def run():
        await _settings(new_chats=True)
        assert (await server.whatsapp_lead_capture(user=OTHER))["new_chats"] is False
        with pytest.raises(HTTPException):
            await server.whatsapp_lead_capture_save({"forwarders": [{"name": "", "phone": "9848000001"}]}, user=ADMIN)
    asyncio.run(run())
