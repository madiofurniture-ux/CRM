"""The Quotations form's products become real, server-priced quotation lines: totals, PDF and the order follow them.

Before: the form saved `line_items` in its own shape (name / unit_price) that the totals engine, the PDF and the
order never read, so a quotation made there had a 0 grand total and a PDF without its products; and a product
picked from stock got its MRP (which already includes GST) with GST added again."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import InventoryCreate, QuoteCreate, QuoteLineCreate  # noqa: E402

A = {"id": "u1", "tenant_id": server.DEFAULT_TENANT, "name": "Admin", "role": "admin", "username": "admin"}


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


create_quote = _route("/api/quotes", "POST")
update_quote = _route("/api/quotes/{item_id}", "PUT")
quote_pdf = _route("/api/quotes/{quote_id}/pdf", "GET")
add_line = _route("/api/quote-lines", "POST")
convert = _route("/api/convert/quote-to-sale/{quote_id}", "POST")


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["quote_form_lines"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def run(c):
    return asyncio.run(c)


def form(**kw):
    base = {"quote_no": "", "date": "2026-10-19", "customer": "Ravi Kumar", "phone": "9876500011",
            "division": "Furniture", "stage": "Quoted", "terms": [], "line_items": []}
    return QuoteCreate(**{**base, **kw})


def stored(db, qid):
    return run(db.quotes.find_one({"id": qid}, {"_id": 0}))


def lines(db, qid):
    return run(db.quote_lines.find({"quote_id": qid}, {"_id": 0}).to_list(50))


def pdf_text(qid):
    resp = run(quote_pdf(qid, user=A))
    return "".join(p.extract_text() for p in PdfReader(io.BytesIO(resp.body)).pages)


def test_typed_items_are_priced_printed_and_carried_to_the_order(db):
    q = run(create_quote(form(line_items=[{"name": "Custom sofa 3+2", "qty": 1, "unit_price": 20000, "discount_pct": 0},
                                          {"name": "Cushions", "qty": 4, "unit_price": 1000, "discount_pct": 10}]), user=A))
    s = stored(db, q["id"])
    assert s["line_items"] == [] and s["priced_by_lines"] is True
    assert sorted((l["description"], l["rate"], l["qty"]) for l in lines(db, q["id"])) == [
        ("Cushions", 900.0, 4.0), ("Custom sofa 3+2", 20000.0, 1.0)]
    assert s["subtotal"] == 23600 and s["grand_total"] > s["subtotal"]           # GST from the division, once
    text = pdf_text(q["id"])
    assert "Custom sofa 3+2" in text and "Cushions" in text
    sale = run(convert(q["id"], user=A))
    assert sale["value"] == pytest.approx(s["grand_total"])


def test_a_picked_stock_item_gets_gst_once_on_the_quotation(db):
    run(_route("/api/inventory", "POST")(InventoryCreate(sku="MF-1", name="T-2090 Dining Table", vendor_code="V-07", mrp=10000, gst_pct=18,
                                                         qty=3), user=A))
    # Stock prices are before GST: the line's rate is the MRP as it stands, whatever the form sent, and the
    # quotation adds GST on its total, once.
    q = run(create_quote(form(line_items=[{"sku": "MF-1", "name": "T-2090 Dining Table", "qty": 1, "unit_price": 8475,
                                           "price_auto": True}]), user=A))
    s = stored(db, q["id"])
    assert lines(db, q["id"])[0]["rate"] == 10000
    assert s["subtotal"] == pytest.approx(10000) and s["grand_total"] == pytest.approx(11800)


def test_saving_the_form_again_replaces_its_lines_and_keeps_workspace_lines(db):
    q = run(create_quote(form(line_items=[{"name": "Wardrobe", "qty": 1, "unit_price": 50000}]), user=A))
    run(add_line(QuoteLineCreate(quote_id=q["id"], description="Installation", qty=1, rate=5000), user=A))
    again = stored(db, q["id"])
    run(update_quote(q["id"], {**again, "line_items": [{"name": "Wardrobe", "qty": 2, "unit_price": 50000}]}, user=A))
    got = sorted((l["description"], l["qty"], bool(l.get("from_form"))) for l in lines(db, q["id"]))
    assert got == [("Installation", 1.0, False), ("Wardrobe", 2.0, True)]
    # A header-only save (no form lines) leaves every line alone.
    run(update_quote(q["id"], {**stored(db, q["id"]), "reference": "Showroom visit"}, user=A))
    assert len(lines(db, q["id"])) == 2 and stored(db, q["id"])["subtotal"] == 105000


def test_builder_quotes_and_old_flat_lines_are_left_alone(db):
    q = run(create_quote(form(line_items=[{"description": "Old flat line", "qty": 1, "rate": 100, "amount": 100}],
                              grand_total=118, subtotal=100), user=A))
    assert lines(db, q["id"]) == [] and stored(db, q["id"])["line_items"][0]["description"] == "Old flat line"


def test_a_quote_saved_the_old_way_still_prints_its_products(db):
    run(db.quotes.insert_one({"id": "old1", "tenant_id": server.DEFAULT_TENANT, "quote_no": "AF-OLD", "date": "2026-10-10",
                              "customer": "Old Customer", "division": "Furniture", "version": 1, "created_at": "x",
                              "line_items": [{"name": "Legacy recliner", "qty": 2, "unit_price": 15000, "discount_pct": 10}]}))
    text = pdf_text("old1")
    assert "Legacy recliner" in text and "13,500" in text        # 15,000 less 10%
