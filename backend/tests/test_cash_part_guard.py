"""The cash part of a purchase is for the admin and promoters (owner, Dec 16 2026): a masked P&L and the PO payment
views give the vendor's bill alone, so the cash paid can't be worked back from a vendor cost or a balance."""
import asyncio
import sys
from pathlib import Path

import pytest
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
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["cashguard"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


po_payments = _route("/api/purchase-orders/{po_id}/payments", "GET")
po_vendor_payments = _route("/api/purchase-orders/{po_id}/vendor-payments", "GET")
company_pnl = _route("/api/finance/pnl", "GET")


async def _seed():
    await server.db.roles.insert_one({"id": "role-accounts", "tenant_id": "madio", "name": "accounts",
                                      "permissions": [grant("cashbook", "view", "create")]})
    po = {"id": "PO1", "po_no": "PO-001", "status": "Received", "date": "2026-11-10", "division": "Furniture",
          "vendor_name": "Sri Timber", "subtotal": 100000, "tax_total": 18000, "grand_total": 118000,
          "cash_part": 20000, "landing_total": 138000, "payable_total": 138000}
    await server.db.purchase_orders.insert_one(tenancy.stamp(dict(po), "purchase_orders", ADMIN))
    for e in ({"id": "E1", "type": "CASH_OUT", "status": "Approved", "amount": 50000, "payment_mode": "Bank",
               "purchase_order_id": "PO1", "created_at": "2026-11-11T10:00:00", "pnl_exclude": True},
              {"id": "E2", "type": "CASH_OUT", "status": "Approved", "amount": 20000, "payment_mode": "Cash",
               "purchase_order_id": "PO1", "created_at": "2026-11-12T10:00:00", "pnl_exclude": True}):
        await server.db.cashbook_entries.insert_one(tenancy.stamp(dict(e), "cashbook_entries", ADMIN))
    for v in ({"id": "VP1", "purchase_order_id": "PO1", "amount": 10000, "mode": "Bank", "date": "2026-11-13"},
              {"id": "VP2", "purchase_order_id": "PO1", "amount": 5000, "mode": "Other", "date": "2026-11-14"}):
        await server.db.vendor_payments.insert_one(tenancy.stamp(dict(v), "vendor_payments", ADMIN))


def test_po_payments_show_the_cash_part_to_the_admin_only():
    async def go():
        await _seed()
        full = await po_payments(po_id="PO1", user=ADMIN)
        assert full["value"] == 138000 and full["paid"] == 70000 and len(full["payments"]) == 2
        clerk = await po_payments(po_id="PO1", user=CLERK)
        assert clerk["value"] == 118000 and clerk["paid"] == 50000 and clerk["balance"] == 68000
        assert [r["id"] for r in clerk["payments"]] == ["E1"]
    run(go())


def test_po_vendor_payments_leave_out_cash_for_the_accounts_team():
    async def go():
        await _seed()
        full = await po_vendor_payments(po_id="PO1", user=ADMIN)
        assert full["value"] == 138000 and full["paid_vendor_payments"] == 15000
        clerk = await po_vendor_payments(po_id="PO1", user=CLERK)
        assert clerk["value"] == 118000 and clerk["paid_vendor_payments"] == 10000
        assert clerk["paid_cashbook"] == 50000 and clerk["paid"] == 60000
        assert [v["id"] for v in clerk["payments"]] == ["VP1"]
    run(go())


def test_masked_company_pnl_counts_the_vendor_bill_without_the_cash_part():
    async def go():
        await _seed()
        full = await company_pnl(start="2026-11-01", end="2026-11-30", mask_other=False, user=ADMIN)
        assert full["statement"]["vendor_cost"] == 120000
        masked = await company_pnl(start="2026-11-01", end="2026-11-30", user=ADMIN)       # privacy mode on
        assert masked["statement"]["vendor_cost"] == 100000
        clerk = await company_pnl(start="2026-11-01", end="2026-11-30", mask_other=False, user=CLERK)
        assert clerk["masked"] is True and clerk["statement"]["vendor_cost"] == 100000
    run(go())
