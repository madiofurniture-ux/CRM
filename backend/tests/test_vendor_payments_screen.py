"""Vendor payments screen (docs/PAYABLES.md): the PO's vendor payments leave out the supplier's name for people
without "See supplier names", and cash going out stays with the admin and promoters (owner, Dec 16 2026): no cash
mode, no cap message that gives away the cash part, and no cancelling a cash payment they can't see."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import tenancy  # noqa: E402

STRICT_ROLES = True
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
CLERK = {"id": "u2", "tenant_id": "madio", "name": "Clerk", "role": "user", "role_id": "role-accounts", "username": "clerk"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["vpscreen"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


get_route = _route("/api/purchase-orders/{po_id}/vendor-payments", "GET")
post_route = _route("/api/purchase-orders/{po_id}/vendor-payments", "POST")
cancel_route = _route("/api/vendor-payments/{payment_id}/cancel", "POST")


async def _seed():
    await server.db.roles.insert_one({"id": "role-accounts", "tenant_id": "madio", "name": "accounts",
                                      "permissions": [grant("cashbook", "view", "create", "approve")]})
    po = {"id": "PO1", "po_no": "PO-001", "status": "Received", "date": "2026-11-10", "division": "Furniture",
          "vendor_id": "V1", "vendor_name": "Sri Timber", "subtotal": 100000, "tax_total": 18000,
          "grand_total": 118000, "cash_part": 20000, "landing_total": 138000, "payable_total": 138000}
    await server.db.purchase_orders.insert_one(tenancy.stamp(dict(po), "purchase_orders", ADMIN))
    for v in ({"id": "VP1", "purchase_order_id": "PO1", "amount": 10000, "mode": "Bank", "date": "2026-11-13",
               "vendor_name": "Sri Timber", "status": "Recorded"},
              {"id": "VP2", "purchase_order_id": "PO1", "amount": 20000, "mode": "Cash", "date": "2026-11-14",
               "vendor_name": "Sri Timber", "status": "Recorded"}):
        await server.db.vendor_payments.insert_one(tenancy.stamp(dict(v), "vendor_payments", ADMIN))


def test_supplier_name_and_cash_left_out_for_the_accounts_team():
    async def go():
        await _seed()
        full = await get_route(po_id="PO1", user=ADMIN)
        assert [v["vendor_name"] for v in full["payments"]] == ["Sri Timber", "Sri Timber"]
        assert full["status"] == "Received" and full["balance"] == 108000
        clerk = await get_route(po_id="PO1", user=CLERK)
        assert [v["id"] for v in clerk["payments"]] == ["VP1"]
        assert all("vendor_name" not in v and "tenant_id" not in v for v in clerk["payments"])
        assert clerk["balance"] == 108000          # 118,000 bill less 10,000 by bank
    run(go())


def test_no_cash_mode_without_view_cash():
    async def go():
        await _seed()
        with pytest.raises(HTTPException) as e:
            await post_route(po_id="PO1", payload=server.VendorPoPaymentIn(amount=1000, mode="Cash"), user=CLERK)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:
            await post_route(po_id="PO1", payload=server.VendorPoPaymentIn(amount=1000, mode="Other"), user=CLERK)
        assert e.value.status_code == 403
        vp = await post_route(po_id="PO1", payload=server.VendorPoPaymentIn(amount=1000, mode="Bank"), user=CLERK)
        assert vp["amount"] == 1000 and "vendor_name" not in vp
    run(go())


def test_cap_message_gives_the_bill_balance_not_the_cash_part():
    async def go():
        await _seed()
        # With a 40,000 cash part, 128,000 is still payable in all; the bill alone has 108,000 left (118,000 less
        # 10,000 by bank). The clerk's cap, and its message, is the bill's balance.
        await server.db.purchase_orders.update_one({"id": "PO1"}, {"$set": {"cash_part": 40000, "payable_total": 158000,
                                                                            "landing_total": 158000}})
        with pytest.raises(HTTPException) as e:
            await post_route(po_id="PO1", payload=server.VendorPoPaymentIn(amount=110000, mode="Bank"), user=CLERK)
        assert e.value.status_code == 400 and "108,000.00" in e.value.detail and "128,000" not in e.value.detail
        ok = await post_route(po_id="PO1", payload=server.VendorPoPaymentIn(amount=120000, mode="Bank"), user=ADMIN)
        assert ok["amount"] == 120000
    run(go())


def test_cash_payment_is_not_theirs_to_cancel():
    async def go():
        await _seed()
        with pytest.raises(HTTPException) as e:
            await cancel_route(payment_id="VP2", user=CLERK)
        assert e.value.status_code == 404
        assert (await cancel_route(payment_id="VP1", user=CLERK))["ok"] is True
        assert (await cancel_route(payment_id="VP2", user=ADMIN))["ok"] is True
    run(go())
