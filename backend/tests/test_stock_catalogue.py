"""Stock & incoming catalogue (docs/STOCK_CATALOGUE.md): furniture free to sell in the store plus furniture still to
arrive on Issued purchase orders, printed as one MADIO catalogue with In stock / Arriving labels."""
import asyncio
import base64
import io
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import stock_catalogue as sc  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin", "username": "g"}


@pytest.fixture(autouse=True)
def _db(monkeypatch, tmp_path):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["stock_catalogue"])
    monkeypatch.setattr(server.storage, "UPLOAD_ROOT", tmp_path)
    monkeypatch.setenv("STORAGE_BACKEND", "local")


def run(c):
    return asyncio.run(c)


def _jpeg() -> str:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), (150, 90, 40)).save(buf, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)


async def _seed(tenant="madio"):
    db = server.db
    await db.inventory.insert_many([
        {"id": "i1", "tenant_id": tenant, "sku": "MF-0001", "name": "Teak Sofa", "category": "Sofa",
         "division": "Furniture", "qty": 3, "mrp": 85000, "cost": 40000, "status": "In Stock",
         "images": [_jpeg()], "image_url": "", "dimensions": "84 x 36 in", "material_finish": "Teak, tan leather",
         "vendor": "Secret Supplier"},
        {"id": "i2", "tenant_id": tenant, "sku": "MF-0002", "name": "Glass Dining Table", "category": "Dining",
         "division": "Furniture", "qty": 1, "mrp": 60000, "cost": 30000, "status": "In Stock"},
        {"id": "i3", "tenant_id": tenant, "sku": "MF-0003", "name": "Sold Chair", "division": "Furniture",
         "qty": 2, "mrp": 9000, "status": "Sold"},
        {"id": "i4", "tenant_id": tenant, "sku": "MF-0004", "name": "Empty Shelf", "division": "Furniture",
         "qty": 0, "mrp": 5000, "status": "In Stock"},
    ])
    # The dining table's one piece is held by a confirmed order: nothing is free to sell.
    await db.stock_movements.insert_one({"id": "m1", "tenant_id": tenant, "type": "Reservation", "product_id": "MF-0002",
                                         "qty": 1})
    await db.po_pictures.insert_one({"id": "pp1", "tenant_id": tenant, "images": [_jpeg()]})
    await db.purchase_orders.insert_many([
        {"id": "po1", "tenant_id": tenant, "po_no": "AF/26-27/001", "status": "Issued", "division": "Furniture",
         "vendor_id": "v1", "vendor_name": "Secret Supplier", "expected_date": "2099-12-12", "billing_pct": 100,
         "line_items": [
             {"sku": "MF-0001", "description": "Teak Sofa", "qty": 4, "rate": 40000},
             {"sku": "VEN-77", "description": "RECLINER 2516 3 STR : 82\"X40\" TAN", "qty": 2, "rate": 25000,
              "picture_id": "pp1", "thumb": "t"},
             {"description": "Transport", "qty": 1, "rate": 3000, "is_charge": True},
             {"sku": "MF-0002", "description": "Glass Dining Table", "qty": 2, "rate": 30000}],
         "received_qty": [1, 0, 0, 0]},
        {"id": "po2", "tenant_id": tenant, "status": "Draft", "division": "Furniture",
         "line_items": [{"description": "Draft Bed", "qty": 1, "rate": 1}]},
        {"id": "po3", "tenant_id": tenant, "status": "Received", "division": "Furniture",
         "line_items": [{"description": "Old Bed", "qty": 1, "rate": 1}], "received_qty": [1]},
    ])


# ── the pure rules ──────────────────────────────────────────────────────────
def test_incoming_is_what_is_still_to_come_on_issued_orders():
    pos = [{"id": "a", "status": "Issued", "expected_date": "2026-12-01",
            "line_items": [{"sku": "X", "qty": 5}, {"qty": 1, "is_charge": True}, {"qty": 2}]},
           {"id": "b", "status": "Draft", "line_items": [{"qty": 9}]}]
    lines = sc.incoming_lines(pos, {"a": [2, 1, 2]}, {"a": [100, 0, 50]})
    assert [(ln["index"], ln["qty"]) for ln in lines] == [(0, 3)]          # charge skipped, line 2 all received


