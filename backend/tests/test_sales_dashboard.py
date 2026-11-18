"""The sales dashboard: a person's walk-ins, leads, quotations, follow-ups and sales (docs/SALES_DASHBOARD.md)."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import sales_dashboard as sd  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
TODAY = date.today()
D = lambda n: (TODAY + timedelta(days=n)).isoformat()   # noqa: E731
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
RAVI = {"Authorization": "Bearer " + auth.create_token("s1", "ravi", "user")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}


def test_periods():
    a, b, pa, pb = sd.period_bounds("month", date(2026, 11, 18))
    assert (a, b, pa, pb) == (date(2026, 11, 1), date(2026, 11, 18), date(2026, 10, 1), date(2026, 10, 18))
    a, _, pa, pb = sd.period_bounds("year", date(2026, 2, 10))
    assert (a, pa) == (date(2025, 4, 1), date(2024, 4, 1))
    a, _, pa, pb = sd.period_bounds("today", date(2026, 11, 18))
    assert a == date(2026, 11, 18) and pa == pb == date(2026, 11, 17)


def test_build_counts_followups_and_funnel():
    out = sd.build(
        visitors=[{"date": D(0), "lead_id": "l1"}, {"date": D(0)}, {"date": D(-400)}],
        leads=[{"id": "l1", "date": D(0), "stage": "New", "follow_up_date": D(-2), "name": "ZZ Late"},
               {"id": "l2", "date": D(0), "stage": "Won"},
               {"id": "l3", "date": D(-400), "stage": "Contacted", "follow_up_date": D(0), "name": "ZZ Today"}],
        quotes=[{"id": "q1", "date": D(0), "stage": "Quoted", "value": 100000, "next_follow_up": D(3), "customer": "ZZ Q"},
                {"id": "q2", "date": D(0), "stage": "Won", "value": 50000}],
        sales=[{"date": D(0), "value": 50000, "paid": 20000, "balance": 30000, "division": "MAP"},
               {"date": D(0), "value": 9, "stage": "Cancelled"}],
        today=TODAY, period="month")
    assert out["visits"]["count"] == 2 and out["visits"]["to_lead"] == 1
    assert out["leads"]["new"] == 2 and out["leads"]["open"] == 2 and out["leads"]["won"] == 1
    assert out["quotes"]["count"] == 2 and out["quotes"]["value"] == 150000 and out["quotes"]["open_value"] == 100000
    assert out["sales"]["value"] == 50000 and out["sales"]["collected"] == 20000 and out["sales"]["balance"] == 30000
    f = out["followups"]
    assert (f["overdue"], f["today"], f["this_week"]) == (1, 1, 1)
    assert [i["name"] for i in f["items"]] == ["ZZ Late", "ZZ Today", "ZZ Q"]
    assert [x["count"] for x in out["funnel"]] == [2, 2, 2, 1]
    assert len(out["trend"]) == 6 and out["trend"][-1]["sales"] == 50000


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["sdash"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "ZZ Ravi", "role": "user"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC Person", "role": "admin"}])
        await db.leads.insert_many([
            {"id": "l1", "tenant_id": T, "name": "ZZ Mine", "date": D(0), "stage": "New", "assigned_to": "ZZ Ravi"},
            {"id": "l2", "tenant_id": T, "name": "ZZ Theirs", "date": D(0), "stage": "New", "assigned_to": "Someone"},
            {"id": "x1", "tenant_id": "othercorp", "name": "OC lead", "date": D(0), "stage": "New", "assigned_to": "ZZ Ravi"}])
        await db.quotes.insert_many([
            {"id": "q1", "tenant_id": T, "quote_no": "Q1", "customer": "ZZ", "date": D(0), "stage": "Quoted",
             "by_user": "ZZ Ravi", "value": 1000},
            {"id": "q2", "tenant_id": T, "quote_no": "Q2", "customer": "ZZ", "date": D(0), "stage": "Quoted",
             "by_user": "Someone", "value": 5000}])
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client


def test_a_person_sees_their_own_and_a_manager_can_pick(api):
    me = api.get("/api/dashboard/sales", headers=RAVI)
    assert me.status_code == 200, me.text
    assert me.json()["leads"]["new"] == 1 and me.json()["quotes"]["value"] == 1000 and me.json()["can_pick"] in (True, False)
    everyone = api.get("/api/dashboard/sales?who=all", headers=ADMIN).json()
    assert everyone["leads"]["new"] == 2 and everyone["quotes"]["value"] == 6000
    assert "OC Person" not in everyone["people"] and "ZZ Ravi" in everyone["people"]
    picked = api.get("/api/dashboard/sales?who=ZZ%20Ravi", headers=ADMIN).json()
    assert picked["quotes"]["value"] == 1000
    theirs = api.get("/api/dashboard/sales?who=all", headers=OTHER).json()
    assert theirs["leads"]["new"] == 1 and theirs["quotes"]["value"] == 0          # only their own company
