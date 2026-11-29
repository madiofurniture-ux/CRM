"""Converting a quotation to a sale marks its stock products Sold (docs/STOCK_FLOW.md "Sold when the order holds
every piece"). Synthetic data only.

The order holds the pieces (Reservation); an item whose every piece on hand is held reads "Sold" on the item, with
its earlier status kept, and goes back on sale when pieces are free again (order cancelled, invoice cancelled, new
stock). Quantities never move here: the issued invoice still takes the stock out, once."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import tenancy  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["sold_on_conversion"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


update_inv = _route("/api/invoices/{item_id}", "PUT")
update_sale = _route("/api/sales/{item_id}", "PUT")


async def _item(sku, qty, **kw):
    doc = {"id": f"i-{sku}", "sku": sku, "name": f"ZZ {sku}", "qty": qty, "cost": 100, "mrp": 200,
           "unit": "pcs", "status": "In Stock", **kw}
    await server.db.inventory.insert_one(tenancy.stamp(doc, "inventory", ADMIN))


async def _item_doc(sku):
    return await server.db.inventory.find_one({"sku": sku, "tenant_id": "madio"}, {"_id": 0})


async def _convert(qid, lines):
    await server.db.quotes.insert_one(tenancy.stamp(
        {"id": qid, "quote_no": f"ZZ-{qid}", "date": "2026-11-01", "customer": "ZZ Anita", "phone": "9876543210",
         "tax_pct": 18, "version": 1, "stage": "Quoted"}, "quotes", ADMIN))
    for n, (sku, qty) in enumerate(lines):
        await server.db.quote_lines.insert_one(tenancy.stamp(
            {"id": f"{qid}-L{n}", "quote_id": qid, "version": 1, "description": f"ZZ {sku}", "qty": qty,
             "rate": 200, "sku": sku, "unit": "pcs", "created_at": f"2026-11-01T00:0{n}"}, "quote_lines", ADMIN))
    return await server.quote_to_sale(qid, user=ADMIN)


def test_every_piece_on_the_order_marks_the_item_sold_and_cancelling_puts_it_back():
    async def go():
        await _item("SOFA", 2)
        sale = await _convert("Q1", [("SOFA", 2)])
        it = await _item_doc("SOFA")
        assert (it["status"], it["qty"], it["sold_by_orders"], it["status_before_sold"]) == ("Sold", 2, True, "In Stock")
        notes = [a.get("note") async for a in server.db.activities.find({"entity_id": it["id"]})]
        assert any("Sold on" in str(n) for n in notes), notes            # on the item's history
        await update_sale(sale["id"], {"stage": "Cancelled"}, user=ADMIN)
        it = await _item_doc("SOFA")
        assert it["status"] == "In Stock" and "sold_by_orders" not in it and it["qty"] == 2
    run(go())


def test_pieces_left_free_keep_the_item_on_sale():
    async def go():
        await _item("BED", 10)
        await _convert("Q2", [("BED", 3)])
        assert (await _item_doc("BED"))["status"] == "In Stock"
    run(go())


def test_two_orders_together_holding_everything_mark_it_sold():
    async def go():
        await _item("TBL", 3)
        first = await _convert("Q3", [("TBL", 2)])
        assert (await _item_doc("TBL"))["status"] == "In Stock"
        await _convert("Q4", [("TBL", 1)])
        assert (await _item_doc("TBL"))["status"] == "Sold"
        await update_sale(first["id"], {"stage": "Cancelled"}, user=ADMIN)
        assert (await _item_doc("TBL"))["status"] == "In Stock"
    run(go())


def test_a_display_piece_goes_back_to_display():
    async def go():
        await _item("LAMP", 1, status="Display")
        sale = await _convert("Q5", [("LAMP", 1)])
        assert (await _item_doc("LAMP"))["status"] == "Sold"
        await update_sale(sale["id"], {"stage": "Cancelled"}, user=ADMIN)
        assert (await _item_doc("LAMP"))["status"] == "Display"
    run(go())


def test_products_not_in_stock_and_missing_items_are_left_alone():
    async def go():
        await _item("GONE", 1, status="Missing")
        sale = await _convert("Q6", [("GONE", 1), ("NOT-IN-STOCK", 2)])
        assert sale["sale_no"]
        assert (await _item_doc("GONE"))["status"] == "Missing"
        assert await _item_doc("NOT-IN-STOCK") is None
    run(go())


def test_the_invoice_still_takes_the_stock_out_once_and_a_cancelled_invoice_puts_it_on_sale():
    async def go():
        await _item("CHAIR", 2)
        sale = await _convert("Q7", [("CHAIR", 2)])
        inv = await server.invoice_from_sale(sale["id"], user=ADMIN)
        await update_inv(inv["id"], {"status": "Sent"}, user=ADMIN)
        it = await _item_doc("CHAIR")
        assert (it["qty"], it["status"]) == (0, "Sold")
        await update_inv(inv["id"], {"status": "Cancelled"}, user=ADMIN)
        it = await _item_doc("CHAIR")
        assert (it["qty"], it["status"]) == (2, "In Stock")
    run(go())


def test_a_partly_invoiced_order_keeps_the_rest_held_and_the_item_sold():
    async def go():
        await _item("DESK", 2)
        sale = await _convert("Q8", [("DESK", 2)])
        inv = await server.invoice_from_sale(sale["id"], user=ADMIN)
        lines = [{**inv["line_items"][0], "qty": 1}]
        await update_inv(inv["id"], {"line_items": lines}, user=ADMIN)
        await update_inv(inv["id"], {"status": "Sent"}, user=ADMIN)
        it = await _item_doc("DESK")
        assert (it["qty"], it["status"]) == (1, "Sold")       # the last piece is still the customer's
    run(go())
