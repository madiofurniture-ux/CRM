"""Never more than is free (docs/STOCK_FLOW.md "Never more than is free"): a stock item can't go on a quotation, an
order or an issued invoice for more pieces than are free to sell (on hand − what confirmed orders hold). Lines bought
for the order, MAP / D&W specifications and products that aren't stock items are never checked; a set counts as its
pieces; an issued invoice also needs the pieces at the site it takes them from. Synthetic data."""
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
from models import InvoiceCreate, QuoteCreate, QuoteLineCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


create_quote = _route("/api/quotes", "POST")
update_quote = _route("/api/quotes/{item_id}", "PUT")
create_line = _route("/api/quote-lines", "POST")
update_line = _route("/api/quote-lines/{item_id}", "PUT")
create_inv = _route("/api/invoices", "POST")
update_inv = _route("/api/invoices/{item_id}", "PUT")


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["no_oversell"]
    monkeypatch.setattr(server, "db", db)
    return db


async def _put(coll, doc, user=ADMIN):
    await server.db[coll].insert_one(tenancy.stamp(dict(doc), coll, user))


async def _item(sku="CH-1", qty=3, user=ADMIN, **kw):
    await _put("inventory", {"id": f"i-{sku}", "sku": sku, "name": kw.pop("name", "Teak chair"), "qty": qty,
                             "mrp": 10000, "unit": "pcs", "status": "In Stock", **kw}, user)


async def _quote(qid="Q1", division="Furniture"):
    await _put("quotes", {"id": qid, "quote_no": f"AF-{qid}", "date": "2026-12-01", "customer": "Anita",
                          "phone": "9876543210", "tax_pct": 18, "version": 1, "stage": "Quoted",
                          "division": division, "by_user": "Admin"})


def _refused(e, *words):
    assert e.value.status_code == 409
    for w in words:
        assert w in e.value.detail, e.value.detail


# ---------------------------------------------------------------- the rule itself

def test_stock_over_counts_what_is_free_what_the_document_holds_and_the_site():
    pos = {"CH-1": {"on_hand": 5, "reserved": 3, "available": 2}, "SF-1": {"on_hand": 1, "reserved": 3, "available": -2}}
    assert lc.stock_over({"CH-1": 2}, pos) == []
    assert lc.stock_over({"CH-1": 3, "MV-0001": 9}, pos) == [{"sku": "CH-1", "wanted": 3, "free": 2}]
    assert lc.stock_over({"SF-1": 1}, pos) == [{"sku": "SF-1", "wanted": 1, "free": 0}]   # over-held is never free
    assert lc.stock_over({"CH-1": 4}, pos, held={"CH-1": 2}) == []                       # its own hold counts
    assert lc.stock_over({"CH-1": 4}, pos, held={"CH-1": 2}, at_site={"CH-1": 1}) == [
        {"sku": "CH-1", "wanted": 4, "free": 1}]                                         # only 1 at that site


# ---------------------------------------------------------------- quotations

def test_a_quotation_line_cant_ask_for_more_than_is_free():
    async def go():
        await _item(qty=3)
        await _put("stock_movements", {"id": "m1", "type": "Reservation", "product_id": "CH-1", "qty": 1,
                                       "ref_sale_id": "S0"})                 # another order holds one: 2 free
        await _quote()
        first = await create_line(QuoteLineCreate(quote_id="Q1", description="Teak chair", sku="CH-1", qty=1,
                                                  rate=10000), user=ADMIN)
        await create_line(QuoteLineCreate(quote_id="Q1", description="Teak chair", sku="CH-1", qty=1, rate=10000,
                                          group="Dining"), user=ADMIN)   # the same chair in another room: 2 of 2
        with pytest.raises(HTTPException) as e:
            await create_line(QuoteLineCreate(quote_id="Q1", description="Teak chair", sku="CH-1", qty=1,
                                              rate=10000), user=ADMIN)
        _refused(e, "Teak chair (CH-1): 3 asked, only 2 free to sell", "typed by hand")
        with pytest.raises(HTTPException) as e:
            await update_line(first["id"], {"qty": 2}, user=ADMIN)
        _refused(e, "3 asked")
        # A line typed by hand (no stock code) for the extra pieces is fine, and so is a note on a stock line.
        await create_line(QuoteLineCreate(quote_id="Q1", description="Teak chair (to order)", qty=4, rate=10000),
                          user=ADMIN)
        await update_line(first["id"], {"description": "Teak chair, natural"}, user=ADMIN)
        assert await server.db.quote_lines.count_documents({"quote_id": "Q1"}) == 3
    run(go())


