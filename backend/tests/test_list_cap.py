"""The list-cap guard (list_cap.py, docs/PERFORMANCE.md "Lists that stop short"): a make_crud list that reaches its
limit says so in its headers instead of quietly stopping; a list under the limit is unchanged."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import list_cap  # noqa: E402
import server  # noqa: E402

TENANT = server.DEFAULT_TENANT
LIMIT = 5


def _h(uid="u-admin", role="admin"):
    return {"Authorization": "Bearer " + auth.create_token(uid, uid, role)}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["list_cap"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(server, "LIST_LIMIT", LIMIT)

    async def seed():
        await db.users.insert_one({"id": "u-admin", "tenant_id": TENANT, "username": "admin", "name": "Admin",
                                   "role": "admin", "pin_hash": "x", "created_at": "2026-12-01T00:00:00+00:00"})
    asyncio.run(seed())
    return TestClient(server.app), db


def _leads(db, n):
    asyncio.run(db.leads.insert_many([
        {"id": f"l-{i:03d}", "tenant_id": TENANT, "name": f"Lead {i}", "division": "Furniture",
         "date": f"2026-11-{1 + i % 28:02d}", "created_at": f"2026-11-{1 + i % 28:02d}T10:00:00+00:00"}
        for i in range(n)]))


def test_cut_keeps_the_limit_and_says_whether_rows_were_left_out():
    assert list_cap.cut([1, 2, 3], 3) == ([1, 2, 3], False)
    assert list_cap.cut([1, 2, 3, 4], 3) == ([1, 2, 3], True)
    assert list_cap.cut([], 3) == ([], False)


def test_a_list_over_the_limit_is_cut_and_marked(world):
    client, db = world
    _leads(db, LIMIT + 3)
    r = client.get("/api/leads", headers=_h())
    assert r.status_code == 200, r.text
    assert len(r.json()) == LIMIT                       # the body is still a plain list, cut at the limit
    assert r.headers.get("X-List-Truncated") == "true"
    assert r.headers.get("X-List-Limit") == str(LIMIT)
    # Newest first, as before: the rows kept are the newest ones.
    dates = [row["date"] for row in r.json()]
    assert dates == sorted(dates, reverse=True)


def test_a_list_exactly_at_the_limit_is_not_marked(world):
    client, db = world
    _leads(db, LIMIT)
    r = client.get("/api/leads", headers=_h())
    assert r.status_code == 200, r.text
    assert len(r.json()) == LIMIT
    assert "X-List-Truncated" not in r.headers
    assert "X-List-Limit" not in r.headers


def test_the_lean_stock_list_is_marked_too(world):
    client, db = world
    asyncio.run(db.inventory.insert_many([
        {"id": f"i-{i}", "tenant_id": TENANT, "name": f"Item {i}", "sku": f"S{i}", "division": "Furniture",
         "qty": 1, "created_at": f"2026-11-{1 + i:02d}T10:00:00+00:00"} for i in range(LIMIT + 1)]))
    r = client.get("/api/inventory", headers=_h())
    assert r.status_code == 200, r.text
    assert len(r.json()) == LIMIT
    assert r.headers.get("X-List-Truncated") == "true"


def test_the_route_still_works_as_a_plain_function_call(world, monkeypatch):
    """Many tests call make_crud routes directly with keyword arguments and no Response: the guard must not break them."""
    client, db = world
    _leads(db, LIMIT + 1)
    route = next(r for r in server.app.routes if getattr(r, "path", "") == "/api/leads" and "GET" in r.methods)
    user = asyncio.run(db.users.find_one({"id": "u-admin"}, {"_id": 0}))
    rows = asyncio.run(route.endpoint(user=user))
    assert len(rows) == LIMIT


def test_cross_origin_callers_can_read_the_headers(world):
    client, db = world
    _leads(db, LIMIT + 1)
    r = client.get("/api/leads", headers={**_h(), "Origin": "https://crm.madio.in"})
    exposed = r.headers.get("access-control-expose-headers", "")
    assert "X-List-Truncated" in exposed and "X-List-Limit" in exposed


def test_leads_filter_indexes_are_planned():
    plan = server.index_plan()
    assert ("leads", [("tenant_id", 1), ("assigned_to", 1), ("date", -1)]) in plan
    assert ("leads", [("tenant_id", 1), ("division", 1), ("date", -1)]) in plan
    assert ("leads", [("tenant_id", 1), ("stage", 1)]) in plan
