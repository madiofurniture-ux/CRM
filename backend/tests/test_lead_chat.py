"""The lead assistant: a chat that gathers a lead by asking for what is missing, confirms, and answers two quick
questions within the asker's own access (docs/LEAD_ASSISTANT.md). Synthetic data."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lead_chat as lcb  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
SOURCES = ["Walk-in", "Instagram", "Referral", "Architect"]
H = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
REP = {"Authorization": "Bearer " + auth.create_token("r1", "rep", "user")}
VIEWER = {"Authorization": "Bearer " + auth.create_token("v1", "viewer", "user")}
NOBODY = {"Authorization": "Bearer " + auth.create_token("n1", "nobody", "user")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ("view", "create", "edit", "delete", "approve", "export")}, "scope": scope}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["lead_chat"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "r1", "tenant_id": T, "username": "rep", "name": "Kiran", "role": "user", "role_id": "r-rep"},
        {"id": "v1", "tenant_id": T, "username": "viewer", "name": "Viewer", "role": "user", "role_id": "r-view"},
        {"id": "n1", "tenant_id": T, "username": "nobody", "name": "Nobody", "role": "user", "role_id": "r-none"},
        {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}]))
    asyncio.run(db.roles.insert_many([
        {"id": "r-rep", "tenant_id": T, "name": "Rep", "permissions": [grant("leads", "view", "create", scope="own"), grant("tasks", "view", "create")]},
        {"id": "r-view", "tenant_id": T, "name": "View", "permissions": [grant("leads", "view", scope="own")]},
        {"id": "r-none", "tenant_id": T, "name": "None", "permissions": []}]))
    asyncio.run(db.leads.insert_many([
        {"id": "l1", "tenant_id": T, "name": "Ramesh Kumar", "phone": "9848012345", "stage": "New", "assigned_to": "Kiran", "date": "2026-11-01"},
        {"id": "l2", "tenant_id": T, "name": "Ramesh Naidu", "phone": "9000011111", "stage": "Quoted", "assigned_to": "Priya", "date": "2026-11-01"},
        {"id": "l3", "tenant_id": "othercorp", "name": "Ramesh Elsewhere", "phone": "9777700000", "stage": "New", "assigned_to": "X", "date": "2026-11-01"}]))
    return TestClient(server.app), db


class Chat:
    """A person talking to the assistant: the screen's job is to hand the state back each turn."""
    def __init__(self, client, who=H):
        self.c, self.who = client, who
        self.state = {"draft": {}, "asking": "", "stage": "collecting", "extra_done": False}

    def say(self, message, **extra):
        r = self.c.post("/api/assistant/chat", headers=self.who, json={"message": message, **self.state, **extra})
        assert r.status_code == 200, r.text
        out = r.json()
        for k in ("draft", "asking", "stage", "extra_done"):
            self.state[k] = out[k]
        return out


def test_a_whole_lead_is_gathered_one_question_at_a_time(api):
    client, _ = api
    chat = Chat(client)
    r = chat.say("new lead")
    assert r["asking"] == "name" and "name" in r["reply"].lower()
    r = chat.say("Anita Rao")
    assert chat.state["draft"]["name"] == "Anita Rao" and r["asking"] == "phone" and "Anita's" in r["reply"]
    r = chat.say("nine eight seven six five zero one two three four")
    assert chat.state["draft"]["phone"] == "9876501234" and r["asking"] == "source" and "Instagram" in r["reply"]
    r = chat.say("Instagram")
    assert chat.state["draft"]["source"] == "Instagram" and r["asking"] == "reference"
    r = chat.say("none")
    assert chat.state["draft"]["reference"] == "Instagram" and r["asking"] == "extra"            # no referrer: the channel stands in
    r = chat.say("wants a three seater sofa budget 4 lakh call her tomorrow")
    d = chat.state["draft"]
    assert (d["requirement"], d["value"], d["division"]) == ("a three seater sofa", 400000, "Furniture") and d["follow_up_date"]
    assert r["stage"] == "confirming" and "Anita Rao" in r["reply"] and "₹4,00,000" in r["reply"] and "Shall I create it?" in r["reply"]
    assert r["create"] is False and r["quick"][0] == "Yes, create it"
    r = chat.say("yes")
    assert r["create"] is True and r["intent"] == "confirm"