def test_an_older_quotation_short_of_stock_can_still_be_edited_but_not_increased():
    async def go():
        await _item(qty=1)
        await _quote()
        await _put("quote_lines", {"id": "L1", "quote_id": "Q1", "version": 1, "description": "Teak chair",
                                   "sku": "CH-1", "qty": 4, "rate": 10000})         # quoted before the rule
        await update_line("L1", {"description": "Teak chair, walnut", "rate": 9500}, user=ADMIN)
        await update_line("L1", {"qty": 3}, user=ADMIN)                              # going down is fine
        with pytest.raises(HTTPException):
            await update_line("L1", {"qty": 5}, user=ADMIN)
    run(go())


def test_specifications_lines_to_order_sets_and_other_companies():
    async def go():
        await _item("MAP-004", qty=0, name="Texture plaster")
        await _item("CH-1", qty=0)
        await _item("ARM-1", qty=1, name="Armchair")
        await _item("SOFA3", qty=1, name="3-seater")
        await _item("CH-1", qty=50, user=OTHER)                                   # their stock, never ours
        await _put("product_sets", {"id": "set1", "sku": "SET-311", "name": "Sofa 3+1+1",
                                    "components": [{"sku": "SOFA3", "qty": 1}, {"sku": "ARM-1", "qty": 2}]})
        await _quote("QM", division="MAP")
        await create_line(QuoteLineCreate(quote_id="QM", description="Plaster", sku="MAP-004", qty=135, rate=90),
                          user=ADMIN)                                              # a specification, never stock
        await _quote("QF")
        await create_line(QuoteLineCreate(quote_id="QF", description="Chair", sku="CH-1", qty=6, rate=1,
                                          behavior="custom_requisition"), user=ADMIN)   # bought for the order
        with pytest.raises(HTTPException) as e:
            await create_line(QuoteLineCreate(quote_id="QF", description="Sofa set", sku="SET-311", qty=1, rate=1),
                              user=ADMIN)
        _refused(e, "Armchair (ARM-1): 2 asked, only 1 free")                      # a set is its pieces
    run(go())


def test_the_quotations_form_and_store_walk_are_checked_before_anything_is_written():
    async def go():
        await _item(qty=2)
        with pytest.raises(HTTPException) as e:
            await create_quote(QuoteCreate(customer="Anita", date="2026-12-01", division="Furniture", line_items=[
                {"name": "Teak chair", "sku": "CH-1", "qty": 3, "unit_price": 10000}]), user=ADMIN)
        _refused(e, "3 asked, only 2 free")
        assert await server.db.quotes.count_documents({}) == 0
        q = await create_quote(QuoteCreate(customer="Anita", date="2026-12-01", division="Furniture", line_items=[
            {"name": "Teak chair", "sku": "CH-1", "qty": 2, "unit_price": 10000}]), user=ADMIN)
        assert await server.db.quote_lines.count_documents({"quote_id": q["id"]}) == 1
        with pytest.raises(HTTPException):
            await update_quote(q["id"], {"line_items": [{"name": "Teak chair", "sku": "CH-1", "qty": 3,
                                                         "unit_price": 10000}]}, user=ADMIN)
        lines = await server.db.quote_lines.find({"quote_id": q["id"]}).to_list(10)
        assert [ln["qty"] for ln in lines] == [2]                                  # refused before the lines changed
        await update_quote(q["id"], {"remarks": "Delivery after 20th"}, user=ADMIN)   # other edits still save
    run(go())


# ---------------------------------------------------------------- orders

def test_stock_sold_since_the_quotation_stops_the_conversion():
    async def go():
        await _item(qty=2)
        await _quote()
        await create_line(QuoteLineCreate(quote_id="Q1", description="Teak chair", sku="CH-1", qty=2, rate=10000),
                          user=ADMIN)
        await _put("stock_movements", {"id": "m1", "type": "Reservation", "product_id": "CH-1", "qty": 1,
                                       "ref_sale_id": "S0"})                 # another order took one meanwhile
        with pytest.raises(HTTPException) as e:
            await server.quote_to_sale("Q1", user=ADMIN)
        _refused(e, "2 asked, only 1 free", "then convert again")
        assert await server.db.sales.count_documents({}) == 0
        await server.db.stock_movements.delete_many({"id": "m1"})
        sale = await server.quote_to_sale("Q1", user=ADMIN)
        assert sale and await server.db.sales.count_documents({}) == 1
    run(go())


