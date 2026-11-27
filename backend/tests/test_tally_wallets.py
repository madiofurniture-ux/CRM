"""Wallets follow Tally (docs/TALLY_CONNECTOR.md "Wallets"): cash / bank ledgers linked to Cashbook wallets take
their balance from Tally and their entries from Payment / Receipt / Contra vouchers; supplier payments whose bill
names a PO are recorded against it; the CRM can't write a Tally wallet twice. Synthetic data."""
import asyncio
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools" / "tally_connector"))

import madio_tally_connector as tc  # noqa: E402
import server  # noqa: E402
import tally_import as ti  # noqa: E402
from models import CashbookEntryCreate, CashbookTopUp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["tally_wallets"])


def run(c):
    return asyncio.run(c)


async def ingest(key, kind, items):
    return await server.tally_ingest({"kind": kind, "items": items, "company": "ZZ Co"}, x_tally_key=key)


PAY = {"guid": "p-1", "voucher_no": "12", "voucher_type": "Payment", "date": "20261105", "narration": "ZZ steel",
       "entries": [{"ledger": "HDFC Bank", "amount": -50000},
                   {"ledger": "ZZ Steel Works", "amount": 50000, "bill_refs": [{"name": "INV-77"}]}]}
FUEL = {"guid": "p-2", "voucher_no": "13", "voucher_type": "Payment", "date": "20261106",
        "entries": [{"ledger": "Cash", "amount": -800}, {"ledger": "Fuel Expenses", "amount": 800}]}
RCPT = {"guid": "r-1", "voucher_no": "4", "voucher_type": "Receipt", "date": "20261107",
        "entries": [{"ledger": "HDFC Bank", "amount": 120000}, {"ledger": "ZZ Anita Rao", "amount": -120000}]}
CONTRA = {"guid": "c-1", "voucher_no": "2", "voucher_type": "Contra", "date": "20261108",
          "entries": [{"ledger": "Cash", "amount": 5000}, {"ledger": "HDFC Bank", "amount": -5000}]}


def test_cash_moves_rules():
    v = ti.money_voucher(CONTRA)
    moves = ti.cash_moves(v, {"Cash": "b-cash", "HDFC Bank": "b-hdfc"})
    assert {(m["cashbook_id"], m["type"], m["amount"], m["party_is_wallet"]) for m in moves} == {
        ("b-cash", "CASH_IN", 5000, True), ("b-hdfc", "CASH_OUT", 5000, True)}
    pay = ti.cash_moves(ti.money_voucher(PAY), {"HDFC Bank": "b-hdfc"})
    assert pay == [{"cashbook_id": "b-hdfc", "ledger": "HDFC Bank", "key": "p-1#HDFC Bank", "type": "CASH_OUT",
                    "amount": 50000, "party": "ZZ Steel Works", "party_is_wallet": False, "bill_refs": ["INV-77"],
                    "kind": "payment"}]
    with pytest.raises(ValueError):
        ti.money_voucher({**PAY, "voucher_type": "Sales"})