def test_badges():
    today = date(2026, 11, 27)
    assert sc.badge({"in_stock": 2, "incoming": 0}, today) == {"text": "In stock", "detail": "", "tone": "stock"}
    b = sc.badge({"in_stock": 2, "incoming": 3, "expected_date": "2026-12-12"}, today, True)
    assert b["text"] == "2 in stock" and b["detail"] == "3 more arriving by 12 Dec"
    assert sc.badge({"in_stock": 0, "incoming": 1, "expected_date": "2027-01-05"}, today)["text"] == "Arriving by 5 Jan 2027"
    assert sc.badge({"in_stock": 0, "incoming": 1, "expected_date": "2026-11-01"}, today)["text"] == "Arriving soon"
    assert sc.badge({"in_stock": 0, "incoming": 1, "expected_date": ""}, today)["tone"] == "incoming"


# ── the screen's list ───────────────────────────────────────────────────────
def test_list_combines_stock_and_incoming_without_cost_or_vendor():
    run(_seed())
    out = run(server.stock_catalogue_items(user=ADMIN))
    rows = {r["key"]: r for r in out["rows"]}
    assert set(rows) == {"item:i1", "item:i2", "po:po1:1"}               # sold, empty, draft and received are out
    sofa = rows["item:i1"]
    assert sofa["kind"] == "stock" and sofa["in_stock"] == 3 and sofa["incoming"] == 3
    assert sofa["expected_date"] == "2099-12-12"
    table = rows["item:i2"]                                               # reserved now, two more on the way
    assert table["kind"] == "incoming" and table["in_stock"] == 0 and table["incoming"] == 2
    new = rows["po:po1:1"]
    assert new["kind"] == "incoming" and new["name"] == "RECLINER 2516" and new["sku"] == ""
    assert new["price"] > 25000 * 2.6 and new["price"] % 100 == 0 and any(f.startswith("Size:") for f in new["features"])
    assert out["counts"] == {"total": 3, "stock": 1, "incoming": 2}
    text = str(out).lower()
    for secret in ("secret supplier", "ven-77", "af/26-27", "40000", "cost"):
        assert secret not in text
    assert [r["key"] for r in out["rows"]][0] == "item:i1"                # stock first
    only_stock = run(server.stock_catalogue_items(kinds="stock", user=ADMIN))
    assert [r["key"] for r in only_stock["rows"]] == ["item:i1"]


def test_another_company_sees_nothing():
    run(_seed())
    assert run(server.stock_catalogue_items(user=OTHER))["rows"] == []


def test_needs_the_stock_grant():
    run(server.db.roles.insert_one({"id": "r1", "tenant_id": "madio", "permissions": [
        {"module": "documents", "view": True, "create": True}]}))
    clerk = {"id": "u5", "tenant_id": "madio", "name": "Clerk", "role": "user", "role_id": "r1"}
    with pytest.raises(HTTPException) as e:
        run(server.stock_catalogue_items(user=clerk))
    assert e.value.status_code == 403
    with pytest.raises(HTTPException):
        run(server.make_stock_catalogue({"all_matching": True}, user=clerk))


# ── the catalogue ───────────────────────────────────────────────────────────
def test_make_publishes_a_catalogue_with_labels_and_no_vendor():
    run(_seed())
    cat = run(server.make_stock_catalogue({"keys": ["item:i1", "po:po1:1"], "title": "Ready & arriving"}, user=ADMIN))
    assert cat["origin"] == "stock" and cat["item_count"] == 2 and cat["stock_count"] == 1
    assert cat["incoming_count"] == 1 and cat["entry_keys"] == ["item:i1", "po:po1:1"]
    assert cat["status"] == "Current" and cat["version"] == 1
    resp = run(server.catalogue_file(cat["id"], user=ADMIN))
    data = resp.body if hasattr(resp, "body") else Path(resp.path).read_bytes()
    text = _pdf_text(data)
    assert "In stock" in text and "Arriving by 12 Dec 2099" in text
    assert "MF-0001" in text and "Teak Sofa" in text and "RECLINER 2516" in text
    assert "1 in stock · 1 arriving" in text
    for secret in ("Secret Supplier", "VEN-77", "AF/26-27"):
        assert secret not in text
    listed = run(server.list_catalogues(user=ADMIN))
    assert [c["id"] for c in listed] == [cat["id"]]