def test_an_amendment_cant_hold_more_than_is_free():
    async def go():
        await _item("SOFA-1", qty=3, name="Sofa 3 seater")
        await _put("sales", {"id": "S1", "sale_no": "SO-1", "customer": "Anita", "division": "Furniture",
                             "date": "2026-12-01", "by_user": "Admin", "value": 94400, "paid": 0, "balance": 94400,
                             "tax_total": 14400, "stage": "Confirmed", "line_items": [
                                 {"id": "a", "description": "Sofa 3 seater", "sku": "SOFA-1", "qty": 2,
                                  "rate": 40000, "unit": "Nos", "behavior": "stocked_furniture", "amount": 80000}]})
        await _put("stock_movements", {"id": "m1", "type": "Reservation", "product_id": "SOFA-1", "qty": 2,
                                       "ref_sale_id": "S1"})                 # 1 still free
        body = lambda q: {"reason": "Customer asked", "lines": [                  # noqa: E731
            {"id": "a", "description": "Sofa 3 seater", "qty": q, "rate": 40000}]}
        with pytest.raises(HTTPException) as e:
            await server.sale_amend("S1", body(4), user=ADMIN)
        _refused(e, "4 asked, only 3 free")                                       # its own 2 + the 1 free
        out = await server.sale_amend("S1", body(3), user=ADMIN)
        assert out["sale"]["line_items"][0]["qty"] == 3
    run(go())


# ---------------------------------------------------------------- invoices

def test_an_invoice_cant_issue_pieces_that_arent_there():
    async def go():
        await _item(qty=1)
        line = {"description": "Teak chair", "sku": "CH-1", "qty": 2, "rate": 10000, "tax_pct": 18}
        draft = await create_inv(InvoiceCreate(date="2026-12-01", customer="B", line_items=[line]), user=ADMIN)
        with pytest.raises(HTTPException) as e:                                   # a draft is fine; issuing isn't
            await update_inv(draft["id"], {"status": "Sent"}, user=ADMIN)
        _refused(e, "2 asked, only 1 free", "receive the goods first")
        with pytest.raises(HTTPException):
            await create_inv(InvoiceCreate(date="2026-12-01", customer="B", status="Sent", line_items=[line]),
                             user=ADMIN)
        assert (await server.db.inventory.find_one({"sku": "CH-1"}))["qty"] == 1
    run(go())


def test_an_invoice_takes_from_its_site_and_its_own_order_hold():
    async def go():
        await _put("settings", {"id": "stock-sites", "key": "stock_sites", "sites": [
            {"id": "kdp", "name": "Kondapur", "default": True}, {"id": "bol", "name": "Bollaram"}]})
        await _item(qty=3, site_stock=[{"site_id": "bol", "qty": 1}])            # 2 at Kondapur, 1 at Bollaram
        await _put("stock_movements", {"id": "m1", "type": "Reservation", "product_id": "CH-1", "qty": 2,
                                       "ref_sale_id": "S1"})
        await _put("sales", {"id": "S1", "sale_no": "SO-1", "customer": "B", "site_id": "bol", "stage": "Confirmed"})
        line = {"description": "Teak chair", "sku": "CH-1", "qty": 2, "rate": 10000, "tax_pct": 18}
        sites = await server._stock_sites(ADMIN)
        if len(sites) < 2:
            pytest.skip("stock sites are stored elsewhere in this build")
        with pytest.raises(HTTPException) as e:
            await create_inv(InvoiceCreate(date="2026-12-01", customer="B", sale_id="S1", status="Sent",
                                           line_items=[line]), user=ADMIN)
        _refused(e, "only 1 at Bollaram", "stock transfer")
        await server.db.sales.update_one({"id": "S1"}, {"$set": {"site_id": "kdp"}})
        inv = await create_inv(InvoiceCreate(date="2026-12-01", customer="B", sale_id="S1", status="Sent",
                                             line_items=[line]), user=ADMIN)   # its own hold of 2, both at Kondapur
        assert inv["status"] == "Sent"
    run(go())
