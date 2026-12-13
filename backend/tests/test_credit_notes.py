"""Credit notes / sales returns, issued invoices locked, sales records that can't be deleted, and the recycle bin
(docs/CREDIT_NOTES.md, docs/RECYCLE_BIN.md)."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import credit_notes as cn  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402
from models import InvoiceCreate, PaymentCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["credit_notes"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


create_inv = _route("/api/invoices", "POST")
update_inv = _route("/api/invoices/{item_id}", "PUT")
delete_inv = _route("/api/invoices/{item_id}", "DELETE")
update_sale = _route("/api/sales/{item_id}", "PUT")
delete_sale = _route("/api/sales/{item_id}", "DELETE")
delete_quote = _route("/api/quotes/{item_id}", "DELETE")
delete_lead = _route("/api/leads/{item_id}", "DELETE")


def body(lines, reason="Goods returned", **kw):
    return server.CreditNoteIn(reason=reason, lines=[server.CreditNoteLineIn(**l) for l in lines], **kw)


async def _item(sku="WR-1", qty=10):
    await server.db.inventory.insert_one(tenancy.stamp(
        {"id": f"i-{sku}", "sku": sku, "name": "Wardrobe", "qty": qty, "cost": 30000, "mrp": 50000, "hsn": "9403",
         "gst_pct": 18, "unit": "pcs"}, "inventory", ADMIN))


async def _qty(sku="WR-1"):
    return (await server.db.inventory.find_one({"sku": sku, "tenant_id": "madio"}))["qty"]


async def _get(coll, rid, user=ADMIN):
    return await server.db[coll].find_one(tenancy.scope({"id": rid}, coll, user), {"_id": 0})


async def _sold_and_invoiced(qty=2):
    """Quote for `qty` wardrobes at 50,000 + 18% → order → invoice issued (stock out)."""
    await _item()
    await server.db.quotes.insert_one(tenancy.stamp(
        {"id": "Q1", "quote_no": "AF-1", "date": "2026-10-01", "customer": "Anita", "phone": "9876543210",
         "tax_pct": 18, "version": 1, "stage": "Quoted"}, "quotes", ADMIN))
    await server.db.quote_lines.insert_one(tenancy.stamp(
        {"id": "L1", "quote_id": "Q1", "version": 1, "description": "Wardrobe", "qty": qty, "rate": 50000,
         "sku": "WR-1", "unit": "pcs", "hsn": "9403", "created_at": "2026-10-01T00"}, "quote_lines", ADMIN))
    await server.quote_approve("Q1", {"approved": True}, user=ADMIN)
    sale = await server.quote_to_sale("Q1", user=ADMIN)
    inv = await server.invoice_from_sale(sale["id"], user=ADMIN)
    inv = await update_inv(inv["id"], {"status": "Sent"}, user=ADMIN)
    return sale, inv


def test_rules_returnable_quantities_and_gst_follow_the_invoice():
    inv = {"is_igst": False, "line_items": [
        {"sku": "A", "description": "Sofa", "qty": 3, "rate": 1000, "discount_pct": 10, "tax_pct": 18},
        {"sku": "", "description": "Fitting", "qty": 1, "rate": 500, "tax_pct": 18}]}
    built = cn.build(inv, [], [{"line_index": 0, "qty": 1, "restock": True}, {"line_index": 1, "qty": 1}])
    assert built["subtotal"] == 1400 and built["cgst"] == 126 and built["total"] == 1652
    assert built["line_items"][1]["restock"] is False          # not a stock item: nothing to put back
    note = {"status": "Issued", **built}
    assert cn.plan(inv, [note])[0]["returnable"] == 2
    with pytest.raises(ValueError):
        cn.build(inv, [note], [{"line_index": 1, "qty": 1}])  # the fitting is fully credited already
    assert cn.plan(inv, [{**note, "status": "Cancelled"}])[1]["returnable"] == 1
    with pytest.raises(ValueError):
        cn.build(inv, [], [{"line_index": 0, "qty": 0}])
    assert cn.next_no([{"credit_note_no": "CN/26-27/0007"}], "2026-27") == "CN/26-27/0008"
    assert cn.refund_due(1000, 400, 1000) == 400 and cn.refund_due(1000, 400, 200) == 0


def test_return_puts_stock_back_lowers_the_order_and_refund_settles_it():
    async def go():
        sale, inv = await _sold_and_invoiced(qty=2)
        assert await _qty() == 8
        total = inv["total"]
        await server.create_payment(PaymentCreate(date="2026-10-05", amount=total, against_sale_id=sale["id"]),
                                    user=ADMIN)
        assert (await _get("invoices", inv["id"]))["status"] == "Paid"

        note = await server.create_credit_note(inv["id"], body([{"line_index": 0, "qty": 1}]), user=ADMIN)
        assert note["credit_note_no"].startswith("CN/") and note["total"] == total / 2
        assert note["stock_returned"] and await _qty() == 9
        s = await _get("sales", sale["id"])
        assert s["value"] == total / 2 and s["credited"] == total / 2 and s["balance"] == 0
        assert note["refund_due"] == total / 2

        # The refund paid back takes the money off the order; nothing is due either way after it.
        await server.create_payment(PaymentCreate(date="2026-10-06", amount=total / 2, direction="Refund",
                                                  against_sale_id=sale["id"]), user=ADMIN)
        s = await _get("sales", sale["id"])
        assert s["paid"] == total / 2 and s["balance"] == 0
        plan = await server.invoice_credit_plan(inv["id"], user=ADMIN)
        assert plan["refund_due"] == 0 and plan["lines"][0]["returnable"] == 1 and plan["credited"] == total / 2

        # More than is left is refused; the second piece can still come back.
        with pytest.raises(HTTPException) as e:
            await server.create_credit_note(inv["id"], body([{"line_index": 0, "qty": 2}]), user=ADMIN)
        assert e.value.status_code == 400
        # The invoice can't be cancelled while a credit note stands against it.
        with pytest.raises(HTTPException) as e:
            await update_inv(inv["id"], {"status": "Cancelled"}, user=ADMIN)
        assert e.value.status_code == 409

        # Cancelling the credit note undoes it: stock out again, the order worth its full value again.
        await server.cancel_credit_note(note["id"], server.CreditNoteCancelIn(reason="entered by mistake"), user=ADMIN)
        assert await _qty() == 8
        s = await _get("sales", sale["id"])
        assert s["value"] == total and s["credited"] == 0 and s["balance"] == total / 2
        assert (await _get("credit_notes", note["id"]))["status"] == "Cancelled"
        again = await server.cancel_credit_note(note["id"], server.CreditNoteCancelIn(), user=ADMIN)
        assert again["status"] == "Cancelled" and await _qty() == 8           # a second cancel changes nothing
    run(go())


def test_credit_note_refusals_and_repeat_saves():
    async def go():
        sale, inv = await _sold_and_invoiced(qty=1)
        with pytest.raises(HTTPException) as e:
            await server.create_credit_note(inv["id"], body([{"line_index": 0, "qty": 1}], reason=""), user=ADMIN)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException) as e:                                 # another company can't reach it
            await server.create_credit_note(inv["id"], body([{"line_index": 0, "qty": 1}]), user=OTHER)
        assert e.value.status_code == 404
        a = await server.create_credit_note(inv["id"], body([{"line_index": 0, "qty": 1, "restock": False}],
                                                            request_id="r-1"), user=ADMIN)
        b = await server.create_credit_note(inv["id"], body([{"line_index": 0, "qty": 1}], request_id="r-1"),
                                            user=ADMIN)
        assert a["id"] == b["id"] and await server.db.credit_notes.count_documents({}) == 1
        assert not a["stock_returned"] and await _qty() == 9                     # damaged: not back on the shelf
        assert await server.list_credit_notes(user=OTHER) == []

        draft = await create_inv(InvoiceCreate(date="2026-10-01", customer="B", line_items=[
            {"description": "Chair", "qty": 1, "rate": 1000, "tax_pct": 18}]), user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await server.create_credit_note(draft["id"], body([{"line_index": 0, "qty": 1}]), user=ADMIN)
        assert e.value.status_code == 409
    run(go())


def test_credit_on_an_invoice_without_an_order():
    async def go():
        inv = await create_inv(InvoiceCreate(date="2026-10-01", customer="B", status="Sent", line_items=[
            {"description": "Chair", "qty": 4, "rate": 1000, "tax_pct": 18}]), user=ADMIN)
        assert inv["total"] == 4720
        await server.create_payment(PaymentCreate(date="2026-10-02", amount=1180, against_invoice_id=inv["id"]),
                                    user=ADMIN)
        await server.create_credit_note(inv["id"], body([{"line_index": 0, "qty": 1}]), user=ADMIN)
        got = await _get("invoices", inv["id"])
        assert got["credited"] == 1180 and got["paid"] == 1180 and got["balance"] == 2360
    run(go())


def test_issued_invoice_is_locked_but_notes_can_change():
    async def go():
        sale, inv = await _sold_and_invoiced(qty=1)
        lines = [{**inv["line_items"][0], "qty": 5}]
        for change in ({"line_items": lines}, {"gstin": "36ABCDE1234F1Z5"}, {"status": "Draft"}):
            with pytest.raises(HTTPException) as e:
                await update_inv(inv["id"], change, user=ADMIN)
            assert e.value.status_code == 409
        # The edit form sends everything back unchanged: that's fine.
        same = {k: inv[k] for k in ("invoice_no", "date", "customer", "line_items", "place_of_supply", "gstin")}
        out = await update_inv(inv["id"], {**same, "notes": "Delivered on 6th", "due_date": "2026-11-30"}, user=ADMIN)
        assert out["notes"] == "Delivered on 6th"
        out = await update_inv(inv["id"], {"status": "Cancelled"}, user=ADMIN)
        assert out["status"] == "Cancelled" and await _qty() == 10
    run(go())


def test_issued_invoice_and_busy_order_cannot_be_deleted():
    async def go():
        sale, inv = await _sold_and_invoiced(qty=1)
        with pytest.raises(HTTPException) as e:
            await delete_inv(inv["id"], user=ADMIN)
        assert e.value.status_code == 409
        with pytest.raises(HTTPException) as e:
            await delete_sale(sale["id"], user=ADMIN)
        assert e.value.status_code == 409 and "Cancelled" in e.value.detail
        with pytest.raises(HTTPException) as e:
            await delete_quote("Q1", user=ADMIN)
        assert e.value.status_code == 409
        assert await _get("invoices", inv["id"]) and await _get("sales", sale["id"])
    run(go())


def test_an_order_with_nothing_on_it_deletes_and_lets_its_stock_go_then_comes_back():
    async def go():
        await _item()
        await server.db.quotes.insert_one(tenancy.stamp(
            {"id": "Q1", "quote_no": "AF-1", "date": "2026-10-01", "customer": "Anita", "phone": "9876543210",
             "tax_pct": 18, "version": 1, "stage": "Quoted"}, "quotes", ADMIN))
        await server.db.quote_lines.insert_one(tenancy.stamp(
            {"id": "L1", "quote_id": "Q1", "version": 1, "description": "Wardrobe", "qty": 3, "rate": 50000,
             "sku": "WR-1", "unit": "pcs", "created_at": "2026-10-01T00"}, "quote_lines", ADMIN))
        await server.quote_approve("Q1", {"approved": True}, user=ADMIN)
        sale = await server.quote_to_sale("Q1", user=ADMIN)
        await server.db.projects.delete_many({})               # conversion may open a project; none for this check
        assert (await server.inventory_lookup(q="WR-1", user=ADMIN))[0]["reserved"] == 3
        await delete_sale(sale["id"], user=ADMIN)
        assert (await server.inventory_lookup(q="WR-1", user=ADMIN))[0]["reserved"] == 0
        rows = await server.list_recycle_bin(user=ADMIN)
        assert [r["collection"] for r in rows] == ["sales"] and rows[0]["restorable"]
        assert await server.list_recycle_bin(user=OTHER) == []
        with pytest.raises(HTTPException):
            await server.restore_recycle_bin_item(rows[0]["id"], user=OTHER)
        out = await server.restore_recycle_bin_item(rows[0]["id"], user=ADMIN)
        assert out["notes"] and await _get("sales", sale["id"])
        assert await server.list_recycle_bin(user=ADMIN) == []
    run(go())


def test_draft_invoice_and_lead_go_to_the_recycle_bin_and_come_back():
    async def go():
        draft = await create_inv(InvoiceCreate(date="2026-10-01", customer="B", line_items=[
            {"description": "Chair", "qty": 1, "rate": 1000, "tax_pct": 18}]), user=ADMIN)
        await delete_inv(draft["id"], user=ADMIN)
        await server.db.leads.insert_one(tenancy.stamp({"id": "LD1", "name": "Ravi", "lead_id": "L-001"},
                                                       "leads", ADMIN))
        await delete_lead("LD1", user=ADMIN)
        rows = await server.list_recycle_bin(user=ADMIN)
        assert {r["collection"] for r in rows} == {"invoices", "leads"}
        assert [r["label"] for r in rows if r["collection"] == "leads"] == ["L-001 · Ravi"]
        assert await server.list_recycle_bin(q="ravi", user=ADMIN) == [r for r in rows if r["collection"] == "leads"]
        for r in rows:
            await server.restore_recycle_bin_item(r["id"], user=ADMIN)
        assert await _get("invoices", draft["id"]) and await _get("leads", "LD1")
    run(go())


def test_deleted_payment_is_kept_and_restoring_counts_it_again():
    async def go():
        sale, inv = await _sold_and_invoiced(qty=1)
        pay = await server.create_payment(PaymentCreate(date="2026-10-05", amount=10000, against_sale_id=sale["id"]),
                                          user=ADMIN)
        await server.delete_payment(pay["id"], user=ADMIN)
        assert (await _get("sales", sale["id"]))["paid"] == 0
        row = (await server.list_recycle_bin(collection="payments", user=ADMIN))[0]
        await server.restore_recycle_bin_item(row["id"], user=ADMIN)
        s = await _get("sales", sale["id"])
        assert s["paid"] == 10000 and s["balance"] == s["value"] - 10000
        with pytest.raises(HTTPException) as e:
            await server.restore_recycle_bin_item(row["id"], user=ADMIN)
        assert e.value.status_code == 404
    run(go())


def test_an_older_refund_never_took_money_off_so_deleting_it_adds_nothing():
    async def go():
        sale, inv = await _sold_and_invoiced(qty=1)
        await server.create_payment(PaymentCreate(date="2026-10-05", amount=20000, against_sale_id=sale["id"]),
                                    user=ADMIN)
        old = {"id": "P-old", "payment_id": "PAY-OLD", "amount": 5000, "direction": "Refund",
               "against_sale_id": sale["id"], "date": "2026-10-06"}
        await server.db.payments.insert_one(tenancy.stamp(old, "payments", ADMIN))
        await server.delete_payment("P-old", user=ADMIN)
        assert (await _get("sales", sale["id"]))["paid"] == 20000
    run(go())


def test_nothing_goes_back_on_the_shelf_that_the_invoice_never_took_out():
    async def go():
        # Issued before the item was in stock: the invoice took nothing out, so a return can't add stock.
        inv = await create_inv(InvoiceCreate(date="2026-10-01", customer="B", status="Sent", line_items=[
            {"sku": "WR-1", "description": "Wardrobe", "qty": 2, "rate": 1000, "tax_pct": 18}]), user=ADMIN)
        await _item(qty=5)
        note = await server.create_credit_note(inv["id"], body([{"line_index": 0, "qty": 2}]), user=ADMIN)
        assert not note["stock_returned"] and await _qty() == 5
        await server.cancel_credit_note(note["id"], server.CreditNoteCancelIn(), user=ADMIN)
        assert await _qty() == 5
    run(go())


def test_an_issued_invoice_keeps_its_prices_and_gst_split_on_a_notes_edit():
    async def go():
        sale, inv = await _sold_and_invoiced(qty=1)
        await server.db.inventory.update_one({"sku": "WR-1"}, {"$set": {"mrp": 99999}})          # price changed since
        await server.db.settings.update_many({}, {"$set": {"home_state": "Karnataka"}})
        same = {k: inv[k] for k in ("line_items", "place_of_supply", "total", "cgst")}
        out = await update_inv(inv["id"], {**same, "is_igst": True, "notes": "x"}, user=ADMIN)
        assert (out["total"], out["cgst"], out["is_igst"]) == (inv["total"], inv["cgst"], inv["is_igst"])
        assert out["line_items"][0]["rate"] == inv["line_items"][0]["rate"]
    run(go())


def test_a_payment_comes_back_only_after_its_order():
    async def go():
        await server.db.sales.insert_one(tenancy.stamp({"id": "S9", "sale_no": "MF 9", "value": 1000, "paid": 0,
                                                        "balance": 1000}, "sales", ADMIN))
        pay = await server.create_payment(PaymentCreate(date="2026-10-05", amount=400, against_sale_id="S9"),
                                          user=ADMIN)
        await server.delete_payment(pay["id"], user=ADMIN)
        await delete_sale("S9", user=ADMIN)
        rows = {r["collection"]: r["id"] for r in await server.list_recycle_bin(user=ADMIN)}
        with pytest.raises(HTTPException) as e:
            await server.restore_recycle_bin_item(rows["payments"], user=ADMIN)
        assert e.value.status_code == 409
        await server.restore_recycle_bin_item(rows["sales"], user=ADMIN)
        await server.restore_recycle_bin_item(rows["payments"], user=ADMIN)
        s = await _get("sales", "S9")
        assert s["paid"] == 400 and s["balance"] == 600
    run(go())