def test_everything_at_once_goes_straight_to_the_summary_after_the_one_extra_question(api):
    client, _ = api
    chat = Chat(client)
    r = chat.say("Customer name is Ravi Teja phone 98765 43210 wants a bed, came through Instagram, budget 2 lakh")
    d = chat.state["draft"]
    assert (d["name"], d["phone"], d["source"], d["value"]) == ("Ravi Teja", "9876543210", "Instagram", 200000)
    assert r["asking"] == "extra"                                                                  # all required fields were there
    r = chat.say("no")
    assert r["stage"] == "confirming" and r["intent"] == "skip" and "Ravi Teja" in r["reply"]


def test_a_bad_number_a_missing_number_and_a_number_already_in_the_crm(api):
    client, _ = api
    chat = Chat(client)
    chat.say("new lead"); chat.say("Meena Rao")
    r = chat.say("12345678")
    assert "doesn't look like a 10-digit" in r["reply"] and "phone" not in chat.state["draft"] and r["asking"] == "phone"
    r = chat.say("9848012345")                                                                     # Ramesh Kumar's number (open lead)
    assert "already has an open lead" in r["reply"] and "Ramesh" not in r["reply"]                 # never says whose
    assert chat.state["draft"]["phone"] == "9848012345" and r["asking"] == "source"               # a new enquiry: carries on
    r = chat.say("no number yet")
    assert chat.state["draft"]["check_with_manager"] is True and "phone" not in chat.state["draft"]
    other = Chat(client, OTHER)
    other.say("new lead"); other.say("Pia"); r = other.say("9848012345")                         # another company's own number is free
    assert "open lead" not in r["reply"] and other.state["draft"]["phone"] == "9848012345"


def test_corrections_cancel_and_a_tampered_draft(api):
    client, _ = api
    chat = Chat(client)
    chat.say("Customer name is Sita Devi phone 9876543210 source referral reference Suresh")
    chat.say("no")
    r = chat.say("no")                                                                             # extra done, now confirming
    assert chat.state["stage"] == "confirming"
    r = chat.say("change something")
    assert r["intent"] == "change" and "What should I change" in r["reply"]
    r = chat.say("phone is 98480 12345")                                                           # that number already has an open lead
    assert "already has an open lead" in r["reply"] and chat.state["draft"]["phone"] == "9848012345"
    r = chat.say("phone is 98765 00001")
    assert chat.state["draft"]["phone"] == "9876500001" and r["stage"] == "confirming"
    r = chat.say("budget 6 lakh")
    assert chat.state["draft"].get("value") == 600000 and r["stage"] == "confirming"
    assert chat.say("cancel")["draft"] == {}
    sent = client.post("/api/assistant/chat", headers=H, json={"message": "Priya Nair", "asking": "name", "stage": "collecting",
                                                                "draft": {"phone": "123", "division": "Hacking", "source": "Nowhere", "value": -5, "name": "<b>x</b>"}}).json()
    assert sent["draft"].get("phone") is None and sent["draft"].get("division") is None and sent["draft"].get("source") is None
    assert sent["draft"]["name"] == "Priya Nair"


def test_find_a_lead_only_among_the_ones_you_may_see(api):
    client, _ = api
    r = Chat(client).say("find Ramesh")
    assert {c["name"] for c in r["cards"]} == {"Ramesh Kumar", "Ramesh Naidu"}                     # not another company's
    assert Chat(client).say("find 98480 12345")["cards"][0]["name"] == "Ramesh Kumar"
    rep = Chat(client, REP).say("find Ramesh")                                                      # an own-records Role: only Kiran's
    assert [c["name"] for c in rep["cards"]] == ["Ramesh Kumar"]
    assert "couldn't find" in Chat(client, REP).say("find Naidu")["reply"]


def test_a_role_that_can_only_view_cannot_start_a_lead_and_one_with_nothing_is_refused(api):
    client, _ = api
    chat = Chat(client, VIEWER)
    assert "can't create" in chat.say("new lead")["reply"] or "can see leads" in chat.say("new lead")["reply"]
    assert chat.say("find Ramesh")["cards"] == []                                                   # own records only: none are Viewer's
    assert client.post("/api/assistant/chat", headers=NOBODY, json={"message": "hi"}).status_code == 403


