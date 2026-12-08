"""Lead-to-Cash fix 4 (docs/LEAD_TO_CASH.md "Tally receipts reach the invoice"): a Tally receipt naming a CRM invoice
is linked to it and brings its order's balance down, or confirms a receipt already typed in the CRM (no second payment);
cancelling it in Tally takes it off. Credit notes go to Tally as Credit Note vouchers. The outbox hands each item to
one connector only. Synthetic data, in-memory database."""
import asyncio
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

import server  # noqa: E402
import tally  # noqa: E402
import tenancy  # noqa: E402
from models import InvoiceCreate, PaymentCreate  # noqa: E402

STRICT_ROLES = True
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
MAPPING = {"sales_ledger": "Sales", "sales_ledgers_by_rate": {"18": "Sales @18%"},
           "cgst_ledger": "Output CGST", "sgst_ledger": "Output SGST", "igst_ledger": "Output IGST",
           "round_off_ledger": "Round Off", "receipt_ledgers": {"UPI": "HDFC UPI"}, "default_receipt_ledger": "HDFC Bank"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["tally_l2c"]
    monkeypatch.setattr(server, "db", db)


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


async def setup():
    await server.set_tally_mapping({"mapping": MAPPING}, user=ADMIN)
    key = (await server.tally_connector_key_create(user=ADMIN))["key"]
    await server.db.sales.insert_one(tenancy.stamp({"id": "S1", "sale_no": "SO-1", "value": 118000, "paid": 0,
                                                    "balance": 118000, "status": "Confirmed", "customer": "ZZ Test",
                                                    "division": "Furniture"}, "sales", ADMIN))
    body = InvoiceCreate(date="2026-10-01", customer="ZZ Test", status="Sent", sale_id="S1", division="Furniture",
                         line_items=[{"description": "Wardrobe", "qty": 2, "rate": 50000, "tax_pct": 18}])
    inv = await _route("/api/invoices", "POST")(payload=body, user=ADMIN)
    return key, inv


def receipt(inv_no, *, guid="g1", amount="20000", date="20261005", cancelled=False):
    return {"guid": guid, "voucher_no": "R-9", "date": date, "party": "ZZ Test", "amount": amount, "mode": "UPI",
            "bill_refs": [{"name": inv_no, "amount": amount}], "cancelled": cancelled}


async def sale_paid():
    return (await server.db.sales.find_one({"id": "S1"}))["paid"]


def test_a_receipt_taken_only_in_tally_reaches_the_invoice_and_its_order():
    async def go():
        key, inv = await setup()
        res = await server.tally_ingest({"kind": "receipts", "items": [receipt(inv["invoice_no"])]}, x_tally_key=key)
        assert res["error_count"] == 0
        pay = await server.db.payments.find_one({"source": "tally"})
        assert pay["against_invoice_id"] == inv["id"] and pay["against_sale_id"] == "S1"
        assert pay["division"] == "Furniture"                                  # from the invoice, not a fixed name
        assert await sale_paid() == 20000
        # The same receipt again (a second sync) changes nothing.
        await server.tally_ingest({"kind": "receipts", "items": [receipt(inv["invoice_no"])]}, x_tally_key=key)
        assert await server.db.payments.count_documents({"source": "tally"}) == 1 and await sale_paid() == 20000
        # Edited in Tally: the order moves by the difference only.
        await server.tally_ingest({"kind": "receipts", "items": [receipt(inv["invoice_no"], amount="25000")]}, x_tally_key=key)
        assert await sale_paid() == 25000
        # Cancelled in Tally: the money comes off again.
        await server.tally_ingest({"kind": "receipts", "items": [receipt(inv["invoice_no"], amount="25000", cancelled=True)]},
                                  x_tally_key=key)
        assert await server.db.payments.count_documents({"source": "tally"}) == 0 and await sale_paid() == 0
    run(go())


def test_a_receipt_already_typed_in_the_crm_is_confirmed_not_counted_twice():
    async def go():
        key, inv = await setup()
        crm = await server.create_payment(PaymentCreate(date="2026-10-04", amount=20000, mode="UPI",
                                                        against_invoice_id=inv["id"]), user=ADMIN)
        paid_before = await sale_paid()
        await server.tally_ingest({"kind": "receipts", "items": [receipt(inv["invoice_no"])]}, x_tally_key=key)
        assert await server.db.payments.count_documents({"source": "tally"}) == 0
        assert await sale_paid() == paid_before
        row = await server.db.payments.find_one({"id": crm["id"]})
        assert row["tally_confirmed_row_key"] == "g1#0"
        # A different amount, or a date far off, is not the same money.
        await server.tally_ingest({"kind": "receipts", "items": [receipt(inv["invoice_no"], guid="g2", amount="5000")]},
                                  x_tally_key=key)
        assert await server.db.payments.count_documents({"source": "tally"}) == 1
        # Cancelling the matched one in Tally clears the confirmation and leaves the CRM receipt alone.
        await server.tally_ingest({"kind": "receipts", "items": [receipt(inv["invoice_no"], cancelled=True)]}, x_tally_key=key)
        row = await server.db.payments.find_one({"id": crm["id"]})
        assert row["tally_confirmed_row_key"] == "" and row["amount"] == 20000
    run(go())


def test_a_credit_note_voucher_mirrors_the_invoice_and_balances():
    m = tally.validate_mapping(MAPPING)
    assert m["credit_note_voucher_type"] == "Credit Note"
    note = {"id": "cn1", "credit_note_no": "CN/26-27/0001", "invoice_no": "INV/26-27/0001", "date": "2026-10-09",
            "customer": "ZZ Test", "line_items": [{"description": "Wardrobe", "qty": 1, "rate": 50000, "tax_pct": 18}],
            "subtotal": 50000, "cgst": 4500, "sgst": 4500, "igst": 0, "round_off": 0, "total": 59000, "reason": "Damaged"}
    v = ET.fromstring(tally.build_credit_note_xml(note, m, "MADIO")).find(".//VOUCHER")
    assert v.get("REMOTEID") == "madio-crm:credit_note:cn1" and v.get("VCHTYPE") == "Credit Note"
    rows = [(e.findtext("LEDGERNAME"), e.findtext("AMOUNT"), e.findtext("ISDEEMEDPOSITIVE"))
            for e in v.findall("ALLLEDGERENTRIES.LIST")]
    assert rows[0] == ("ZZ Test", "59000.00", "No")                             # customer credited
    assert ("Sales @18%", "-50000.00", "Yes") in rows and ("Output CGST", "-4500.00", "Yes") in rows
    party = v.find("ALLLEDGERENTRIES.LIST")
    assert party.findtext("BILLALLOCATIONS.LIST/NAME") == "INV/26-27/0001"
    assert party.findtext("BILLALLOCATIONS.LIST/BILLTYPE") == "Agst Ref"
    for ro in (0.4, -0.4):
        tally.build_credit_note_xml({**note, "round_off": ro, "total": 59000 + ro}, m)   # balances both ways
    with pytest.raises(ValueError, match="does not balance"):
        tally.build_credit_note_xml({**note, "total": 60000}, m)


def test_credit_notes_are_queued_after_their_invoice_and_marked_when_sent():
    async def go():
        key, inv = await setup()
        note = await _route("/api/invoices/{invoice_id}/credit-notes", "POST")(
            invoice_id=inv["id"], body=server.CreditNoteIn(reason="Damaged", lines=[{"line_index": 0, "qty": 1}]),
            user=ADMIN)
        await server.tally_outbox_queue({"kind": "invoice", "ids": [inv["id"]]}, user=ADMIN)
        out = await server.tally_outbox_queue({"kind": "credit_note", "ids": [note["id"]]}, user=ADMIN)
        assert out["counts"] == {"queued": 1}
        items = (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"]
        assert [i["kind"] for i in items] == ["ledger", "invoice", "credit_note"]
        cn = items[-1]
        await server.tally_outbox_result(cn["id"], {"accepted": True, "message": "Created"}, x_tally_key=key)
        assert (await server.db.credit_notes.find_one({"id": note["id"]}))["tally_push"]["status"] == "sent"
    run(go())


def test_two_connectors_asking_at_once_never_get_the_same_item():
    async def go():
        key, inv = await setup()
        await server.tally_outbox_queue({"kind": "invoice", "ids": [inv["id"]]}, user=ADMIN)
        a, b = await asyncio.gather(server.tally_outbox_collect(limit=50, x_tally_key=key),
                                    server.tally_outbox_collect(limit=50, x_tally_key=key))
        ids_a = {i["id"] for i in a["items"]}
        ids_b = {i["id"] for i in b["items"]}
        assert not ids_a & ids_b and len(ids_a | ids_b) == 2
    run(go())


def test_a_credit_note_queued_alone_takes_its_invoice_and_waits_for_it():
    async def go():
        key, inv = await setup()
        note = await _route("/api/invoices/{invoice_id}/credit-notes", "POST")(
            invoice_id=inv["id"], body=server.CreditNoteIn(reason="Damaged", lines=[{"line_index": 0, "qty": 1}]),
            user=ADMIN)
        out = await server.tally_outbox_queue({"kind": "credit_note", "ids": [note["id"]]}, user=ADMIN)
        assert out["counts"] == {"queued": 1}
        kinds = sorted(r["kind"] for r in await server.db.tally_outbox.find({}, {"_id": 0, "kind": 1}).to_list(10))
        assert kinds == ["credit_note", "invoice", "ledger"]            # the invoice was queued too
        first = (await server.tally_outbox_collect(limit=2, x_tally_key=key))["items"]
        assert [i["kind"] for i in first] == ["ledger", "invoice"]
        for it in first:                                                 # the invoice fails in Tally
            await server.tally_outbox_result(it["id"], {"accepted": it["kind"] == "ledger", "message": "x"},
                                             x_tally_key=key)
        assert (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"] == []   # credit note held
        inv_item = next(i for i in first if i["kind"] == "invoice")
        await server.tally_outbox_retry(inv_item["id"], user=ADMIN)
        again = (await server.tally_outbox_collect(limit=50, x_tally_key=key))["items"]
        assert [i["kind"] for i in again] == ["invoice", "credit_note"]  # in the same batch, invoice first
    run(go())
