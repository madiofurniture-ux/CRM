"""WhatsApp team inbox (wa_inbox.py + server.py "Team inbox"): staff see only the chats given to them, new chats are
handed out (lead owner first, then in turn by division), saved replies, and the "waiting on us" timer. Same approach
as test_whatsapp_campaigns.py: the real route functions, server.db on mongomock, the Cloud API faked."""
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
import wa_inbox as wib  # noqa: E402
from models import WhatsAppConversationUpdate, WhatsAppReplyCreate  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
RAVI = {"id": "u2", "tenant_id": "acme", "name": "Ravi", "role": "sales", "role_id": "r-own"}
SITA = {"id": "u3", "tenant_id": "acme", "name": "Sita", "role": "sales", "role_id": "r-own"}
MANAGER = {"id": "u4", "tenant_id": "acme", "name": "Kiran", "role": "manager", "role_id": "r-team", "team_id": "t1"}
SECRET = "app-secret-from-meta"
ROLES = [
    {"id": "r-own", "name": "Sales", "permissions": [
        {"module": "whatsapp", "view": True, "create": True, "edit": True, "scope": "own"}]},
    {"id": "r-team", "name": "Sales manager", "permissions": [
        {"module": "whatsapp", "view": True, "create": True, "edit": True, "scope": "team"}]},
]


# ---------- the rules (pure) ----------

def test_routing_settings_are_cleaned():
    r = wib.clean_routing({"enabled": 1, "pools": {"MAP": ["Ravi", " ravi ", "", "Sita"], "": ["X"], "Empty": []},
                           "general": ["Admin"], "reply_within_minutes": 1})
    assert r == {"enabled": True, "by_owner": True, "pools": {"MAP": ["Ravi", "Sita"]}, "general": ["Admin"],
                 "reply_within_minutes": wib.MIN_REPLY_WITHIN}
    assert wib.clean_routing(None)["reply_within_minutes"] == wib.DEFAULT_REPLY_WITHIN
    assert wib.clean_routing({"by_owner": False})["by_owner"] is False


def test_next_in_turn_wraps_and_skips_people_away():
    pool = ["Ravi", "Sita", "Anil"]
    assert wib.next_in_turn(pool, "") == "Ravi"
    assert wib.next_in_turn(pool, "Ravi") == "Sita"
    assert wib.next_in_turn(pool, "Anil") == "Ravi"
    assert wib.next_in_turn(pool, "Ravi", available={"Ravi", "Anil"}) == "Anil"
    assert wib.next_in_turn(pool, "Gone") == "Ravi"
    assert wib.next_in_turn(pool, "", available=set()) == ""


def test_pick_assignee_owner_first_then_division_then_general():
    r = wib.clean_routing({"enabled": True, "pools": {"MAP": ["Ravi", "Sita"]}, "general": ["Admin"]})
    assert wib.pick_assignee(r, owner="Anil", division="MAP", available={"Anil", "Ravi"}) == ("Anil", "")
    assert wib.pick_assignee(r, owner="Gone", division="MAP", available={"Ravi", "Sita"}) == ("Ravi", "MAP")
    assert wib.pick_assignee(r, division="MAP", turns={"MAP": "Ravi"}) == ("Sita", "MAP")
    assert wib.pick_assignee(r, division="Furniture") == ("Admin", wib.GENERAL)
    assert wib.pick_assignee({**r, "enabled": False}, division="MAP") == ("", "")
    assert wib.pick_assignee({**r, "by_owner": False}, owner="Anil", division="MAP") == ("Ravi", "MAP")


def test_quick_replies_are_cleaned():
    rows = wib.clean_quick_replies([{"id": "new1", "title": " Price  list ", "text": "Hi {first_name}"},
                                    {"title": "", "text": "x"}, {"title": "No text"}, "junk",
                                    {"id": "keep_1", "title": "Address", "text": "We are at …", "division": "MAP"}])
    assert [r["title"] for r in rows] == ["Price list", "Address"]
    assert rows[0]["id"] != "new1" and rows[1]["id"] == "keep_1" and rows[1]["division"] == "MAP"


