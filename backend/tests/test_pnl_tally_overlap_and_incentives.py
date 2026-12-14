"""Money counted once: a wallet's own entries and Tally's vouchers for the same days (finance_lineage.tally_overlap),
bank-to-petty-cash Payments as transfers, and one incentive per sale (deal won or money in, never both).
Synthetic data."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import finance_lineage as fl  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

T = "acme"
ADMIN = {"id": "u1", "tenant_id": T, "name": "Admin", "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["pnl_overlap_test"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def run(c):
    return asyncio.run(c)


async def _put(db, coll, docs):
    for d in docs:
        await db[coll].insert_one(tenancy.stamp(dict(d), coll, ADMIN))


def _e(id_, book, amount, day, **kw):
    return {"id": id_, "cashbook_id": book, "type": "CASH_OUT", "status": "Approved", "amount": amount,
            "category": kw.pop("category", "Rent"), "date": day, "approved_at": f"{day}T10:00:00+05:30", **kw}


# ── the rule itself ───────────────────────────────────────────────────────────────────────────────────────────────
def test_tally_overlap_rule():
    books = [{"id": "bt", "tally_ledger": "HDFC Bank"}, {"id": "gk", "tally_ledger": ""}]
    entries = [
        _e("old", "bt", 9000, "2026-09-20", entry_person="Go-live import"),       # before Tally's first day: kept
        _e("dup", "bt", 20000, "2026-11-10", entry_person="Go-live import"),      # Tally sends the same rent: out
        _e("t1", "bt", 20000, "2026-11-10", source="tally", tally_party="ZZ Landlord"),
        _e("t0", "bt", 500, "2026-11-01", source="tally", tally_party="Bank Charges"),
        _e("gk1", "gk", 700, "2026-11-12", category="Fuel"),                       # CRM-only wallet: kept
        _e("t2", "bt", 15000, "2026-11-11", source="tally", tally_party="GK Petty Cash"),  # bank -> petty: out
    ]
    kept, out = fl.tally_overlap(entries, books, {"HDFC Bank", "GK Petty Cash"})
    assert {e["id"] for e in kept} == {"old", "t1", "t0", "gk1"}
    assert {e["id"] for e in out} == {"dup", "t2"}
    # nothing linked, nothing known: every entry counts as before
    kept, out = fl.tally_overlap(entries, [{"id": "bt"}, {"id": "gk"}])
    assert len(kept) == len(entries) and out == []
    s = fl.overlap_summary([e for e in entries if e["id"] in ("dup", "t2")], date(2026, 11, 1), date(2026, 11, 30))
    assert s == {"entries": 2, "amount": 35000.0}
    assert fl.overlap_summary(out, date(2026, 12, 1), date(2026, 12, 31)) == {"entries": 0, "amount": 0.0}


# ── the Company P&L ───────────────────────────────────────────────────────────────────────────────────────────────
def test_company_pnl_counts_a_bank_payment_once(db):
    async def go():
        await _put(db, "cashbooks", [{"id": "bt", "book_name": "Bank Transfer", "status": "ACTIVE",
                                      "tally_ledger": "HDFC Bank", "project_id": ""}])
        await _put(db, "tally_cash_ledgers", [{"name": "HDFC Bank", "group": "Bank Accounts", "balance": 1},
                                              {"name": "GK Petty Cash", "group": "Cash-in-Hand", "balance": 1}])
        await _put(db, "cashbook_entries", [
            _e("old", "bt", 9000, "2026-10-05", entry_person="Go-live import"),
            _e("dup", "bt", 20000, "2026-11-10", entry_person="Go-live import"),
            _e("t1", "bt", 20000, "2026-11-10", source="tally", tally_party="ZZ Landlord", category="Payment"),
            _e("t2", "bt", 15000, "2026-11-11", source="tally", tally_party="GK Petty Cash", category="Payment"),
        ])
        out = await server.company_pnl(start="2026-10-01", end="2026-11-30", mask_other=False, user=ADMIN)
        # 9,000 from October's Daily Book + Tally's 20,000 rent; not the copy, not the move to petty cash
        assert out["statement"]["overheads"] == 29000
        assert out["tally_overlap"] == {"entries": 2, "amount": 35000.0}
        masked = await server.company_pnl(start="2026-10-01", end="2026-11-30", user=ADMIN)
        assert masked["tally_overlap"] is None
    run(go())


def test_bank_to_petty_cash_payment_comes_in_as_a_transfer(db):
    async def go():
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        await _put(db, "cashbooks", [{"id": "bt", "book_name": "Bank Transfer", "status": "ACTIVE", "current_balance": 0}])
        await server.tally_ingest({"kind": "cash_bank_ledgers", "company": "ZZ", "items": [
            {"name": "HDFC Bank", "group": "Bank Accounts", "closing_balance": 100000},
            {"name": "GK Petty Cash", "group": "Cash-in-Hand", "closing_balance": 2000}]}, x_tally_key=key)
        await server.tally_cash_ledger_link(server.TallyLedgerLink(ledger="HDFC Bank", cashbook_id="bt"), user=ADMIN)
        topup = {"guid": "p-7", "voucher_no": "31", "voucher_type": "Payment", "date": "20261111",
                 "entries": [{"ledger": "HDFC Bank", "amount": -15000}, {"ledger": "GK Petty Cash", "amount": 15000}]}
        rent = {"guid": "p-8", "voucher_no": "32", "voucher_type": "Payment", "date": "20261112",
                "entries": [{"ledger": "HDFC Bank", "amount": -20000}, {"ledger": "ZZ Rent", "amount": 20000}]}
        out = await server.tally_ingest({"kind": "money_vouchers", "company": "ZZ", "items": [topup, rent]},
                                        x_tally_key=key)
        assert out["created"] == 2 and not out["errors"]
        rows = {e["tally_key"]: e for e in await db.cashbook_entries.find({}, {"_id": 0}).to_list(10)}
        assert rows["p-7#HDFC Bank"]["category"] == "Transfer" and rows["p-7#HDFC Bank"]["pnl_exclude"] is True
        assert rows["p-8#HDFC Bank"]["category"] == "Payment" and rows["p-8#HDFC Bank"]["pnl_exclude"] is False
    run(go())


# ── incentives: one sale, one incentive ───────────────────────────────────────────────────────────────────────────
async def _seed_sales(db):
    await _put(db, "sales", [
        {"id": "S1", "sale_no": "S-1", "quote_id": "Q1", "by_user": "Ravi", "division": "Furniture", "value": 100000},
        {"id": "S2", "sale_no": "S-2", "quote_id": "Q2", "by_user": "Ravi", "division": "Furniture", "value": 50000},
    ])
    await _put(db, "projects", [{"id": "P1", "sale_id": "S1", "quote_id": "Q1", "division": "Furniture"}])
    # S1 was won through the CRM: its incentive was made then (Earned)
    await _put(db, "commission_payouts", [{"id": "won1", "period": "2026-10", "payee": "Ravi", "payee_type": "user",
                                           "division": "Furniture", "base_amount": 100000, "rate_pct": 1,
                                           "commission_amount": 1000, "status": "Earned", "project_id": "P1",
                                           "quote_id": "Q1"}])
    await _put(db, "commission_rules", [{"id": "r1", "payee_type": "user", "payee": "", "division": "",
                                         "rate_pct": 2, "active": True}])
    await _put(db, "payments", [
        {"id": "pay1", "direction": "In", "date": "2026-11-05", "amount": 60000, "against_sale_id": "S1"},
        {"id": "pay2", "direction": "In", "date": "2026-11-06", "amount": 50000, "against_sale_id": "S2"},
    ])


def test_money_in_does_not_pay_again_for_a_deal_won_incentive(db):
    async def go():
        await _seed_sales(db)
        rows = await server.analytics_commissions(period="2026-11", user=ADMIN)
        ravi = [r for r in rows if r["payee"] == "Ravi"]
        # only S2's 50,000 (no deal-won incentive); S1's 60,000 is already paid for by "won1"
        assert len(ravi) == 1 and ravi[0]["base_amount"] == 50000 and ravi[0]["commission_amount"] == 1000
    run(go())


def test_a_month_is_approved_once(db):
    async def go():
        await _seed_sales(db)
        row = (await server.analytics_commissions(period="2026-11", user=ADMIN))[0]
        first = await server.approve_commission({**row, "period": "2026-11"}, user=ADMIN)
        assert first["status"] == "Approved"
        with pytest.raises(HTTPException) as e:
            await server.approve_commission({**row, "period": "2026-11"}, user=ADMIN)
        assert e.value.status_code == 409
        assert await db.commission_payouts.count_documents({"period": "2026-11"}) == 1
        # the screen now shows the approved row, frozen
        again = await server.analytics_commissions(period="2026-11", user=ADMIN)
        assert [r["id"] for r in again] == [first["id"]]
    run(go())


def test_two_approvals_at_once_still_pay_once(db, monkeypatch):
    async def go():
        await _seed_sales(db)
        row = (await server.analytics_commissions(period="2026-11", user=ADMIN))[0]
        first = await server.approve_commission({**row, "period": "2026-11"}, user=ADMIN)
        # the second request read before the first one wrote: its lookup finds nothing
        real = db.commission_payouts.find_one

        async def missed(q, *a, **k):
            return None if "payee" in q else await real(q, *a, **k)
        monkeypatch.setattr(db.commission_payouts, "find_one", missed)
        with pytest.raises(HTTPException) as e:
            await server.approve_commission({**row, "period": "2026-11"}, user=ADMIN)
        assert e.value.status_code == 409 and first["status"] == "Approved"
        assert await db.commission_payouts.count_documents({"period": "2026-11"}) == 1
    run(go())


def test_a_won_deal_pays_the_rep_when_money_comes_in(db):
    async def go():
        await _put(db, "projects", [{"id": "P9", "sale_id": "S9", "value": 200000, "division": "Furniture",
                                     "customer": "ZZ", "project_no": "PR-9"}])
        await _put(db, "architects", [{"id": "A1", "name": "Ar. Test"}])
        project = {"id": "P9", "value": 200000, "division": "Furniture", "architect_id": "A1"}
        await server._provision_project_wallet_and_incentives(project, {"id": "Q9", "by_user": "Ravi"}, ADMIN)
        made = await db.commission_payouts.find({}, {"_id": 0}).to_list(10)
        assert [p["payee_type"] for p in made] == ["architect"]          # the rep's waits for the money
        await _put(db, "sales", [{"id": "S9", "quote_id": "Q9", "by_user": "Ravi", "division": "Furniture"}])
        await _put(db, "payments", [{"id": "pay9", "direction": "In", "date": "2026-12-03", "amount": 80000,
                                     "against_sale_id": "S9"}])
        rows = [r for r in await server.analytics_commissions(period="2026-12", user=ADMIN) if r["payee"] == "Ravi"]
        # no rule of his own: the same 2% a won deal used to pay
        assert len(rows) == 1 and rows[0]["base_amount"] == 80000 and rows[0]["commission_amount"] == 1600
        assert rows[0]["status"] == "Draft"
    run(go())
