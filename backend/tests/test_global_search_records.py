"""Ctrl K finds sales orders, tax invoices, purchase orders and e-way bills by their number (docs/GLOBAL_SEARCH.md).

Each kind follows the screen it opens: only with that module's view, only records in the person's own / team scope, a
supplier's name only with "See supplier names", and never an amount (an order or bill total can carry the cash part,
a PO total is the landing cost). Synthetic data, mongomock."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

T = server.DEFAULT_TENANT
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
ADMIN = {"id": "a1", "tenant_id": T, "name": "Admin", "role": "admin"}
STORE = {"id": "s1", "tenant_id": T, "name": "Store Keeper", "role": "user", "role_id": "r-store"}
REP = {"id": "p1", "tenant_id": T, "name": "Priya", "role": "user", "role_id": "r-rep"}
OTHER_CO = {"id": "o1", "tenant_id": "other-co", "name": "Other Admin", "role": "admin"}


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


@pytest.fixture(autouse=True)
def world(monkeypatch):
    db = AsyncMongoMockClient()["global_search_records"]
    monkeypatch.setattr(server, "db", db)

    async def seed():
        await db.roles.insert_many([
            {"id": "r-store", "tenant_id": T, "name": "Store", "permissions": [grant("inventory", "view")]},
            {"id": "r-rep", "tenant_id": T, "name": "Sales", "permissions": [
                grant("sales", "view", scope="own"), grant("invoice-gen", "view", scope="own")]},
        ])
        await db.sales.insert_many([
            {"id": "so1", "tenant_id": T, "sale_no": "SO-2612-041", "customer": "ZZ Latha", "by_user": "Priya",
             "grand_total": 250000, "cash_amount": 40000, "created_at": "2026-12-01"},
            {"id": "so2", "tenant_id": T, "sale_no": "SO-2612-042", "customer": "ZZ Ravi", "by_user": "Ravi",
             "grand_total": 90000, "created_at": "2026-12-02"},
        ])
        await db.invoices.insert_many([
            {"id": "in1", "tenant_id": T, "invoice_no": "MF/26-27/0101", "customer": "ZZ Latha", "by_user": "Priya",
             "status": "Issued", "grand_total": 210000, "created_at": "2026-12-03"},
            {"id": "in2", "tenant_id": T, "invoice_no": "MF/26-27/0102", "customer": "ZZ Ravi", "by_user": "Ravi",
             "status": "Issued", "grand_total": 90000, "created_at": "2026-12-04"},
        ])
        await db.purchase_orders.insert_one(
            {"id": "po1", "tenant_id": T, "po_no": "PO-2612-007", "vendor_name": "ZZ Teak Works", "vendor_code": "V-014",
             "status": "Ordered", "by_user": "Store Keeper", "total": 180000, "created_at": "2026-12-05"})
        await db.eway_bills.insert_many([
            {"tenant_id": T, "invoice_id": "in1", "ewb_no": "331009876543", "doc_no": "MF/26-27/0101",
             "status": "Generated"},
            {"tenant_id": T, "invoice_id": "in2", "ewb_no": "331009876544", "doc_no": "MF/26-27/0102",
             "status": "Generated"},
        ])
    asyncio.run(seed())
    yield db


def search(q, user):
    return asyncio.run(server.global_search(q=q, user=user))


def kinds(rows):
    return [(r["type"], r["title"]) for r in rows]


def test_finds_orders_bills_pos_and_eway_bills_by_number():
    assert ("sale", "SO-2612-041") in kinds(search("SO-2612-041", ADMIN))
    assert ("invoice", "MF/26-27/0101") in kinds(search("26-27/0101", ADMIN))
    assert ("purchase_order", "PO-2612-007") in kinds(search("PO-2612", ADMIN))
    rows = search("331009876543", ADMIN)
    bill = [r for r in rows if r["type"] == "eway_bill"]
    assert [(b["title"], b["id"], b["query"]) for b in bill] == [("331009876543", "in1", "331009876543")]
    # The admin sees the supplier's name on a PO, and finds it by that name.
    po = [r for r in search("ZZ Teak", ADMIN) if r["type"] == "purchase_order"]
    assert po and "ZZ Teak Works" in po[0]["subtitle"]


def test_no_amounts_on_orders_bills_or_pos():
    rows = search("ZZ", ADMIN) + search("PO-2612", ADMIN) + search("3310098765", ADMIN)
    for r in rows:
        if r["type"] in ("sale", "invoice", "purchase_order", "eway_bill"):
            assert "₹" not in r["subtitle"]
            for figure in ("250000", "250,000", "40000", "40,000", "180000", "180,000", "210000", "210,000"):
                assert figure not in r["subtitle"]


def test_supplier_name_stays_hidden_without_see_supplier_names():
    rows = search("PO-2612-007", STORE)
    po = [r for r in rows if r["type"] == "purchase_order"]
    assert len(po) == 1 and "V-014" in po[0]["subtitle"] and "Teak" not in po[0]["subtitle"]
    # Searching the supplier's name finds no PO for them: a hit would tell them who it is.
    assert not [r for r in search("ZZ Teak", STORE) if r["type"] == "purchase_order"]
    # No sales or invoice view, so no orders, bills or e-way bills.
    assert not [r for r in search("ZZ", STORE) + search("3310098765", STORE)
                if r["type"] in ("sale", "invoice", "eway_bill")]


def test_own_scope_and_other_companies():
    rows = search("ZZ", REP)
    assert ("sale", "SO-2612-041") in kinds(rows) and ("sale", "SO-2612-042") not in kinds(rows)
    assert ("invoice", "MF/26-27/0101") in kinds(rows) and ("invoice", "MF/26-27/0102") not in kinds(rows)
    # An e-way bill comes only with an invoice she may open.
    bills = [r["title"] for r in search("3310098765", REP) if r["type"] == "eway_bill"]
    assert bills == ["331009876543"]
    # No stock view: no purchase orders.
    assert not [r for r in search("PO-2612", REP) if r["type"] == "purchase_order"]
    # Another company sees none of it.
    assert not [r for r in search("SO-2612", OTHER_CO) + search("3310098765", OTHER_CO)
                if r["type"] in ("sale", "invoice", "purchase_order", "eway_bill")]
