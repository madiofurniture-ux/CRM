"""Sales forecast API (docs/FORECAST.md): deals by month against targets; only the admin and promoters see or set
targets. Synthetic data only (ZZ names)."""
import asyncio
from datetime import date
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
    db = AsyncMongoMockClient()["forecast_api"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(server, "_ist_today", lambda: date(2026, 12, 18))
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "rep", "tenant_id": T, "username": "rep", "name": "Rep One", "role": "user", "role_id": "r-all"},
    ]))
    run(db.roles.insert_one({"id": "r-all", "tenant_id": T, "name": "ZZ Sales", "active": True,
                             "permissions": [grant("quotes", "view", "create", "edit")]}))
    base = {"tenant_id": T, "division": "Furniture", "division_key": "furniture"}
    run(db.opportunities.insert_many([
        {**base, "id": "o1", "name": "ZZ Won", "status": "Won", "stage": "Won", "value": 300000, "owner": "Boss",
         "closed_at": "2026-12-05"},
        {**base, "id": "o2", "name": "ZZ Commit", "status": "Open", "stage": "Negotiation", "value": 200000,
         "probability": 80, "owner": "Rep One", "expected_close": "2026-12-28"},
        {**base, "id": "o3", "name": "ZZ Late", "status": "Open", "stage": "Quoted", "value": 90000, "owner": "Rep One",
         "expected_close": "2026-11-30", "primary_quote_id": "q3"},
        {**base, "id": "o4", "name": "ZZ Next", "status": "Open", "stage": "Quoted", "value": 100000, "owner": "Boss",
         "expected_close": "2027-01-15"},
    ]))
    return TestClient(server.app), db


def test_admin_sets_targets_and_sees_the_gap(ctx):
    c, _db = ctx
    r = c.put("/api/forecast/targets", headers=ADMIN, json={"targets": {"2026-12": {"_all": 700000}}})
    assert r.status_code == 200, r.text
    r = c.get("/api/forecast?months=3", headers=ADMIN)
    assert r.status_code == 200, r.text
    d = r.json()
    dec = d["months"][0]
    assert dec["month"] == "2026-12"
    assert dec["won"] == 300000 and dec["commit"] == 200000
    assert dec["target"] == 700000
    assert d["can_set_targets"] is True
    assert [a["id"] for a in d["attention"]] == ["o3"]
    assert d["months"][1]["open_count"] == 1
    assert set(d["owners"]) == {"Boss", "Rep One"}


def test_owner_filter_hides_company_target(ctx):
    c, _db = ctx
    c.put("/api/forecast/targets", headers=ADMIN, json={"targets": {"2026-12": {"_all": 700000}}})
    d = c.get("/api/forecast?owner=Rep%20One", headers=ADMIN).json()
    assert d["months"][0]["won"] == 0 and d["months"][0]["commit"] == 200000
    assert d["months"][0]["target"] is None


def test_reps_cannot_see_or_set_targets(ctx):
    c, _db = ctx
    assert c.get("/api/forecast/targets", headers=REP).status_code == 403
    assert c.put("/api/forecast/targets", headers=REP, json={"targets": {"2026-12": {"_all": 1}}}).status_code == 403
    r = c.get("/api/forecast", headers=REP)
    assert r.status_code == 200, r.text
    assert r.json()["can_set_targets"] is False
