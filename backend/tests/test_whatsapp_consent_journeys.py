"""WhatsApp consent and follow-ups (docs/WHATSAPP.md "Consent" and "Follow-ups"): a record of who agreed to offers
and how, an optional rule that Marketing templates go only to them, START / STOP keeping it current, and the Flows
step "Send a WhatsApp template". Same approach as test_whatsapp_campaigns.py: the real route functions, server.db
on mongomock, the Cloud API faked."""
import asyncio
import hashlib
import hmac
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import flows as fl  # noqa: E402
import server  # noqa: E402
import notifications as notif  # noqa: E402
import wa_inbox as wib  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "other", "name": "Other admin", "role": "admin"}
SECRET = "app-secret-from-meta"
OFFER = {"id": "t1", "name": "diwali_offer", "language": "en", "category": "MARKETING", "status": "APPROVED",
         "body": "Hi {{1}}, {{2}} has 20% off this week.", "params": 2}
THANKS = {"id": "t2", "name": "visit_thanks", "language": "en", "category": "UTILITY", "status": "APPROVED",
          "body": "Hi {{1}}, thank you for visiting us.", "params": 1}


# ---------- the rules (pure) ----------

def test_only_marketing_is_held_back():
    assert wib.marketing_block("UTILITY", opted_out=True, needs_optin=True, has_consent=False) == ""
    assert "STOP" in wib.marketing_block("MARKETING", opted_out=True, needs_optin=False, has_consent=True)
    assert wib.marketing_block("marketing", opted_out=False, needs_optin=True, has_consent=False) == \
        "no agreement to offers on record"
    assert wib.marketing_block("MARKETING", opted_out=False, needs_optin=True, has_consent=True) == ""
    assert wib.marketing_block("MARKETING", opted_out=False, needs_optin=False, has_consent=False) == ""


def test_consent_needs_a_known_source_and_settings_default_off():
    assert wib.clean_consent({"source": "In showroom", "note": " signed the visit form "}) == \
        {"source": "In showroom", "note": "signed the visit form"}
    with pytest.raises(ValueError, match="how they agreed"):
        wib.clean_consent({"source": "Bought a list"})
    assert wib.clean_consent_settings(None) == {"marketing_needs_optin": False}
    assert wib.clean_consent_settings({"marketing_needs_optin": "yes"}) == {"marketing_needs_optin": False}
    assert wib.clean_consent_settings({"marketing_needs_optin": True}) == {"marketing_needs_optin": True}


def test_a_flows_template_is_not_a_persons_reply():
    assert not wib.is_person_reply("Flow", {"via_flow": True})
    assert wib.is_person_reply("Ravi", {})


def test_flow_step_is_checked():
    step = fl.validate_step({"type": "whatsapp_template", "template_id": "t1", "values": ["{name}", "MADIO"]},
                            "Step 1", "lead", {}, [])
    assert step == {"type": "whatsapp_template", "template_id": "t1", "values": ["{name}", "MADIO"],
                    "skip_if_chatting": True}
    assert fl.validate_step({"type": "whatsapp_template", "template_id": "t1", "skip_if_chatting": False},
                            "Step 1", "lead", {}, [])["skip_if_chatting"] is False
    with pytest.raises(ValueError, match="template"):
        fl.validate_step({"type": "whatsapp_template"}, "Step 1", "lead", {}, [])
    with pytest.raises(ValueError, match="at most"):
        fl.validate_step({"type": "whatsapp_template", "template_id": "t1", "values": ["x"] * 11},
                         "Step 1", "lead", {}, [])


# ---------- through the server ----------

