"""Quoting while walking a customer through the five-floor store: products narrowed by the floor they stand on,
picked into rooms, and the whole quotation made in one save (priced lines grouped by room, PDF straight away)."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import InventoryCreate, QuoteCreate  # noqa: E402

A = {"id": "u1", "tenant_id": server.DEFAULT_TENANT, "name": "Admin", "role": "admin", "username": "admin"}
B = {**A, "id": "u2", "tenant_id": "other-co"}


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


lookup = _route("/api/inventory/lookup")
facets = _route("/api/inventory/lookup/facets")
add_item = _route("/api/inventory", "POST")
create_quote = _route("/api/quotes", "POST")
quote_pdf = _route("/api/quotes/{quote_id}/pdf")


def run(c):
    return asyncio.run(c)


def look(**kw):
    base = dict(q="", limit=20, skus="", category="", vendor="", colour="", thumbs=False, offset=0, source="",
                in_stock=False, floor="")
    return run(lookup(**{**base, **kw}, user=kw.pop("user", A)))


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["store_walk"]
    monkeypatch.setattr(server, "db", mock)
    for sku, name, loc, user in [("SW-1", "Recliner Sofa", "2nd Floor", A), ("SW-2", "Dining Table", "GROUND FLOOR", A),
                                 ("SW-3", "Bed King", "4 th floor", A), ("SW-4", "Lamp", "Warehouse", A),
                                 ("SW-9", "Other company sofa", "2nd Floor", B)]:
        run(add_item(InventoryCreate(sku=sku, name=name, vendor_code="V-01", mrp=10000, gst_pct=18, qty=2,
                                     location=loc), user=user))
    return mock


def test_floor_filter_and_floor_shown_on_each_product():
    rows = look(floor="2nd floor")
    assert [r["sku"] for r in rows] == ["SW-1"] and rows[0]["location"] == "2nd Floor"
    assert [r["sku"] for r in look(floor="Ground Floor")] == ["SW-2"]          # stored dirty, matched clean
    assert {r["sku"] for r in look()} == {"SW-1", "SW-2", "SW-3", "SW-4"}       # other company never


def test_facets_list_floors_ground_first_then_upwards():
    f = run(facets(user=A))
    assert f["floors"] == ["Ground Floor", "2nd Floor", "4th Floor"]                 # "Warehouse": one item only


def test_places_like_showroom_and_godown_are_offered_but_not_status_notes(db):
    """MADIO's stock says where it is as Showroom / Warehouse / Godown rather than a floor."""
    for n, loc in enumerate(["Showroom", "Showroom", "showroom ", "Godown", "Godown", "Sold", "Sold", "Missing",
                             "Missing", "12", "12", "Warehouse"]):
        run(add_item(InventoryCreate(sku=f"PL-{n}", name=f"Place item {n}", vendor_code="V-01", mrp=1000, qty=1,
                                     location=loc), user=A))
    f = run(facets(user=A))
    assert f["floors"] == ["Ground Floor", "2nd Floor", "4th Floor", "Showroom", "Warehouse", "Godown"]   # busiest first
    assert {r["sku"] for r in look(floor="showroom", source="stock")} == {"PL-0", "PL-1", "PL-2"}


def test_one_save_makes_a_priced_quote_grouped_by_room(db):
    q = run(create_quote(QuoteCreate(quote_no="", date="2026-10-19", customer="Walk-in Ravi", phone="9876500071",
                                     division="Furniture", stage="Quoted", line_items=[
        {"sku": "SW-1", "name": "Recliner Sofa", "qty": 1, "unit_price": 10000, "price_auto": True, "group": "Living Room"},
        {"sku": "SW-3", "name": "Bed King", "qty": 2, "unit_price": 10000, "price_auto": True, "group": "Master Bedroom"},
    ]), user=A))
    stored = run(db.quotes.find_one({"id": q["id"]}, {"_id": 0}))
    lines = run(db.quote_lines.find({"quote_id": q["id"]}, {"_id": 0}).to_list(10))
    assert sorted((l["sku"], l["group"], l["qty"]) for l in lines) == [("SW-1", "Living Room", 1.0),
                                                                      ("SW-3", "Master Bedroom", 2.0)]
    assert stored["subtotal"] == pytest.approx(30000) and stored["grand_total"] == pytest.approx(35400)
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(run(quote_pdf(q["id"], user=A)).body)).pages)
    assert "Living Room" in text and "Master Bedroom" in text


PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


def test_a_product_added_by_hand_keeps_its_size_finish_and_photo(db):
    """Seen in a vendor's book on the floor: typed in with its price (before GST), size, finish and a photo."""
    q = run(create_quote(QuoteCreate(quote_no="", date="2026-10-19", customer="Walk-in Asha", phone="9876500072",
                                     division="Furniture", stage="Quoted", line_items=[
        {"sku": "", "name": "Accent chair (made to order)", "qty": 2, "unit_price": 20000, "price_auto": False,
         "group": "Living Room", "specs": {"size": "700 × 750 × 820 mm", "colour": "Teal velvet"}, "image_url": PNG},
        {"sku": "", "name": "Side table", "qty": 1, "unit_price": 5000, "price_auto": False,
         "image_url": "javascript:alert(1)", "specs": {"colour": {"nested": "no"}}},
    ]), user=A))
    lines = {l["description"]: l for l in run(db.quote_lines.find({"quote_id": q["id"]}, {"_id": 0}).to_list(10))}
    chair, table = lines["Accent chair (made to order)"], lines["Side table"]
    assert chair["rate"] == 20000 and chair["image_url"] == PNG
    assert chair["sku"] == chair["model_no"] == "MV-0001" and table["sku"] == "MV-0002"   # MADIO codes given
    assert chair["specs"] == {"size": "700 × 750 × 820 mm", "colour": "Teal velvet"}
    assert table["image_url"] == "" and not table.get("specs")                        # bad picture / spec dropped
    stored = run(db.quotes.find_one({"id": q["id"]}, {"_id": 0}))
    assert stored["subtotal"] == pytest.approx(45000) and stored["grand_total"] == pytest.approx(53100)
    text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(run(quote_pdf(q["id"], user=A)).body)).pages)
    assert "Accent chair" in text and "Teal velvet" in text and "700 × 750 × 820 mm" in text
    assert "MV-0001" in text


def test_stock_and_made_to_order_page_separately():
    """The store tab pages through stock only, so "Show more" never skips a stock item."""
    first = look(source="stock", limit=2)
    second = look(source="stock", limit=2, offset=2)
    assert len(first) == 2 and len(second) == 2 and not ({r["sku"] for r in first} & {r["sku"] for r in second})
    assert all(not r.get("virtual") for r in first + second)
