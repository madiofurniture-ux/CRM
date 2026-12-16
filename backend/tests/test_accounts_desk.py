"""The accounts team's home screen (GET /accounts/desk): money owed, receipts due, received today, money requests
waiting and wallet balances, each shown only to whoever may see it on its own screen.

Over HTTP against the real app, in-memory database, synthetic data, production role rule (STRICT_ROLES)."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import accounts_desk as desk  # noqa: E402
import auth  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
T = server.DEFAULT_TENANT
TODAY = date.today()
D = lambda n: (TODAY + timedelta(days=n)).isoformat()            # noqa: E731
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ROLES = {"accounts": [grant(m, "view", "create", "edit", "approve") for m in ("invoice-gen", "cashbook")],
         "sales-own": [grant(m, "view", "create", "edit", scope="own") for m in ("leads", "quotes", "sales")]}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["accounts_desk"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.roles.insert_many([{"id": f"role-{k}", "tenant_id": T, "name": k, "permissions": v} for k, v in ROLES.items()])
        await db.roles.insert_one({"id": "set-cash", "tenant_id": T, "name": "Landing prices and cash", "kind": "permission_set",
                                   "permissions": [], "special": ["split_payments", "view_cash", "view_cost"]})
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "u1", "tenant_id": T, "username": "acc", "name": "Accounts", "role": "user", "role_id": "role-accounts",
             "permission_set_ids": ["set-cash"]},                               # holds "Landing prices and cash"
            {"id": "u3", "tenant_id": T, "username": "acc2", "name": "Accounts Two", "role": "user", "role_id": "role-accounts"},
            {"id": "u2", "tenant_id": T, "username": "rep", "name": "Rep", "role": "user", "role_id": "role-sales-own"}])
        await db.sales.insert_many([
            {"id": "s1", "tenant_id": T, "sale_no": "SO-1", "customer": "Ravi", "customer_id": "c1", "value": 100000,
             "balance": 60000, "date": D(-10), "stage": "Confirmed"},
            {"id": "s2", "tenant_id": T, "sale_no": "SO-2", "customer": "Ravi", "customer_id": "c1", "value": 50000,
             "balance": 20000, "date": D(-75), "stage": "Confirmed"},
            {"id": "s3", "tenant_id": T, "sale_no": "SO-3", "customer": "Old", "balance": 9000, "date": D(-5), "stage": "Cancelled"},
            {"id": "s4", "tenant_id": "othercorp", "sale_no": "X", "customer": "Elsewhere", "balance": 777777, "date": D(-1)}])
        await db.invoices.insert_many([
            {"id": "i1", "tenant_id": T, "invoice_no": "INV-1", "customer": "Ravi", "customer_id": "c1", "sale_id": "s1",
             "balance": 60000, "date": D(-10), "due_date": D(0), "status": "Sent"},
            {"id": "i2", "tenant_id": T, "invoice_no": "INV-2", "customer": "Meena", "customer_id": "c2", "sale_id": "",
             "balance": 15000, "date": D(-40), "due_date": D(-3), "status": "Sent"},
            {"id": "i3", "tenant_id": T, "invoice_no": "INV-3", "customer": "Meena", "customer_id": "c2", "sale_id": "",
             "balance": 5000, "date": D(-1), "due_date": D(4), "status": "Sent"},
            {"id": "i4", "tenant_id": T, "invoice_no": "INV-4", "customer": "Draft", "balance": 99999, "date": D(0),
             "due_date": D(0), "status": "Draft"}])
        await db.payments.insert_many([
            {"id": "p1", "tenant_id": T, "date": D(0), "direction": "In", "amount": 25000},
            {"id": "p2", "tenant_id": T, "date": D(-1), "direction": "In", "amount": 1000},
            {"id": "p3", "tenant_id": T, "date": D(0), "direction": "Out", "amount": 500}])
        await db.cashbooks.insert_many([
            {"id": "w1", "tenant_id": T, "book_name": "Showroom cash", "current_balance": 1500, "imprest_limit": 20000,
             "status": "ACTIVE"},
            {"id": "w2", "tenant_id": T, "book_name": "Bank", "current_balance": 250000, "status": "ACTIVE"},
            {"id": "w3", "tenant_id": T, "book_name": "Old", "current_balance": 10, "status": "ARCHIVED"}])
        await db.money_requests.insert_many([
            {"id": "m1", "tenant_id": T, "status": "Pending transfer", "amount": 4000, "raised_by_id": "u2",
             "approvals": [{"step": "finance", "status": "approved"}]},
            {"id": "m2", "tenant_id": T, "status": "Transferred", "amount": 900, "raised_by_id": "u2", "approvals": []}])
    asyncio.run(seed())
    return TestClient(server.app)


def h(uid, name, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


def test_accounts_sees_money_owed_due_received_requests_and_wallets(api):
    r = api.get("/api/accounts/desk", params={"mask_other": False}, headers=h("u1", "acc"))
    assert r.status_code == 200, r.text
    d = r.json()
    rec = d["receivables"]
    # SO-1 60,000 + SO-2 20,000 + standalone INV-2 15,000 + INV-3 5,000; the order's invoice once; cancelled,
    # draft and other companies left out.
    assert rec["total"] == 100000 and rec["customers"] == 2
    assert rec["top"][0]["customer"] == "Ravi" and rec["top"][0]["amount"] == 80000
    assert {b["id"]: b["amount"] for b in rec["buckets"]}["d61_90"] == 20000
    due = d["due"]
    assert [i["ref"] for i in due["today"]["items"]] == ["INV-1"] and due["today"]["amount"] == 60000
    assert [i["ref"] for i in due["overdue"]["items"]] == ["INV-2"] and due["overdue"]["items"][0]["days"] == -3
    assert [i["ref"] for i in due["this_week"]["items"]] == ["INV-3"]
    assert d["received_today"] == {"amount": 25000, "count": 1}
    assert d["money_requests"]["counts"]["Pending transfer"] == 1
    w = d["wallets"]
    assert w["total"] == 251500 and w["low"] == 1 and w["items"][0]["name"] == "Showroom cash"
    assert "777777" not in r.text and "Elsewhere" not in r.text


def test_privacy_mode_hides_wallet_balances(api):
    w = api.get("/api/accounts/desk", headers=h("u1", "acc")).json()["wallets"]
    assert w["hidden"] is True and w["total"] is None and all(i["balance"] is None for i in w["items"])
    # Without the set, asking for the cash figures changes nothing (Dec 16 2026: cash for administrators and promoters).
    w = api.get("/api/accounts/desk", params={"mask_other": False}, headers=h("u3", "acc2")).json()["wallets"]
    assert w["hidden"] is True and w["total"] is None


def test_a_rep_limited_to_own_records_gets_no_company_money(api):
    r = api.get("/api/accounts/desk", headers=h("u2", "rep"))
    assert r.status_code == 200
    d = r.json()
    assert d["receivables"] is None and d["due"] is None and d["received_today"] is None and d["wallets"] is None
    assert d["money_requests"] is not None                     # their own requests, as on Money Requests


def test_project_payments_due_need_project_financials(api):
    async def add():
        await server.db.projects.insert_one({"id": "pr1", "tenant_id": T, "project_no": "PRJ-1", "customer": "Kiran",
                                             "value": 300000, "paid": 100000, "next_payment_due": D(0)})
    asyncio.run(add())
    admin = api.get("/api/accounts/desk", headers=h("a1", "boss", "admin")).json()
    assert "PRJ-1" in [i["ref"] for i in admin["due"]["today"]["items"]]
    acc = api.get("/api/accounts/desk", headers=h("u1", "acc")).json()          # no projects grant
    assert "PRJ-1" not in [i["ref"] for i in acc["due"]["today"]["items"]]


def test_pure_helpers():
    today = date(2026, 10, 21)
    assert desk.received_today([{"date": "2026-10-21", "amount": "10", "direction": "In"}], today)["amount"] == 10
    w = desk.wallets([{"book_name": "Minus", "current_balance": -5, "status": "ACTIVE"}])
    assert w["low"] == 1 and w["total"] == -5
    assert desk.receivables([], [], today)["total"] == 0


def test_owed_rules_are_shared_with_outstanding():
    assert desk.owed_on_order({"balance": 500, "stage": "Confirmed"}) == 500
    assert desk.owed_on_order({"balance": 500, "stage": "Cancelled"}) == 0
    assert desk.owed_on_order({"balance": 500, "status": "cancelled"}) == 0      # older records cancel in status
    assert desk.owed_on_invoice({"balance": 300, "status": "Sent"}) == 300
    assert desk.owed_on_invoice({"balance": 300, "status": "Draft"}) == 0
    assert desk.owed_on_invoice({"balance": 300, "status": "Cancelled"}) == 0
    assert desk.owed_on_invoice({"balance": 300, "status": "Sent", "sale_id": "S"}) == 0