@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["wa_consent_test"])
    monkeypatch.setattr(server, "WHATSAPP_WEBHOOK_TENANT_ID", "acme")
    monkeypatch.setattr(server, "WHATSAPP_APP_SECRET", SECRET)
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")
    monkeypatch.setenv("WHATSAPP_WABA_ID", "waba1")
    sent = []

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "json": json})
        return SimpleNamespace(status_code=200, text="", json=lambda: {"messages": [{"id": f"wamid.out{len(sent)}"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)
    yield sent


def _signed(payload):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()

    async def body():
        return raw
    return SimpleNamespace(body=body, headers={"x-hub-signature-256": sig})


def _inbound(phone, text="Hello", msg_id="wamid.in1"):
    return _signed({"entry": [{"changes": [{"value": {"messages": [{"from": phone, "id": msg_id,
                                                                     "text": {"body": text}}]}}]}]})


async def _templates():
    for t in (OFFER, THANKS):
        await server.db.whatsapp_wa_templates.insert_one(dict(stamp(dict(t), "whatsapp_wa_templates", ADMIN)))


def _templates_sent(sent):
    return [c["json"] for c in sent if (c["json"] or {}).get("type") == "template"]


async def _flow_step(step, record):
    return await server._run_flow_step(step, "lead", "leads", {"id": record["id"], "tenant_id": "acme"}, record,
                                       record.get("stage", ""), ADMIN)


LEAD = {"id": "l1", "tenant_id": "acme", "name": "Asha Rao", "phone": "9811100030", "stage": "New"}


def test_consent_is_recorded_listed_removed_and_kept_per_company():
    async def run():
        row = await server.whatsapp_consent_add(
            server.WhatsAppConsentIn(phone="98111 00031", source="In showroom", note="visit form"), user=ADMIN)
        assert row["phone"] == "919811100031" and row["source"] == "In showroom" and row["by"] == "Admin"
        again = await server.whatsapp_consent_add(
            server.WhatsAppConsentIn(phone="9811100031", source="Phone call"), user=ADMIN)
        assert again["source"] == "Phone call"                                      # one row per number
        out = await server.whatsapp_consents(user=ADMIN)
        assert len(out["rows"]) == 1 and out["settings"] == {"marketing_needs_optin": False}
        assert "In showroom" in out["sources"]
        assert (await server.whatsapp_consents(user=OTHER))["rows"] == []
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_consent_add(server.WhatsAppConsentIn(phone="9811100031", source="Bought it"),
                                              user=ADMIN)
        assert e.value.status_code == 400
        assert await server.whatsapp_consent_remove("919811100031", user=ADMIN) == {"ok": True}
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_consent_remove("919811100031", user=ADMIN)
        assert e.value.status_code == 404
    asyncio.run(run())


def test_start_records_consent_and_stop_removes_it():
    async def run():
        await server.whatsapp_webhook_receive(_inbound("919811100032", "START", "wamid.s1"))
        row = await server.db.whatsapp_consents.find_one({"phone": "919811100032", "tenant_id": "acme"}, {"_id": 0})
        assert row and row["source"] == wib.REPLIED_START
        await server.whatsapp_webhook_receive(_inbound("919811100032", "STOP", "wamid.s2"))
        assert not await server.db.whatsapp_consents.find_one({"phone": "919811100032"})
    asyncio.run(run())


def test_offers_only_to_people_who_agreed_when_switched_on(_env):
    async def run():
        await _templates()
        await server.whatsapp_webhook_receive(_inbound("919811100033", "hi", "wamid.c1"))
        conv = await server.db.whatsapp_conversations.find_one({"phone": "919811100033"}, {"_id": 0})
        send = server.WhatsAppTemplateSend
        assert (await server.whatsapp_consent_settings_save({"marketing_needs_optin": True}, user=ADMIN)) == \
            {"marketing_needs_optin": True}
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_conversation_template(conv["id"], send(template_id="t1", values=["Asha", "MADIO"]),
                                                        user=ADMIN)
        assert "no agreement" in e.value.detail
        msg = await server.whatsapp_conversation_template(conv["id"], send(template_id="t2", values=["Asha"]),
                                                          user=ADMIN)
        assert msg["template_name"] == "visit_thanks"                               # Utility still goes
        await server.whatsapp_consent_add(server.WhatsAppConsentIn(phone="9811100033", source="Messaged us"),
                                          user=ADMIN)
        msg = await server.whatsapp_conversation_template(conv["id"], send(template_id="t1", values=["Asha", "MADIO"]),
                                                          user=ADMIN)
        assert msg["template_name"] == "diwali_offer"
    asyncio.run(run())


def test_broadcast_skips_people_without_agreement_when_switched_on(_env):
    async def run():
        await _templates()
        for lid, phone, name in (("l1", "9811100034", "Asha Rao"), ("l2", "9811100035", "Vijay Kumar")):
            await server.db.leads.insert_one(dict(stamp(
                {"id": lid, "name": name, "phone": phone, "division": "Furniture", "stage": "New",
                 "assigned_to": "Ravi", "date": "2026-12-01", "created_at": "2026-12-01T00:00:00+00:00"},
                "leads", ADMIN)))
        await server.whatsapp_consent_settings_save({"marketing_needs_optin": True}, user=ADMIN)
        await server.whatsapp_consent_add(server.WhatsAppConsentIn(phone="9811100034", source="In showroom"),
                                          user=ADMIN)
        later = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        bc = await server.whatsapp_broadcast_create(server.WhatsAppBroadcastCreate(
            name="Diwali", template_id="t1", audience=server.WhatsAppAudience(source="leads"), send_at=later,
            mapping=[{"source": "first_name"}, {"source": "company", "text": "MADIO"}]), user=ADMIN)
        await server.db.whatsapp_broadcasts.update_one({"id": bc["id"]}, {"$set": {"status": "sending"}})
        assert await server._wa_run_broadcast("acme", bc["id"]) == {"sent": 1, "failed": 0}
        rows = await server.db.whatsapp_broadcast_recipients.find({"broadcast_id": bc["id"]}, {"_id": 0}).to_list(10)
        skipped = [r for r in rows if r["status"] == "skipped"]
        assert len(skipped) == 1 and skipped[0]["error"] == "No agreement to offers"
    asyncio.run(run())


def test_flow_step_sends_the_template_filled_from_the_record(_env):
    async def run():
        await _templates()
        out = await _flow_step({"type": "whatsapp_template", "template_id": "t1", "values": ["{name}", "MADIO"],
                                "skip_if_chatting": True}, LEAD)
        assert out == "WhatsApp 'diwali_offer' to +919811100030"
        tpl = _templates_sent(_env)[-1]["template"]
        assert tpl["name"] == "diwali_offer"
        assert [p["text"] for p in tpl["components"][0]["parameters"]] == ["Asha Rao", "MADIO"]
        msg = await server.db.whatsapp_messages.find_one({"template_id": "t1"}, {"_id": 0})
        assert msg["via_flow"] is True and msg["by_user"] == "Flow"
        await _flow_step({"type": "whatsapp_template", "template_id": "t2", "values": ["{name}"]},
                         {**LEAD, "whatsapp": "9811100039"})                         # its own WhatsApp number wins
        assert _env[-1]["json"]["to"] == "919811100039"
        await _flow_step({"type": "whatsapp_template", "template_id": "t2", "values": ["{name}"]},
                         {**LEAD, "phone": "501234567", "phone_country_code": "+971"})
        assert _env[-1]["json"]["to"] == "971501234567"
    asyncio.run(run())


def test_flow_step_skips_with_a_reason(_env):
    async def run():
        await _templates()
        step = {"type": "whatsapp_template", "template_id": "t1", "values": ["{name}", "MADIO"],
                "skip_if_chatting": True}
        assert "no phone" in await _flow_step(step, {**LEAD, "phone": ""})
        assert "no longer exists" in await _flow_step({**step, "template_id": "gone"}, LEAD)
        await server.db.whatsapp_wa_templates.update_one({"id": "t2"}, {"$set": {"status": "PAUSED"}})
        assert (await _flow_step({**step, "template_id": "t2", "values": ["{name}"]}, LEAD)).startswith("skipped")
        await server.whatsapp_optout_add(server.WhatsAppOptOut(phone="9811100030"), user=ADMIN)
        assert "STOP" in await _flow_step(step, LEAD)
        before = len(_templates_sent(_env))
        await server.whatsapp_webhook_receive(_inbound("919811100036", "Is the sofa in stock?", "wamid.j1"))
        assert "24 hours" in await _flow_step(step, {**LEAD, "phone": "9811100036"})
        out = await _flow_step({**step, "skip_if_chatting": False}, {**LEAD, "phone": "9811100036"})
        assert out.startswith("WhatsApp")
        assert len(_templates_sent(_env)) == before + 1
    asyncio.run(run())


def test_a_flows_template_does_not_stop_the_waiting_timer(_env):
    async def run():
        await _templates()
        await server.whatsapp_webhook_receive(_inbound("919811100037", "Price of the bed?", "wamid.w1"))
        conv = await server.db.whatsapp_conversations.find_one({"phone": "919811100037"}, {"_id": 0})
        waiting = conv.get("awaiting_since")
        await _flow_step({"type": "whatsapp_template", "template_id": "t2", "values": ["{name}"],
                          "skip_if_chatting": False}, {**LEAD, "phone": "9811100037"})
        conv = await server.db.whatsapp_conversations.find_one({"phone": "919811100037"}, {"_id": 0})
        assert conv.get("awaiting_since") == waiting
    asyncio.run(run())


def test_flow_builder_offers_usable_templates_only():
    async def run():
        await _templates()
        await server.db.whatsapp_wa_templates.insert_one(dict(stamp(
            {**OFFER, "id": "t3", "name": "pending_one", "status": "PENDING"}, "whatsapp_wa_templates", ADMIN)))
        meta = await server.flows_meta(user=ADMIN)
        assert sorted(t["name"] for t in meta["wa_templates"]) == ["diwali_offer", "visit_thanks"]
        assert {t["id"]: t["params"] for t in meta["wa_templates"]} == {"t1": 2, "t2": 1}
        assert (await server.flows_meta(user=OTHER))["wa_templates"] == []
    asyncio.run(run())