def test_follow_ups_due_today_are_the_askers_own_and_help_lists_what_it_does(api):
    client, db = api
    today = server._ist_today()
    asyncio.run(db.tasks.insert_many([
        {"id": "t1", "tenant_id": T, "title": "Call Ramesh", "assigned_to": "Kiran", "due_date": today.isoformat(), "done": False, "linked_entity_name": "Ramesh Kumar"},
        {"id": "t2", "tenant_id": T, "title": "Send quote", "assigned_to": "Kiran", "due_date": (today.replace(day=1)).isoformat() if today.day > 1 else today.isoformat(), "done": False},
        {"id": "t3", "tenant_id": T, "title": "Someone else's", "assigned_to": "Priya", "due_date": today.isoformat(), "done": False},
        {"id": "t4", "tenant_id": T, "title": "Done already", "assigned_to": "Kiran", "due_date": today.isoformat(), "done": True},
        {"id": "t5", "tenant_id": T, "title": "Next week", "assigned_to": "Kiran", "due_date": "2099-01-01", "done": False}]))
    r = Chat(client, REP).say("what are my follow ups for today?")
    assert "Call Ramesh (Ramesh Kumar) — due today" in r["reply"] and "Someone else" not in r["reply"] and "Done already" not in r["reply"] and "Next week" not in r["reply"]
    assert "Nothing is due" in Chat(client, H).say("my follow-ups today")["reply"]                    # Boss has none of his own
    h = Chat(client).say("help")
    assert "Add a lead" in h["reply"] and "Find a lead" in h["reply"]


def test_every_button_the_assistant_offers_means_what_it_says():
    """The screen sends a quick reply's own words back, so each one has to be understood in the place it is offered."""
    assert lcb.classify("Yes, create it", "confirming", "") == "confirm"
    assert lcb.classify("Change something", "confirming", "") == "change"
    assert lcb.classify("Cancel", "confirming", "") == "cancel"
    assert lcb.classify("No, that's all", "collecting", "extra") == "skip"
    assert lcb.classify("None", "collecting", "reference") == "fill" and lcb.classify("No number yet", "collecting", "phone") == "fill"
    assert lcb.classify("New lead", "collecting", "") == "new" and lcb.classify("My follow-ups today", "collecting", "") == "followups"
    assert lcb.classify("Help", "collecting", "") == "help"
    for source in SOURCES:
        assert lcb.classify(source, "collecting", "source") == "fill"


def test_a_bare_phone_number_is_not_filed_as_what_they_want(api):
    client, _ = api
    chat = Chat(client)
    chat.say("new lead"); chat.say("Meena Rao"); chat.say("nine eight seven six five zero one two three four")
    assert chat.state["draft"]["phone"] == "9876501234" and "requirement" not in chat.state["draft"]


def test_money_in_indian_grouping():
    assert [lcb.money(v) for v in (0, 999, 1000, 50000, 400000, 1234567, 12345678)] == ["₹0", "₹999", "₹1,000", "₹50,000", "₹4,00,000", "₹12,34,567", "₹1,23,45,678"]


def test_the_wording_rules_by_hand():
    assert lcb.classify("yes", "confirming", "") == "confirm" and lcb.classify("yes", "collecting", "source") == "fill"
    assert lcb.classify("no", "collecting", "extra") == "skip" and lcb.classify("no", "confirming", "") == "change"
    assert lcb.classify("find 9848012345", "collecting", "") == "lookup" and lcb.classify("Instagram", "collecting", "source") == "fill"
    assert lcb.classify("show me my tasks due today", "collecting", "") == "followups"
    assert lcb.classify("start over", "confirming", "") == "cancel" and lcb.classify("new lead", "collecting", "") == "new"
    assert lcb.direct_answer("name", "it's Ramesh kumar", SOURCES) == {"name": "Ramesh Kumar"}
    assert lcb.direct_answer("name", "I would like a sofa for my new house in the city", SOURCES) == {}
    assert lcb.direct_answer("source", "insta", SOURCES) == {"source": "Instagram"} and lcb.direct_answer("source", "a", SOURCES) == {} and lcb.direct_answer("source", "referral", SOURCES) == {"source": "Referral"}
    assert lcb.match_leads([{"name": "Ramesh Kumar", "phone": "9848012345"}], "Ramesh kumar") and not lcb.match_leads([{"name": "Anil", "phone": "1"}], "")
