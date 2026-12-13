"""Invoicing: server numbering per FY, money from payments not the form,
sale-linked invoices mirror the sale, IGST from place of supply."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402
from models import InvoiceCreate, PaymentCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["invoicing"])


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


create_inv = _route("/api/invoices", "POST")
update_inv = _route("/api/invoices/{item_id}", "PUT")
LINE = {"description": "Wardrobe", "qty": 1, "rate": 100000, "tax_pct": 18}


def run(c):
    return asyncio.run(c)


async def _get(inv_id, user=ADMIN):
    return await server.db.invoices.find_one(tenancy.scope({"id": inv_id}, "invoices", user), {"_id": 0})


def test_numbers_are_server_side_per_fy_and_unique():
    async def go():
        a = await create_inv(InvoiceCreate(date="2026-10-01", customer="A", line_items=[LINE]), user=ADMIN)
        b = await create_inv(InvoiceCreate(date="2026-10-02", customer="B", line_items=[LINE]), user=ADMIN)
        # A company with no office record yet numbers with the neutral INV prefix.
        assert a["invoice_no"] == "INV/26-27/0001" and b["invoice_no"] == "INV/26-27/0002"
        with pytest.raises(HTTPException) as e:
            await create_inv(InvoiceCreate(invoice_no=a["invoice_no"], date="2026-10-03", customer="C"), user=ADMIN)
        assert e.value.status_code == 409
        # Another tenant starts its own series.
        c = await create_inv(InvoiceCreate(date="2026-10-01", customer="X", line_items=[LINE]), user=OTHER)
        assert c["invoice_no"] == "INV/26-27/0001"
    run(go())


def test_paid_comes_from_payments_and_survives_edits():
    async def go():
        inv = await create_inv(InvoiceCreate(date="2026-10-01", customer="A", line_items=[LINE], paid=99999),
                               user=ADMIN)
        assert inv["paid"] == 0 and inv["balance"] == 118000
        pay = await server.create_payment(PaymentCreate(date="2026-10-02", amount=18000,
                                                        against_invoice_id=inv["id"]), user=ADMIN)
        assert (await _get(inv["id"]))["balance"] == 100000
        # An edit from a stale form can't wipe the payment or fake "Paid".
        out = await update_inv(inv["id"], {"notes": "x", "paid": 0, "balance": 0, "status": "Paid"}, user=ADMIN)
        assert out["paid"] == 18000 and out["balance"] == 100000 and out["status"] == "Sent"
        await server.create_payment(PaymentCreate(date="2026-10-03", amount=100000,
                                                  against_invoice_id=inv["id"]), user=ADMIN)
        assert (await _get(inv["id"]))["status"] == "Paid"
        await server.delete_payment(pay["id"], user=ADMIN)   # deleting reverses it on the invoice too
        after = await _get(inv["id"])
        assert after["paid"] == 100000 and after["balance"] == 18000 and after["status"] == "Sent"
    run(go())


def test_igst_follows_place_of_supply():
    async def go():
        inv = await create_inv(InvoiceCreate(date="2026-10-01", customer="A", place_of_supply="Karnataka",
                                             line_items=[LINE]), user=ADMIN)
        assert inv["is_igst"] and inv["igst"] == 18000 and inv["cgst"] == 0
        inv = await update_inv(inv["id"], {"place_of_supply": "Telangana"}, user=ADMIN)
        assert not inv["is_igst"] and inv["cgst"] == 9000 and inv["sgst"] == 9000
    run(go())


async def _sale_with_quote():
    db = server.db
    q = {"id": "Q1", "quote_no": "AF-1", "date": "2026-09-01", "customer": "Anita", "phone": "9876543210",
         "tax_pct": 18, "discount": 10000, "version": 1, "subtotal": 100000}
    await db.quotes.insert_one(tenancy.stamp(dict(q), "quotes", ADMIN))
    for i, (desc, w, h, rate) in enumerate((("Wardrobe", 10, 8, 1000), ("Loft", 5, 4, 1000))):
        await db.quote_lines.insert_one(tenancy.stamp(
            {"id": f"L{i}", "quote_id": "Q1", "version": 1, "description": desc, "w": w, "h": h,
             "qty": 1, "rate": rate, "created_at": f"2026-09-01T0{i}"}, "quote_lines", ADMIN))
    sale = {"id": "S1", "sale_no": "MF 001", "quote_id": "Q1", "customer": "Anita", "phone": "9876543210",
            "value": 118000, "paid": 0, "balance": 118000, "date": "2026-09-05"}
    await db.sales.insert_one(tenancy.stamp(dict(sale), "sales", ADMIN))
    await db.projects.insert_one(tenancy.stamp({"id": "P1", "sale_id": "S1", "site_address": "Kondapur"},
                                               "projects", ADMIN))


def test_invoice_from_sale_matches_the_quote_and_mirrors_sale_payments():
    async def go():
        await _sale_with_quote()
        inv = await server.invoice_from_sale("S1", user=ADMIN)
        # 100 sqft x 1000 = 1,00,000 less 10,000 discount = 90,000 + 18% GST = 1,06,200
        assert inv["subtotal"] == 90000 and inv["total"] == 106200
        assert inv["line_items"][0]["unit"] == "sqft" and inv["line_items"][0]["qty"] == 80
        assert (inv["sale_id"], inv["project_id"], inv["quote_id"]) == ("S1", "P1", "Q1")
        assert inv["billing_address"] == "Kondapur"
        assert (await server.invoice_from_sale("S1", user=ADMIN))["id"] == inv["id"]  # idempotent
        await server.create_payment(PaymentCreate(date="2026-10-01", amount=50000, against_sale_id="S1"), user=ADMIN)
        got = await _get(inv["id"])
        assert got["paid"] == 50000 and got["balance"] == 56200
        with pytest.raises(HTTPException):
            await server.invoice_from_sale("S1", user=OTHER)
    run(go())


def test_sale_linked_invoice_is_not_counted_twice_in_receivables():
    async def go():
        await _sale_with_quote()
        await server.invoice_from_sale("S1", user=ADMIN)
        out = await server.outstanding_report(user=ADMIN)
        assert out["invoice_outstanding"] == 0
    run(go())


def test_payment_state_rules():
    # A draft is never issued by a payment: it stays a Draft until someone issues it, then Paid follows the balance.
    assert lc.invoice_payment_state(1000, 1000, "Draft")["status"] == "Draft"
    assert lc.invoice_payment_state(1000, 1000, "Draft")["balance"] == 0
    assert lc.invoice_payment_state(1000, 1000, "Sent")["status"] == "Paid"
    assert lc.invoice_payment_state(1000, 0, "Paid")["status"] == "Sent"
    assert lc.invoice_payment_state(1000, 1000, "Cancelled")["status"] == "Cancelled"
    assert lc.invoice_payment_state(1000, 5000, "Sent")["balance"] == 0
    assert lc.next_invoice_no([{"invoice_no": "MAD/26-27/0009"}, {"invoice_no": "MAD/25-26/0040"}],
                              "MAD", "2026-27") == "MAD/26-27/0010"


def test_sale_without_lines_invoices_to_the_exact_sale_value():
    for value in (302900, 84500, 118000, 99999, 1, 2500000):
        lines = lc.invoice_lines_from_sale([], 0, 18, value, "As per order")
        out = lc.invoice_totals(lines, False)
        assert out["total"] == value and abs(out["round_off"]) < 0.5


def test_a_draft_invoice_stays_draft_when_its_order_is_paid_in_full():
    """Paying the order must not issue its draft tax invoice (that locks it, takes stock out and queues it for
    Tally): staff issue it on purpose, and only then does it read Paid."""
    async def go():
        await _sale_with_quote()
        inv = await server.invoice_from_sale("S1", user=ADMIN)
        assert inv["status"] == "Draft"
        sale = await server.db.sales.find_one({"id": "S1"}, {"_id": 0})
        await server.create_payment(PaymentCreate(date="2026-10-01", amount=sale["value"], against_sale_id="S1"),
                                    user=ADMIN)
        got = await _get(inv["id"])
        assert got["status"] == "Draft" and got["balance"] == 0
        issued = await update_inv(inv["id"], {"status": "Sent"}, user=ADMIN)
        assert issued["status"] == "Paid"
    run(go())


def test_no_money_in_against_a_cancelled_invoice_but_a_refund_is_fine():
    async def go():
        inv = await create_inv(InvoiceCreate(date="2026-10-01", customer="A", line_items=[LINE]), user=ADMIN)
        await update_inv(inv["id"], {"status": "Cancelled"}, user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await server.create_payment(PaymentCreate(date="2026-10-02", amount=1000, against_invoice_id=inv["id"]),
                                        user=ADMIN)
        assert e.value.status_code == 409
        await server.create_payment(PaymentCreate(date="2026-10-02", amount=1000, direction="Refund",
                                                  against_invoice_id=inv["id"]), user=ADMIN)
    run(go())


def test_no_money_in_against_a_cancelled_order():
    async def go():
        await _sale_with_quote()
        await server.db.sales.update_one({"id": "S1"}, {"$set": {"stage": "Cancelled"}})
        with pytest.raises(HTTPException) as e:
            await server.create_payment(PaymentCreate(date="2026-10-01", amount=500, against_sale_id="S1"), user=ADMIN)
        assert e.value.status_code == 409
        await server.db.sales.update_one({"id": "S1"}, {"$set": {"stage": "Confirmed", "status": "Cancelled"}})
        with pytest.raises(HTTPException) as e:          # an older record cancelled in its status
            await server.create_payment(PaymentCreate(date="2026-10-01", amount=500, against_sale_id="S1"), user=ADMIN)
        assert e.value.status_code == 409
    run(go())


def test_receipt_numbers_are_unique_even_at_the_same_moment():
    async def go():
        await _sale_with_quote()
        await asyncio.gather(*[
            server.create_payment(PaymentCreate(date="2026-10-01", amount=100, against_sale_id="S1"), user=ADMIN)
            for _ in range(5)])
        rows = await server.db.payments.find({}, {"_id": 0, "payment_id": 1}).to_list(None)
        nos = [r["payment_id"] for r in rows]
        assert len(nos) == 5 and len(set(nos)) == 5
        assert all(n.startswith(f"PY-{lc.yymm()}-") for n in nos)
    run(go())


def test_a_receipt_takes_its_orders_division():
    async def go():
        await _sale_with_quote()
        await server.db.sales.update_one({"id": "S1"}, {"$set": {"division": "MAP"}})
        await server.create_payment(PaymentCreate(date="2026-10-01", amount=100, against_sale_id="S1"), user=ADMIN)
        pay = await server.db.payments.find_one({"against_sale_id": "S1"}, {"_id": 0})
        assert pay["division"] == "MAP"
    run(go())


def test_outstanding_leaves_out_cancelled_orders_and_unissued_invoices():
    async def go():
        await server.db.sales.insert_many([
            tenancy.stamp({"id": "A", "sale_no": "SO-1", "date": "2026-10-01", "value": 1000, "balance": 1000,
                           "stage": "Confirmed"}, "sales", ADMIN),
            tenancy.stamp({"id": "B", "sale_no": "SO-2", "date": "2026-10-01", "value": 5000, "balance": 5000,
                           "stage": "Cancelled"}, "sales", ADMIN)])
        await server.db.invoices.insert_many([
            tenancy.stamp({"id": "I1", "invoice_no": "INV/1", "status": "Draft", "balance": 700}, "invoices", ADMIN),
            tenancy.stamp({"id": "I2", "invoice_no": "INV/2", "status": "Cancelled", "balance": 800}, "invoices", ADMIN),
            tenancy.stamp({"id": "I3", "invoice_no": "INV/3", "status": "Sent", "balance": 900}, "invoices", ADMIN)])
        out = await server.outstanding_report(user=ADMIN)
        assert out["sales_outstanding"] == 1000 and [s["id"] for s in out["outstanding_sales"]] == ["A"]
        assert out["invoice_outstanding"] == 900 and [i["id"] for i in out["outstanding_invoices"]] == ["I3"]
    run(go())
