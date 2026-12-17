"""A product picked onto a quotation from stock or the Virtual Catalogue brings its picture with it (AS-7): the line
keeps a copy, the workspace shows it and the PDF prints it, and a later picture change in the catalogue leaves the
quotation as it was made."""
import asyncio
import base64
import io
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient
from PIL import Image
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import QuoteCreate, QuoteLineCreate  # noqa: E402

T = server.DEFAULT_TENANT
A = {"id": "u1", "tenant_id": T, "name": "Admin", "role": "admin", "username": "admin"}


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


create_quote = _route("/api/quotes", "POST")
add_line = _route("/api/quote-lines", "POST")
update_line = _route("/api/quote-lines/{item_id}", "PUT")
quote_pdf = _route("/api/quotes/{quote_id}/pdf", "GET")


def run(c):
    return asyncio.run(c)


def picture(colour, px=1200):
    buf = io.BytesIO()
    Image.new("RGB", (px, px // 2), colour).save(buf, "JPEG", quality=95)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


RED, BLUE = picture((200, 30, 30)), picture((30, 30, 200))


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["quote_line_pictures"]
    monkeypatch.setattr(server, "db", mock)
    run(mock.inventory.insert_one({"id": "i1", "tenant_id": T, "sku": "SOFA-1", "name": "Sofa", "mrp": 59000,
                                   "qty": 30, "image_url": RED}))
    run(mock.virtual_items.insert_one({"id": "v1", "tenant_id": T, "sku": "MV-0001", "name": "Dining table",
                                       "mrp": 80000, "images": [BLUE]}))
    run(mock.inventory.insert_one({"id": "i2", "tenant_id": "othercorp", "sku": "OTHER-1", "image_url": BLUE}))
    return mock


def quote(division="Furniture"):
    return run(create_quote(QuoteCreate(quote_no="", date="2026-10-21", customer="Ravi", phone="9876500011",
                                        division=division, stage="Quoted", terms=[], line_items=[]), user=A))


def line(qid, **kw):
    desc = kw.pop("description", "Item")
    return run(add_line(QuoteLineCreate(quote_id=qid, description=desc, qty=1, rate=1000, **kw), user=A))


def pixels(data_url):
    raw = base64.b64decode(data_url.split(",", 1)[1])
    return Image.open(io.BytesIO(raw)).size


def test_a_stock_or_catalogue_product_brings_its_picture(db):
    q = quote()
    stock = line(q["id"], sku="SOFA-1")
    virtual = line(q["id"], sku="MV-0001")
    assert stock["image_url"].startswith("data:image/jpeg") and max(pixels(stock["image_url"])) <= 600
    assert virtual["image_url"].startswith("data:image/jpeg") and max(pixels(virtual["image_url"])) <= 600
    typed = line(q["id"], description="Custom sofa")                 # no product: no picture invented
    assert not typed.get("image_url")


def test_the_quote_keeps_its_picture_when_the_catalogue_changes(db):
    q = quote()
    l1 = line(q["id"], sku="SOFA-1")
    run(db.inventory.update_one({"sku": "SOFA-1"}, {"$set": {"image_url": BLUE}}))
    saved = run(db.quote_lines.find_one({"id": l1["id"]}, {"_id": 0}))
    assert saved["image_url"] == l1["image_url"]
    red = Image.open(io.BytesIO(base64.b64decode(saved["image_url"].split(",", 1)[1]))).convert("RGB").getpixel((5, 5))
    assert red[0] > 150 and red[2] < 100


def test_a_chosen_or_removed_picture_is_respected(db):
    q = quote()
    own = picture((20, 160, 20), 300)
    mine = line(q["id"], sku="SOFA-1", image_url=own)
    assert mine["image_url"] == own                                   # a picture given with the line wins
    l2 = line(q["id"], sku="SOFA-1")
    cleared = run(update_line(l2["id"], {"image_url": "", "qty": 2}, user=A))
    assert cleared["image_url"] == ""                                 # removed in the workspace: stays removed
    assert run(update_line(l2["id"], {"qty": 3}, user=A))["image_url"] == ""     # a later edit doesn't bring it back
    swapped = run(update_line(l2["id"], {"sku": "MV-0001", "description": "Table"}, user=A))
    assert swapped["image_url"].startswith("data:image/jpeg")         # a different product brings its own


def test_another_companys_product_lends_no_picture(db):
    q = quote()
    assert not line(q["id"], sku="OTHER-1").get("image_url")


def test_the_pdf_prints_the_line_picture(db):
    q = quote()
    line(q["id"], sku="SOFA-1", description="Sofa")
    resp = run(quote_pdf(q["id"], user=A))
    reader = PdfReader(io.BytesIO(resp.body))
    images = [img for p in reader.pages for img in p.images]
    assert any(i.image.size[0] >= 100 for i in images)


def test_quote_picture_shrinks_only_large_pictures():
    small = picture((1, 2, 3), 200)
    assert server._quote_picture(small) == small
    assert max(pixels(server._quote_picture(RED))) <= 600
    assert server._quote_picture("https://example.com/x.jpg") == ""
    assert server._quote_picture("not a picture") == ""
