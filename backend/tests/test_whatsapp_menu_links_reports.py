"""WhatsApp chat menus, click-to-chat links and reports (docs/WHATSAPP.md "Chat menus, links and reports").
Pure rules first (wa_menu.py), then through the server: the real route functions, server.db on mongomock, the
Cloud API faked, the same approach as test_whatsapp_campaigns.py."""
import asyncio
import hashlib
import hmac
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import wa_business as wab  # noqa: E402
import wa_menu as wam  # noqa: E402


# ---------- chat menus (pure) ----------

def test_buttons_are_checked_and_shaped_for_meta():
    menu = wam.clean_menu({"kind": "buttons", "buttons": [{"title": "Sofas"}, "Beds", {"title": ""}], "footer": "MADIO"})
    assert [b["title"] for b in menu["buttons"]] == ["Sofas", "Beds"]
    assert menu["buttons"][0]["id"] == "c1-sofas" and menu["footer"] == "MADIO"
    body = wam.interactive_body("What are you looking for?", menu)
    assert body["type"] == "interactive" and body["interactive"]["type"] == "button"
    assert body["interactive"]["action"]["buttons"][1] == {"type": "reply", "reply": {"id": "c2-beds", "title": "Beds"}}
    assert body["interactive"]["footer"] == {"text": "MADIO"}
    assert wam.menu_text("What are you looking for?", menu) == "What are you looking for?\n[Sofas] | [Beds]"
    assert wam.clean_menu(None) == {} and wam.clean_menu({"kind": "none"}) == {}
    with pytest.raises(wam.MenuError, match="3 buttons"):
        wam.clean_menu({"kind": "buttons", "buttons": ["a", "b", "c", "d"]})
    with pytest.raises(wam.MenuError, match="20 characters"):
        wam.clean_menu({"kind": "buttons", "buttons": ["A very long button title here"]})
    with pytest.raises(wam.MenuError, match="different"):
        wam.clean_menu({"kind": "buttons", "buttons": ["Beds", "beds"]})


def test_a_list_holds_up_to_ten_choices():
    menu = wam.clean_menu({"kind": "list", "button": "Pick one",
                           "rows": [{"title": "Modular kitchen", "description": "L, U or parallel"}, {"title": "Wardrobe"}]})
    assert menu["button"] == "Pick one" and menu["rows"][0]["description"] == "L, U or parallel"
    inter = wam.interactive_body("Choose", menu)["interactive"]
    assert inter["type"] == "list" and inter["action"]["button"] == "Pick one"
    assert inter["action"]["sections"][0]["rows"][1] == {"id": "c2-wardrobe", "title": "Wardrobe"}
    with pytest.raises(wam.MenuError, match="10 choices"):
        wam.clean_menu({"kind": "list", "rows": [f"Choice {i}" for i in range(11)]})
    with pytest.raises(wam.MenuError, match="at least one"):
        wam.clean_menu({"kind": "list", "rows": []})


def test_a_tap_comes_back_as_its_title():
    assert wam.inbound_choice({"interactive": {"type": "button_reply", "button_reply": {"id": "c1-sofas", "title": "Sofas"}}}) == \
        {"id": "c1-sofas", "title": "Sofas"}
    assert wam.inbound_choice({"interactive": {"list_reply": {"id": "c2-x", "title": "Wardrobe"}}})["title"] == "Wardrobe"
    assert wam.inbound_choice({"button": {"payload": "YES", "text": "Yes please"}}) == {"id": "YES", "title": "Yes please"}
    assert wam.inbound_choice({"text": {"body": "hi"}}) == {}


def test_auto_reply_rules_carry_a_menu():
    rules = wab.clean_rules([{"kind": "welcome", "reply": "Hi! What can we help with?",
                              "menu": {"kind": "buttons", "buttons": ["Furniture", "Kitchens"]}}])
    assert [b["title"] for b in rules[0]["menu"]["buttons"]] == ["Furniture", "Kitchens"]
    assert wab.clean_rules([{"kind": "welcome", "reply": "Hi"}])[0]["menu"] == {}
    with pytest.raises(wab.WaError, match="Auto-reply 1: WhatsApp allows 3"):
        wab.clean_rules([{"kind": "welcome", "reply": "Hi", "menu": {"kind": "buttons", "buttons": list("abcd")}}])
    with pytest.raises(wab.WaError, match="goes with the menu"):
        wab.clean_rules([{"kind": "welcome", "tag": "x", "menu": {"kind": "buttons", "buttons": ["a"]}}])