def test_waiting_minutes_and_overdue():
    now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    since = (now - timedelta(minutes=45)).isoformat()
    assert wib.waiting_minutes(since, now) == 45
    assert wib.waiting_minutes("", now) is None
    assert wib.reply_view(since, 30, now) == {"waiting_minutes": 45, "overdue": True}
    assert wib.reply_view(since, 60, now) == {"waiting_minutes": 45, "overdue": False}
    assert wib.reply_view(None, 30, now) == {"waiting_minutes": None, "overdue": False}


def test_auto_replies_and_broadcasts_are_not_a_persons_reply():
    assert wib.is_person_reply("Ravi")
    assert not wib.is_person_reply("Auto-reply")
    assert not wib.is_person_reply("CRM")
    assert not wib.is_person_reply("Admin", {"broadcast_id": "b1"})


# ---------- through the server ----------

@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["wa_team_inbox_test"])
    monkeypatch.setattr(server, "WHATSAPP_WEBHOOK_TENANT_ID", "acme")
    monkeypatch.setattr(server, "WHATSAPP_APP_SECRET", SECRET)
    monkeypatch.setenv("WHATSAPP_TOKEN", "fake-token")
    monkeypatch.setenv("WHATSAPP_PHONE_ID", "12345")

    async def roles_for(user):
        return ROLES
    monkeypatch.setattr(server, "_roles_for", roles_for)
    sent = []

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append({"url": url, "json": json})
        return SimpleNamespace(status_code=200, text="", json=lambda: {"messages": [{"id": f"wamid.out{len(sent)}"}]})
    monkeypatch.setattr(notif.requests, "post", fake_post)
    yield sent


def _inbound(phone, text="Hello", msg_id="wamid.in1"):
    raw = json.dumps({"entry": [{"changes": [{"value": {"messages": [
        {"from": phone, "id": msg_id, "text": {"body": text}}]}}]}]}).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest()

    async def body():
        return raw
    return SimpleNamespace(body=body, headers={"x-hub-signature-256": sig})


async def _conv(phone):
    return await server.db.whatsapp_conversations.find_one({"phone": phone}, {"_id": 0})


async def _staff(*people):
    for p in people:
        await server.db.users.insert_one({"id": p["id"], "tenant_id": "acme", "name": p["name"], "active": True,
                                          "team_id": p.get("team_id", "t1")})


async def _lead(lid, phone, owner, division="MAP"):
    doc = stamp({"id": lid, "name": "Asha Rao", "phone": phone, "division": division, "stage": "New",
                 "assigned_to": owner, "created_at": "2026-12-01T00:00:00+00:00"}, "leads", ADMIN)
    await server.db.leads.insert_one(dict(doc))


async def _routing_on(**over):
    await server.whatsapp_routing_save({"enabled": True, "pools": {"MAP": ["Ravi", "Sita"]}, "general": ["Admin"],
                                        **over}, user=ADMIN)


def test_staff_see_only_the_chats_given_to_them(_env):
    async def run():
        await _staff(RAVI, SITA, MANAGER, {"id": "u5", "name": "Other team", "team_id": "t2"})
        for n, who in enumerate(["Ravi", "Sita", "", "Other team"]):
            await server.whatsapp_webhook_receive(_inbound(f"91981110010{n}", "Hi", f"wamid.v{n}"))
            if who:
                conv = await _conv(f"91981110010{n}")
                await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(assigned_to=who),
                                                          user=ADMIN)
        mine = await server.list_whatsapp_conversations(user=RAVI)
        assert [r["assigned_to"] for r in mine] == ["Ravi"]
        team = await server.list_whatsapp_conversations(user=MANAGER)
        assert sorted(r["assigned_to"] for r in team) == ["Ravi", "Sita"]
        assert len(await server.list_whatsapp_conversations(user=ADMIN)) == 4          # unassigned too
        # Someone else's chat reads as missing: open, reply, files.
        sitas = await _conv("919811100101")
        with pytest.raises(HTTPException) as e:
            await server.get_whatsapp_conversation(sitas["id"], user=RAVI)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException):
            await server.send_whatsapp_reply(sitas["id"], WhatsAppReplyCreate(text="hi"), user=RAVI)
        # A filter by someone else's name doesn't widen it.
        assert await server.list_whatsapp_conversations(assigned_to="Sita", user=RAVI) == []
    asyncio.run(run())


