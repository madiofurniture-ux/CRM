"""WhatsApp campaigns (wa_business.py + server.py "WhatsApp campaigns"): Meta template messages, broadcasts with
delivery / read / reply figures, STOP / START opt-out, auto-replies and click-to-WhatsApp ad leads. Same approach as
test_whatsapp_conversations.py: the real route functions, server.db on mongomock, the Cloud API faked."""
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

import server  # noqa: E402
import notifications as notif  # noqa: E402
import wa_business as wab  # noqa: E402
from models import WhatsAppConvertToLead, WhatsAppConversationUpdate  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "other", "name": "Other admin", "role": "admin"}
SECRET = "app-secret-from-meta"
APPROVED = {"id": "t1", "name": "diwali_offer", "language": "en", "category": "MARKETING", "status": "APPROVED",
            "header_text": "Diwali at {{0}}", "body": "Hi {{1}}, {{2}} has 20% off this week. Visit us!",
            "footer": "Reply STOP to opt out", "params": 2}


# ---------- the rules (pure) ----------

def test_stop_and_start_are_only_the_word_itself():
    assert wab.opt_keyword("STOP") == "out" and wab.opt_keyword(" Unsubscribe. ") == "out"
    assert wab.opt_keyword("start") == "in"
    assert wab.opt_keyword("stop the delivery till Monday") == ""
    assert wab.opt_keyword("Hi") == ""


def test_phone_key_reads_whatsapp_and_crm_numbers_alike():
    assert wab.phone_key("919876543210") == "919876543210"
    assert wab.phone_key("9876543210") == "919876543210"
    assert wab.phone_key("98765") == ""


def test_new_template_is_checked_like_meta_checks_it():
    ok = wab.check_new_template({"name": "Diwali Offer", "category": "marketing", "body": "Hi {{1}}, offer for you!",
                                 "examples": ["Asha"], "quick_replies": ["Yes", "Stop"]})
    assert ok["name"] == "diwali_offer" and ok["params"] == 1
    payload = wab.meta_payload(ok)
    body = next(c for c in payload["components"] if c["type"] == "BODY")
    assert body["example"] == {"body_text": [["Asha"]]}
    assert payload["components"][-1]["buttons"][0] == {"type": "QUICK_REPLY", "text": "Yes"}
    for bad, words in [({"name": "x", "body": "Hi {{2}} there"}, "in order"),
                       ({"name": "x", "body": "{{1}} hello"}, "starts or ends"),
                       ({"name": "x", "body": "Hi {{1}} there"}, "example"),
                       ({"name": "x", "body": "Hi", "url": "http://x.in", "url_text": "Go"}, "https"),
                       ({"name": "Bad name!", "body": "Hi"}, "small letters")]:
        with pytest.raises(wab.WaError) as e:
            wab.check_new_template(bad)
        assert words in str(e.value)


def test_template_fields_must_all_be_filled_and_text_is_kept():
    with pytest.raises(wab.WaError):
        wab.fill_params(APPROVED, ["Asha"])
    values = wab.fill_params(APPROVED, ["Asha", "Madio Furniture"])
    msg = wab.template_message(APPROVED, values)
    assert msg["template"]["components"][0]["parameters"][1] == {"type": "text", "text": "Madio Furniture"}
    assert "Hi Asha, Madio Furniture has 20% off" in wab.template_text(APPROVED, values)


def test_recipients_drop_bad_repeated_and_opted_out_numbers():
    people = [{"name": "A", "phone": "9876543210"}, {"name": "A again", "phone": "+91 98765 43210"},
              {"name": "B", "phone": "123"}, {"name": "C", "phone": "9000000001"},
              {"name": "D", "phone": "501234567", "phone_country_code": "+971"}]
    out = wab.recipients(people, ["919000000001"])
    assert [p["wa"] for p in out["send"]] == ["919876543210", "971501234567"]
    assert out["skipped"] == {"invalid": 1, "repeated": 1, "opted_out": 1}


