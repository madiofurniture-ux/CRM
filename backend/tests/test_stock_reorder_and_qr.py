"""Price tags carry a QR code that opens Store Walk with the product added, and stock items can carry a reorder level
that puts them on the low-stock list (docs/PRICE_TAGS.md, docs/STOCK_REORDER.md). Synthetic data."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import price_tags as pt  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}


def test_qr_holds_the_scan_address_only_for_a_real_app_address():
    item = {"sku": "MF 01/2"}
    assert pt.qr_text(item, "https://crm.madio.in/") == "https://crm.madio.in/scan/MF%2001%2F2"
    assert pt.qr_text(item, "http://localhost:3000") == "http://localhost:3000/scan/MF%2001%2F2"
    for bad in ("", "javascript:alert(1)", "https://x.in/path", "ftp://x.in", "https://evil.in\"<"):
        assert pt.qr_text(item, bad) == "MF 01/2"
    assert pt.qr_text({"model_no": "M-1"}, "https://crm.madio.in") == ""          # no stock code: no QR



def test_tag_sheet_still_prints_prices_with_the_qr_beside_them():
    items = [{"sku": f"ZZ-{i}", "name": f"ZZ Chair {i}", "mrp": 9999999} for i in range(3)] + [{"name": "ZZ No code", "mrp": 5}]
    text = PdfReader(io.BytesIO(pt.render(items, "https://crm.madio.in"))).pages[0].extract_text()
    assert text.count("PRICE:") == 4 and "99,99,999/-" in text


def test_low_stock_rule():
    items = [
        {"id": "1", "sku": "A", "name": "Watched, short", "qty": 5, "reorder_level": 3, "reorder_qty": 10},
        {"id": "2", "sku": "B", "name": "Watched, fine", "qty": 9, "reorder_level": 3},
        {"id": "3", "sku": "C", "name": "Not watched", "qty": 0},
        {"id": "4", "sku": "D", "name": "Sold out item", "qty": 0, "reorder_level": 2, "status": "Sold"},
        {"id": "5", "sku": "E", "name": "Exactly at level", "qty": 2, "reorder_level": 2},
        {"id": "6", "sku": "F", "name": "Level zero, none left", "qty": 0, "reorder_level": 0},
    ]
    positions = {"A": lc.stock_position(5, 3), "B": lc.stock_position(9, 0)}   # A: 5 on hand, 3 held by orders
    rows = lc.low_stock(items, positions)
    assert [r["sku"] for r in rows] == ["A", "E", "F"]
    a = rows[0]
    assert (a["available"], a["reserved"], a["to_order"], a["out"]) == (2, 3, 10, False)
    assert rows[1]["to_order"] == 1 and rows[2]["out"] is True                       # no reorder qty: at least one


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["reorder"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "ZZ-1", "name": "ZZ Chair", "qty": 4, "reorder_level": 5, "reorder_qty": 12},
            {"id": "i2", "tenant_id": T, "sku": "ZZ-2", "name": "ZZ Old item", "qty": 0},
            {"id": "x1", "tenant_id": "othercorp", "sku": "OC-1", "name": "OC Sofa", "qty": 0, "reorder_level": 3}])
        await db.stock_movements.insert_one({"id": "m1", "tenant_id": T, "type": "Reservation", "product_id": "ZZ-1",
                                             "qty": 1})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_low_stock_list_is_this_companys_and_counts_reservations(api):
    client, _ = api
    r = client.get("/api/inventory/low-stock", headers=ADMIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == 1 and body["rows"][0]["sku"] == "ZZ-1"
    assert (body["rows"][0]["available"], body["rows"][0]["to_order"]) == (3, 12)
    other = client.get("/api/inventory/low-stock", headers=OTHER).json()
    assert [x["sku"] for x in other["rows"]] == ["OC-1"]


def test_reorder_level_is_saved_on_the_item_and_an_old_item_keeps_working(api):
    client, db = api
    item = {"sku": "ZZ-2", "name": "ZZ Old item", "qty": 0, "vendor_code": "V-1", "reorder_level": 2, "reorder_qty": 6}
    r = client.put("/api/inventory/i2", headers=ADMIN, json=item)
    assert r.status_code == 200, r.text
    saved = asyncio.run(db.inventory.find_one({"id": "i2"}))
    assert (saved["reorder_level"], saved["reorder_qty"]) == (2, 6)
    assert {x["sku"] for x in client.get("/api/inventory/low-stock", headers=ADMIN).json()["rows"]} == {"ZZ-1", "ZZ-2"}
    assert client.put("/api/inventory/i2", headers=ADMIN, json={**item, "reorder_level": -1}).status_code == 422
