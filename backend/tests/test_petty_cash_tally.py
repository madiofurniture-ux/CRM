"""Petty cash → Tally and the petty cash statement (docs/PETTY_CASH.md): wallet spends as Payment vouchers, top-ups as
Contra, the ledger mapping, the outbox the office connector collects, the CRM's own vouchers not counted again when Tally
sends them back, one decision per expense, spend dates and links, and the statement. Synthetic data, in-memory database."""
import asyncio
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import petty_cash  # noqa: E402
import server  # noqa: E402
import tally  # noqa: E402
from models import CashbookEntryApproval, CashbookExpense, CashbookTopUp  # noqa: E402

STRICT_ROLES = True
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}
CLERK = {"id": "u5", "tenant_id": "madio", "name": "Clerk", "role": "user", "username": "clerk", "role_id": "r-view"}

PETTY = {"default_expense_ledger": "ZZ Misc Expenses", "expense_ledgers": {"Fuel": "ZZ Conveyance"},
         "topup_source_ledger": "ZZ HDFC Bank"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["petty_tally"]
    monkeypatch.setattr(server, "db", db)
    asyncio.run(db.roles.insert_one({"id": "r-view", "tenant_id": "madio", "name": "View",
                                     "permissions": [{"module": "cashbook", "view": True, "create": True, "edit": False,
                                                      "delete": False, "approve": False, "export": False, "scope": "all"}]}))


def run(c):
    return asyncio.run(c)


async def book(bid="w1", user=ADMIN, **k):
    doc = {"id": bid, "book_name": k.pop("book_name", "ZZ Ravi float"), "initial_balance": 0, "current_balance": 0,
           "status": "ACTIVE", "assigned_users": [], "project_id": "", "imprest_limit": 0, "strict_overdraft": False,
           "created_at": "2026-10-01T00:00:00+00:00", **k}
    server.tenancy.stamp(doc, "cashbooks", user)
    await server.db.cashbooks.insert_one(dict(doc))
    return doc


RECEIPT = "data:image/jpeg;base64,AA"


async def spend(bid="w1", approve=True, **k):
    if k.get("amount", 400) >= 500:
        k.setdefault("receipt_url", RECEIPT)                                   # the policy needs a photo from ₹500
    e = await server.cashbook_expense(bid, CashbookExpense(**{"amount": 400, "category": "Fuel", **k}), user=ADMIN)
    if approve:
        e = await server.cashbook_entry_approve(e["id"], CashbookEntryApproval(approved=True), user=ADMIN)
    return e


async def map_wallets(wallets=None, **k):
    return await server.set_petty_mapping({"mapping": {**PETTY, "wallet_ledgers": wallets or {"w1": "ZZ Petty Cash Ravi"},
                                                       **k}}, user=ADMIN)


def legs(xml):
    v = ET.fromstring(xml).find(".//VOUCHER")
    return v, [(e.findtext("LEDGERNAME"), e.findtext("AMOUNT"), e.findtext("ISDEEMEDPOSITIVE"))
               for e in v.findall("ALLLEDGERENTRIES.LIST")]


# ── builders ──────────────────────────────────────────────────────────────────────────────────────

def test_a_spend_is_a_balanced_payment_voucher_with_the_crm_id():
    m = tally.validate_petty_mapping({**PETTY})
    e = {"id": "e1", "type": "CASH_OUT", "status": "Approved", "amount": 400.5, "category": "Fuel", "date": "2026-11-02",
         "payout_utr": "UTR9"}
    v, rows = legs(tally.build_petty_expense_xml(e, "ZZ Petty Cash Ravi", m, "ZZ Co", "CRM petty cash · fuel"))
    assert v.get("REMOTEID") == "madio-crm:petty-expense:e1" and v.get("VCHTYPE") == "Payment" and v.get("ACTION") == "Create"
    assert v.findtext("DATE") == "20261102" and v.findtext("REFERENCE") == "UTR9"
    assert rows == [("ZZ Conveyance", "-400.50", "Yes"), ("ZZ Petty Cash Ravi", "400.50", "No")]
    other = legs(tally.build_petty_expense_xml({**e, "category": "Tea"}, "ZZ Petty Cash Ravi", m))[1]
    assert other[0][0] == "ZZ Misc Expenses"                                    # unmapped category → default ledger


def test_a_top_up_is_a_contra_from_the_bank_ledger():
    m = tally.validate_petty_mapping({**PETTY})
    e = {"id": "t1", "type": "CASH_IN", "status": "Approved", "amount": 5000,
         "created_at": "2026-11-01T20:00:00+00:00"}                             # 01:30 on the 2nd in India
    v, rows = legs(tally.build_petty_topup_xml(e, "ZZ Petty Cash Ravi", m["topup_source_ledger"], m, alter=True))
    assert v.get("VCHTYPE") == "Contra" and v.get("ACTION") == "Alter" and v.findtext("DATE") == "20261102"
    assert rows == [("ZZ Petty Cash Ravi", "-5000.00", "Yes"), ("ZZ HDFC Bank", "5000.00", "No")]
    with pytest.raises(ValueError):
        tally.build_petty_topup_xml(e, "ZZ Petty Cash Ravi", "", m)            # no source ledger set
    with pytest.raises(ValueError):
        tally.build_petty_topup_xml(e, "ZZ Bank", "ZZ Bank", m)


def test_what_is_not_sent_and_why():
    assert tally.petty_kind({"type": "CASH_OUT", "status": "Pending"})[0] == ""
    assert "vendor" in tally.petty_kind({"type": "CASH_OUT", "status": "Approved", "purchase_order_id": "po1"})[1]
    assert "transfer" in tally.petty_kind({"type": "CASH_OUT", "status": "Approved", "pnl_exclude": True})[1]
    assert "receipt" in tally.petty_kind({"type": "CASH_IN", "status": "Approved", "customer_payment_id": "p1"})[1]
    assert tally.petty_kind({"type": "CASH_OUT", "status": "Approved", "source": "tally"})[1] == "came from Tally"
    assert tally.petty_kind({"type": "CASH_IN", "status": "Approved"})[0] == tally.PETTY_TOPUP
    with pytest.raises(tally.MappingError):
        tally.validate_petty_mapping({"wallet_ledgers": {"w1": "X"}})        # default expense ledger required
    with pytest.raises(tally.MappingError):
        tally.validate_petty_mapping({**PETTY, "wallet_ledgers": {"nope": "X"}}, {"w1"})


# ── mapping and queue ─────────────────────────────────────────────────────────────────────────────

def test_mapping_refuses_tally_driven_wallets_and_other_companies():
    async def go():
        await book("w1")
        await book("w-bank", book_name="ZZ HDFC", tally_ledger="ZZ HDFC Bank")
        await book("w-other", user=OTHER)
        with pytest.raises(HTTPException) as e:
            await map_wallets({"w-bank": "ZZ Petty"})                          # follows Tally already
        assert e.value.status_code == 422
        with pytest.raises(HTTPException) as e:
            await map_wallets({"w-other": "ZZ Petty"})                         # another company's wallet
        assert e.value.status_code == 422
        with pytest.raises(HTTPException) as e:
            await map_wallets({"w1": "ZZ HDFC Bank"})                          # a ledger a Tally wallet follows
        assert "follows Tally" in e.value.detail
        with pytest.raises(HTTPException) as e:
            await server.set_petty_mapping({"mapping": PETTY}, user=CLERK)     # needs Cashbook approve
        assert e.value.status_code == 403
        saved = await map_wallets()
        assert saved["mapping"]["wallet_ledgers"] == {"w1": "ZZ Petty Cash Ravi"}
        seen = await server.get_petty_mapping(user=CLERK)
        assert seen["mapping"]["default_expense_ledger"] == "ZZ Misc Expenses"
        assert {w["id"] for w in seen["wallets"]} == {"w1", "w-bank"}
        assert (await server.get_petty_mapping(user=OTHER))["mapping"] is None
    run(go())


def test_queue_sends_approved_spends_and_top_ups_in_date_order_once():
    async def go():
        await book("w1")
        await server.cashbook_top_up("w1", CashbookTopUp(amount=5000, date="2026-11-01"), user=ADMIN)
        fuel = await spend(date="2026-11-03", remark="ZZ diesel")
        await spend(date="2026-11-02", amount=250, category="Tea")
        pending = await spend(approve=False, date="2026-11-04")
        with pytest.raises(HTTPException) as e:
            await server.tally_petty_queue({"from": "2026-11-01"}, user=ADMIN)
        assert e.value.status_code == 409                                      # nothing mapped yet
        await map_wallets()
        out = await server.tally_petty_queue({"from": "2026-11-01"}, user=ADMIN)
        assert out["counts"] == {"queued": 3, "skipped": 1}
        assert [r["status"] for r in out["results"] if r["id"] == pending["id"]] == ["skipped"]
        # the connector collects: the wallet ledger master first, then vouchers by date
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        items = (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"]
        assert [i["kind"] for i in items] == ["ledger", "petty-topup", "petty-expense", "petty-expense"]
        assert "Cash-in-Hand" in items[0]["xml"]
        dates = [ET.fromstring(i["xml"]).find(".//VOUCHER").findtext("DATE") for i in items[1:]]
        assert dates == ["20261101", "20261102", "20261103"]
        fuel_item = next(i for i in items if f"petty-expense:{fuel['id']}" in i["xml"])
        assert "ZZ diesel" in fuel_item["xml"]
        for i in items:
            await server.tally_outbox_result(i["id"], {"accepted": True, "message": "Created 1"}, x_tally_key=key)
        entry = await server.db.cashbook_entries.find_one({"id": fuel["id"]})
        assert entry["tally_push"]["status"] == "sent"
        again = await server.tally_petty_queue({"from": "2026-11-01"}, user=ADMIN)
        assert again["counts"].get("unchanged") == 3 and "queued" not in again["counts"]
        # another company sees none of it
        assert (await server.tally_outbox_list(user=OTHER))["items"] == []
    run(go())


def test_a_tally_driven_wallet_is_never_sent():
    async def go():
        await book("w1")
        await map_wallets()
        await server.db.cashbooks.update_one({"id": "w1"}, {"$set": {"tally_ledger": "ZZ Cash"}})
        await server.db.cashbook_entries.insert_one({"id": "x", "tenant_id": "madio", "cashbook_id": "w1", "type": "CASH_OUT",
                                                     "amount": 10, "status": "Approved", "date": "2026-11-02"})
        out = await server.tally_petty_queue({"from": "2026-11-01"}, user=ADMIN)
        assert out["results"][0]["message"] == "this wallet follows Tally"
    run(go())


def test_own_petty_vouchers_coming_back_from_tally_are_not_counted_twice():
    async def go():
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        await book("w1")
        await book("w-bank", book_name="ZZ HDFC", tally_ledger="ZZ HDFC Bank", tally_group="Bank Accounts", current_balance=100000)
        await map_wallets()
        top = await server.cashbook_top_up("w1", CashbookTopUp(amount=5000, date="2026-11-01"), user=ADMIN)
        fuel = await spend(date="2026-11-02")
        back = [
            {"guid": "g-top", "voucher_no": "7", "voucher_type": "Contra", "date": "20261101",
             "remote_id": f"madio-crm:petty-topup:{top['id']}",
             "entries": [{"ledger": "ZZ Petty Cash Ravi", "amount": 5000}, {"ledger": "ZZ HDFC Bank", "amount": -5000}]},
            {"guid": "g-exp", "voucher_no": "8", "voucher_type": "Payment", "date": "20261102",
             "remote_id": f"madio-crm:petty-expense:{fuel['id']}",
             "entries": [{"ledger": "ZZ Conveyance", "amount": 400}, {"ledger": "ZZ Petty Cash Ravi", "amount": -400}]},
        ]
        await server.tally_ingest({"kind": "money_vouchers", "items": back, "company": "ZZ Co"}, x_tally_key=key)
        bank = await server.db.cashbook_entries.find({"cashbook_id": "w-bank"}, {"_id": 0}).to_list(10)
        assert len(bank) == 1 and bank[0]["type"] == "CASH_OUT" and bank[0]["pnl_exclude"] is True
        assert bank[0]["category"] == "Transfer"                               # bank → petty cash is not spending
        # the petty wallet later follows its own ledger: its pushed vouchers still don't come in again
        await server.db.cashbooks.update_one({"id": "w1"}, {"$set": {"tally_ledger": "ZZ Petty Cash Ravi"}})
        await server.tally_ingest({"kind": "money_vouchers", "items": back, "company": "ZZ Co"}, x_tally_key=key)
        assert await server.db.cashbook_entries.count_documents({"cashbook_id": "w1"}) == 2
    run(go())


# ── wallet entries ────────────────────────────────────────────────────────────────────────────────

def test_one_decision_per_expense_and_strict_overdraft_in_the_same_write():
    async def go():
        await book("w1", current_balance=1000, strict_overdraft=True)
        e = await spend(approve=False, amount=600)
        await server.cashbook_entry_approve(e["id"], CashbookEntryApproval(approved=True), user=ADMIN)
        with pytest.raises(HTTPException) as err:
            await server.cashbook_entry_approve(e["id"], CashbookEntryApproval(approved=True), user=ADMIN)
        assert err.value.status_code == 400                                    # no longer pending: not debited twice
        assert (await server.db.cashbooks.find_one({"id": "w1"}))["current_balance"] == 400
        # two people press Approve at the same moment: one wins, the wallet is debited once
        e2 = await spend(approve=False, amount=300)
        both = await asyncio.gather(*[server.cashbook_entry_approve(e2["id"], CashbookEntryApproval(approved=True), user=ADMIN)
                                      for _ in range(2)], return_exceptions=True)
        assert sum(isinstance(r, HTTPException) for r in both) == 1
        assert (await server.db.cashbooks.find_one({"id": "w1"}))["current_balance"] == 100
        e3 = await spend(approve=False, amount=300)
        with pytest.raises(HTTPException):                                     # strict: would overdraw
            await server.cashbook_entry_approve(e3["id"], CashbookEntryApproval(approved=True), user=ADMIN)
        assert (await server.db.cashbook_entries.find_one({"id": e3["id"]}))["status"] == "Pending"
    run(go())


def test_spend_date_links_and_receipt_required():
    async def go():
        await book("w1")
        await book("w-site", project_id="P-site")
        await server.db.projects.insert_one({"id": "p1", "tenant_id": "madio", "project_no": "ZZ-PRJ-1", "sale_id": "s1",
                                             "customer": "ZZ Anita", "division": "Furniture"})
        e = await spend(approve=False, date="2026-11-02", project_id="p1", amount=900)
        assert e["date"] == "2026-11-02" and e["sale_id"] == "s1" and e["division"] == "Furniture"
        with pytest.raises(HTTPException) as no_photo:                          # ₹900 ≥ the ₹500 policy limit, no photo
            await spend(approve=False, amount=900, receipt_url="")
        assert no_photo.value.status_code == 400 and "receipt" in no_photo.value.detail
        small = await spend(approve=False, amount=100)
        assert small["date"] == server._today()
        site = await spend("w-site", approve=False, amount=100)
        assert site["project_id"] == "P-site"                                  # a project wallet's spend is that project's
        with pytest.raises(HTTPException):
            await spend(approve=False, date="2999-01-01")
        with pytest.raises(HTTPException):
            await spend(approve=False, project_id="not-ours")
    run(go())


def test_deleting_an_entry_already_in_tally_warns():
    async def go():
        await book("w1")
        e = await spend()
        await server.db.cashbook_entries.update_one({"id": e["id"]}, {"$set": {"tally_push": {"status": "sent"}}})
        out = await server.delete_cashbook_entry(e["id"], user=ADMIN)
        assert "Tally" in out["tally_warning"]
        assert (await server.db.cashbooks.find_one({"id": "w1"}))["current_balance"] == 0
    run(go())


# ── statement ─────────────────────────────────────────────────────────────────────────────────────

def test_statement_works_back_from_the_wallet_balance():
    async def go():
        await book("w1", initial_balance=1000, current_balance=1000, imprest_limit=10000)
        await server.cashbook_top_up("w1", CashbookTopUp(amount=5000, date="2026-10-20"), user=ADMIN)
        await spend(date="2026-10-25", amount=300)
        await spend(date="2026-11-03", amount=400)
        await spend(date="2026-11-04", amount=250, category="Tea", receipt_url="data:image/jpeg;base64,AA")
        await spend(approve=False, date="2026-11-05", amount=700)
        await spend(date="2026-11-15", amount=100)                            # after the period
        await map_wallets()
        rep = await server.cashbook_statement(start="2026-11-01", end="2026-11-10", mask_other=False, user=ADMIN)
        w = rep["wallets"][0]
        assert (w["opening"], w["money_in"], w["money_out"], w["closing"]) == (5700, 0, 650, 5050)
        assert w["pending"] == 700 and w["pending_count"] == 1
        assert w["by_category"] == [{"category": "Fuel", "amount": 400}, {"category": "Tea", "amount": 250}]
        assert w["not_in_tally"] == 2 and w["in_tally"] is True
        assert w["top_up_needed"] == 10000 - 4950 and w["closing"] == 5050                             # limit − today's balance
        masked = await server.cashbook_statement(start="2026-11-01", end="2026-11-10", user=ADMIN)
        assert masked["wallets"][0]["closing"] is None and masked["wallets"][0]["pending_count"] == 1
        assert (await server.cashbook_statement(start="2026-11-01", end="2026-11-10", mask_other=False,
                                                user=OTHER))["wallets"] == []
        with pytest.raises(HTTPException):
            await server.cashbook_statement(start="2026-11-10", end="2026-11-01", user=ADMIN)
    run(go())


def test_statement_pure_open_period_uses_initial_balance():
    rep = petty_cash.statement([{"id": "b", "initial_balance": 50, "current_balance": 80}],
                               [{"cashbook_id": "b", "type": "CASH_IN", "amount": 30, "status": "Approved", "date": "2026-01-01"}],
                               "", "")
    assert rep["wallets"][0]["opening"] == 50 and rep["wallets"][0]["closing"] == 80


def test_sent_ledger_stays_skipped_and_cannot_move_to_another_wallet():
    async def go():
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        await book("w1")
        await book("w2", book_name="ZZ Other")
        await map_wallets()
        fuel = await spend(date="2026-11-02")
        await server.tally_petty_queue({"from": "2026-11-01"}, user=ADMIN)
        await server.tally_ingest({"kind": "cash_bank_ledgers", "company": "ZZ Co", "items": [
            {"name": "ZZ Petty Cash Ravi", "group": "Cash-in-Hand", "closing_balance": 0}]}, x_tally_key=key)
        with pytest.raises(HTTPException) as e:                               # mapped for w1: not to another wallet
            await server.tally_cash_ledger_link(server.TallyLedgerLink(ledger="ZZ Petty Cash Ravi", cashbook_id="w2"), user=ADMIN)
        assert e.value.status_code == 409
        # even if that ledger ends up on another wallet, the CRM's own voucher leg is never imported again
        await server.db.cashbooks.update_one({"id": "w2"}, {"$set": {"tally_ledger": "ZZ Petty Cash Ravi"}})
        back = [{"guid": "g-exp", "voucher_no": "8", "voucher_type": "Payment", "date": "20261102",
                 "remote_id": f"madio-crm:petty-expense:{fuel['id']}",
                 "entries": [{"ledger": "ZZ Conveyance", "amount": 400}, {"ledger": "ZZ Petty Cash Ravi", "amount": -400}]}]
        await server.tally_ingest({"kind": "money_vouchers", "items": back, "company": "ZZ Co"}, x_tally_key=key)
        assert await server.db.cashbook_entries.count_documents({"cashbook_id": "w2"}) == 0
    run(go())
