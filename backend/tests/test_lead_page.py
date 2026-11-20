"""The lead record page (GET /leads/{id}/context).

It reads the lead exactly as the Leads list may: another company's lead, a
lead outside an "own" Role's scope and a lead outside a Role's divisions all
read as not found. It brings the quotations, tasks and walk-ins that came from
the lead, and only those the person may see."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
TODAY = date.today().isoformat()
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")

ADMIN = {"id": "adm", "tenant_id": TENANT, "name": "Admin", "role": "admin", "username": "admin"}
OUTSIDER = {"id": "out", "tenant_id": "other-co", "name": "Outsider", "role": "admin", "username": "out"}
REP = {"id": "rep", "tenant_id": TENANT, "name": "Rep One", "role": "user", "username": "rep", "role_id": "r-own"}
LEADS_ONLY = {"id": "lo", "tenant_id": TENANT, "name": "Lead Only", "role": "user", "username": "lo", "role_id": "r-lead"}
MAP_ONLY = {"id": "mp", "tenant_id": TENANT, "name": "Map Rep", "role": "user", "username": "mp", "role_id": "r-map"}


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    mock = AsyncMongoMockClient()["lead_page_test"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


lead_context = _route("/api/leads/{lead_id}/context")


async def _seed(db):
    await db.users.insert_many([{**u, "pin_hash": "x"} for u in (ADMIN, REP, LEADS_ONLY, MAP_ONLY)])
    await db.roles.insert_many([
        {"id": "r-own", "tenant_id": TENANT, "name": "Own leads",
         "permissions": [grant("leads", "view", "edit", scope="own"), grant("quotes", "view", scope="own")]},
        {"id": "r-lead", "tenant_id": TENANT, "name": "Leads", "permissions": [grant("leads", "view")]},
        {"id": "r-map", "tenant_id": TENANT, "name": "MAP", "divisions": ["MAP"],
         "permissions": [grant("leads", "view")]},
    ])
    base = {"tenant_id": TENANT, "date": TODAY, "source": "Walk-in", "phone": "9876543210", "stage": "New"}
    await db.leads.insert_many([
        {**base, "id": "L1", "name": "Ravi", "assigned_to": "Rep One", "division": "Furniture",
         "remarks": "Wants a sofa", "customer_id": "C1"},
        {**base, "id": "L2", "name": "Sita", "assigned_to": "Someone Else", "division": "Furniture", "phone": "9876500000"},
        {**base, "id": "L3", "name": "Other co", "tenant_id": "other-co", "assigned_to": "Rep One"},
    ])
    await db.customers.insert_one({"id": "C1", "tenant_id": TENANT, "name": "Ravi", "phone": "9876543210", "code": "C-1"})
    await db.quotes.insert_many([
        {"id": "Q1", "tenant_id": TENANT, "lead_id": "L1", "quote_no": "Q-1", "date": TODAY, "by_user": "Rep One",
         "grand_total": 50000.0},
        {"id": "Q2", "tenant_id": TENANT, "lead_id": "L1", "quote_no": "Q-2", "date": TODAY, "by_user": "Someone Else",
         "grand_total": 9000.0},
        {"id": "Q3", "tenant_id": TENANT, "lead_id": "L2", "quote_no": "Q-3", "date": TODAY, "by_user": "Rep One"},
    ])
    await db.tasks.insert_one({"id": "T1", "tenant_id": TENANT, "title": "Call back", "ref": "L1", "ref_type": "lead",
                               "assigned_to": "Admin", "created_by": "Admin", "due_date": TODAY})
    await db.visitors.insert_one({"id": "V1", "tenant_id": TENANT, "date": TODAY, "converted_lead_id": "L1"})


def test_lead_page_brings_the_lead_its_customer_and_its_records():
    async def go():
        await _seed(server.db)
        out = await lead_context("L1", user=ADMIN)
        assert out["lead"]["name"] == "Ravi"
        assert out["lead"]["remarks_history"][0]["text"] == "Wants a sofa"     # legacy remark shaped as for the list
        assert out["customer"]["code"] == "C-1"
        assert {q["id"] for q in out["records"]["quotes"]} == {"Q1", "Q2"}
        assert [t["id"] for t in out["records"]["tasks"]] == ["T1"]
        assert [v["id"] for v in out["records"]["visitors"]] == ["V1"]
        assert "leads" not in out["records"] and "payments" not in out["records"]
        assert out["totals"]["quotes"] == 2
        assert any(t.get("entity") == "lead" for t in out["timeline"])
    asyncio.run(go())


def test_lead_page_follows_scope_divisions_and_tenant():
    async def go():
        await _seed(server.db)
        mine = await lead_context("L1", user=REP)
        assert [q["id"] for q in mine["records"]["quotes"]] == ["Q1"]            # own quotes only
        assert "visitors" not in mine["records"]                                 # no walk-ins grant
        with pytest.raises(HTTPException) as e:
            await lead_context("L2", user=REP)                                   # someone else's lead
        assert e.value.status_code == 404
        assert (await lead_context("L2", user=LEADS_ONLY))["lead"]["id"] == "L2"
        assert "quotes" not in (await lead_context("L1", user=LEADS_ONLY))["records"]
        with pytest.raises(HTTPException):
            await lead_context("L1", user=MAP_ONLY)                              # Furniture lead, MAP-only Role
        with pytest.raises(HTTPException):
            await lead_context("L1", user=OUTSIDER)                              # another company
        with pytest.raises(HTTPException):
            await lead_context("L3", user=ADMIN)
    asyncio.run(go())