def test_wallets_follow_tally_end_to_end():
    async def go():
        db = server.db
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        await db.cashbooks.insert_one({"id": "w-old", "tenant_id": "madio", "book_name": "B.T", "current_balance": 10,
                                       "initial_balance": 10, "status": "ACTIVE"})
        await db.purchase_orders.insert_one({"id": "po1", "tenant_id": "madio", "po_no": "AF/26-27/180",
                                             "vendor_id": "v1", "vendor_invoices": [{"invoice_no": "inv-77"}]})
        led = await ingest(key, "cash_bank_ledgers", [{"name": "HDFC Bank", "group": "Bank Accounts", "closing_balance": 245000},
                                                      {"name": "Cash", "group": "Cash-in-Hand", "closing_balance": 12000}])
        assert led["skipped"] == 2                                   # not linked yet: listed, nothing changed
        early = await ingest(key, "money_vouchers", [PAY])
        assert early["created"] == 0 and "not linked" in early["errors"][-1]
        ledgers = await server.tally_cash_ledgers(user=ADMIN)
        assert [l["name"] for l in ledgers["ledgers"]] == ["Cash", "HDFC Bank"] and ledgers["ledgers"][0]["wallet"] is None
        # link HDFC to the existing B.T wallet, and make a new wallet for Cash
        bt = await server.tally_cash_ledger_link(server.TallyLedgerLink(ledger="HDFC Bank", cashbook_id="w-old"), user=ADMIN)
        assert bt["current_balance"] == 245000 and bt["tally_ledger"] == "HDFC Bank"
        cash = await server.tally_cash_ledger_link(server.TallyLedgerLink(ledger="Cash", create=True), user=ADMIN)
        assert cash["book_name"] == "Cash" and cash["current_balance"] == 12000
        out = await ingest(key, "money_vouchers", [PAY, FUEL, RCPT, CONTRA])
        assert out["created"] == 5 and not out["errors"]
        rows = {(e["tally_key"]): e for e in await db.cashbook_entries.find({}, {"_id": 0}).to_list(20)}
        steel = rows["p-1#HDFC Bank"]
        assert (steel["type"], steel["amount"], steel["purchase_order_id"], steel["category"]) == ("CASH_OUT", 50000, "po1", "Vendor payment")
        fuel = rows["p-2#Cash"]
        assert fuel["pnl_exclude"] is False and not fuel["purchase_order_id"] and fuel["date"] == "2026-11-06"
        assert rows["r-1#HDFC Bank"]["type"] == "CASH_IN" and rows["c-1#Cash"]["pnl_exclude"] is True
        po = await server.purchase_order_payments("po1", user=ADMIN)
        assert po["paid"] == 50000
        # re-sending updates in place; a cancelled voucher takes its entries out
        again = await ingest(key, "money_vouchers", [PAY, {**CONTRA, "cancelled": True}])
        assert again["created"] == 0
        assert await db.cashbook_entries.count_documents({"tally_key": {"$regex": "^c-1#"}}) == 0
        # balances follow Tally's ledger
        await ingest(key, "cash_bank_ledgers", [{"name": "HDFC Bank", "group": "Bank Accounts", "closing_balance": 199000}])
        assert (await db.cashbooks.find_one({"id": "w-old"}))["current_balance"] == 199000
        # the CRM can't write a Tally wallet, nor delete a Tally entry
        with pytest.raises(HTTPException) as e:
            await server.create_cashbook_entry("w-old", CashbookEntryCreate(cashbook_id="w-old", type="CASH_OUT", amount=5), user=ADMIN)
        assert e.value.status_code == 409
        with pytest.raises(HTTPException):
            await server.cashbook_top_up("w-old", CashbookTopUp(amount=5), user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await server.delete_cashbook_entry(steel["id"], user=ADMIN)
        assert e.value.status_code == 409
        # another company sees none of it and can't link our ledgers
        assert (await server.tally_cash_ledgers(user=OTHER))["ledgers"] == []
        with pytest.raises(HTTPException):
            await server.tally_cash_ledger_link(server.TallyLedgerLink(ledger="Cash", create=True), user=OTHER)
        # unlinking hands the wallet back to the CRM
        await server.tally_cash_ledger_link(server.TallyLedgerLink(ledger="HDFC Bank"), user=ADMIN)
        assert not (await db.cashbooks.find_one({"id": "w-old"})).get("tally_ledger")
    run(go())


MONEY_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<VOUCHER VCHTYPE="Payment" REMOTEID=""><GUID>p-9</GUID><VOUCHERNUMBER>21</VOUCHERNUMBER><DATE>20261110</DATE>
<VOUCHERTYPENAME>Payment</VOUCHERTYPENAME><ISCANCELLED>No</ISCANCELLED><NARRATION>steel</NARRATION>
<ALLLEDGERENTRIES.LIST><LEDGERNAME>ZZ Steel Works</LEDGERNAME><AMOUNT>-25000.00</AMOUNT>
 <BILLALLOCATIONS.LIST><NAME>INV-77</NAME><BILLTYPE>Agst Ref</BILLTYPE><AMOUNT>-25000.00</AMOUNT></BILLALLOCATIONS.LIST>
</ALLLEDGERENTRIES.LIST>
<ALLLEDGERENTRIES.LIST><LEDGERNAME>HDFC Bank</LEDGERNAME><AMOUNT>25000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
</VOUCHER></COLLECTION></DATA></BODY></ENVELOPE>"""


def test_connector_reads_money_vouchers_and_upgrades_old_settings(tmp_path):
    v = tc.parse_money(ET.fromstring(MONEY_XML))[0]
    assert v["voucher_type"] == "Payment" and v["entries"] == [
        {"ledger": "ZZ Steel Works", "amount": 25000.0, "bill_refs": [{"name": "INV-77"}]},
        {"ledger": "HDFC Bank", "amount": -25000.0, "bill_refs": []}]
    assert "IsContra" in tc.money_request("ZZ Co", __import__("datetime").date(2026, 11, 1), __import__("datetime").date(2026, 11, 18))
    ini = tmp_path / "t.ini"
    ini.write_text("[connector]\ncrm_url = https://x.onrender.com\nconnector_key = mtc_abc\n"
                   "kinds = stock_items,ledgers,sales_vouchers,receipts,vendor_ledgers,purchase_vouchers\n")
    s = tc.load_settings(ini)
    assert "money_vouchers" in s["kinds"] and "cash_bank_ledgers" in s["kinds"] and "Bank Accounts" in s["cash_groups"]
    ini.write_text("[connector]\ncrm_url = https://x.onrender.com\nconnector_key = mtc_abc\nkinds = stock_items\n")
    assert tc.load_settings(ini)["kinds"] == ["stock_items"]          # a deliberate choice is kept


def test_payment_for_a_partner_invoice_loaded_without_a_po_is_not_counted_twice():
    """A supplier payment whose bill names a partner invoice loaded on MAP Materials (no CRM PO) is a Vendor payment
    against that invoice, left out of the Company P&L (the invoice is the cost there)."""
    async def go():
        db = server.db
        key = (await server.tally_connector_key_create(user=ADMIN))["key"]
        await db.cashbooks.insert_one({"id": "w-hdfc", "tenant_id": "madio", "book_name": "HDFC", "current_balance": 0,
                                       "initial_balance": 0, "status": "ACTIVE"})
        await db.material_receipts.insert_one({"id": "mr1", "tenant_id": "madio", "invoice_no": "AHF/3794",
                                               "vendor_id": "vh", "status": "Received", "purchase_order_id": ""})
        await db.material_receipts.insert_one({"id": "mr2", "tenant_id": "studio", "invoice_no": "AHF/3830",
                                               "vendor_id": "vx", "status": "Received"})
        await ingest(key, "cash_bank_ledgers", [{"name": "HDFC Bank", "group": "Bank Accounts", "closing_balance": 0}])
        await server.tally_cash_ledger_link(server.TallyLedgerLink(ledger="HDFC Bank", cashbook_id="w-hdfc"), user=ADMIN)
        pay = {"guid": "p-h", "voucher_no": "31", "voucher_type": "Payment", "date": "20261125",
               "entries": [{"ledger": "HDFC Bank", "amount": -11800},
                           {"ledger": "Heuristic", "amount": 11800, "bill_refs": [{"name": "ahf/3794"}]}]}
        other = {**pay, "guid": "p-x", "voucher_no": "32",
                 "entries": [{"ledger": "HDFC Bank", "amount": -500},
                             {"ledger": "Heuristic", "amount": 500, "bill_refs": [{"name": "AHF/3830"}]}]}
        await ingest(key, "money_vouchers", [pay, other])
        rows = {e["tally_key"]: e for e in await db.cashbook_entries.find({}, {"_id": 0}).to_list(10)}
        h = rows["p-h#HDFC Bank"]
        assert (h["category"], h["material_receipt_id"], h["vendor_id"]) == ("Vendor payment", "mr1", "vh")
        x = rows["p-x#HDFC Bank"]                                   # another company's invoice: not matched
        assert not x["material_receipt_id"] and x["category"] == "Payment"
    run(go())