def test_pasted_numbers_with_and_without_names():
    rows = wab.parse_numbers("Asha Rao, 98765 43210\n+919000000001\nno number here\n+971 50 123 4567 Omar")
    assert rows[0] == {"name": "Asha Rao", "phone": "9876543210", "phone_country_code": "+91"}
    assert rows[1]["phone"] == "9000000001"
    assert wab.phone_key(rows[2]["phone"], rows[2]["phone_country_code"]) == "971501234567"
    assert rows[2]["name"] == "Omar"


def test_delivery_states_never_go_backwards_and_stats_add_up():
    assert wab.next_state("read", "delivered") == "read"
    assert wab.next_state("sent", "failed") == "failed"
    assert wab.next_state("delivered", "failed") == "delivered"
    assert wab.next_state("replied", "read") == "replied"
    s = wab.stats([{"status": x} for x in ("sent", "delivered", "read", "replied", "failed", "queued")])
    assert (s["sent"], s["delivered"], s["read"], s["replied"], s["failed"]) == (4, 3, 2, 1, 1)
    assert s["read_pct"] == 67


def test_auto_reply_rules_welcome_keyword_away_and_cooldown():
    rules = wab.clean_rules([
        {"kind": "welcome", "reply": "Welcome to {company}!"},
        {"kind": "keyword", "keywords": ["price", "rate"], "reply": "Our price list: …", "tag": "Price ask"},
        {"kind": "away", "reply": "We're closed now."}])
    now = datetime(2026, 12, 5, 6, 0, tzinfo=timezone.utc)          # 11:30 IST, a Saturday
    picked = wab.pick_rules(rules, "What is the PRICE?", first_message=True, open_now=True, fired={}, now=now)
    assert [r["kind"] for r in picked] == ["welcome", "keyword"]
    fired = {r["id"]: now.isoformat() for r in picked}
    again = wab.pick_rules(rules, "price please", first_message=False, open_now=False, fired=fired,
                           now=now + timedelta(hours=1))
    assert [r["kind"] for r in again] == ["away"]                    # keyword cooling down; away fires
    assert wab.pick_rules(rules, "priceless", first_message=False, open_now=True, fired={}) == []
    assert wab.within_hours({"days": [5], "start": "10:00", "end": "20:00"}, now)
    assert not wab.within_hours({"days": [0], "start": "10:00", "end": "20:00"}, now)
    with pytest.raises(wab.WaError):
        wab.clean_rules([{"kind": "keyword", "reply": "x"}])


def test_click_to_whatsapp_ad_is_read_from_the_referral():
    msg = {"referral": {"source_type": "ad", "source_id": "123", "headline": "Sofa sale", "ctwa_clid": "abc"}}
    src = wab.ad_source(msg)
    assert src["headline"] == "Sofa sale" and wab.ad_label(src) == "From a click-to-WhatsApp ad: Sofa sale"
    assert wab.ad_source({"text": {"body": "hi"}}) == {}


# ---------- through the server ----------

