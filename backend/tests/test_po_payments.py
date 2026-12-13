"""Payments against each purchase order (docs/PO_PAYMENTS.md): the PO's paid / balance counts payments recorded
against it (advance, part, balance, by bank or UPI as well as from a wallet) and Cashbook payments naming it, each
once; the list gets paid / balance / received per PO, money only for people who see the Cashbook and landing prices.
Synthetic data, in-memory database."""
import asyncio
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
STORE = {"Authorization": "Bearer " + auth.create_token("s1", "store", "user")}   # stock rights, no Cashbook


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["po_payments"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "store", "name": "Store", "role": "user", "role_id": "r-store"}])
        grant = {"view": True, "create": True, "edit": True, "delete": False, "approve": False, "scope": "all"}
        await db.roles.insert_one({"id": "r-store", "tenant_id": T, "name": "Store", "active": True,
                                   "permissions": [{"module": "inventory", **grant}]})
        await db.vendors.insert_one({"id": "v1", "tenant_id": T, "name": "ZZ Plaster Works", "code": "V-01"})
        await db.cashbooks.insert_one({"id": "w1", "tenant_id": T, "name": "Petty cash", "status": "ACTIVE",
                                       "current_balance": 50000})
    asyncio.run(seed())
    return TestClient(server.app), db


def _po(c, status="Issued"):
    r = c.post("/api/purchase-orders", headers=ADMIN, json={
        "vendor_id": "v1", "status": status, "billing_pct": 100,
        "line_items": [{"description": "Silcol 26112305", "qty": 10, "unit": "kg", "rate": 1000, "tax_pct": 18}]})
    assert r.status_code == 200, r.text
    return r.json()


def test_bank_payment_against_a_po_shows_in_its_paid_and_balance(api):
    c, _db = api
    po = _po(c)                                                     # 10,000 + 18% = 11,800
    r = c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN,
               json={"amount": 5000, "mode": "Bank", "kind": "advance", "reference_no": "UTR1"})
    assert r.status_code == 200, r.text
    s = c.get(f"/api/purchase-orders/{po['id']}/payments", headers=ADMIN).json()
    assert s["value"] == 11800 and s["paid"] == 5000 and s["balance"] == 6800
    assert s["payment_state"] == "Part paid" and s["can_pay"] is True
    assert [v["kind"] for v in s["vendor_payments"]] == ["advance"]


def test_a_wallet_payment_counts_once(api):
    c, db = api
    po = _po(c)
    r = c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN,
               json={"amount": 2000, "mode": "Cash", "wallet_id": "w1"})
    assert r.status_code == 200, r.text
    # A Cashbook payment typed by hand naming the PO also counts.
    asyncio.run(db.cashbook_entries.insert_one({"id": "e9", "tenant_id": T, "cashbook_id": "w1", "type": "CASH_OUT",
                                                "status": "Approved", "amount": 800, "purchase_order_id": po["id"]}))
    s = c.get(f"/api/purchase-orders/{po['id']}/payments", headers=ADMIN).json()
    assert s["paid"] == 2800 and s["balance"] == 9000
    assert len(s["payments"]) == 1                                  # the wallet side of the vendor payment isn't listed twice


def test_paying_the_rest_marks_it_paid_and_more_is_refused(api):
    c, _db = api
    po = _po(c)
    assert c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN, json={"amount": 11800}).status_code == 200
    s = c.get(f"/api/purchase-orders/{po['id']}/payments", headers=ADMIN).json()
    assert s["payment_state"] == "Paid" and s["balance"] == 0
    assert c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN, json={"amount": 1}).status_code == 400


def test_the_list_summary_gives_money_only_to_people_who_may_see_it(api):
    c, _db = api
    po = _po(c)
    draft = _po(c, status="Draft")
    c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN, json={"amount": 1800})
    m = c.get("/api/purchase-orders/money", headers=ADMIN).json()
    assert m["money"] is True
    assert m["rows"][po["id"]] == {"received_pct": 0.0, "value": 11800, "paid": 1800, "balance": 10000,
                                   "payment_state": "Part paid"}
    assert m["rows"][draft["id"]]["value"] == 0 and m["rows"][draft["id"]]["payment_state"] == ""
    s = c.get("/api/purchase-orders/money", headers=STORE).json()
    assert s["money"] is False and s["rows"][po["id"]] == {"received_pct": 0.0}


def test_received_share_follows_receive_goods(api):
    c, db = api
    po = _po(c)
    asyncio.run(db.inventory.insert_one({"id": "i1", "tenant_id": T, "sku": "MP-0001", "name": "Silcol", "qty": 0,
                                         "unit": "kg"}))
    r = c.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN,
               json={"lines": [{"index": 0, "qty": 4, "item_id": "i1"}]})
    assert r.status_code == 200, r.text
    assert c.get("/api/purchase-orders/money", headers=ADMIN).json()["rows"][po["id"]]["received_pct"] == 40.0
