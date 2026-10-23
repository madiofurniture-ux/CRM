"""The stock ledger stays the record of every stock change (step 1 of inventory audits, docs/STOCK_FLOW.md):
- editing an item's quantity on the item itself writes an Adjustment movement for the difference, through the
  ledger's own pathway (_post_stock_move), without changing the stock a second time;
- a stock movement sent twice (a double tap, a retry after a dropped connection, two tabs) is recorded once.
Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import server  # noqa: E402
from models import InventoryCreate, StockMovementCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "beta", "name": "Beta Admin", "role": "admin"}
VIEWER = {"id": "u5", "tenant_id": "acme", "name": "Viewer", "role": "user", "role_id": "viewer"}


@pytest.fixture(autouse=True)
def db(monkeypatch):
    d = AsyncMongoMockClient()["stock_ledger"]
    monkeypatch.setattr(server, "db", d)
    asyncio.run(d.roles.insert_one({"id": "viewer", "tenant_id": "acme", "name": "viewer", "permissions": [
        {"module": "inventory", "view": True, "create": False, "edit": False, "delete": False, "approve": False,
         "export": False, "scope": "all"}]}))
    return d


def _route(path, method):
    for r in list(server.api.routes) + list(server.app.routes):
        if getattr(r, "path", None) == path and method in getattr(r, "methods", set()):
            return r.endpoint
    raise AssertionError(f"{method} {path} not registered")


def run(coro):
    return asyncio.run(coro)


async def _create(user=ADMIN, **kw):
    item = dict(sku="ZZ-CHAIR", name="ZZ Oak Chair", vendor_code="V-1", qty=10, cost=4000, mrp=5000, location="Ground")
    item.update(kw)
    return await _route("/api/inventory", "POST")(InventoryCreate(**item), user=user)


async def _moves(db, **q):
    return await db.stock_movements.find(q, {"_id": 0}).to_list(100)


async def _qty(db, item_id):
    return (await db.inventory.find_one({"id": item_id}))["qty"]


def test_editing_the_quantity_on_the_item_writes_one_adjustment_and_moves_stock_once(db):
    async def body():
        item = await _create()
        put = _route("/api/inventory/{item_id}", "PUT")
        await put(item["id"], {"qty": 4}, user=ADMIN)
        assert await _qty(db, item["id"]) == 4                              # stock changed once, not twice
        moves = await _moves(db, product_id="ZZ-CHAIR")
        assert len(moves) == 1
        m = moves[0]
        assert (m["type"], m["qty"], m["tenant_id"], m["by_user"]) == ("Adjustment", -6, "acme", "Admin")
        assert "10" in m["reason"] and "4" in m["reason"] and m["movement_no"] and m["inventory_id"] == item["id"]
        acts = await server.list_activities(entity="stock_movement", entity_id=m["id"], user=ADMIN)
        assert [a["action"] for a in acts] == ["create"]

        await put(item["id"], {"qty": 13}, user=ADMIN)                      # back up: a positive adjustment
        moves = await _moves(db, product_id="ZZ-CHAIR")
        assert sorted(x["qty"] for x in moves) == [-6, 9]
        # The ledger now accounts for every change since the item was made at 10.
        assert 10 + sum(lc.signed_qty(x) for x in moves) == await _qty(db, item["id"]) == 13
    run(body())


def test_saves_that_leave_the_quantity_alone_write_nothing(db):
    async def body():
        item = await _create()
        put = _route("/api/inventory/{item_id}", "PUT")
        await put(item["id"], {"location": "First"}, user=ADMIN)
        await put(item["id"], {"qty": 10}, user=ADMIN)                      # resent unchanged (whole-form saves)
        await put(item["id"], {"qty": "10", "mrp": 5200}, user=ADMIN)
        assert await _moves(db) == []
    run(body())


def test_a_renamed_item_records_the_change_under_its_new_code(db):
    async def body():
        item = await _create()
        await _route("/api/inventory/{item_id}", "PUT")(item["id"], {"sku": "ZZ-CHAIR-2", "qty": 12}, user=ADMIN)
        assert [(m["product_id"], m["qty"]) for m in await _moves(db)] == [("ZZ-CHAIR-2", 2)]
    run(body())


def test_no_change_without_the_right_or_in_another_company(db):
    async def body():
        item = await _create()
        put = _route("/api/inventory/{item_id}", "PUT")
        with pytest.raises(HTTPException) as e:
            await put(item["id"], {"qty": 1}, user=OTHER)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            await put(item["id"], {"qty": 1}, user=VIEWER)
        assert e.value.status_code == 403
        assert await _qty(db, item["id"]) == 10 and await _moves(db) == []
    run(body())


def test_the_same_movement_sent_twice_is_recorded_once(db):
    async def body():
        item = await _create()
        post = _route("/api/stock-movements", "POST")
        mv = dict(type="Adjustment", product_id="ZZ-CHAIR", qty=-2, reason="ZZ damaged in the showroom",
                  request_id="req-1")
        first = await post(StockMovementCreate(**mv), user=ADMIN)
        again = await post(StockMovementCreate(**mv), user=ADMIN)            # a retry
        assert again["id"] == first["id"]
        # Two arriving at the same moment (two tabs, a double tap that beat the button lock).
        both = await asyncio.gather(post(StockMovementCreate(**{**mv, "request_id": "req-2"}), user=ADMIN),
                                    post(StockMovementCreate(**{**mv, "request_id": "req-2"}), user=ADMIN))
        assert both[0]["id"] == both[1]["id"]
        assert len(await _moves(db)) == 2 and await _qty(db, item["id"]) == 6
        # Without an id every save counts, as before; another company's id never matches ours.
        await post(StockMovementCreate(type="Receipt", product_id="ZZ-CHAIR", qty=1), user=ADMIN)
        await post(StockMovementCreate(type="Receipt", product_id="ZZ-CHAIR", qty=1), user=ADMIN)
        await _create(user=OTHER)
        theirs = await post(StockMovementCreate(**mv), user=OTHER)
        assert theirs["id"] != first["id"] and theirs["tenant_id"] == "beta"
        assert await _qty(db, item["id"]) == 8
    run(body())
