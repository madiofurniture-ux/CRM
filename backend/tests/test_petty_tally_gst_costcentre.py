"""Petty cash → Tally, decisions of 2026-12-08 (docs/PETTY_CASH.md "GST on a bill", "Project cost centres", "Deleted
after it reached Tally"): GST split only on a bill with a GSTIN, the project as a Tally cost centre, and a voucher
deleted in the CRM after it reached Tally flagged for the accountant (never changed in Tally automatically).
Synthetic data, in-memory database."""
import asyncio
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import finance_lineage as fl  # noqa: E402
import server  # noqa: E402
import tally  # noqa: E402
from models import CashbookEntryApproval, CashbookExpense  # noqa: E402

STRICT_ROLES = True
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}
CLERK = {"id": "u5", "tenant_id": "madio", "name": "Clerk", "role": "user", "username": "clerk", "role_id": "r-view"}
PETTY = {"default_expense_ledger": "ZZ Misc Expenses", "topup_source_ledger": "ZZ HDFC Bank",
         "input_cgst_ledger": "ZZ Input CGST", "input_sgst_ledger": "ZZ Input SGST", "input_igst_ledger": "ZZ Input IGST"}
GSTIN = "36ABCDE1234F1Z5"


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["petty_gst"]
    monkeypatch.setattr(server, "db", db)
    asyncio.run(db.roles.insert_one({"id": "r-view", "tenant_id": "madio", "name": "View",
                                     "permissions": [{"module": "cashbook", "view": True, "create": True, "edit": False,
                                                      "delete": False, "approve": False, "export": False, "scope": "all"}]}))
    asyncio.run(db.projects.insert_one(server.tenancy.stamp(
        {"id": "P1", "project_no": "PRJ-0012", "customer": "Anita Rao", "division": "Furniture"}, "projects", ADMIN)))
    asyncio.run(db.cashbooks.insert_one(server.tenancy.stamp(
        {"id": "w1", "book_name": "ZZ Ravi float", "initial_balance": 0, "current_balance": 5000, "status": "ACTIVE",
         "assigned_users": [], "project_id": "", "imprest_limit": 0, "strict_overdraft": False,
         "created_at": "2026-10-01T00:00:00+00:00"}, "cashbooks", ADMIN)))


def run(c):
    return asyncio.run(c)


async def spend(approve=True, user=ADMIN, **k):
    k.setdefault("receipt_url", "data:image/jpeg;base64,AA")
    e = await server.cashbook_expense("w1", CashbookExpense(**{"amount": 1180, "category": "Hardware",
                                                               "date": "2026-12-02", **k}), user=user)
    if approve:
        e = await server.cashbook_entry_approve(e["id"], CashbookEntryApproval(approved=True), user=ADMIN)
    return e


def legs(xml):
    v = ET.fromstring(xml).find(".//VOUCHER")
    return v, [(e.findtext("LEDGERNAME"), e.findtext("AMOUNT")) for e in v.findall("ALLLEDGERENTRIES.LIST")]


# ── GST on a bill ─────────────────────────────────────────────────────────────────────────────────

def test_gst_is_split_only_when_the_bill_has_a_gstin():
    m = tally.validate_petty_mapping(PETTY)
    e = {"id": "e1", "type": "CASH_OUT", "status": "Approved", "amount": 1180, "date": "2026-12-02",
         "vendor_gstin": GSTIN, "gst_amount": 180}
    v, rows = legs(tally.build_petty_expense_xml(e, "ZZ Petty", m))
    assert rows == [("ZZ Misc Expenses", "-1000.00"), ("ZZ Input CGST", "-90.00"), ("ZZ Input SGST", "-90.00"),
                    ("ZZ Petty", "1180.00")]
    assert v.findtext("PARTYGSTIN") == GSTIN
    rows = legs(tally.build_petty_expense_xml({**e, "gst_igst": True}, "ZZ Petty", m))[1]
    assert rows == [("ZZ Misc Expenses", "-1000.00"), ("ZZ Input IGST", "-180.00"), ("ZZ Petty", "1180.00")]
    # no GSTIN: the whole bill is expense, whatever GST was typed
    rows = legs(tally.build_petty_expense_xml({**e, "vendor_gstin": ""}, "ZZ Petty", m))[1]
    assert rows == [("ZZ Misc Expenses", "-1180.00"), ("ZZ Petty", "1180.00")]
    # GST but no input ledgers named: refused with a reason, not posted half-right
    with pytest.raises(ValueError):
        tally.build_petty_expense_xml(e, "ZZ Petty", tally.validate_petty_mapping({"default_expense_ledger": "X"}))