# ---------- click-to-chat links (pure) ----------

def test_links_are_checked_and_build_a_wa_me_address():
    links = wam.clean_links([{"name": "Website", "number": "98765 43210", "text": "Hi, I'd like a quote",
                              "division": "Furniture", "lead_source": "Website"},
                             {"name": "Showroom QR", "code": "show-1", "number": "+91 98765 43210"}])
    assert links[0]["code"] == "WEBSITE" and links[0]["number"] == "919876543210"
    assert links[1]["code"] == "SHOW-1"
    assert wam.link_text(links[0]) == "Hi, I'd like a quote (Ref WEBSITE)"
    url = wam.link_url(links[0])
    assert url.startswith("https://wa.me/919876543210?text=") and unquote(url.split("text=")[1]) == wam.link_text(links[0])
    with pytest.raises(wam.MenuError, match="reference SAME"):
        wam.clean_links([{"name": "A", "code": "same", "number": "9876543210"},
                         {"name": "B", "code": "SAME", "number": "9876543210"}])
    with pytest.raises(wam.MenuError, match="country code"):
        wam.clean_links([{"name": "A", "number": "12345"}])
    with pytest.raises(wam.MenuError, match="give it a name"):
        wam.clean_links([{"number": "9876543210"}])


def test_a_reference_finds_its_link_only_at_the_end_and_while_active():
    links = wam.clean_links([{"name": "Website", "number": "9876543210"},
                             {"name": "Old flyer", "code": "FLY", "number": "9876543210", "active": False}])
    assert wam.find_link("Hi, I'd like a quote (Ref WEBSITE)", links)["name"] == "Website"
    assert wam.find_link("(Ref WEBSITE) and more", links) == {}
    assert wam.find_link("Hello (Ref FLY)", links) == {}
    assert wam.find_link("Hello (Ref NOPE)", links) == {}
    src = wam.link_source(links[0])
    assert src["source_type"] == "link" and wab.ad_label(src) == "From the click-to-chat link: Website"
    assert wam.source_label({"ad_source": src}) == "Link: Website"


# ---------- reports (pure) ----------

NOW = datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc)


def _at(hours_ago):
    return (NOW - timedelta(hours=hours_ago)).isoformat()


def test_report_counts_chats_first_replies_sources_and_broadcasts():
    convs = [
        {"created_at": _at(5), "first_response_at": _at(4.5), "first_response_by": "Ravi", "assigned_to": "Ravi",
         "lead_id": "l1", "ad_source": {"source_type": "link", "headline": "Website"}},
        {"created_at": _at(30), "first_response_at": _at(29), "first_response_by": "Ravi", "assigned_to": "Ravi"},
        {"created_at": _at(50), "assigned_to": "Meena", "ad_source": {"source_type": "ad", "headline": "Sofa sale"}},
        {"created_at": _at(24 * 40)},                                       # before the period
    ]
    msgs = [{"direction": "inbound", "created_at": _at(5)}, {"direction": "outbound", "created_at": _at(4.5), "by_user": "Ravi"},
            {"direction": "outbound", "created_at": _at(5), "by_user": "Auto-reply"},
            {"direction": "inbound", "created_at": _at(24 * 40)}]
    bcs = [{"name": "Diwali", "created_at": _at(10), "stats": {"sent": 10, "delivered": 8, "read": 4, "replied": 2, "failed": 1}}]
    out = wam.report(convs, msgs, bcs, days=30, now=NOW)
    s = out["summary"]
    assert s["new_chats"] == 3 and s["replied_chats"] == 2 and s["unanswered_chats"] == 1
    assert s["median_first_reply_mins"] == 45 and s["received"] == 1 and s["sent"] == 2 and s["auto_sent"] == 1
    assert len(out["per_day"]) == 30 and sum(d["new_chats"] for d in out["per_day"]) == 3
    srcs = {r["source"]: r for r in out["sources"]}
    assert srcs["Link: Website"] == {"source": "Link: Website", "chats": 1, "leads": 1}
    assert srcs["Ad: Sofa sale"]["chats"] == 1 and srcs["Messaged us directly"]["chats"] == 1
    ravi = next(p for p in out["staff"] if p["name"] == "Ravi")
    assert ravi == {"name": "Ravi", "chats": 2, "first_replies": 2, "sent": 1, "median_first_reply_mins": 45}
    meena = next(p for p in out["staff"] if p["name"] == "Meena")
    assert meena["median_first_reply_mins"] is None
    assert out["broadcasts"]["totals"]["sent"] == 10 and out["broadcasts"]["totals"]["read_pct"] == 50
    assert out["broadcasts"]["rows"][0]["name"] == "Diwali"