def test_make_again_follows_todays_stock_and_keeps_shared_links():
    run(_seed())
    cat = run(server.make_stock_catalogue({"all_matching": True, "filters": {"kinds": ["stock", "incoming"]}},
                                          user=ADMIN))
    assert cat["item_count"] == 3
    # The recliners arrive and the sofa sells out: the next version follows.
    run(server.db.purchase_orders.update_one({"id": "po1"}, {"$set": {"received_qty": [4, 2, 0, 0]}}))
    run(server.db.inventory.update_one({"id": "i1"}, {"$set": {"qty": 0}}))
    again = run(server.regenerate_madio_catalogue(cat["id"], user=ADMIN))
    assert again["family_id"] == cat["family_id"] and again["version"] == 2
    assert again["entry_keys"] == ["item:i2"]                            # only the table is still on its way
    old = run(server.db.catalogues.find_one({"id": cat["id"]}, {"_id": 0}))
    assert old["status"] == "Archived"


def test_nothing_left_is_refused_and_other_catalogues_cant_be_replaced():
    run(_seed())
    with pytest.raises(HTTPException) as e:
        run(server.make_stock_catalogue({"keys": ["item:i3"]}, user=ADMIN))
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        run(server.make_stock_catalogue({"keys": []}, user=ADMIN))
    assert e.value.status_code == 400
    run(server.db.catalogues.insert_one({"id": "c1", "tenant_id": "madio", "family_id": "c1", "origin": "generated",
                                         "status": "Current", "title": "x"}))
    with pytest.raises(HTTPException) as e:
        run(server.make_stock_catalogue({"keys": ["item:i1"], "replaces": "c1"}, user=ADMIN))
    assert e.value.status_code == 400


def test_a_sold_item_on_order_keeps_its_code_and_picked_items_survive_a_filter_change():
    run(_seed())
    # MF-0003 is marked Sold, but two more are on an issued order: it shows as arriving under its own code.
    run(server.db.purchase_orders.insert_one({"id": "po4", "tenant_id": "madio", "status": "Issued", "division": "Furniture",
                                              "line_items": [{"sku": "MF-0003", "description": "vendor text", "qty": 2,
                                                              "rate": 100}]}))
    rows = {r["key"]: r for r in run(server.stock_catalogue_items(user=ADMIN))["rows"]}
    assert rows["item:i3"]["kind"] == "incoming" and rows["item:i3"]["in_stock"] == 0
    assert rows["item:i3"]["name"] == "Sold Chair" and not any(k.startswith("po:po4") for k in rows)
    # Picked while it was in stock (list filtered to In stock); all its pieces then get reserved, more are coming.
    cat = run(server.make_stock_catalogue({"keys": ["item:i1"], "filters": {"kinds": ["stock"]}}, user=ADMIN))
    run(server.db.stock_movements.insert_one({"id": "m2", "tenant_id": "madio", "type": "Reservation",
                                              "product_id": "MF-0001", "qty": 3}))
    again = run(server.regenerate_madio_catalogue(cat["id"], user=ADMIN))
    assert again["entry_keys"] == ["item:i1"] and again["incoming_count"] == 1