def test_giving_a_chat_away_returns_it_and_then_it_is_gone(_env):
    async def run():
        await _staff(RAVI, SITA)
        await server.whatsapp_webhook_receive(_inbound("919811100110", "Hi", "wamid.g1"))
        conv = await _conv("919811100110")
        await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(assigned_to="Ravi"), user=ADMIN)
        out = await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(assigned_to="Sita"),
                                                        user=RAVI)
        assert out["assigned_to"] == "Sita"
        assert await server.list_whatsapp_conversations(user=RAVI) == []
        assert len(await server.list_whatsapp_conversations(user=SITA)) == 1
    asyncio.run(run())


def test_new_chat_goes_to_the_lead_owner(_env):
    async def run():
        await _staff(RAVI, SITA)
        await _lead("l1", "919811100200", "Sita")
        await _routing_on()
        await server.whatsapp_webhook_receive(_inbound("919811100200", "Any update?", "wamid.o1"))
        conv = await _conv("919811100200")
        assert conv["assigned_to"] == "Sita" and conv["assigned_by"] == "Routing"
        assert [r["id"] for r in await server.list_whatsapp_conversations(user=SITA)] == [conv["id"]]
    asyncio.run(run())


def test_new_chats_take_turns_and_unknown_division_goes_to_the_general_list(_env):
    async def run():
        await _staff(RAVI, SITA, ADMIN)
        await _lead("l1", "919811100300", "", division="MAP")
        await _lead("l2", "919811100301", "", division="MAP")
        await _lead("l3", "919811100302", "", division="MAP")
        await _routing_on()
        for n in range(3):
            await server.whatsapp_webhook_receive(_inbound(f"91981110030{n}", "Hi", f"wamid.r{n}"))
        assert [(await _conv(f"91981110030{n}"))["assigned_to"] for n in range(3)] == ["Ravi", "Sita", "Ravi"]
        await server.whatsapp_webhook_receive(_inbound("919811100399", "Hi", "wamid.r9"))   # a stranger: no division
        assert (await _conv("919811100399"))["assigned_to"] == "Admin"
    asyncio.run(run())


def test_routing_off_or_already_given_leaves_the_chat_alone(_env):
    async def run():
        await _staff(RAVI, SITA)
        await server.whatsapp_webhook_receive(_inbound("919811100400", "Hi", "wamid.n1"))
        assert (await _conv("919811100400"))["assigned_to"] == ""
        await _routing_on()
        conv = await _conv("919811100400")
        await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(assigned_to="Sita"), user=ADMIN)
        await server.whatsapp_webhook_receive(_inbound("919811100400", "Hello?", "wamid.n2"))
        assert (await _conv("919811100400"))["assigned_to"] == "Sita"
    asyncio.run(run())


def test_auto_reply_assignment_wins_over_turns(_env):
    async def run():
        await _staff(RAVI, SITA)
        await _routing_on(general=["Ravi"])
        await server.whatsapp_auto_replies_save({"enabled": True, "hours": {"days": [0, 1, 2, 3, 4, 5, 6], "start": "00:00", "end": "23:59"},
                                                 "rules": [{"kind": "welcome", "reply": "Hello!", "assign_to": "Sita"}]},
                                                user=ADMIN)
        await server.whatsapp_webhook_receive(_inbound("919811100500", "Hi", "wamid.a1"))
        assert (await _conv("919811100500"))["assigned_to"] == "Sita"
    asyncio.run(run())


