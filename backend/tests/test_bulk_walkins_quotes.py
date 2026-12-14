"""Bulk actions on Walk-ins and Quotations (docs/BULK_ACTIONS.md): POST /visitors/bulk and /quotes/bulk change up to
200 records each through the normal save of that list. Synthetic data only (ZZ names, 90000000xx)."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
REP = {"Authorization": "Bearer " + auth.create_token("rep", "rep", "user")}
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def run(coro):
    return asyncio.run(coro)


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def visitor(n, **x):
    base = {"id": f"V{n:03d}", "tenant_id": T, "date": "2026-11-02", "created_at": "2026-11-02T00:00:00+00:00",
            "name": f"ZZ Walkin {n}", "phone": f"90000{n:05d}", "stage": "New", "status": "New",
            "division": "Furniture", "divisions": ["Furniture"], "attend_person": "Boss", "attend_person_id": "a1",
            "remarks": []}
    base.update(x)
    return base


def quote(n, **x):
    base = {"id": f"Q{n:03d}", "tenant_id": T, "quote_no": f"QT-{n:04d}", "date": "2026-11-02",
            "created_at": "2026-11-02T00:00:00+00:00", "customer": f"ZZ Customer {n}", "phone": f"90000{n:05d}",
            "division": "Furniture", "stage": "Quoted", "by_user": "Boss", "by_user_id": "a1", "value": 1000,
            "line_items": [], "log": []}
    base.update(x)
    return base


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["bulk_walkins_quotes"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "rep", "tenant_id": T, "username": "rep", "name": "Rep One", "role": "user", "role_id": "r-own"},
        {"id": "u2", "tenant_id": T, "username": "kiran", "name": "Kiran", "role": "user"},
        {"id": "x1", "tenant_id": "other-co", "username": "x", "name": "Elsewhere", "role": "user"},
    ]))
    run(db.roles.insert_one({"id": "r-own", "tenant_id": T, "name": "ZZ Own sales", "active": True,
                             "permissions": [grant("quotes", "view", "create", "edit", scope="own"),
                                             grant("visitors", "view")]}))
    return TestClient(server.app), db


def post(c, path, body, headers=ADMIN, status=200):
    r = c.post(f"/api/{path}/bulk", json=body, headers=headers)
    assert r.status_code == status, r.text
    return r.json()


def test_walkins_change_who_attends_and_group_the_audit_entries(ctx):
    c, db = ctx
    run(db.visitors.insert_many([visitor(1), visitor(2), visitor(3, attend_person="Kiran", attend_person_id="u2")]))
    run(db.visitors.insert_one(visitor(9, tenant_id="other-co")))
    body = post(c, "visitors", {"ids": ["V001", "V002", "V003", "V009"], "action": "owner", "value": "u2"})
    assert [d["id"] for d in body["done"]] == ["V001", "V002"]
    assert {s["id"]: s["reason"] for s in body["skipped"]} == {
        "V003": "Already set", "V009": "Not found, or outside what you can change"}
    for vid in ("V001", "V002"):
        doc = run(db.visitors.find_one({"id": vid}))
        assert (doc["attend_person"], doc["attend_person_id"]) == ("Kiran", "u2")
    assert run(db.visitors.find_one({"id": "V009"}))["attend_person"] == "Boss"
    logs = run(db.activities.find({"entity": "visitor", "action": "update"}).to_list(10))
    assert sorted(a["entity_id"] for a in logs) == ["V001", "V002"]
    assert {a["batch_id"] for a in logs} == {body["batch_id"]}


def test_walkins_restage_lists_what_the_stage_rules_refuse(ctx):
    c, db = ctx
    stages = server.tenancy.default_workflow("visitor")
    for s in stages:
        if s["key"] == "qualified":
            s["required_fields"] = ["requirement"]
    run(db.workflows.insert_one({"tenant_id": T, "entity": "visitor", "stages": stages, "enforced": True}))
    run(db.visitors.insert_many([visitor(n, requirement="ZZ sofa" if n <= 3 else "") for n in range(1, 6)]))
    body = post(c, "visitors", {"ids": [f"V{n:03d}" for n in range(1, 6)], "action": "stage", "value": "Qualified"})
    assert body["done_count"] == 3 and body["skipped_count"] == 2
    assert [s["name"] for s in body["skipped"]] == ["ZZ Walkin 4", "ZZ Walkin 5"]
    assert all("equirement" in s["reason"] for s in body["skipped"])
    assert len(run(db.visitors.find({"stage": "Qualified"}).to_list(10))) == 3


def test_walkins_need_the_edit_grant_and_offer_only_their_actions(ctx):
    c, db = ctx
    run(db.visitors.insert_one(visitor(1)))
    post(c, "visitors", {"ids": ["V001"], "action": "owner", "value": "u2"}, headers=REP, status=403)
    assert post(c, "visitors", {"ids": ["V001"], "action": "follow_up", "value": "2026-12-20"},
                status=400)["detail"] == "Unknown action."


def test_quotes_change_owner_with_own_scope_only_reaches_your_own(ctx):
    c, db = ctx
    run(db.quotes.insert_many([quote(1, by_user="Rep One", by_user_id="rep"), quote(2)]))
    body = post(c, "quotes", {"ids": ["Q001", "Q002"], "action": "owner", "value": "rep"}, headers=REP)
    assert body["done_count"] == 0                                  # Q001 is already theirs
    assert {s["id"]: s["reason"] for s in body["skipped"]} == {
        "Q001": "Already set", "Q002": "Not found, or outside what you can change"}
    assert run(db.quotes.find_one({"id": "Q002"}))["by_user"] == "Boss"
    # Giving their quotation to someone outside their own scope needs all-records access.
    assert "outside" in post(c, "quotes", {"ids": ["Q001"], "action": "owner", "value": "u2"}, headers=REP,
                             status=403)["detail"]
    body = post(c, "quotes", {"ids": ["Q001", "Q002"], "action": "owner", "value": "u2"})
    assert body["done_count"] == 2
    assert {q["by_user"] for q in run(db.quotes.find({}).to_list(5))} == {"Kiran"}


def test_quotes_lost_needs_a_reason_and_won_is_refused(ctx):
    c, db = ctx
    run(db.quotes.insert_many([quote(1), quote(2)]))
    assert "Convert to Sale" in post(c, "quotes", {"ids": ["Q001"], "action": "stage", "value": "Won"},
                                     status=400)["detail"]
    body = post(c, "quotes", {"ids": ["Q001", "Q002"], "action": "stage", "value": "Lost"})
    assert body["done_count"] == 0 and body["skipped_count"] == 2
    body = post(c, "quotes", {"ids": ["Q001", "Q002"], "action": "stage",
                              "value": {"stage": "Lost", "lost_reason": "Price too high"}})
    assert body["done_count"] == 2
    for q in run(db.quotes.find({}).to_list(5)):
        assert (q["stage"], q["lost_reason"]) == ("Lost", "Price too high")
    assert post(c, "quotes", {"ids": ["Q001"], "action": "team", "value": ""}, status=400)["detail"] == "Unknown action."


def test_a_shared_login_cant_be_given_records(ctx):
    c, db = ctx
    run(db.users.insert_one({"id": "desk", "tenant_id": T, "username": "desk", "name": "Front Desk", "role": "user",
                             "shared_login": True}))
    run(db.quotes.insert_one(quote(1)))
    r = c.post("/api/quotes/bulk", json={"ids": ["Q001"], "action": "owner", "value": "desk"}, headers=ADMIN)
    assert r.status_code == 400 and "shared login" in r.json()["detail"]
    assert run(db.quotes.find_one({"id": "Q001"}))["by_user"] == "Boss"
