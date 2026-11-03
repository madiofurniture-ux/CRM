"""Daily Planner (/my-day) carries a compact alerts summary — overdue and due-today follow-ups, same "my
own records only" rule as its quote_followups and going_cold fields — so a person sees what's due today
without a separate click into Follow-Up Alerts. See the navigation-simplification note in docs/NAVIGATION.md.
Synthetic data."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402

TODAY = date.fromisoformat(lc.today_iso())        # alerts are dated against the real "today" (IST), not a fixture date
T = server.DEFAULT_TENANT


def ago(n):
    return (TODAY - timedelta(days=n)).isoformat()


def _h(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


ADMIN, RAVI, MEENA = _h("a1", "boss", "admin"), _h("s1", "ravi"), _h("s2", "meena")


def _role(rid, scope):
    return {"id": rid, "tenant_id": T, "name": rid, "permissions": [
        {"module": m, "view": True, "create": True, "edit": True, "delete": False, "approve": False,
         "export": False, "scope": scope} for m in ("leads", "quotes", "sales", "tasks")]}


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["my_day_alerts"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.roles.insert_many([_role("sales", "own")])
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user", "role_id": "sales"},
            {"id": "s2", "tenant_id": T, "username": "meena", "name": "Meena", "role": "user", "role_id": "sales"},
        ])
        await db.leads.insert_many([
            {"id": "L-overdue", "tenant_id": T, "name": "ZZ Overdue", "stage": "Contacted", "division": "MAP",
             "assigned_to": "Ravi", "phone": "9000000041", "next_action_date": ago(1), "date": ago(5),
             "created_at": ago(5) + "T10:00:00+00:00"},
            {"id": "L-today", "tenant_id": T, "name": "ZZ Today", "stage": "Contacted", "division": "MAP",
             "assigned_to": "Meena", "phone": "9000000042", "next_action_date": ago(0), "date": ago(5),
             "created_at": ago(5) + "T10:00:00+00:00"},
        ])
    asyncio.run(seed())
    return TestClient(server.app)


def test_overdue_and_due_today_follow_ups_show_on_the_persons_own_day(world):
    c = world
    ravi = c.get("/api/my-day", headers=RAVI).json()
    assert ravi["alerts"]["by_group"] == {"overdue": 1}
    assert ravi["alerts"]["count"] == 1 and ravi["stats"]["alerts"] == 1
    assert ravi["alerts"]["rows"][0]["title"] == "ZZ Overdue" and ravi["alerts"]["rows"][0]["group"] == "overdue"

    meena = c.get("/api/my-day", headers=MEENA).json()
    assert meena["alerts"]["by_group"] == {"today": 1}
    assert [r["title"] for r in meena["alerts"]["rows"]] == ["ZZ Today"]          # never Ravi's lead

    # The admin owns no lead by that name, so their own day shows none — same "my day, not everyone's" rule
    # as going_cold and quote_followups already apply in this endpoint.
    boss = c.get("/api/my-day", headers=ADMIN).json()
    assert boss["alerts"]["count"] == 0
