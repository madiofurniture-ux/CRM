"""Purchase order integrity: what has arrived (received_qty, counted per line position) can only be written by
Receive goods, an edit can't remove, move or cut a received line, and a PO that goods or money went through can't be
deleted (cancel it instead). Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import PurchaseOrderCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["po_integrity"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


create_po = _route("/api/purchase-orders", "POST")
update_po = _route("/api/purchase-orders/{item_id}", "PUT")
delete_po = _route("/api/purchase-orders/{item_id}", "DELETE")


def L(desc, qty, rate=100):
    return {"description": desc, "qty": qty, "rate": rate, "tax_pct": 18}


async def _po(received=None):
    await server.db.vendors.insert_one({"id": "v1", "tenant_id": "acme", "name": "ZZ Sharma", "code": "VEN-1"})
    po = await create_po(PurchaseOrderCreate(vendor_id="v1", status="Draft", line_items=[L("ZZ Ply", 10), L("ZZ Laminate", 5)]),
                         user=ADMIN)
    if received is not None:
        await server.db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"received_qty": received}})
    return po


async def _received(po_id):
    return (await server.db.purchase_orders.find_one({"id": po_id}))["received_qty"]


def test_an_edit_cant_write_what_has_arrived():
    async def go():
        po = await _po(received=[4, 0])
        await update_po(po["id"], {"remarks": "x", "received_qty": [10, 5]}, user=ADMIN)
        assert await _received(po["id"]) == [4, 0]
    run(go())


def test_new_lines_go_at_the_end_and_start_at_zero():
    async def go():
        po = await _po(received=[4, 0])
        await update_po(po["id"], {"line_items": [L("ZZ Ply", 10), L("ZZ Laminate", 5), L("ZZ Hinge", 20)]}, user=ADMIN)
        assert await _received(po["id"]) == [4, 0, 0]
        await update_po(po["id"], {"line_items": [L("ZZ Ply 18mm", 10), L("ZZ Laminate", 5), L("ZZ Hinge", 20)]},
                        user=ADMIN)                                       # wording fixed in place is fine
        assert await _received(po["id"]) == [4, 0, 0]
        await update_po(po["id"], {"line_items": [L("ZZ Ply 18mm", 10)]}, user=ADMIN)   # unreceived lines can go
        assert await _received(po["id"]) == [4]
    run(go())


@pytest.mark.parametrize("lines", [
    [L("ZZ Laminate", 5), L("ZZ Ply", 10)],      # moved
    [L("ZZ Laminate", 5)],                       # removed
    [L("ZZ Ply", 3), L("ZZ Laminate", 5)],       # cut below what arrived
])
def test_a_received_line_cant_be_moved_removed_or_cut(lines):
    async def go():
        po = await _po(received=[4, 0])
        with pytest.raises(HTTPException) as e:
            await update_po(po["id"], {"line_items": lines}, user=ADMIN)
        assert e.value.status_code == 409
        assert await _received(po["id"]) == [4, 0]
    run(go())


def test_a_po_with_goods_received_cant_be_deleted():
    async def go():
        po = await _po(received=[1, 0])
        with pytest.raises(HTTPException) as e:
            await delete_po(po["id"], user=ADMIN)
        assert e.value.status_code == 409
        assert await server.db.purchase_orders.count_documents({"id": po["id"]}) == 1
    run(go())


def test_a_po_with_money_paid_cant_be_deleted_until_the_payment_is_cancelled():
    async def go():
        po = await _po()
        await server.db.vendor_payments.insert_one({"id": "vp1", "tenant_id": "acme", "purchase_order_id": po["id"],
                                                    "amount": 500, "status": "Paid"})
        with pytest.raises(HTTPException) as e:
            await delete_po(po["id"], user=ADMIN)
        assert e.value.status_code == 409
        await server.db.vendor_payments.update_one({"id": "vp1"}, {"$set": {"status": "Cancelled"}})
        await server.db.cashbook_entries.insert_one({"id": "ce1", "tenant_id": "acme", "purchase_order_id": po["id"],
                                                     "type": "CASH_OUT", "amount": 200, "status": "Approved"})
        with pytest.raises(HTTPException):
            await delete_po(po["id"], user=ADMIN)
        await server.db.cashbook_entries.update_one({"id": "ce1"}, {"$set": {"status": "Rejected"}})
        await server.db.cashbook_entries.insert_one({"id": "ce2", "tenant_id": "acme", "purchase_order_id": po["id"],
                                                     "type": "CASH_OUT", "amount": 200, "status": "Cancelled"})
        await delete_po(po["id"], user=ADMIN)       # a cancelled payout's entry no longer holds the PO
        assert await server.db.purchase_orders.count_documents({"id": po["id"]}) == 0
    run(go())
