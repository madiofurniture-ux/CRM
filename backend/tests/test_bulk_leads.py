"""Bulk actions on Leads (docs/BULK_ACTIONS.md): POST /leads/bulk changes up to 200 leads, each through the normal Leads
save, and answers what changed and what didn't and why. Synthetic data only (ZZ names, 90000000xx)."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import bulk_actions as bulk  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
REP = {"Authorization": "Bearer " + auth.create_token("rep", "rep", "user")}
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def run(coro):
    return asyncio.run(coro)


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def lead(n, **x):
    base = {"id": f"L{n:03d}", "tenant_id": T, "lead_id": f"LD-{n:04d}", "date": "2026-11-02",
            "created_at": "2026-11-02T00:00:00+00:00", "name": f"ZZ Lead {n}", "phone": f"90000{n:05d}",
            "stage": "New", "division": "Furniture", "value": 0, "source": "Walk-in", "reference": "ZZ",
            "assigned_to": "Boss", "assigned_to_id": "a1", "remarks_history": []}
    base.update(x)
    return base


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["bulk_leads"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "rep", "tenant_id": T, "username": "rep", "name": "Rep One", "role": "user", "role_id": "r-own"},
        {"id": "u2", "tenant_id": T, "username": "kiran", "name": "Kiran", "role": "user"},
        {"id": "gone", "tenant_id": T, "username": "gone", "name": "Old Hand", "role": "user", "active": False},
        {"id": "x1", "tenant_id": "other-co", "username": "x", "name": "Elsewhere", "role": "user"},
    ]))
    run(db.roles.insert_one({"id": "r-own", "tenant_id": T, "name": "ZZ Own sales", "active": True,
                             "permissions": [grant("leads", "view", "create", "edit", scope="own")]}))
    return TestClient(server.app), db


def post(c, body, headers=ADMIN, status=200):
    r = c.post("/api/leads/bulk", json=body, headers=headers)
    assert r.status_code == status, r.text
    return r.json()


def test_change_owner_moves_open_tasks_and_groups_the_audit_entries(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(1, follow_up_date="2026-12-20"), lead(2),
                              lead(3, assigned_to="Kiran", assigned_to_id="u2")]))
    run(db.leads.insert_one(lead(9, tenant_id="other-co")))
    run(db.tasks.insert_many([
        {"id": "t1", "tenant_id": T, "ref": "L001", "ref_type": "lead", "category": "Follow-up", "title": "ZZ call",
         "due_date": "2026-12-20", "assigned_to": "Boss", "done": False},
        {"id": "t2", "tenant_id": T, "ref": "L001", "ref_type": "lead", "title": "ZZ site photos",
         "assigned_to": "Rep One", "done": False},                     # someone else's task stays theirs
        {"id": "t3", "tenant_id": T, "ref": "L002", "ref_type": "lead", "title": "ZZ old", "assigned_to": "Boss",
         "done": True},                                                 # a done task isn't moved
        {"id": "t4", "tenant_id": T, "ref": "L002", "ref_type": "lead", "title": "ZZ unassigned", "assigned_to": "",
         "done": False},
    ]))
    body = post(c, {"ids": ["L001", "L002", "L003", "L009", "L001"], "action": "owner", "value": "u2"})
    assert [d["id"] for d in body["done"]] == ["L001", "L002"]
    assert {d["id"]: d["tasks_moved"] for d in body["done"]} == {"L001": 1, "L002": 1}
    assert {s["id"]: s["reason"] for s in body["skipped"]} == {
        "L003": "Already set", "L009": "Not found, or outside what you can change"}
    for lid in ("L001", "L002"):
        doc = run(db.leads.find_one({"id": lid}))
        assert (doc["assigned_to"], doc["assigned_to_id"]) == ("Kiran", "u2")
    tasks = {t["id"]: t for t in run(db.tasks.find({}).to_list(10))}
    assert tasks["t1"]["assigned_to"] == "Kiran" and tasks["t1"]["assigned_to_id"] == "u2"
    assert tasks["t2"]["assigned_to"] == "Rep One"
    assert tasks["t3"]["assigned_to"] == "Boss"
    assert tasks["t4"]["assigned_to"] == "Kiran"
    assert run(db.leads.find_one({"id": "L009"}))["assigned_to"] == "Boss"       # another company's lead untouched
    logs = run(db.activities.find({"entity": "lead", "action": "update"}).to_list(10))
    assert sorted(a["entity_id"] for a in logs) == ["L001", "L002"]
    assert {a["batch_id"] for a in logs} == {body["batch_id"]}
    assert logs[0]["after"]["assigned_to"] == "Kiran"


def test_owner_must_be_an_active_account_in_this_company(ctx):
    c, db = ctx
    run(db.leads.insert_one(lead(1)))
    for who in ("gone", "x1", "nobody"):
        assert "active account" in post(c, {"ids": ["L001"], "action": "owner", "value": who}, status=400)["detail"]
    assert run(db.leads.find_one({"id": "L001"}))["assigned_to"] == "Boss"


def test_restage_moves_what_passes_and_lists_the_rest_with_the_reason(ctx):
    c, db = ctx
    stages = server.tenancy.default_workflow("lead")
    for s in stages:
        if s["key"] == "qualified":
            s["required_fields"] = ["location"]
    run(db.workflows.insert_one({"tenant_id": T, "entity": "lead", "stages": stages, "enforced": True}))
    run(db.leads.insert_many([lead(n, location="ZZ Town" if n <= 7 else "") for n in range(1, 11)]))
    body = post(c, {"ids": [f"L{n:03d}" for n in range(1, 11)], "action": "stage", "value": "Qualified"})
    assert body["done_count"] == 7 and body["skipped_count"] == 3
    assert all("Location" in s["reason"] or "location" in s["reason"] for s in body["skipped"])
    assert [s["name"] for s in body["skipped"]] == ["ZZ Lead 8", "ZZ Lead 9", "ZZ Lead 10"]
    moved = run(db.leads.find({"stage": "Qualified"}).to_list(20))
    assert len(moved) == 7 and all(m.get("stage_history") for m in moved)


def test_lost_needs_a_reason_and_takes_it_for_every_lead(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(1), lead(2)]))
    body = post(c, {"ids": ["L001", "L002"], "action": "stage", "value": "Lost"})
    assert body["done_count"] == 0 and all("lost" in s["reason"].lower() for s in body["skipped"])
    body = post(c, {"ids": ["L001", "L002"], "action": "stage", "value": {"stage": "Lost", "lost_reason": "Price too high"}})
    assert body["done_count"] == 2, body["skipped"]
    assert {d["lost_reason"] for d in run(db.leads.find({}).to_list(5))} == {"Price too high"}


def test_follow_up_date_and_team(ctx):
    c, db = ctx
    run(db.teams.insert_one({"id": "tm1", "tenant_id": T, "name": "ZZ South", "active": True}))
    run(db.teams.insert_one({"id": "tm9", "tenant_id": "other-co", "name": "ZZ Elsewhere", "active": True}))
    run(db.leads.insert_many([lead(1), lead(2)]))
    body = post(c, {"ids": ["L001", "L002"], "action": "follow_up", "value": "2026-12-20"})
    assert body["done_count"] == 2
    tasks = run(db.tasks.find({"category": "Follow-up"}).to_list(5))
    assert sorted(t["ref"] for t in tasks) == ["L001", "L002"] and {t["due_date"] for t in tasks} == {"2026-12-20"}
    assert post(c, {"ids": ["L001"], "action": "follow_up", "value": "20-12-2026"}, status=400)
    assert post(c, {"ids": ["L001"], "action": "team", "value": "tm9"}, status=400)
    assert post(c, {"ids": ["L001", "L002"], "action": "team", "value": "tm1"})["done_count"] == 2
    assert {d["team_id"] for d in run(db.leads.find({}).to_list(5))} == {"tm1"}


def test_own_scope_changes_only_its_own_leads_and_hands_them_only_inside_its_team(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(1, assigned_to="Rep One", assigned_to_id="rep"), lead(2)]))
    body = post(c, {"ids": ["L001", "L002"], "action": "follow_up", "value": "2026-12-20"}, headers=REP)
    assert [d["id"] for d in body["done"]] == ["L001"]
    assert body["skipped"] == [{"id": "L002", "name": "", "reason": "Not found, or outside what you can change"}]
    assert run(db.leads.find_one({"id": "L002"})).get("follow_up_date", "") == ""
    # Giving a lead to someone outside an own-scope person's team needs all-records access.
    assert post(c, {"ids": ["L001"], "action": "owner", "value": "u2"}, headers=REP, status=403)
    # No edit grant at all: refused outright.
    run(db.roles.update_one({"id": "r-own"}, {"$set": {"permissions": [grant("leads", "view", scope="own")]}}))
    post(c, {"ids": ["L001"], "action": "follow_up", "value": "2026-12-21"}, headers=REP, status=403)


def test_customer_messages_are_held_back_and_listed(ctx, monkeypatch):
    c, db = ctx
    sent = []

    async def fake_notify(*a, **k):
        sent.append(k.get("to"))
    monkeypatch.setattr(server.notif, "notify", fake_notify)
    run(db.flows.insert_one({"id": "f1", "tenant_id": T, "name": "ZZ tell the customer", "entity": "lead",
                             "active": True, "trigger": {"type": "updated"}, "conditions": [],
                             "steps": [{"type": "notify_customer", "event": "lead_assigned"},
                                       {"type": "create_task", "title": "ZZ call the customer", "assign_to": "owner",
                                        "due_in_days": 0, "priority": "Medium"}]}))
    run(db.leads.insert_many([lead(1), lead(2)]))
    body = post(c, {"ids": ["L001", "L002"], "action": "owner", "value": "u2"})
    assert body["done_count"] == 2 and sent == []
    assert [(h["record_id"], h["message"]) for h in body["held_messages"]] == [
        ("L001", "lead_assigned"), ("L002", "lead_assigned")]
    runs = run(db.flow_runs.find({}).to_list(5))
    assert all("held back" in r["log"][0]["result"] for r in runs) and all(r["log"][1]["ok"] for r in runs)
    assert len(run(db.tasks.find({"title": "ZZ call the customer"}).to_list(5))) == 2     # internal steps still run
    # Outside a bulk change the same flow sends as before.
    r = c.put("/api/leads/L001", json={"remarks": "ZZ note"}, headers=ADMIN)
    assert r.status_code == 200, r.text
    assert len(sent) == 1


def test_request_checks():
    with pytest.raises(bulk.BulkError):
        bulk.clean_ids([])
    with pytest.raises(bulk.BulkError):
        bulk.clean_ids([f"L{n}" for n in range(201)])
    with pytest.raises(bulk.BulkError):
        bulk.clean_ids([{"$ne": ""}])
    assert bulk.clean_ids(["a", "b", "a"]) == ["a", "b"]
    with pytest.raises(bulk.BulkError):
        bulk.lead_change("delete", "x")
    assert bulk.lead_change("stage", "Won") == {"stage": "Won"}
    assert bulk.lead_change("follow_up", "") == {"follow_up_date": ""}
    assert bulk.skip_reason({"message": "Fill in Location before moving to 'Qualified'."}).startswith("Fill in")
    assert bulk.skip_reason("Not found") == "Not found, or outside what you can change"


def test_select_all_that_match_returns_ids_in_list_order(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(n, stage="Won" if n % 2 else "New") for n in range(1, 21)]))
    r = c.get("/api/leads?page=1&size=50&stage=Won&ids_only=1", headers=ADMIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 10 and not body["capped"] and len(body["ids"]) == 10
    page = c.get("/api/leads?page=1&size=50&stage=Won", headers=ADMIN).json()
    assert body["ids"] == [x["id"] for x in page["rows"]]
    rep = c.get("/api/leads?page=1&size=50&ids_only=1", headers=REP).json()
    assert rep["ids"] == [] and rep["total"] == 0