def test_waiting_on_us_until_a_person_replies(_env):
    async def run():
        await _staff(RAVI)
        await server.whatsapp_auto_replies_save({"enabled": True, "hours": {"days": [0, 1, 2, 3, 4, 5, 6], "start": "00:00", "end": "23:59"},
                                                 "rules": [{"kind": "welcome", "reply": "Hello!"}]}, user=ADMIN)
        await server.whatsapp_webhook_receive(_inbound("919811100600", "Hi", "wamid.w1"))
        conv = await _conv("919811100600")
        first_wait = conv["awaiting_since"]
        assert first_wait                                            # the auto-reply did not stop the timer
        await server.whatsapp_webhook_receive(_inbound("919811100600", "Hello?", "wamid.w2"))
        assert (await _conv("919811100600"))["awaiting_since"] == first_wait
        rows = await server.list_whatsapp_conversations(waiting="1", user=ADMIN)
        assert [r["id"] for r in rows] == [conv["id"]] and rows[0]["waiting_minutes"] == 0
        assert rows[0]["overdue"] is False
        await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(assigned_to="Ravi"), user=ADMIN)
        await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(text="Hi, Ravi here"), user=RAVI)
        after = await _conv("919811100600")
        assert after["awaiting_since"] == "" and after["first_response_by"] == "Ravi"
        assert await server.list_whatsapp_conversations(waiting="1", user=ADMIN) == []
        await server.whatsapp_webhook_receive(_inbound("919811100600", "Thanks", "wamid.w3"))
        await server.send_whatsapp_reply(conv["id"], WhatsAppReplyCreate(text="Welcome"), user=ADMIN)
        assert (await _conv("919811100600"))["first_response_by"] == "Ravi"     # the first reply is kept
    asyncio.run(run())


def test_overdue_after_the_answer_within_target(_env):
    async def run():
        await _routing_on(enabled=False, reply_within_minutes=10)
        await server.whatsapp_webhook_receive(_inbound("919811100700", "Hi", "wamid.s1"))
        old = (datetime.now(timezone.utc) - timedelta(minutes=25)).isoformat()
        await server.db.whatsapp_conversations.update_one({"phone": "919811100700"}, {"$set": {"awaiting_since": old}})
        row = (await server.list_whatsapp_conversations(user=ADMIN))[0]
        assert row["waiting_minutes"] >= 25 and row["overdue"] is True
    asyncio.run(run())


def test_saved_replies_filled_for_the_chat_and_kept_to_their_division(_env):
    async def run():
        await _staff(RAVI)
        await server.whatsapp_quick_replies_save({"rows": [
            {"title": "Hello", "text": "Hi {first_name}, this is {staff}."},
            {"title": "MAP address", "text": "Our MAP showroom is open.", "division": "MAP"},
            {"title": "Furniture address", "text": "Our furniture showroom is open.", "division": "Furniture"}]}, user=ADMIN)
        await _lead("l1", "919811100800", "Ravi", division="MAP")
        await server.whatsapp_webhook_receive(_inbound("919811100800", "Hi", "wamid.q1"))
        conv = await _conv("919811100800")
        await server.update_whatsapp_conversation(conv["id"], WhatsAppConversationUpdate(assigned_to="Ravi",
                                                                                         division="MAP"), user=ADMIN)
        out = await server.whatsapp_quick_replies_for(conv["id"], user=RAVI)
        assert [r["title"] for r in out["rows"]] == ["Hello", "MAP address"]
        assert out["rows"][0]["filled"] == "Hi Asha, this is Ravi."
        assert len((await server.whatsapp_quick_replies(user=RAVI))["rows"]) == 3
    asyncio.run(run())
