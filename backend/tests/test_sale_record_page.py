"""Sales order record page (docs/SALES_ORDERS.md, Salesforce Order): GET /sales/{id}/context brings the order with its
quotation, lead, project, invoices, payments, vendor POs, delivery challans and money, each only within the person's
Role; landing prices stay off the lines for others; the order has its own activity timeline. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import server  # noqa: E402

STRICT_ROLES = True
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}
REP = {"id": "u5", "tenant_id": "madio", "name": "Ravi", "role": "user", "username": "ravi", "role_id": "r-rep"}


def _perm(module, scope="own", **k):
    return {"module": module, "view": True, "create": False, "edit": False, "delete": False, "approve": False,
            "export": False, "scope": scope, **k}


def run(c):
    return asyncio.run(c)


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["sale_page"]
    monkeypatch.setattr(server, "db", db)
    run(db.roles.insert_one({"id": "r-rep", "tenant_id": "madio", "name": "Rep",
                             "permissions": [_perm("sales"), _perm("quotes")]}))
    rows = [
        ("sales", {"id": "S1", "sale_no": "SO-2612-01", "customer": "Anita Rao", "customer_id": "C1", "quote_id": "Q1",
                   "lead_id": "L1", "project_id": "P1", "division": "Furniture", "date": "2026-12-01", "by_user": "Ravi",
                   "value": 118000, "paid": 50000, "balance": 68000, "tax_total": 18000, "stage": "Confirmed",
                   "line_items": [{"id": "ln1", "description": "Sofa", "qty": 1, "rate": 100000, "cost_rate": 60000,
                                   "markup": 1.6}]}),
        ("sales", {"id": "S2", "sale_no": "SO-2612-02", "customer": "Other", "division": "Furniture",
                   "date": "2026-12-02", "by_user": "Someone", "value": 1000}),
        ("quotes", {"id": "Q1", "quote_no": "AF-2612-240", "customer": "Anita Rao", "lead_id": "L1", "by_user": "Ravi",
                    "division": "Furniture", "date": "2026-11-28", "grand_total": 118000, "stage": "Won"}),
        ("leads", {"id": "L1", "name": "Anita Rao", "division": "Furniture", "assigned_to": "Ravi"}),
        ("projects", {"id": "P1", "project_no": "PRJ-0012", "customer": "Anita Rao", "sale_id": "S1", "division": "Furniture"}),
        ("customers", {"id": "C1", "name": "Anita Rao", "phone": "9876543210"}),
        ("invoices", {"id": "I1", "invoice_no": "INV-1", "sale_id": "S1", "total": 59000, "status": "Sent",
                      "date": "2026-12-03", "by_user": "Ravi"}),
        ("invoices", {"id": "I2", "invoice_no": "INV-2", "sale_id": "S1", "total": 10000, "status": "Cancelled",
                      "date": "2026-12-04", "by_user": "Ravi"}),
        ("payments", {"id": "PAY1", "against_sale_id": "S1", "amount": 50000, "date": "2026-12-02", "direction": "In"}),
        ("purchase_orders", {"id": "PO1", "po_no": "AF/26-27/300", "sale_id": "S1", "grand_total": 50000,
                             "date": "2026-12-02", "by_user": "Ravi", "status": "Issued"}),
        ("delivery_challans", {"id": "DC1", "dc_no": "DC/26-27/001", "sale_id": "S1", "status": "Dispatched",
                               "date": "2026-12-05", "proof_url": "secret", "by_user": "Ravi"}),
        ("sales", {"id": "SX", "sale_no": "X-1", "customer": "Theirs", "division": "Furniture", "date": "2026-12-01"}),
    ]
    for coll, doc in rows:
        run(db[coll].insert_one(server.tenancy.stamp(dict(doc), coll, OTHER if doc["id"] == "SX" else ADMIN)))


def test_admin_sees_the_whole_order_with_money_and_related_lists():
    out = run(server.sale_context("S1", user=ADMIN))
    assert out["sale"]["sale_no"] == "SO-2612-01"
    assert out["sale"]["line_items"][0]["cost_rate"] == 60000               # admins may see landing prices
    r = out["records"]
    assert [x["id"] for x in r["quotes"]] == ["Q1"] and [x["id"] for x in r["leads"]] == ["L1"]
    assert [x["id"] for x in r["projects"]] == ["P1"]
    assert {x["id"] for x in r["invoices"]} == {"I1", "I2"} and [x["id"] for x in r["payments"]] == ["PAY1"]
    assert [x["id"] for x in r["purchase_orders"]] == ["PO1"]
    assert out["challans"][0]["dc_no"] == "DC/26-27/001" and "proof_url" not in out["challans"][0]
    assert out["challans"][0]["has_proof"] is True
    m = out["money"]
    assert m == {"value": 118000, "tax_total": 18000, "paid": 50000, "balance": 68000, "invoiced": 59000,
                 "to_invoice": 59000}                                       # the cancelled invoice doesn't count
    assert out["customer"]["name"] == "Anita Rao"


def test_a_rep_sees_only_what_the_role_opens_and_no_landing_price():
    out = run(server.sale_context("S1", user=REP))
    assert "cost_rate" not in out["sale"]["line_items"][0] and "markup" not in out["sale"]["line_items"][0]
    assert set(out["records"]) == {"quotes", "payments"}                   # no invoices / POs / projects grant
    assert out["customer"] is None and out["money"]["to_invoice"] is None
    with pytest.raises(HTTPException) as e:
        run(server.sale_context("S2", user=REP))                           # someone else's order (own scope)
    assert e.value.status_code == 404


def test_another_company_never_sees_the_order():
    with pytest.raises(HTTPException) as e:
        run(server.sale_context("S1", user=OTHER))
    assert e.value.status_code == 404
    with pytest.raises(HTTPException):
        run(server.sale_context("SX", user=ADMIN))


def test_the_order_has_its_own_activity_timeline():
    run(server.append_log("sale", "S1", {"text": "Customer asked for Saturday delivery"}, user=ADMIN))
    out = run(server.record_activity_timeline("sale", "S1", user=ADMIN))
    assert any("Saturday" in str(i.get("text") or i.get("title") or "") for i in out.get("items", out.get("timeline", [])))
    with pytest.raises(HTTPException):
        run(server.record_activity_timeline("sale", "S2", user=REP))


def test_projects_on_the_order_follow_project_scope_and_hide_finance():
    """Codex review on PR 90: a related project list must apply the project's own scope (people on it) and keep its
    costing / incentive / petty budget from people without the finance grant, as the project list and page do."""
    run(server.db.roles.update_one({"id": "r-rep"}, {"$set": {"permissions": [
        _perm("sales"), _perm("quotes"), _perm("projects")]}}))
    run(server.db.projects.update_one({"id": "P1"}, {"$set": {
        "project_manager": "Someone Else", "costing": {"total": 5}, "incentive_total": 9, "budgeted_petty_cash": 7}}))
    assert run(server.sale_context("S1", user=REP))["records"]["projects"] == []     # assigned to someone else
    run(server.db.projects.update_one({"id": "P1"}, {"$set": {"project_manager": "Ravi"}}))
    rows = run(server._context_records({"id": "P1"}, REP))["projects"]
    assert [p["id"] for p in rows] == ["P1"]
    assert not {"costing", "incentive_total", "budgeted_petty_cash"} & set(rows[0])
    rows = run(server._context_records({"id": "P1"}, ADMIN))["projects"]
    assert rows[0]["incentive_total"] == 9                                           # admins keep the figures