def test_spend_sheet_checks_gst_fields_and_pnl_counts_before_gst():
    async def go():
        with pytest.raises(HTTPException) as err:
            await spend(gst_amount=180)                                 # GST without the seller's GSTIN
        assert err.value.status_code == 400 and "GSTIN" in err.value.detail
        with pytest.raises(HTTPException):
            await spend(vendor_gstin="12345")                           # not a GSTIN
        with pytest.raises(HTTPException):
            await spend(vendor_gstin=GSTIN, gst_amount=1180)            # GST can't be the whole bill
        e = await spend(vendor_gstin=" 36abcde1234f1z5 ", gst_amount=180, bill_no="INV-77")
        assert e["vendor_gstin"] == GSTIN and e["gst_amount"] == 180 and e["bill_no"] == "INV-77"
        assert e["amount"] == 1180                                       # the wallet pays the whole bill
        assert fl.spend_cost(e) == 1000                                  # the P&L sees it before GST
        assert fl.spend_cost({**e, "vendor_gstin": ""}) == 1180
        assert (await server.db.cashbooks.find_one({"id": "w1"}))["current_balance"] == 5000 - 1180
        # a pending spend can be corrected, GST too
        p = await spend(approve=False, amount=590, user=CLERK)
        fixed = await server.cashbook_entry_edit(p["id"], CashbookExpense(amount=590, category="Hardware",
                                                 vendor_gstin=GSTIN, gst_amount=90, gst_igst=True,
                                                 receipt_url="data:image/jpeg;base64,AA"), user=CLERK)
        assert fixed["gst_amount"] == 90 and fixed["gst_igst"] is True
    run(go())


# ── Project cost centres ──────────────────────────────────────────────────────────────────────────

def test_cost_centre_name_and_master():
    assert tally.cost_centre_name({"project_no": "PRJ-0012", "customer": "Anita <Rao>"}) == "PRJ-0012 Anita Rao"
    assert tally.cost_centre_name(None) == ""
    root = ET.fromstring(tally.build_cost_centre_xml("PRJ-0012 Anita Rao", "ZZ Co"))
    cc = root.find(".//COSTCENTRE")
    assert cc.get("NAME") == "PRJ-0012 Anita Rao" and cc.findtext("CATEGORY") == "Primary Cost Category"


