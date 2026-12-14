"""New leads nobody has contacted (docs/LEAD_RESPONSE.md): the clock a live lead gets, contact marked as it happens,
the owner alerted at the due time and the manager at the escalation time, and imports left out. Synthetic data only."""
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import csv_engine  # noqa: E402
import lead_response as lr  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT


def _u(uid, name, role="user", **x):
    return {"id": uid, "tenant_id": T, "username": name.lower(), "name": name, "role": role, "pin_hash": "x",
            "pages": [], "created_at": "2026-10-01", **x}


@pytest.fixture()
def client(monkeypatch):
    db = AsyncMongoMockClient()["lead_response"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([_u("a1", "Boss", "admin"), _u("m1", "Meera Manager", "admin"),
                                      _u("r1", "Rep One", reports_to="m1")]))
    return TestClient(server.app), db


def hdr(uid="a1", name="boss", role="admin"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


def make_lead(c, phone="9000000011", **extra):
    r = c.post("/api/leads", headers=hdr(), json={
        "date": "2026-12-15", "name": "ZZ Test", "first_name": "ZZ", "surname": "Test", "phone": phone,
        "assigned_to": "Rep One", "assigned_to_id": "r1", "source": "Website", "reference": "madio.in form",
        "location": "Hyderabad", **extra})
    assert r.status_code in (200, 201), r.text
    return r.json()


def run(db, now, **kw):
    return asyncio.run(server.run_lead_response_checks(tenant_id=T, now=now, **kw))


def lead_row(db, lid):
    return asyncio.run(db.leads.find_one({"id": lid}, {"_id": 0}))


def tasks(db):
    return asyncio.run(db.tasks.find({"category": server.LEAD_RESPONSE_TASK}, {"_id": 0}).to_list(50))


def at_due(lead, key="response_due_at", plus=1):
    return datetime.fromisoformat(lead[key]) + timedelta(minutes=plus)


def test_new_lead_gets_a_clock_and_cannot_set_it(client):
    c, db = client
    lead = make_lead(c, first_contacted_at="2026-01-01T00:00:00+00:00", response_due_at="2099-01-01")
    row = lead_row(db, lead["id"])
    s = lr.clean_settings({})
    expect = lr.clock_for(row["created_at"], s)
    assert row["response_due_at"] == expect["response_due_at"]
    assert row["response_escalate_at"] == expect["response_escalate_at"]
    assert not row.get("first_contacted_at")          # a form can't say it was contacted
    # An edit can't move the clock either.
    c.put(f"/api/leads/{lead['id']}", headers=hdr(), json={"response_due_at": "2099-01-01", "remarks": "x"})
    assert lead_row(db, lead["id"])["response_due_at"] == expect["response_due_at"]


def test_owner_alerted_at_due_time_and_manager_at_twice(client):
    c, db = client
    lead = make_lead(c)
    row = lead_row(db, lead["id"])
    assert run(db, at_due(row, plus=-5)) == {"alerted": 0, "escalated": 0, "contacted": 0}
    assert run(db, at_due(row))["alerted"] == 1
    owner = tasks(db)
    assert len(owner) == 1 and owner[0]["assigned_to"] == "Rep One" and owner[0]["priority"] == "High"
    assert owner[0]["ref"] == lead["id"] and owner[0]["ref_type"] == "lead" and owner[0]["remind_minutes"] == 0
    assert owner[0]["due_time"]                       # pops up on screen through the bell
    assert run(db, at_due(row, plus=30))["alerted"] == 0   # once only
    assert run(db, at_due(row, "response_escalate_at"))["escalated"] == 1
    mgr = [t for t in tasks(db) if t["assigned_to"] == "Meera Manager"]
    assert len(mgr) == 1 and "Rep One" in mgr[0]["title"]
    assert run(db, at_due(row, "response_escalate_at", 60)) == {"alerted": 0, "escalated": 0, "contacted": 0}
    assert len(tasks(db)) == 2
    acts = asyncio.run(db.activities.find({"entity": "lead", "entity_id": lead["id"], "action": "automation"},
                                          {"_id": 0}).to_list(10))
    assert len(acts) == 2


def test_logging_a_call_stops_the_alert(client):
    c, db = client
    lead = make_lead(c)
    r = c.post("/api/calls", headers=hdr(), json={"phone": "+91 90000 00011", "name": "ZZ Test",
                                                   "outcome": "Interested", "call_type": "Follow-up"})
    assert r.status_code in (200, 201), r.text
    row = lead_row(db, lead["id"])
    assert row.get("first_contacted_at")
    assert run(db, at_due(row, "response_escalate_at")) == {"alerted": 0, "escalated": 0, "contacted": 0}
    assert tasks(db) == []


def test_an_open_alert_task_closes_when_they_are_reached(client):
    c, db = client
    lead = make_lead(c)
    row = lead_row(db, lead["id"])
    run(db, at_due(row))
    r = c.post(f"/api/log/lead/{lead['id']}", headers=hdr(), json={"text": "Visited the showroom", "kind": "visit"})
    assert r.status_code == 200, r.text
    assert r.json().get("first_contacted_at")
    t = tasks(db)[0]
    assert t["done"] is True and t["status"] == "Completed"


def test_a_note_is_not_contact_but_a_stage_move_is(client):
    c, db = client
    lead = make_lead(c)
    c.post(f"/api/log/lead/{lead['id']}", headers=hdr(), json={"text": "Looks keen", "kind": "note"})
    assert not lead_row(db, lead["id"]).get("first_contacted_at")
    r = c.put(f"/api/leads/{lead['id']}", headers=hdr(), json={"stage": "Contacted"})
    assert r.status_code == 200, r.text
    assert lead_row(db, lead["id"]).get("first_contacted_at")


def test_contact_found_at_check_time_is_marked_not_alerted(client):
    """A reply sent from WhatsApp before this change (or any path that didn't mark it) is found by the check."""
    c, db = client
    lead = make_lead(c)
    row = lead_row(db, lead["id"])
    sent = (datetime.fromisoformat(row["created_at"]) + timedelta(minutes=20)).isoformat()
    asyncio.run(db.whatsapp_messages.insert_many([
        {"id": "auto", "tenant_id": T, "phone": "919000000011", "direction": "outbound", "by_user": "Auto-reply",
         "created_at": sent},
    ]))
    assert run(db, at_due(row))["alerted"] == 1        # an auto-reply isn't a person reaching them
    lead2 = make_lead(c, phone="9000000022")
    row2 = lead_row(db, lead2["id"])
    asyncio.run(db.whatsapp_messages.insert_one(
        {"id": "m2", "tenant_id": T, "phone": "919000000022", "direction": "outbound", "by_user": "Rep One",
         "created_at": (datetime.fromisoformat(row2["created_at"]) + timedelta(minutes=5)).isoformat()}))
    out = run(db, at_due(row2))
    assert out["contacted"] == 1 and lead_row(db, lead2["id"])["first_contacted_at"]


def test_walk_in_style_and_imported_leads_get_no_alert(client):
    c, db = client
    lead = make_lead(c, stage="Contacted")             # made already past its first stage
    assert lead_row(db, lead["id"]).get("first_contacted_at")
    user = {"id": "a1", "name": "Boss", "username": "boss", "role": "admin", "tenant_id": T}
    out = asyncio.run(csv_engine.commit_import(
        db, "leads", user, "Name,Phone,Date,Source,Reference,Location\nYY Import,9000000033,2026-12-15,Website,Sheet,Hyderabad\n",
        {"Name": "name", "Phone": "phone", "Date": "date", "Source": "source", "Reference": "reference",
         "Location": "location"}))
    assert out["imported"] == 1, out
    imp = asyncio.run(db.leads.find_one({"name": "YY Import"}, {"_id": 0}))
    assert not imp.get("response_due_at")
    far = datetime.now(timezone.utc) + timedelta(days=30)
    assert run(db, far) == {"alerted": 0, "escalated": 0, "contacted": 0}


def test_switched_off_means_no_clock(client):
    c, db = client
    r = c.put("/api/lead-response/settings", headers=hdr(), json={"enabled": False})
    assert r.status_code == 200 and r.json()["enabled"] is False
    lead = make_lead(c)
    assert not lead_row(db, lead["id"]).get("response_due_at")


def test_settings_are_checked_and_admin_only(client):
    c, db = client
    assert c.get("/api/lead-response/settings", headers=hdr("r1", "rep one", "user")).json()["hours"] == 2
    assert c.put("/api/lead-response/settings", headers=hdr("r1", "rep one", "user"), json={}).status_code == 403
    bad = c.put("/api/lead-response/settings", headers=hdr(), json={"hours": 5, "escalate_hours": 3})
    assert bad.status_code == 400
    assert c.put("/api/lead-response/settings", headers=hdr(), json={"escalate_to": "nobody"}).status_code == 400
    ok = c.put("/api/lead-response/settings", headers=hdr(), json={"hours": 1, "escalate_hours": 3,
                                                                   "escalate_to": "a1"})
    assert ok.status_code == 200 and ok.json()["escalate_to"] == "a1"


def test_escalation_goes_to_the_chosen_person(client):
    c, db = client
    c.put("/api/lead-response/settings", headers=hdr(), json={"escalate_to": "a1"})
    lead = make_lead(c)
    row = lead_row(db, lead["id"])
    run(db, at_due(row, "response_escalate_at"))
    assert {t["assigned_to"] for t in tasks(db)} == {"Rep One", "Boss"}


def test_backfill_marks_old_leads_that_already_have_calls(client):
    c, db = client
    asyncio.run(db.leads.insert_many([
        {"id": "old1", "tenant_id": T, "name": "Old One", "phone": "9000000044", "stage": "New",
         "created_at": "2026-11-01T09:00:00+00:00"},
        {"id": "old2", "tenant_id": T, "name": "Old Two", "phone": "9000000055", "stage": "New",
         "created_at": "2026-11-01T09:00:00+00:00"},
    ]))
    asyncio.run(db.calls.insert_one({"id": "c1", "tenant_id": T, "phone": "9000000044", "by_user": "Rep One",
                                     "created_at": "2026-11-02T10:00:00+00:00", "date": "2026-11-02"}))
    r = c.post("/api/lead-response/backfill", headers=hdr())
    assert r.status_code == 200 and r.json() == {"checked": 2, "marked": 1}
    assert lead_row(db, "old1")["first_contacted_at"] == "2026-11-02T10:00:00+00:00"
    assert not lead_row(db, "old2").get("first_contacted_at")
    assert not lead_row(db, "old1").get("response_due_at")      # old leads get no due time
    assert c.post("/api/lead-response/backfill", headers=hdr("r1", "rep one", "user")).status_code == 403


def test_daily_planner_lists_my_leads_not_contacted(client):
    c, db = client
    lead = make_lead(c)
    make_lead(c, phone="9000000066", stage="Contacted")      # already past the first stage: not listed
    asyncio.run(db.leads.update_many({}, {"$set": {"assigned_to": "Boss", "assigned_to_id": "a1"}}))
    r = c.get("/api/my-day", headers=hdr())
    assert r.status_code == 200, r.text
    body = r.json()["not_contacted"]
    assert body["count"] == 1 and body["rows"][0]["id"] == lead["id"]
    assert body["rows"][0]["state"] in ("waiting", "due_soon", "overdue")


def test_a_lead_won_or_lost_before_contact_closes_its_alert_task(client):
    c, db = client
    lead = make_lead(c)
    row = lead_row(db, lead["id"])
    run(db, at_due(row))
    assert tasks(db)[0]["done"] is not True
    r = c.put(f"/api/leads/{lead['id']}", headers=hdr(), json={"stage": "Lost", "lost_reason": "Price too high"})
    assert r.status_code == 200, r.text
    t = tasks(db)[0]
    assert t["done"] is True and t["status"] == "Completed"
