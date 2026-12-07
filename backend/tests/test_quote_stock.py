"""While a quotation is made, each stock line shows how much comes from stock and how much is to order
(POST /quotes/stock-check, lc.stock_split). Available = on hand − reserved by confirmed orders; open quotations hold
nothing. Synthetic data."""
import asyncio
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}


def test_split_shares_stock_across_lines():
    pos = {"CH-1": {"on_hand": 3, "reserved": 1, "available": 2}, "TB-1": {"on_hand": 0, "reserved": 0, "available": 0},
           "SF-1": {"on_hand": 1, "reserved": 3, "available": -2}}
    out = lc.stock_split([{"sku": "CH-1", "qty": 1}, {"sku": "CH-1", "qty": 2}, {"sku": "TB-1", "qty": 1},
                          {"sku": "MV-0001", "qty": 1}, {"sku": "", "qty": 4}, {"sku": "SF-1", "qty": 1}], pos)
    assert [(x["from_stock"], x["to_order"]) if x else None for x in out] == [
        (1, 0), (1, 1), (0, 1), None, None, (0, 1)]              # over-reserved stock never counts as available


def test_stock_check_route(monkeypatch):
    db = AsyncMongoMockClient()["quote_stock"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([{"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
                                    {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "CH-1", "name": "Teak Chair", "qty": 4},
            {"id": "i2", "tenant_id": T, "sku": "TB-1", "name": "Dining Table", "qty": 1},
            {"id": "ix", "tenant_id": "othercorp", "sku": "CH-1", "name": "Their Chair", "qty": 50}])
        # A confirmed order holds 2 chairs; an open quotation holds nothing.
        await db.stock_movements.insert_one({"id": "m1", "tenant_id": T, "type": "Reservation", "product_id": "CH-1", "qty": 2})
    asyncio.run(seed())
    c = TestClient(server.app)
    r = c.post("/api/quotes/stock-check", headers=ADMIN, json={"lines": [
        {"sku": "CH-1", "qty": 1}, {"sku": "CH-1", "qty": 3}, {"sku": "TB-1", "qty": 1}, {"sku": "", "qty": 2}]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert [(x["available"], x["from_stock"], x["to_order"]) if x else None for x in body["lines"]] == [
        (2, 1, 0), (2, 1, 2), (1, 1, 0), None]
    assert body["to_order"] == 1
    # Another company sees its own stock, never ours.
    other = c.post("/api/quotes/stock-check", headers=OTHER, json={"lines": [{"sku": "CH-1", "qty": 3}, {"sku": "TB-1", "qty": 1}]}).json()
    assert other["lines"][0]["available"] == 50 and other["lines"][1] is None
    assert c.post("/api/quotes/stock-check", json={"lines": []}).status_code in (401, 403)


def test_stock_check_skips_specification_lines(monkeypatch):
    """MAP finishes and D&W openings are specifications: never "Not in stock · N to order" on a quotation, even when
    their code is a stock item (docs/HYBRID_FULFILMENT.md). A line typed as stocked is still checked."""
    db = AsyncMongoMockClient()["quote_stock_spec"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"})
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "MAP-004", "name": "Texture plaster", "qty": 0},
            {"id": "i2", "tenant_id": T, "sku": "CH-1", "name": "Teak Chair", "qty": 1}])
    asyncio.run(seed())
    c = TestClient(server.app)
    lines = [{"sku": "MAP-004", "qty": 135}, {"sku": "CH-1", "qty": 3}]
    for division in ("MAP", "D&W", "Doors & Windows"):
        body = c.post("/api/quotes/stock-check", headers=ADMIN, json={"lines": lines, "division": division}).json()
        assert body["lines"] == [None, None] and body["to_order"] == 0, division
    body = c.post("/api/quotes/stock-check", headers=ADMIN,
                  json={"division": "MAP", "lines": [{"sku": "MAP-004", "qty": 135, "behavior": "stocked_furniture"},
                                                     {"sku": "CH-1", "qty": 3, "behavior": "nonsense"}]}).json()
    assert body["lines"][0]["to_order"] == 135 and body["lines"][1] is None
    # Furniture (or no division sent, as older screens do) is checked as before; a line bought for the order is not.
    body = c.post("/api/quotes/stock-check", headers=ADMIN,
                  json={"division": "Furniture", "lines": [{"sku": "CH-1", "qty": 3},
                                                           {"sku": "CH-1", "qty": 3, "behavior": "custom_requisition"}]}).json()
    assert body["lines"][0]["to_order"] == 2 and body["lines"][1] is None
    assert c.post("/api/quotes/stock-check", headers=ADMIN, json={"lines": lines}).json()["to_order"] == 2
