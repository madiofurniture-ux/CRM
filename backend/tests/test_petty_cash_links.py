"""Petty cash made easy (docs/PETTY_CASH.md "Cash book", "Expenses on a record"): the wallet's cash book with opening,
running and closing balance, spends tagged to a Project / Quotation / Sales order through the lookup, the Expenses
related list on those records, editing a pending spend, the delete and self-approval fixes. Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import petty_cash  # noqa: E402
import server  # noqa: E402
from models import CashbookEntryApproval, CashbookEntryCreate, CashbookExpense, CashbookTopUp  # noqa: E402

STRICT_ROLES = True
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}
FIELD = {"id": "u5", "tenant_id": "madio", "name": "Ravi", "role": "user", "username": "ravi", "role_id": "r-field"}
FINANCE = {"id": "u6", "tenant_id": "madio", "name": "Sravani", "role": "user", "username": "sravani", "role_id": "r-fin",
           "special_access": ["view_cash"]}                                   # holds the "Landing prices and cash" set
RECEIPT = "data:image/jpeg;base64,AA"


def _perm(**k):
    return {"module": "cashbook", "view": True, "create": True, "edit": False, "delete": False, "approve": False,
            "export": False, "scope": "all", **k}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["petty_links"]
    monkeypatch.setattr(server, "db", db)
    run(db.roles.insert_many([
        {"id": "r-field", "tenant_id": "madio", "name": "Field", "permissions": [_perm()]},
        {"id": "r-fin", "tenant_id": "madio", "name": "Finance", "permissions": [_perm(approve=True, delete=True)]},
    ]))
    deal = [("projects", {"id": "P1", "project_no": "PM-101", "customer": "Anita Rao", "sale_id": "S1", "quote_id": "Q1",
                          "lead_id": "L1", "division": "Furniture", "date": "2026-11-20"}),
            ("sales", {"id": "S1", "sale_no": "SO-2611-01", "customer": "Anita Rao", "quote_id": "Q1", "lead_id": "L1",
                       "division": "Furniture", "date": "2026-11-18"}),
            ("quotes", {"id": "Q1", "quote_no": "AF-2611-231", "customer": "Anita Rao", "lead_id": "L1",
                        "division": "Furniture", "date": "2026-11-10"}),
            ("quotes", {"id": "Q2", "quote_no": "AF-2611-232", "customer": "Bala K", "lead_id": "L2",
                        "division": "Furniture", "date": "2026-11-12"}),
            ("leads", {"id": "L1", "name": "Anita Rao", "division": "Furniture"}),
            ("quotes", {"id": "QX", "quote_no": "ST-1", "customer": "Anita Rao", "division": "Furniture"})]
    for coll, doc in deal:
        user = OTHER if doc["id"] == "QX" else ADMIN
        run(db[coll].insert_one(server.tenancy.stamp(dict(doc), coll, user)))
    run(book())


def run(c):
    return asyncio.run(c)


async def book(bid="w1", user=ADMIN, **k):
    doc = {"id": bid, "book_name": k.pop("book_name", "Ravi float"), "initial_balance": 0, "current_balance": 0,
           "status": "ACTIVE", "assigned_users": [], "project_id": "", "imprest_limit": 5000, "strict_overdraft": False,
           "created_at": "2026-10-01T00:00:00+00:00", **k}
    server.tenancy.stamp(doc, "cashbooks", user)
    await server.db.cashbooks.insert_one(dict(doc))
    return doc


def balance(bid="w1"):
    return run(server.db.cashbooks.find_one({"id": bid}))["current_balance"]


def spend(user=ADMIN, bid="w1", **k):
    if k.get("amount", 300) >= 500:
        k.setdefault("receipt_url", RECEIPT)
    return run(server.cashbook_expense(bid, CashbookExpense(**{"amount": 300, "category": "Transport", **k}), user=user))


def approve(entry_id, user=ADMIN, ok=True):
    return run(server.cashbook_entry_approve(entry_id, CashbookEntryApproval(approved=ok), user=user))


def top_up(amount, day, user=ADMIN):
    return run(server.cashbook_top_up("w1", CashbookTopUp(amount=amount, date=day), user=user))


# ── fixes ─────────────────────────────────────────────────────────────────────────────────────────────

def test_deleting_a_pending_or_rejected_spend_leaves_the_balance_alone():
    top_up(2000, "2026-11-01")
    pending = spend(amount=300)
    rejected = spend(amount=200)
    approve(rejected["id"], ok=False)
    run(server.delete_cashbook_entry(pending["id"], user=ADMIN))
    run(server.delete_cashbook_entry(rejected["id"], user=ADMIN))
    assert balance() == 2000                    # used to become 2,500
    done = spend(amount=150)
    approve(done["id"])
    assert balance() == 1850
    run(server.delete_cashbook_entry(done["id"], user=ADMIN))
    assert balance() == 2000                    # an approved spend still comes back


def test_an_entry_from_the_generic_route_moved_the_balance_so_delete_reverses_it_whatever_its_status():
    top_up(1000, "2026-11-01")
    e = run(server.create_cashbook_entry("w1", CashbookEntryCreate(cashbook_id="w1", type="CASH_OUT", amount=200,
                                                                   status="Pending"), user=ADMIN))
    assert balance() == 800
    approve(e["id"])
    assert balance() == 800                     # not taken out a second time
    run(server.delete_cashbook_entry(e["id"], user=ADMIN))
    assert balance() == 1000


def test_an_approver_without_create_can_correct_someone_elses_pending_spend():
    run(server.db.roles.insert_one({"id": "r-appr", "tenant_id": "madio", "name": "Mgmt",
                                    "permissions": [_perm(create=False, approve=True)]}))
    mgr = {**FINANCE, "id": "u8", "role_id": "r-appr"}
    e = spend(user=FIELD, amount=200)
    out = run(server.cashbook_entry_edit(e["id"], CashbookExpense(amount=250, category="Fuel"), user=mgr))
    assert out["amount"] == 250


def test_nobody_but_an_admin_approves_their_own_spend():
    mine = spend(user=FINANCE)
    with pytest.raises(HTTPException) as e:
        approve(mine["id"], user=FINANCE)
    assert e.value.status_code == 403
    approve(mine["id"], user=ADMIN)             # someone else can
    theirs = spend(user=FIELD)
    assert approve(theirs["id"], user=FINANCE)["status"] == "Approved"


# ── lookup + tagging ──────────────────────────────────────────────────────────────────────────────────

def test_lookup_finds_projects_quotations_and_sales_by_number_or_customer_in_this_company_only():
    q = run(server.finance_link_lookup(type="quote", q="anita", user=FIELD))
    assert [r["id"] for r in q] == ["Q1"]                       # QX is another company's
    assert q[0]["label"] == "AF-2611-231 · Anita Rao"
    assert [r["id"] for r in run(server.finance_link_lookup(type="sale", q="SO-2611", user=FIELD))] == ["S1"]
    assert [r["id"] for r in run(server.finance_link_lookup(type="project", q="pm-101", user=FIELD))] == ["P1"]
    assert run(server.finance_link_lookup(type="quote", q="(", user=FIELD)) == []      # typed text is not a pattern
    with pytest.raises(HTTPException):
        run(server.finance_link_lookup(type="invoice", q="", user=FIELD))


def test_a_spend_tagged_to_the_quotation_fills_its_sale_and_project():
    e = spend(user=FIELD, quote_id="Q1")
    assert (e["quote_id"], e["sale_id"], e["project_id"], e["lead_id"]) == ("Q1", "S1", "P1", "L1")
    assert e["division"] == "Furniture" and "PM-101" in e["link_label"]
    with pytest.raises(HTTPException):
        spend(user=FIELD, quote_id="QX")                         # another company's quotation


# ── related list ──────────────────────────────────────────────────────────────────────────────────────

def test_expenses_related_list_shows_the_deal_spend_on_project_quote_sale_and_lead():
    top_up(3000, "2026-11-01")
    a = spend(amount=600, project_id="P1", category="Transport", remark="Lorry to site")
    approve(a["id"])
    b = spend(amount=250, sale_id="S1", category="Refreshments")
    spend(amount=100, quote_id="Q2")                             # another deal
    spend(amount=90)                                             # overhead
    for entity, rid in (("project", "P1"), ("quote", "Q1"), ("sale", "S1"), ("lead", "L1")):
        out = run(server.record_expenses(entity, rid, mask_other=False, user=FINANCE))
        assert {r["id"] for r in out["rows"]} == {a["id"], b["id"]}, entity
        assert (out["approved"], out["waiting"]) == (600, 250)
    row = next(r for r in out["rows"] if r["id"] == a["id"])
    assert row["wallet"] == "Ravi float" and row["has_receipt"] and row["note"] == "Lorry to site"
    masked = run(server.record_expenses("project", "P1", user=FINANCE))
    assert masked["approved"] is None and all(r["amount"] is None for r in masked["rows"])
    q2 = run(server.record_expenses("quote", "Q2", mask_other=False, user=FINANCE))
    assert q2["count"] == 1 and q2["waiting"] == 100
    with pytest.raises(HTTPException):
        run(server.record_expenses("quote", "QX", user=FINANCE))


def test_open_money_requests_show_and_paid_ones_are_not_counted_twice():
    run(server.db.money_requests.insert_many([
        server.tenancy.stamp({"id": "MR1", "request_no": "MR-1", "title": "Site cleaning", "amount": 800,
                              "category": "Labour", "status": "Pending review", "project_id": "P1", "date": "2026-11-21"},
                             "money_requests", ADMIN),
        server.tenancy.stamp({"id": "MR2", "title": "Paid one", "amount": 500, "status": "Transferred",
                              "project_id": "P1"}, "money_requests", ADMIN)]))
    out = run(server.record_expenses("project", "P1", mask_other=False, user=FINANCE))
    assert [r["id"] for r in out["rows"]] == ["MR1"] and out["waiting"] == 800


def test_project_petty_summary_counts_spend_tagged_from_any_wallet():
    run(book("w2", book_name="Site box", project_id="P1"))
    top_up(1000, "2026-11-01")
    a = spend(amount=200, project_id="P1")
    approve(a["id"])
    spend(bid="w2", amount=50)                                   # untagged in the project's own wallet
    spend(amount=70)                                             # overhead elsewhere: not this project
    s = run(server.project_petty_cash_summary("P1", user=FINANCE))
    assert (s["burn_total"], s["pending_total"], s["spend_count"]) == (200, 50, 2)


# ── cash book + edit ──────────────────────────────────────────────────────────────────────────────────

def test_cash_book_has_opening_running_and_closing_balance():
    top_up(1000, "2026-10-28")
    top_up(2000, "2026-11-01")
    x = spend(amount=300, date="2026-11-03")
    approve(x["id"])
    spend(amount=120, date="2026-11-04")                         # pending: listed, balance unchanged
    y = spend(amount=400, date="2026-12-01")
    approve(y["id"])
    out = run(server.cashbook_day_book("w1", start="2026-11-01", end="2026-11-30", mask_other=False, user=FINANCE))
    assert (out["opening"], out["money_in"], out["money_out"], out["pending"], out["closing"]) == (1000, 2000, 300, 120, 2700)
    assert [(e["day"], e["balance"]) for e in out["entries"]] == [
        ("2026-11-04", None), ("2026-11-03", 2700), ("2026-11-01", 3000)]
    assert "receipt_url" not in out["entries"][0]
    whole = run(server.cashbook_day_book("w1", mask_other=False, user=FINANCE))
    assert whole["opening"] == 0 and whole["closing"] == balance() == 2300
    hidden = run(server.cashbook_day_book("w1", user=FINANCE))
    assert hidden["closing"] is None and all(e["balance"] is None for e in hidden["entries"])


def test_pending_spend_can_be_corrected_by_its_maker_until_it_is_decided():
    e = spend(user=FIELD, amount=200)
    fixed = run(server.cashbook_entry_edit(e["id"], CashbookExpense(amount=650, category="Hardware", project_id="P1",
                                                                    receipt_url=RECEIPT), user=FIELD))
    assert (fixed["amount"], fixed["category"], fixed["sale_id"]) == (650, "Hardware", "S1")
    with pytest.raises(HTTPException) as no_photo:
        run(server.cashbook_entry_edit(e["id"], CashbookExpense(amount=700, category="Hardware"), user=FIELD))
    assert no_photo.value.status_code == 400
    other = {**FIELD, "id": "u7", "name": "Kiran"}
    with pytest.raises(HTTPException) as e403:
        run(server.cashbook_entry_edit(e["id"], CashbookExpense(amount=100), user=other))
    assert e403.value.status_code == 403
    approve(e["id"], user=FINANCE)
    with pytest.raises(HTTPException) as locked:
        run(server.cashbook_entry_edit(e["id"], CashbookExpense(amount=100), user=FINANCE))
    assert locked.value.status_code == 409


def test_pending_totals_in_one_read():
    spend(amount=100)
    spend(amount=250)
    out = run(server.cashbooks_pending(mask_other=False, user=FINANCE))
    assert out["count"] == 2 and out["amount"] == 350 and out["by_wallet"]["w1"]["amount"] == 350
    assert run(server.cashbooks_pending(user=FINANCE))["amount"] is None


def test_day_book_and_spends_are_pure():
    assert petty_cash.spend_query({f: set() for f in petty_cash.LINK_FIELDS}) == {"id": "__none__"}
    ids = petty_cash.deal_ids("sale", {"id": "S1", "quote_id": "Q1"}, projects=[{"id": "P1", "sale_id": "S1"}],
                              sales=[], quotes=[])
    assert ids["project_id"] == {"P1"} and ids["quote_id"] == {"Q1"} and ids["lead_id"] == set()