def test_project_spend_carries_its_cost_centre_and_the_master_goes_first():
    async def go():
        await server.set_petty_mapping({"mapping": {**PETTY, "wallet_ledgers": {"w1": "ZZ Petty"}}}, user=ADMIN)
        tagged = await spend(project_id="P1", amount=300)
        await spend(amount=200)                                          # overhead: no cost centre
        out = await server.tally_petty_queue({"from": "2026-12-01"}, user=ADMIN)
        assert out["counts"] == {"queued": 2}
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        items = (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"]
        kinds = [i["kind"] for i in items]
        assert kinds.index("cost_centre") < kinds.index("petty-expense")
        mine = next(i for i in items if f"petty-expense:{tagged['id']}" in i["xml"])
        node = ET.fromstring(mine["xml"]).find(".//ALLLEDGERENTRIES.LIST")
        alloc = node.find("CATEGORYALLOCATIONS.LIST")
        assert alloc.findtext("CATEGORY") == "Primary Cost Category"
        assert alloc.find("COSTCENTREALLOCATIONS.LIST").findtext("NAME") == "PRJ-0012 Anita Rao"
        assert alloc.find("COSTCENTREALLOCATIONS.LIST").findtext("AMOUNT") == "-300.00"
        other = next(i for i in items if i["kind"] == "petty-expense" and i is not mine)
        assert "COSTCENTRE" not in other["xml"]
        # Tally saying the cost centre already exists counts as done
        cc = next(i for i in items if i["kind"] == "cost_centre")
        assert (await server.tally_outbox_result(cc["id"], {"accepted": False, "message": "Cost Centre already exists"},
                                                 x_tally_key=key))["status"] == "sent"
        # switched off: no cost centre on the voucher
        await server.set_petty_mapping({"mapping": {**PETTY, "wallet_ledgers": {"w1": "ZZ Petty"},
                                                    "project_cost_centres": False}}, user=ADMIN)
        again = await server.tally_petty_queue({"ids": [tagged["id"]]}, user=ADMIN)
        assert again["counts"] == {"replaced": 1}
        row = await server.db.tally_outbox.find_one({"source_id": tagged["id"], "status": "pending"})
        assert "COSTCENTRE" not in row["xml"]
    run(go())


# ── Deleted after it reached Tally ────────────────────────────────────────────────────────────────

def test_deleted_spend_is_flagged_for_the_accountant_and_pending_ones_called_off():
    async def go():
        await server.set_petty_mapping({"mapping": {**PETTY, "wallet_ledgers": {"w1": "ZZ Petty"}}}, user=ADMIN)
        sent = await spend(amount=300, remark="ZZ cab")
        waiting = await spend(amount=200)
        await server.tally_petty_queue({"from": "2026-12-01"}, user=ADMIN)
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        items = (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"]
        first = next(i for i in items if f"petty-expense:{sent['id']}" in i["xml"])
        await server.tally_outbox_result(first["id"], {"accepted": True, "message": "Created 1"}, x_tally_key=key)

        out = await server.delete_cashbook_entry(sent["id"], user=ADMIN)
        assert "accountant" in out["tally_warning"]
        await server.delete_cashbook_entry(waiting["id"], user=ADMIN)
        called_off = await server.db.tally_outbox.find_one({"source_id": waiting["id"]})
        assert called_off["status"] == "cancelled"                       # never reaches Tally
        left = (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"]
        assert all(waiting["id"] not in i["xml"] for i in left)

        listed = await server.tally_petty_deleted(user=CLERK)
        assert listed["count"] == 1
        row = listed["items"][0]
        assert row["deleted_amount"] == 300 and row["deleted_remark"] == "ZZ cab" and row["deleted_by"] == "Admin"
        assert (await server.tally_petty_deleted(user=OTHER))["count"] == 0     # another company sees none
        with pytest.raises(HTTPException):
            await server.tally_petty_deleted_done(row["id"], {}, user=CLERK)    # needs Cashbook approve
        await server.tally_petty_deleted_done(row["id"], {"note": "cancelled vch 41"}, user=ADMIN)
        assert (await server.tally_petty_deleted(user=ADMIN))["count"] == 0
        with pytest.raises(HTTPException) as err:
            await server.tally_petty_deleted_done(row["id"], {}, user=ADMIN)
        assert err.value.status_code == 404
        # the outbox record itself stays: sent, as Tally answered
        assert (await server.db.tally_outbox.find_one({"id": row["id"]}))["status"] == "sent"
    run(go())


def test_a_voucher_collected_before_its_spend_was_deleted_is_listed_if_tally_takes_it():
    """Codex review on PR 90: the connector may already hold the XML when the spend is deleted. A late "accepted"
    puts it on the accountant's list; a late refusal leaves it cancelled, never retried."""
    async def go():
        await server.set_petty_mapping({"mapping": {**PETTY, "wallet_ledgers": {"w1": "ZZ Petty"}}}, user=ADMIN)
        a = await spend(amount=300, remark="ZZ late yes")
        b = await spend(amount=200, remark="ZZ late no")
        await server.tally_petty_queue({"from": "2026-12-01"}, user=ADMIN)
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        items = (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"]
        ia = next(i for i in items if f"petty-expense:{a['id']}" in i["xml"])
        ib = next(i for i in items if f"petty-expense:{b['id']}" in i["xml"])
        await server.delete_cashbook_entry(a["id"], user=ADMIN)
        await server.delete_cashbook_entry(b["id"], user=ADMIN)
        assert (await server.tally_outbox_result(ia["id"], {"accepted": True, "message": "Created 1"},
                                                 x_tally_key=key))["status"] == "sent"
        assert (await server.tally_outbox_result(ib["id"], {"accepted": False, "message": "busy"},
                                                 x_tally_key=key))["status"] == "cancelled"
        listed = (await server.tally_petty_deleted(user=ADMIN))["items"]
        assert [r["id"] for r in listed] == [ia["id"]] and listed[0]["deleted_remark"] == "ZZ late yes"
        assert (await server.db.tally_outbox.find_one({"id": ib["id"]}))["status"] == "cancelled"
        left = (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"]
        assert all(i["id"] != ib["id"] for i in left)
    run(go())