def test_report_with_nothing_yet():
    out = wam.report([], [], [], days=7, now=NOW)
    assert out["summary"]["new_chats"] == 0 and out["summary"]["median_first_reply_mins"] is None
    assert out["sources"] == [] and out["staff"] == [] and len(out["per_day"]) == 7


# ---------- through the server ----------

try:
    from fastapi import HTTPException
    from mongomock_motor import AsyncMongoMockClient
    import notifications as notif
    import server
    from models import WhatsAppConvertToLead, WhatsAppReplyCreate
    from tenancy import stamp
    HAVE_SERVER = True
except ImportError:          # the pure tests above still run without the app's packages
    HAVE_SERVER = False

needs_server = pytest.mark.skipif(not HAVE_SERVER, reason="needs the app's packages")
ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "other", "name": "Other admin", "role": "admin"}
SECRET = "app-secret-from-meta"
ALWAYS = {"days": [0, 1, 2, 3, 4, 5, 6], "start": "00:00", "end": "23:59"}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["wa_menu_test"])
    monkeypatch.setattr(server, "WHATSAPP_WEBHOOK_TENANT_ID", "acme")
    monkeypatch.setattr(server, "WHATSAPP_APP_SECRET", SECRET)
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")
    sent = []

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "json": json})
        return SimpleNamespace(status_code=200, text="", json=lambda: {"messages": [{"id": f"wamid.out{len(sent)}"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)
    yield sent


def _signed(msg):
    raw = json.dumps({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()

    async def body():
        return raw
    return SimpleNamespace(body=body, headers={"x-hub-signature-256": sig})


def _text(phone, text, msg_id):
    return _signed({"from": phone, "id": msg_id, "text": {"body": text}})


async def _conv(phone):
    return await server.db.whatsapp_conversations.find_one({"phone": phone, "tenant_id": "acme"}, {"_id": 0})


@needs_server
def test_welcome_menu_goes_out_and_a_tap_fires_the_keyword_reply(env):
    async def run():
        await server.whatsapp_auto_replies_save({"enabled": True, "hours": ALWAYS, "rules": [
            {"kind": "welcome", "reply": "Hi! What are you looking for?",
             "menu": {"kind": "buttons", "buttons": ["Sofas", "Kitchens"]}},
            {"kind": "keyword", "keywords": ["kitchens"], "match": "exact", "reply": "Our kitchen team will call you.",
             "tag": "Kitchen"}]}, user=ADMIN)
        await server.whatsapp_webhook_receive(_text("919811100070", "Hello", "wamid.m1"))
        first = env[-1]["json"]
        assert first["type"] == "interactive" and first["interactive"]["type"] == "button"
        assert [b["reply"]["title"] for b in first["interactive"]["action"]["buttons"]] == ["Sofas", "Kitchens"]
        conv = await _conv("919811100070")
        out = await server.db.whatsapp_messages.find_one({"conversation_id": conv["id"], "direction": "outbound"}, {"_id": 0})
        assert out["text"].endswith("[Sofas] | [Kitchens]") and out["menu"]["kind"] == "buttons"
        await server.whatsapp_webhook_receive(_signed({"from": "919811100070", "id": "wamid.m2", "type": "interactive",
                                                       "interactive": {"type": "button_reply",
                                                                       "button_reply": {"id": "c2-kitchens", "title": "Kitchens"}}}))
        assert env[-1]["json"]["text"]["body"] == "Our kitchen team will call you."
        tap = await server.db.whatsapp_messages.find_one({"wa_message_id": "wamid.m2"}, {"_id": 0})
        assert tap["text"] == "Kitchens" and tap["choice_id"] == "c2-kitchens"
        assert (await _conv("919811100070"))["tags"] == ["Kitchen"]
    asyncio.run(run())


@needs_server
def test_inbox_reply_with_a_list(env):
    async def run():
        await server.whatsapp_webhook_receive(_text("919811100071", "Hi", "wamid.l1"))
        conv = await _conv("919811100071")
        doc = await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(
            text="Which room?", menu={"kind": "list", "rows": ["Living", "Bedroom"]}), user=ADMIN)
        assert env[-1]["json"]["interactive"]["type"] == "list"
        assert doc["text"] == "Which room?\n[Living] | [Bedroom]"
        with pytest.raises(HTTPException) as e:
            await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(
                text="x", menu={"kind": "buttons", "buttons": list("abcd")}), user=ADMIN)
        assert e.value.status_code == 400
    asyncio.run(run())


@needs_server
def test_a_link_is_saved_and_a_chat_from_it_keeps_its_source_on_the_lead(env):
    async def run():
        out = await server.whatsapp_links_save({"links": [
            {"name": "Website", "number": "9876543210", "text": "Hi, I'd like a quote", "division": "Furniture",
             "lead_source": "Website"}]}, user=ADMIN)
        link = out["links"][0]
        assert link["url"].startswith("https://wa.me/919876543210?text=") and link["chats"] == 0
        assert (await server.whatsapp_links(user=OTHER))["links"] == []
        await server.whatsapp_webhook_receive(_text("919811100072", link["first_message"], "wamid.k1"))
        conv = await _conv("919811100072")
        assert conv["ad_source"]["source_type"] == "link" and conv["ad_source"]["source_id"] == "WEBSITE"
        assert conv["division"] == "Furniture"
        visitor = await server.db.visitors.find_one({"id": conv["visitor_id"]}, {"_id": 0})
        assert visitor["remarks"] == "From the click-to-chat link: Website"
        res = await server.whatsapp_conversation_to_lead(conv["id"], WhatsAppConvertToLead(name="Kiran"), user=ADMIN)
        lead = await server.db.leads.find_one({"id": res["lead"]["id"]}, {"_id": 0})
        assert lead["source"] == "Website" and lead["ad_source"]["source_id"] == "WEBSITE"
        again = (await server.whatsapp_links(user=ADMIN))["links"][0]
        assert again["chats"] == 1 and again["leads"] == 1
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_links_save({"links": [{"name": "Bad", "number": "1"}]}, user=ADMIN)
        assert e.value.status_code == 400
    asyncio.run(run())


@needs_server
def test_reports_through_the_server_stay_within_the_company(env):
    async def run():
        await server.whatsapp_webhook_receive(_text("919811100073", "Hello", "wamid.r1"))
        conv = await _conv("919811100073")
        await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(text="Hi, Admin here"), user=ADMIN)
        out = await server.whatsapp_reports(days=7, user=ADMIN)
        assert out["summary"]["new_chats"] == 1 and out["summary"]["replied_chats"] == 1
        assert out["summary"]["received"] == 1 and out["summary"]["sent"] == 1
        assert any(p["name"] == "Admin" for p in out["staff"])
        assert out["partial"] is False
        other = await server.whatsapp_reports(days=7, user=OTHER)
        assert other["summary"]["new_chats"] == 0
    asyncio.run(run())


@needs_server
def test_reports_say_when_they_are_partial(env, monkeypatch):
    async def run():
        monkeypatch.setattr(server, "WA_REPORT_MAX_MESSAGES", 1)
        await server.whatsapp_webhook_receive(_text("919811100074", "Hello", "wamid.p1"))
        await server.whatsapp_webhook_receive(_text("919811100074", "Anyone?", "wamid.p2"))
        out = await server.whatsapp_reports(days=7, user=ADMIN)
        assert out["partial"] is True and out["summary"]["received"] == 1
    asyncio.run(run())
