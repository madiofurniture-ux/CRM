"""Deals board (docs/DEALS_BOARD.md): moving a deal moves its primary quotation through the ordinary quotation save,
and choosing which quotation a deal counts runs Make primary. Synthetic data only (ZZ names, 90000000xx phones)."""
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


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["deals_board"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "rep", "tenant_id": T, "username": "rep", "name": "Rep One", "role": "user", "role_id": "r-own"},
    ]))
    run(db.roles.insert_one({"id": "r-own", "tenant_id": T, "name": "ZZ Own sales", "active": True,
                             "permissions": [grant("quotes", "view", "create", "edit", scope="own"),
                                             grant("leads", "view", "create", "edit")]}))
    run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _lead(c, phone="9000000081"):
    r = c.post("/api/leads", headers=ADMIN, json={"date": "2026-12-07", "name": "ZZ Board", "phone": phone,
                                                  "division": "Furniture", "stage": "New",
                                                  "source": "Walk-in", "reference": "Walk-in"})
    assert r.status_code == 200, r.text
    return r.json()


def _quote(c, lead, value, by_user="Boss", division="Furniture"):
    r = c.post("/api/quotes", headers=ADMIN, json={
        "date": "2026-12-07", "customer": "ZZ Board", "phone": lead["phone"], "division": division,
        "stage": "Quoted", "lead_id": lead["id"], "value": value, "by_user": by_user})
    assert r.status_code == 200, r.text
    return r.json()


def _deal(db, lead_id):
    rows = run(db.opportunities.find({"lead_id": lead_id}, {"_id": 0}).to_list(10))
    assert len(rows) == 1
    return rows[0]


def test_moving_a_deal_moves_its_primary_quotation(ctx):
    c, db = ctx
    lead = _lead(c)
    q = _quote(c, lead, 120000)
    deal = _deal(db, lead["id"])
    r = c.post(f"/api/opportunities/{deal['id']}/stage", headers=ADMIN, json={"stage": "Negotiation"})
    assert r.status_code == 200, r.text
    assert r.json()["opportunity"]["stage"] == "Negotiation" and r.json()["quote"]["id"] == q["id"]
    saved = run(db.quotes.find_one({"id": q["id"]}, {"_id": 0}))
    assert saved["stage"] == "Negotiation"
    assert _deal(db, lead["id"])["stage"] == "Negotiation"
    # The quotation's own history records the move, as a save from its page would.
    log = run(db.activities.find_one({"entity": "quote", "entity_id": q["id"], "action": "update"}, {"_id": 0}))
    assert log["after"]["stage"] == "Negotiation" and log["by_user"] == "Boss"


def test_a_lost_move_asks_why_and_a_closed_deal_stays_put(ctx):
    c, db = ctx
    lead = _lead(c, "9000000082")
    _quote(c, lead, 50000)
    deal = _deal(db, lead["id"])
    r = c.post(f"/api/opportunities/{deal['id']}/stage", headers=ADMIN, json={"stage": "Lost"})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "lost_reason_required"
    assert _deal(db, lead["id"])["status"] == "Open"
    r = c.post(f"/api/opportunities/{deal['id']}/stage", headers=ADMIN,
               json={"stage": "Lost", "lost_reason": "Price too high", "lost_note": "ZZ cheaper elsewhere"})
    assert r.status_code == 200, r.text
    after = _deal(db, lead["id"])
    assert after["status"] == "Lost"
    r = c.post(f"/api/opportunities/{after['id']}/stage", headers=ADMIN, json={"stage": "Quoted"})
    assert r.status_code == 400 and "already Lost" in r.json()["detail"]


def test_a_move_needs_a_stage(ctx):
    c, db = ctx
    lead = _lead(c, "9000000083")
    _quote(c, lead, 1000)
    deal = _deal(db, lead["id"])
    assert c.post(f"/api/opportunities/{deal['id']}/stage", headers=ADMIN, json={}).status_code == 400
    assert c.post("/api/opportunities/nope/stage", headers=ADMIN, json={"stage": "Quoted"}).status_code == 404


def test_choosing_the_quotation_a_deal_counts(ctx):
    c, db = ctx
    lead = _lead(c, "9000000084")
    first = _quote(c, lead, 100000)
    second = _quote(c, lead, 180000)
    deal = _deal(db, lead["id"])
    assert deal["primary_quote_id"] == first["id"] and deal["value"] == 100000
    r = c.post(f"/api/opportunities/{deal['id']}/primary", headers=ADMIN, json={"quote_id": second["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["opportunity"]["primary_quote_id"] == second["id"]
    assert r.json()["opportunity"]["value"] == 180000
    other = _lead(c, "9000000085")
    stray = _quote(c, other, 5)
    r = c.post(f"/api/opportunities/{deal['id']}/primary", headers=ADMIN, json={"quote_id": stray["id"]})
    assert r.status_code == 400


def test_a_deal_outside_the_callers_scope_reads_as_missing(ctx):
    c, db = ctx
    lead = _lead(c, "9000000086")
    _quote(c, lead, 70000, by_user="Someone Else")
    theirs = _deal(db, lead["id"])
    assert c.post(f"/api/opportunities/{theirs['id']}/stage", headers=REP,
                  json={"stage": "Negotiation"}).status_code == 404
    assert c.post(f"/api/opportunities/{theirs['id']}/primary", headers=REP,
                  json={"quote_id": theirs["primary_quote_id"]}).status_code == 404
    assert run(db.quotes.find_one({"id": theirs["primary_quote_id"]}))["stage"] == "Quoted"
    mine_lead = _lead(c, "9000000087")
    _quote(c, mine_lead, 90000, by_user="Rep One")
    mine = _deal(db, mine_lead["id"])
    r = c.post(f"/api/opportunities/{mine['id']}/stage", headers=REP, json={"stage": "Negotiation"})
    assert r.status_code == 200, r.text
    assert _deal(db, mine_lead["id"])["stage"] == "Negotiation"


def test_the_deal_page_shows_each_quotations_status_from_its_stage(ctx):
    c, db = ctx
    lead = _lead(c, "9000000088")
    first = _quote(c, lead, 100000)
    second = _quote(c, lead, 80000)
    deal = _deal(db, lead["id"])
    # A quotation closed by its stage alone has no stored status; the deal page still reads it as Lost, not open.
    run(db.quotes.update_one({"id": second["id"]}, {"$set": {"stage": "Lost", "status": ""}}))
    r = c.get(f"/api/opportunities/{deal['id']}", headers=ADMIN)
    assert r.status_code == 200, r.text
    rows = {q["id"]: q for q in r.json()["quotes"]}
    assert rows[second["id"]]["status"] == "Lost" and rows[second["id"]]["open"] is False
    assert rows[first["id"]]["open"] is True