def test_the_catalogue_opens_with_an_about_page_that_staff_can_edit_or_leave_out():
    run(_seed())
    listed = run(server.stock_catalogue_items(user=ADMIN))
    assert "ready in our store today" in listed["intro"]
    cat = run(server.make_stock_catalogue({"keys": ["item:i1"]}, user=ADMIN))
    resp = run(server.catalogue_file(cat["id"], user=ADMIN))
    text = _pdf_text(resp.body if hasattr(resp, "body") else Path(resp.path).read_bytes())
    assert "About " in text and "ready in our store today" in text and "In this catalogue" in text
    assert text.index("About ") < text.index("Teak Sofa")                # the introduction comes before the products
    assert cat["intro"] == listed["intro"]
    # Staff's own words are printed, and kept when it is made again.
    own = run(server.make_stock_catalogue({"keys": ["item:i1"], "intro": "Family run since we opened.\n\n\n\nCome by."},
                                          user=ADMIN))
    assert own["intro"] == "Family run since we opened.\n\nCome by."
    again = run(server.regenerate_madio_catalogue(own["id"], user=ADMIN))
    assert again["intro"] == own["intro"]
    resp = run(server.catalogue_file(again["id"], user=ADMIN))
    text = _pdf_text(resp.body if hasattr(resp, "body") else Path(resp.path).read_bytes())
    assert "Family run since we opened." in text and "ready in our store today" not in text
    # An empty introduction leaves it out; the first page still tells what is in stock.
    none = run(server.make_stock_catalogue({"keys": ["item:i1"], "intro": ""}, user=ADMIN))
    resp = run(server.catalogue_file(none["id"], user=ADMIN))
    text = _pdf_text(resp.body if hasattr(resp, "body") else Path(resp.path).read_bytes())
    assert "About " not in text and "In this catalogue" in text


def test_the_first_page_introduces_the_company_and_the_stock_before_any_product_picture():
    import catalogue_pdf
    import quotation_templates
    import stock_catalogue as sc
    from datetime import date
    from pypdf import PdfReader

    preset = quotation_templates.division_preset("madio", "Furniture", {})
    pictured = [{"code": "MF-1", "name": "Sofa", "images": [_jpeg()], "price": 100}]
    bare = [{"code": "MF-1", "name": "Sofa", "images": [], "price": 100}]
    lines = ["2 products ready now at our store", "Includes Sofas"]

    def first_page(items, **kw):
        pdf = catalogue_pdf.render(title="T", items=items, preset=preset, tenant_id="madio", **kw)
        pages = PdfReader(io.BytesIO(pdf)).pages
        return pages[0], pages

    logo_only = len(first_page(bare)[0].images)
    page1, pages = first_page(pictured, intro="We are MADIO.\n\nCome and see.", summary=lines)
    text = page1.extract_text()
    assert "About " in text and "We are MADIO." in text and "In this catalogue" in text and "Includes Sofas" in text
    assert len(page1.images) == logo_only                             # no product picture on the first page
    assert "Sofa" in pages[1].extract_text() and len(pages[1].images) > logo_only
    assert len(pages) == 3                                            # first page, the product, how to order
    # With nothing to say, the cover still shows the first pictures (a one-combo offer sheet).
    assert len(first_page(pictured)[0].images) > logo_only
    # The summary: products ready, products on the way and the earliest date, the kinds, the price basis.
    rows = [{"kind": "stock", "category": "Sofas"}, {"kind": "stock", "category": "Sofas"},
            {"kind": "incoming", "category": "Beds", "expected_date": "2099-12-12"},
            {"kind": "incoming", "category": "", "expected_date": "2099-12-20"}]
    got = sc.summary(rows, date(2099, 1, 1))
    assert got == ["2 products ready now at our store", "2 products on the way to us, the first by 12 Dec: book them now",
                   "Includes Sofas, Beds", "Prices shown are before GST"]
    assert sc.summary(rows[:1], date(2099, 1, 1), show_prices=False) == ["1 product ready now at our store",
                                                                           "Includes Sofas"]


