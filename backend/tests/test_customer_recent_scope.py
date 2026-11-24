"""A returning customer's last architect / location on /customers/search (`recent`) comes only from records the person
could open: own-scope leads and Role divisions apply, and each customer's newest record wins however long the history.
HTTP-level, synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
T = server.DEFAULT_TENANT
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["customer_recent"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_one({"id": "rep", "tenant_id": T, "username": "priya", "name": "Priya", "role": "user",
                                   "pin_hash": "x", "pages": [], "created_at": NOW, "role_id": "r-own"})
        await db.roles.insert_one({"id": "r-own", "tenant_id": T, "name": "Sales", "permissions": [
            grant("leads", "view", "create", "edit", scope="own"), grant("customers", "view")]})
        await db.customers.insert_one({"id": "c1", "tenant_id": T, "name": "ZZ Latha", "phone": "9000000035"})
        # Ravi's lead (another rep) is the newest but Priya can't open it: hers wins.
        await db.leads.insert_many([
            {"id": "L1", "tenant_id": T, "customer_id": "c1", "name": "ZZ Latha", "date": "2026-11-20",
             "assigned_to": "Ravi", "location": "Secret", "architect_id": "arZ", "architect_name": "Ar. Hidden"},
            {"id": "L2", "tenant_id": T, "customer_id": "c1", "name": "ZZ Latha", "date": "2026-10-01",
             "assigned_to": "Priya", "location": "Kondapur", "architect_id": "ar1", "architect_name": "Ar. Kiran"},
        ])
        # A long older history of hers must not hide the newest of hers.
        await db.leads.insert_many([{"id": f"O{i}", "tenant_id": T, "customer_id": "c1", "name": "ZZ Latha",
                                     "date": "2025-01-01", "assigned_to": "Priya", "location": "Old"} for i in range(600)])
    asyncio.run(seed())
    return TestClient(server.app)


def test_recent_comes_only_from_records_the_person_can_open(world):
    headers = {"Authorization": "Bearer " + auth.create_token("rep", "priya", "user")}
    rows = world.get("/api/customers/search?q=ZZ%20Latha", headers=headers).json()
    recent = next(r for r in rows if r["id"] == "c1")["recent"]
    assert recent["location"] == "Kondapur" and recent["architect_id"] == "ar1"
