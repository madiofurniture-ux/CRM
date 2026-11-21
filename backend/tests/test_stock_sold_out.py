"""Marking stock items sold out, the "not updated" list and the item record page (docs/STOCK_SOLD_OUT.md).
Synthetic data."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import stock_sold_out as sso  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
STORE = {"Authorization": "Bearer " + auth.create_token("s1", "store", "user")}
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def test_not_updated_rule():
    today = date(2026, 11, 21)
    items = [
        {"id": "1", "sku": "A", "name": "Old", "qty": 2, "created_at": "2026-01-01T00:00:00Z"},
        {"id": "2", "sku": "B", "name": "Edited lately", "qty": 2, "created_at": "2026-01-01", "updated_at": "2026-11-10"},
        {"id": "3", "sku": "C", "name": "Moved lately", "qty": 1, "created_at": "2026-01-01"},
        {"id": "4", "sku": "D", "name": "Already sold", "qty": 1, "status": "Sold", "created_at": "2026-01-01"},
        {"id": "5", "sku": "E", "name": "None left", "qty": 0, "created_at": "2026-01-01"},
        {"id": "6", "sku": "F", "name": "No dates", "qty": 3},
        {"id": "7", "sku": "G", "name": "Tally only", "qty": 1, "created_at": "2026-01-01", "tally_synced_at": "2026-11-20"},
    ]
    rows = sso.not_updated(items, {"C": "2026-11-01"}, today, 90)
    assert [r["sku"] for r in rows] == ["F", "A", "G"]           # never-dated first, then oldest
    assert rows[1]["days"] == (today - date(2026, 1, 1)).days and rows[0]["days"] is None


def test_plan_skips_held_and_already_sold():
    items = [{"id": "1", "sku": "A", "qty": 3}, {"id": "2", "sku": "B", "qty": 2},
             {"id": "3", "sku": "C", "qty": 0, "status": "Sold"}]
    p = sso.plan(items, {"B": 1})
    assert [r["sku"] for r in p["mark"]] == ["A"] and p["units"] == 3
    assert {r["sku"]: r["why"] for r in p["skip"]}["C"] == "Already sold out"
    assert "held by an open sales order" in {r["sku"]: r["why"] for r in p["skip"]}["B"]


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["soldout"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "store", "name": "Store", "role": "user", "role_id": "r-store"}])
        await db.roles.insert_one({"id": "r-store", "tenant_id": T, "name": "Store", "permissions": [
            {"module": "inventory", **{a: a == "view" for a in ACTIONS}, "scope": "all"}]})
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "ZZ-1", "name": "ZZ Chair", "qty": 3, "status": "Display",
             "places": [{"location": "Ground Floor", "qty": 1}], "created_at": "2025-01-01T00:00:00Z"},
            {"id": "i2", "tenant_id": T, "sku": "ZZ-2", "name": "ZZ Table", "qty": 2, "status": "In Stock",
             "created_at": "2025-01-01T00:00:00Z"},
            {"id": "i3", "tenant_id": T, "sku": "ZZ-3", "name": "ZZ New", "qty": 1, "status": "In Stock",
             "created_at": "2099-01-01T00:00:00Z"},
            {"id": "x1", "tenant_id": "othercorp", "sku": "OC-1", "name": "OC Sofa", "qty": 5,
             "created_at": "2025-01-01T00:00:00Z"}])
        await db.sales.insert_one({"id": "s1", "tenant_id": T, "so_no": "SO-1", "customer_name": "Ravi"})
        await db.stock_movements.insert_one({"id": "m1", "tenant_id": T, "type": "Reservation", "product_id": "ZZ-2",
                                             "qty": 1, "sale_id": "s1", "date": "2025-01-02"})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_not_updated_list_is_this_companys(api):
    client, _ = api
    r = client.get("/api/inventory/not-updated?days=90", headers=ADMIN)
    assert r.status_code == 200
    assert {x["sku"] for x in r.json()["rows"]} == {"ZZ-1", "ZZ-2"}
    other = client.get("/api/inventory/not-updated?days=90", headers=OTHER).json()["rows"]
    assert [x["sku"] for x in other] == ["OC-1"]


def test_mark_sold_out_posts_to_ledger_skips_held_and_undoes(api):
    client, db = api
    pre = client.post("/api/inventory/sold-out/preview", json={"ids": ["i1", "i2", "x1"]}, headers=ADMIN).json()
    assert [r["sku"] for r in pre["mark"]] == ["ZZ-1"] and [r["sku"] for r in pre["skip"]] == ["ZZ-2"]  # x1: other company

    r = client.post("/api/inventory/sold-out", json={"ids": ["i1", "i2"], "reason": "Sold from display"}, headers=ADMIN)
    assert r.status_code == 200
    body = r.json()
    assert [x["sku"] for x in body["marked"]] == ["ZZ-1"] and body["run_id"]

    async def state():
        item = await db.inventory.find_one({"id": "i1"}, {"_id": 0})
        moves = await db.stock_movements.find({"product_id": "ZZ-1"}, {"_id": 0}).to_list(10)
        held = await db.inventory.find_one({"id": "i2"}, {"_id": 0})
        return item, moves, held
    item, moves, held = asyncio.run(state())
    assert (item["qty"], item["status"], item["places"]) == (0, "Sold", [])
    assert item["sold_out_reason"] == "Sold from display"
    assert [(m["type"], m["qty"]) for m in moves] == [("Adjustment", -3)]
    assert held["qty"] == 2 and held["status"] == "In Stock"              # held by an order: untouched

    # Already sold out: nothing new posted.
    again = client.post("/api/inventory/sold-out", json={"ids": ["i1"]}, headers=ADMIN).json()
    assert again["marked"] == [] and again["run_id"] == ""

    # Another company can't undo it; undo puts it back as it was, once.
    assert client.post(f"/api/inventory/sold-out/{body['run_id']}/undo", headers=OTHER).status_code == 404
    u = client.post(f"/api/inventory/sold-out/{body['run_id']}/undo", headers=ADMIN)
    assert u.status_code == 200 and [x["sku"] for x in u.json()["restored"]] == ["ZZ-1"]
    item, moves, _ = asyncio.run(state())
    assert (item["qty"], item["status"], item["places"]) == (3, "Display", [{"location": "Ground Floor", "qty": 1}])
    assert "sold_out_at" not in item
    assert sum(m["qty"] for m in moves) == 0
    assert client.post(f"/api/inventory/sold-out/{body['run_id']}/undo", headers=ADMIN).status_code == 409


def test_undo_leaves_an_item_changed_since(api):
    client, db = api
    run = client.post("/api/inventory/sold-out", json={"ids": ["i3"]}, headers=ADMIN).json()["run_id"]
    asyncio.run(db.inventory.update_one({"id": "i3"}, {"$set": {"qty": 4, "status": "In Stock"}}))
    u = client.post(f"/api/inventory/sold-out/{run}/undo", headers=ADMIN).json()
    assert u["restored"] == [] and u["kept"][0]["why"].startswith("Changed")


def test_stock_coming_back_puts_a_sold_item_on_sale(api):
    client, db = api
    client.post("/api/inventory/sold-out", json={"ids": ["i3"]}, headers=ADMIN)
    user = {"id": "a1", "tenant_id": T, "role": "admin", "name": "Boss"}
    asyncio.run(server._bump_item_qty("ZZ-3", 2, user))
    item = asyncio.run(db.inventory.find_one({"id": "i3"}, {"_id": 0}))
    assert item["qty"] == 2 and item["status"] == "In Stock"


def test_item_context(api):
    client, _ = api
    r = client.get("/api/inventory/i2/context", headers=ADMIN)
    assert r.status_code == 200
    d = r.json()
    assert d["position"] == {"on_hand": 2.0, "reserved": 1.0, "available": 1.0}
    assert d["orders"][0]["so_no"] == "SO-1" and d["orders"][0]["customer_name"] == "Ravi"
    assert d["last_touched"] == "2025-01-02"
    assert client.get("/api/inventory/i2/context", headers=OTHER).status_code == 404


def test_item_context_hides_the_customer_from_stock_only_roles(api):
    client, db = api
    # An older hold beyond the page of history shown still counts.
    asyncio.run(db.stock_movements.insert_many([{"id": f"n{k}", "tenant_id": T, "type": "Adjustment", "product_id": "ZZ-2",
                                                 "qty": 0, "date": "2025-06-01"} for k in range(250)]))
    d = client.get("/api/inventory/i2/context", headers=STORE).json()
    assert d["position"]["reserved"] == 1.0 and d["movement_count"] == 251 and len(d["movements"]) == 200
    assert d["orders"] == [{"qty": 1.0, "so_no": "", "customer_name": ""}]
    assert "Ravi" not in str(d)


def test_plan_part_sale():
    items = [{"id": "1", "sku": "A", "qty": 5}, {"id": "2", "sku": "B", "qty": 3}, {"id": "3", "sku": "C", "qty": 2}]
    p = sso.plan(items, {"B": 1}, {"1": 2, "2": 2, "3": 0})
    rows = {r["sku"]: r for r in p["mark"]}
    assert (rows["A"]["sell"], rows["A"]["left"], rows["A"]["partial"]) == (2, 3, True)
    assert (rows["B"]["sell"], rows["B"]["left"]) == (2, 1)              # held 1, 2 free: those can go
    assert {r["sku"]: r["why"] for r in p["skip"]}["C"] == "Nothing to take off"
    assert p["units"] == 4
    over = sso.plan(items[1:2], {"B": 1}, {"2": 3})                         # more than is free
    assert over["mark"] == [] and "mark up to 2 sold" in over["skip"][0]["why"]
    whole = sso.plan(items[:1], {}, {"1": 9})                               # more than on hand = all of it
    assert (whole["mark"][0]["sell"], whole["mark"][0]["left"]) == (5, 0)


def test_part_sale_keeps_the_rest_on_sale_and_undoes(api):
    client, db = api
    asyncio.run(db.inventory.update_one({"id": "i1"}, {"$set": {"qty": 5, "places": [{"location": "Ground Floor", "qty": 4}]}}))
    r = client.post("/api/inventory/sold-out", json={"ids": ["i1", "i2"], "quantities": {"i1": 2, "i2": 1}}, headers=ADMIN)
    assert r.status_code == 200
    body = r.json()
    assert {x["sku"]: x["sell"] for x in body["marked"]} == {"ZZ-1": 2, "ZZ-2": 1}   # ZZ-2: 1 held, 1 free

    async def state(i, sku):
        item = await db.inventory.find_one({"id": i}, {"_id": 0})
        moves = await db.stock_movements.find({"product_id": sku, "type": "Adjustment"}, {"_id": 0}).to_list(10)
        return item, moves
    item, moves = asyncio.run(state("i1", "ZZ-1"))
    assert (item["qty"], item["status"], item["places"]) == (3, "Display", [{"location": "Ground Floor", "qty": 3}])
    assert "sold_out_at" not in item and [m["qty"] for m in moves] == [-2]
    assert "Marked 2 of 5 sold" in moves[0]["reason"]
    held, _ = asyncio.run(state("i2", "ZZ-2"))
    assert (held["qty"], held["status"]) == (1, "In Stock")

    u = client.post(f"/api/inventory/sold-out/{body['run_id']}/undo", headers=ADMIN).json()
    assert sorted(x["sku"] for x in u["restored"]) == ["ZZ-1", "ZZ-2"]
    item, moves = asyncio.run(state("i1", "ZZ-1"))
    assert (item["qty"], item["status"], item["places"]) == (5, "Display", [{"location": "Ground Floor", "qty": 4}])
    assert sum(m["qty"] for m in moves) == 0


def test_part_sale_undo_leaves_an_item_changed_since(api):
    client, db = api
    run = client.post("/api/inventory/sold-out", json={"ids": ["i1"], "quantities": {"i1": 1}}, headers=ADMIN).json()["run_id"]
    asyncio.run(db.inventory.update_one({"id": "i1"}, {"$set": {"qty": 7}}))
    u = client.post(f"/api/inventory/sold-out/{run}/undo", headers=ADMIN).json()
    assert u["restored"] == [] and u["kept"][0]["why"].startswith("Changed")