@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["wa_campaign_test"])
    monkeypatch.setattr(server, "WHATSAPP_WEBHOOK_TENANT_ID", "acme")
    monkeypatch.setattr(server, "WHATSAPP_APP_SECRET", SECRET)
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")
    monkeypatch.setenv("WHATSAPP_WABA_ID", "waba1")
    sent = []

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "json": json})
        if url.endswith("/message_templates"):
            return SimpleNamespace(status_code=200, text="", json=lambda: {"id": "m99", "status": "PENDING", "category": "MARKETING"})
        return SimpleNamespace(status_code=200, text="", json=lambda: {"messages": [{"id": f"wamid.out{len(sent)}"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)
    yield sent


def _signed(payload):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()

    async def body():
        return raw
    return SimpleNamespace(body=body, headers={"x-hub-signature-256": sig})


def _inbound(phone, text="Hello", msg_id="wamid.in1", referral=None):
    msg = {"from": phone, "id": msg_id, "text": {"body": text}}
    if referral:
        msg["referral"] = referral
    return _signed({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]})


def _status(wa_id, status):
    return _signed({"entry": [{"changes": [{"value": {"statuses": [{"id": wa_id, "status": status}]}}]}]})


async def _conv(phone):
    return await server.db.whatsapp_conversations.find_one({"phone": phone}, {"_id": 0})


async def _template(**over):
    doc = stamp({**APPROVED, **over}, "whatsapp_wa_templates", ADMIN)
    await server.db.whatsapp_wa_templates.insert_one(dict(doc))
    return doc


async def _lead(lid, phone, name="Asha Rao", division="Furniture"):
    doc = stamp({"id": lid, "name": name, "phone": phone, "division": division, "stage": "New",
                 "assigned_to": "Ravi", "date": "2026-12-01", "created_at": "2026-12-01T00:00:00+00:00"}, "leads", ADMIN)
    await server.db.leads.insert_one(dict(doc))
    return doc


def test_stop_opts_out_confirms_and_start_opts_back_in(_env):
    async def run():
        await server.whatsapp_webhook_receive(_inbound("919811100001", "STOP", "wamid.a"))
        assert await server.db.whatsapp_optouts.find_one({"phone": "919811100001", "tenant_id": "acme"})
        conv = await _conv("919811100001")
        assert conv["opted_out"] is True
        assert "won't get offers" in _env[-1]["json"]["text"]["body"]
        detail = await server.get_whatsapp_conversation(conv["id"], user=ADMIN)
        assert detail["conversation"]["opted_out"] and detail["conversation"]["window_open"]
        assert await server.whatsapp_optouts(user=OTHER) == []                    # another company never sees it
        await server.whatsapp_webhook_receive(_inbound("919811100001", "start", "wamid.b"))
        assert not await server.db.whatsapp_optouts.find_one({"phone": "919811100001"})
        assert (await _conv("919811100001"))["opted_out"] is False
    asyncio.run(run())


def test_template_sync_reads_meta_and_marks_missing_ones_deleted(monkeypatch):
    meta_rows = [{"id": "m1", "name": "order_update", "language": "en", "category": "UTILITY", "status": "APPROVED",
                  "components": [{"type": "BODY", "text": "Hi {{1}}, your order {{2}} is ready."}]}]
    monkeypatch.setattr(notif.requests, "get", lambda url, headers=None, timeout=None: SimpleNamespace(
        status_code=200, text="", json=lambda: {"data": meta_rows}))

    async def run():
        await _template(id="old", name="gone_template", status="APPROVED")
        out = await server.whatsapp_wa_templates_sync(user=ADMIN)
        names = {t["name"]: t for t in out["templates"]}
        assert names["order_update"]["params"] == 2 and names["order_update"]["status"] == "APPROVED"
        assert names["gone_template"]["status"] == "DELETED"
        await server.whatsapp_wa_templates_sync(user=ADMIN)                       # again: no duplicate
        assert await server.db.whatsapp_wa_templates.count_documents({"name": "order_update"}) == 1
    asyncio.run(run())


def test_new_template_goes_to_meta_and_waits_for_approval(_env):
    async def run():
        doc = await server.whatsapp_wa_template_create(
            {"name": "visit_reminder", "category": "UTILITY", "body": "Hi {{1}}, see you at the showroom today.",
             "examples": ["Asha"]}, user=ADMIN)
        assert doc["status"] == "PENDING" and doc["meta_id"] == "m99"
        assert _env[-1]["url"].endswith("/waba1/message_templates")
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_wa_template_create({"name": "visit_reminder", "body": "Hi {{1}}, again.",
                                                      "examples": ["A"], "category": "UTILITY"}, user=ADMIN)
        assert e.value.status_code == 409
    asyncio.run(run())


def test_template_into_a_conversation_and_marketing_refused_after_stop(_env):
    async def run():
        await _template()
        await server.whatsapp_webhook_receive(_inbound("919811100002", "hi", "wamid.c"))
        conv = await _conv("919811100002")
        msg = await server.whatsapp_conversation_template(
            conv["id"], server.WhatsAppTemplateSend(template_id="t1", values=["Asha", "Madio Furniture"]), user=ADMIN)
        assert msg["template_name"] == "diwali_offer" and "Hi Asha" in msg["text"]
        assert _env[-1]["json"]["type"] == "template"
        with pytest.raises(HTTPException):          # a field left empty
            await server.whatsapp_conversation_template(
                conv["id"], server.WhatsAppTemplateSend(template_id="t1", values=["Asha"]), user=ADMIN)
        await server.whatsapp_optout_add(server.WhatsAppOptOut(phone="9811100002"), user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_conversation_template(
                conv["id"], server.WhatsAppTemplateSend(template_id="t1", values=["Asha", "X"]), user=ADMIN)
        assert "STOP" in e.value.detail
    asyncio.run(run())


def test_broadcast_to_leads_counts_delivery_read_and_replies(_env):
    async def run():
        await _template()
        await _lead("l1", "9811100010", "Asha Rao")
        await _lead("l2", "9811100011", "Vijay Kumar")
        await _lead("l3", "9811100010", "Asha again")         # same number: once
        await _lead("l4", "12345", "Bad number")
        await _lead("l5", "9811100012", "Opted out")
        await _lead("l6", "9811100013", "D&W lead", division="D&W")
        await server.whatsapp_optout_add(server.WhatsAppOptOut(phone="9811100012"), user=ADMIN)
        aud = server.WhatsAppAudience(source="leads", division="Furniture")
        preview = await server.whatsapp_broadcast_audience(aud, user=ADMIN)
        assert preview["count"] == 2 and preview["skipped"] == {"invalid": 1, "repeated": 1, "opted_out": 1}
        later = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        bc = await server.whatsapp_broadcast_create(server.WhatsAppBroadcastCreate(
            name="Diwali", template_id="t1", audience=aud, send_at=later,
            mapping=[{"source": "first_name"}, {"source": "company", "text": "MADIO"}]), user=ADMIN)
        assert bc["status"] == "scheduled" and bc["total"] == 2
        await server.db.whatsapp_broadcasts.update_one({"id": bc["id"]}, {"$set": {"status": "sending"}})
        out = await server._wa_run_broadcast("acme", bc["id"])
        assert out == {"sent": 2, "failed": 0}
        params = [c["json"]["template"]["components"][0]["parameters"][0]["text"] for c in _env if c["json"].get("type") == "template"]
        assert sorted(params) == ["Asha", "Vijay"]
        logged = await server.db.leads.find({"log.kind": "whatsapp-broadcast"}, {"_id": 0, "id": 1}).to_list(10)
        assert sorted(r["id"] for r in logged) in (["l1", "l2"], ["l2", "l3"])     # one of the two Asha leads
        rows = await server.db.whatsapp_broadcast_recipients.find({"broadcast_id": bc["id"]}, {"_id": 0}).to_list(10)
        by_name = {r["name"].split()[0]: r for r in rows}
        await server.whatsapp_webhook_receive(_status(by_name["Asha"]["wa_message_id"], "delivered"))
        await server.whatsapp_webhook_receive(_status(by_name["Asha"]["wa_message_id"], "read"))
        await server.whatsapp_webhook_receive(_status(by_name["Vijay"]["wa_message_id"], "failed"))
        await server.whatsapp_webhook_receive(_inbound("919811100010", "Interested!", "wamid.r1"))
        detail = await server.whatsapp_broadcast_detail(bc["id"], user=ADMIN)
        assert detail["status"] == "sent"
        s = detail["stats"]
        assert (s["delivered"], s["read"], s["replied"], s["failed"]) == (1, 1, 1, 1)
        again = await server.whatsapp_broadcast_audience(
            server.WhatsAppAudience(source="broadcast", broadcast_id=bc["id"], who="failed"), user=ADMIN)
        assert again["count"] == 1 and again["sample"][0]["name"] == "Vijay Kumar"
        assert await server.whatsapp_broadcasts(user=OTHER) == []
    asyncio.run(run())


def test_broadcast_needs_an_approved_template_and_can_be_cancelled(_env):
    async def run():
        await _template(id="t2", name="pending_one", status="PENDING")
        await _template()
        await _lead("l1", "9811100020")
        aud = server.WhatsAppAudience(source="leads")
        with pytest.raises(HTTPException):
            await server.whatsapp_broadcast_create(server.WhatsAppBroadcastCreate(
                name="x", template_id="t2", audience=aud), user=ADMIN)
        with pytest.raises(HTTPException):          # {{2}} with nothing to fill it
            await server.whatsapp_broadcast_create(server.WhatsAppBroadcastCreate(
                name="x", template_id="t1", audience=aud, mapping=[{"source": "first_name"}]), user=ADMIN)
        later = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        bc = await server.whatsapp_broadcast_create(server.WhatsAppBroadcastCreate(
            name="x", template_id="t1", audience=aud, send_at=later,
            mapping=[{"source": "first_name"}, {"source": "text", "text": "MADIO"}]), user=ADMIN)
        out = await server.whatsapp_broadcast_cancel(bc["id"], user=ADMIN)
        assert out["status"] == "cancelled"
        assert await server._wa_run_broadcast("acme", bc["id"]) == {"sent": 0}
    asyncio.run(run())


def test_auto_replies_welcome_then_keyword_and_tag(_env):
    async def run():
        await server.db.tenants.insert_one({"id": "acme", "name": "Madio Group"})
        await server.whatsapp_auto_replies_save({"enabled": True, "hours": {"days": [0, 1, 2, 3, 4, 5, 6], "start": "00:00", "end": "23:59"},
                                                 "rules": [{"kind": "welcome", "reply": "Welcome to {company}!"},
                                                           {"kind": "keyword", "keywords": ["price"], "reply": "Prices: …",
                                                            "tag": "Price ask", "assign_to": "Ravi"}]}, user=ADMIN)
        await server.whatsapp_webhook_receive(_inbound("919811100030", "Hello", "wamid.w1"))
        assert _env[-1]["json"]["text"]["body"].startswith("Welcome to")
        n = len(_env)
        await server.whatsapp_webhook_receive(_inbound("919811100030", "hello again", "wamid.w2"))
        assert len(_env) == n                                             # no second welcome
        await server.whatsapp_webhook_receive(_inbound("919811100030", "what's the price?", "wamid.w3"))
        assert _env[-1]["json"]["text"]["body"] == "Prices: …"
        conv = await _conv("919811100030")
        assert conv["tags"] == ["Price ask"] and conv["assigned_to"] == "Ravi"
        msgs = await server.db.whatsapp_messages.find({"conversation_id": conv["id"], "direction": "outbound"}).to_list(10)
        assert {m["by_user"] for m in msgs} == {"Auto-reply"}
    asyncio.run(run())


def test_auto_replies_off_send_nothing(_env):
    async def run():
        await server.whatsapp_webhook_receive(_inbound("919811100031", "Hello", "wamid.x1"))
        assert _env == []
    asyncio.run(run())


def test_ad_click_is_kept_on_the_conversation_visitor_and_lead(_env):
    async def run():
        ref = {"source_type": "ad", "source_id": "ad1", "headline": "Sofa sale", "ctwa_clid": "c1"}
        await server.whatsapp_webhook_receive(_inbound("919811100040", "Is this available?", "wamid.ad1", referral=ref))
        conv = await _conv("919811100040")
        assert conv["ad_source"]["headline"] == "Sofa sale"
        visitor = await server.db.visitors.find_one({"id": conv["visitor_id"]}, {"_id": 0})
        assert visitor["remarks"] == "From a click-to-WhatsApp ad: Sofa sale"
        out = await server.whatsapp_conversation_to_lead(conv["id"], WhatsAppConvertToLead(name="Meera"), user=ADMIN)
        lead = await server.db.leads.find_one({"id": out["lead"]["id"]}, {"_id": 0})
        assert lead["ad_source"]["source_id"] == "ad1"
        detail = await server.get_whatsapp_conversation(conv["id"], user=ADMIN)
        assert detail["conversation"]["ad_label"].endswith("Sofa sale")
    asyncio.run(run())


def test_tags_on_a_conversation_and_list_filter(_env):
    async def run():
        await server.whatsapp_webhook_receive(_inbound("919811100050", "Hi", "wamid.t1"))
        conv = await _conv("919811100050")
        out = await server.update_whatsapp_conversation(
            conv["id"], WhatsAppConversationUpdate(tags=["VIP", " vip ", "Sofa"]), user=ADMIN)
        assert out["tags"] == ["VIP", "Sofa"]
        rows = await server.list_whatsapp_conversations(tag="VIP", user=ADMIN)
        assert [r["id"] for r in rows] == [conv["id"]] and rows[0]["window_open"]
        assert await server.list_whatsapp_conversations(tag="Other", user=ADMIN) == []
    asyncio.run(run())


# ---------- review follow-ups ----------

def test_a_foreign_number_that_said_stop_stays_left_out():
    people = [{"name": "Omar", "phone": "501234567", "phone_country_code": "+971"},
              {"name": "Asha", "phone": "9848012345", "phone_country_code": "+91"}]
    out = wab.recipients(people, opted_out=["971501234567", "919848012345"])
    assert out["send"] == [] and out["skipped"]["opted_out"] == 2


def test_overnight_hours_belong_to_the_day_they_open():
    ist = timezone(timedelta(hours=5, minutes=30))
    hours = {"days": [0], "start": "22:00", "end": "03:00"}                        # Monday 22:00 – Tuesday 03:00
    at = lambda d, h: datetime(2026, 12, d, h, 0, tzinfo=ist)                     # 7 Dec 2026 is a Monday
    assert wab.within_hours(hours, at(7, 23)) and wab.within_hours(hours, at(8, 1))
    assert not wab.within_hours(hours, at(7, 1))                                  # Sunday night isn't open
    assert not wab.within_hours(hours, at(8, 23)) and not wab.within_hours(hours, at(8, 12))
    assert wab.within_hours({"days": [0], "start": "10:00", "end": "20:00"}, at(7, 12))


def test_templates_needing_parts_the_crm_does_not_fill_are_not_offered():
    assert wab.usable(APPROVED)
    assert not wab.usable({**APPROVED, "header_format": "IMAGE"})
    assert not wab.usable({**APPROVED, "header_params": 1})
    assert not wab.usable({**APPROVED, "buttons": [{"type": "URL", "text": "Open", "url": "https://x.in/{{1}}"}]})
    assert "picture" in wab.unsupported({**APPROVED, "header_format": "IMAGE"})


def test_a_sync_cut_short_by_meta_deletes_nothing(monkeypatch):
    pages = [SimpleNamespace(status_code=200, text="", json=lambda: {
                 "data": [{"id": "m1", "name": "order_update", "language": "en", "category": "UTILITY",
                           "status": "APPROVED", "components": [{"type": "BODY", "text": "Hi {{1}}, ready."}]}],
                 "paging": {"next": "https://graph/next"}}),
             SimpleNamespace(status_code=500, text="boom", json=lambda: {"error": {"message": "Try later"}})]
    monkeypatch.setattr(notif.requests, "get", lambda url, headers=None, timeout=None: pages.pop(0))

    async def run():
        await _template(id="keep", name="still_there", status="APPROVED")
        out = await server.whatsapp_wa_templates_sync(user=ADMIN)
        names = {t["name"]: t for t in out["templates"]}
        assert names["still_there"]["status"] == "APPROVED" and out["warning"]
        assert names["order_update"]["usable"] is True
    asyncio.run(run())


def test_marketing_template_refused_to_a_foreign_number_that_said_stop(_env):
    async def run():
        await _template()
        await server.whatsapp_webhook_receive(_inbound("971501234567", "STOP", "wamid.f1"))
        conv = await _conv("971501234567")
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_conversation_template(
                conv["id"], server.WhatsAppTemplateSend(template_id="t1", values=["Omar", "Madio"]), user=ADMIN)
        assert "STOP" in e.value.detail
    asyncio.run(run())