def test_every_product_picture_carries_the_logo_as_a_watermark():
    import catalogue_pdf
    import quotation_templates
    from pypdf import PdfReader

    preset = quotation_templates.division_preset("madio", "Furniture", {})
    items = [{"code": "MF-1", "name": "Sofa", "images": [_jpeg(), _jpeg()], "price": 100}]

    def pictures_on_product_page(watermark):
        pdf = catalogue_pdf.render(title="T", items=items, preset=preset, tenant_id="madio", watermark=watermark)
        page = PdfReader(io.BytesIO(pdf)).pages[1]                      # no intro: page 2 is the product
        return len(page.images)

    with_mark, without = pictures_on_product_page(True), pictures_on_product_page(False)
    assert without >= 2 and with_mark > without                       # the logo is drawn over the pictures
    assert catalogue_pdf._watermark_reader(None) is None


def _deck_text(data: bytes) -> str:
    from pptx import Presentation
    out = []
    for slide in Presentation(io.BytesIO(data)).slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                out.append(shape.text_frame.text)
    return "\n".join(out)


def test_each_catalogue_comes_with_the_same_pages_as_a_powerpoint():
    run(_seed())
    cat = run(server.make_stock_catalogue({"keys": ["item:i1", "po:po1:1"], "title": "Ready & arriving"}, user=ADMIN))
    assert cat["pptx_url"] and cat["pptx_size"] > 0
    resp = run(server.catalogue_pptx_file(cat["id"], user=ADMIN))
    data = resp.body if hasattr(resp, "body") else Path(resp.path).read_bytes()
    text = _deck_text(data)
    assert "Ready & arriving" in text and "About " in text and "In this catalogue" in text and "In stock" in text and "Arriving by 12 Dec 2099" in text
    assert "MF-0001" in text and "Teak Sofa" in text and "RECLINER 2516" in text and "before GST" in text
    for secret in ("Secret Supplier", "VEN-77", "AF/26-27"):
        assert secret not in text
    # Made again: a fresh deck with the new version.
    again = run(server.regenerate_madio_catalogue(cat["id"], user=ADMIN))
    assert again["pptx_url"] and again["pptx_url"] != cat["pptx_url"]
    # A catalogue made before decks existed says how to get one.
    run(server.db.catalogues.update_one({"id": again["id"]}, {"$set": {"pptx_url": ""}}))
    with pytest.raises(HTTPException) as e:
        run(server.catalogue_pptx_file(again["id"], user=ADMIN))
    assert e.value.status_code == 404 and "Make again" in e.value.detail


def test_powerpoint_shade_card_and_a_broken_picture():
    import catalogue_pptx
    import quotation_templates
    from pptx import Presentation

    preset = quotation_templates.division_preset("madio", "MAP", {})
    items = [{"code": f"MV-{n:04d}", "name": f"Shade {n}", "images": [_jpeg()], "price": 450, "features": ["Finish: Matt"]}
             for n in range(8)] + [{"code": "MV-0099", "name": "No picture", "images": ["data:image/png;base64,xx"]}]
    deck = Presentation(io.BytesIO(catalogue_pptx.render(title="Shades", items=items, preset=preset, tenant_id="madio",
                                                         layout="swatches")))
    assert len(deck.slides) == 1 + 2 + 1                                # cover, two grids of six, back
    assert catalogue_pptx._picture("not a picture") is None


def test_the_server_installs_the_powerpoint_library():
    # Render installs requirements-prod.txt; without python-pptx every catalogue would quietly have no deck.
    prod = (Path(__file__).resolve().parents[1] / "requirements-prod.txt").read_text().lower()
    assert "python-pptx" in prod


def test_a_deck_that_cant_be_saved_never_stops_the_pdf(monkeypatch):
    run(_seed())
    real_save = server.storage.save

    def save(tid, kind, name, data):
        if name.endswith(".pptx"):
            raise server.storage.SharePointError("upload failed")
        return real_save(tid, kind, name, data)

    monkeypatch.setattr(server.storage, "save", save)
    cat = run(server.make_stock_catalogue({"keys": ["item:i1"]}, user=ADMIN))
    assert cat["status"] == "Current" and cat["pptx_url"] == "" and cat["file_url"]
