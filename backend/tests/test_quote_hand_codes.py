"""A product added to a quotation by hand gets a MADIO code (docs/QUOTATIONS.md "Products added by hand get an MV code").

On a Furniture-style quotation (catalogue layout) a line typed in with no product code becomes a Virtual Catalogue
item under the next MV code, which is also the line's model number, so the product can be found and quoted again.
D&W openings and MAP areas are specifications, not products, and get none; a typed model number is kept. Partner
products picked from the Virtual Catalogue print their MV code as their model number."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import QuoteCreate, QuoteLineCreate  # noqa: E402

T = server.DEFAULT_TENANT
A = {"id": "u1", "tenant_id": T, "name": "Admin", "role": "admin", "username": "admin"}
B = {**A, "id": "u2", "tenant_id": "other-co"}


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


create_quote = _route("/api/quotes", "POST")
add_line = _route("/api/quote-lines", "POST")
update_line = _route("/api/quote-lines/{item_id}", "PUT")
delete_line = _route("/api/quote-lines/{item_id}", "DELETE")


def run(c):
    return asyncio.run(c)


PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["quote_hand_codes"]
    monkeypatch.setattr(server, "db", mock)
    # MV-0001 is a partner product already; MV-0002 a stock item someone gave a code in the same series.
    run(mock.virtual_items.insert_one({"id": "v1", "tenant_id": T, "sku": "MV-0001", "name": "Dining table",
                                       "mrp": 80000, "images": [], "virtual": True, "status": "Active"}))
    run(mock.inventory.insert_one({"id": "i1", "tenant_id": T, "sku": "MV-0002", "name": "Old stool", "qty": 1}))
    run(mock.inventory.insert_one({"id": "i2", "tenant_id": T, "sku": "SOFA-1", "name": "Sofa", "mrp": 59000,
                                   "qty": 3}))
    return mock


def quote(division="Furniture", user=A):
    return run(create_quote(QuoteCreate(quote_no="", date="2026-12-14", customer="Ravi", phone="9876500011",
                                        division=division, stage="Quoted", terms=[], line_items=[]), user=user))


def line(qid, user=A, **kw):
    desc = kw.pop("description", "Item")
    return run(add_line(QuoteLineCreate(quote_id=qid, description=desc, qty=1, rate=kw.pop("rate", 1000), **kw),
                        user=user))


def stored(db, lid):
    return run(db.quote_lines.find_one({"id": lid}, {"_id": 0}))


def test_a_product_typed_by_hand_gets_the_next_mv_code(db):
    q = quote()
    made = line(q["id"], description="Teak accent chair", rate=24000, specs={"size": "700 x 750 mm"})
    assert made["sku"] == made["model_no"] == "MV-0003"          # clear of the catalogue's and stock's codes
    saved = stored(db, made["id"])
    assert saved["sku"] == saved["model_no"] == "MV-0003" and saved["hand_code"] is True
    item = run(db.virtual_items.find_one({"sku": "MV-0003"}, {"_id": 0}))
    assert item["name"] == "Teak accent chair" and item["mrp"] == 24000 and item["division"] == "Furniture"
    assert item["origin"] == "quote" and item["source_line_id"] == made["id"] and item["virtual"] is True
    assert item["cost"] == 0 and item["vendor_id"] == "" and item["tenant_id"] == T
    assert item["dimensions"] == "700 x 750 mm"
    second = line(q["id"], description="Side table")
    assert second["sku"] == "MV-0004"


def test_a_stock_line_and_a_typed_model_number_are_left_alone(db):
    q = quote()
    stock = line(q["id"], sku="SOFA-1", description="Sofa")
    assert stock["sku"] == "SOFA-1" and not stock.get("hand_code")
    typed = line(q["id"], description="Lounge chair", model_no="LC-77")
    assert typed["sku"] == "" and typed["model_no"] == "LC-77"
    service = line(q["id"], description="Installation", sac="995419")
    assert service["sku"] == ""
    assert run(db.virtual_items.count_documents({"origin": "quote"})) == 0


@pytest.mark.parametrize("division", ["D&W", "MAP"])
def test_openings_and_areas_get_no_code(db, division):
    q = quote(division)
    made = line(q["id"], description="Sliding window W1")
    assert made["sku"] == "" and not stored(db, made["id"]).get("hand_code")
    assert run(db.virtual_items.count_documents({"origin": "quote"})) == 0


def test_a_blank_workspace_line_gets_its_code_once_named_and_keeps_it(db):
    q = quote()
    blank = line(q["id"], description="")
    assert blank["sku"] == ""                                     # nothing typed yet: no code
    named = run(update_line(blank["id"], {"description": "Sof", "rate": 50000}, user=A))
    assert named["sku"] == named["model_no"] == "MV-0003"
    # The screen's next save still holds the line from before the code came, with the sku blank.
    later = run(update_line(blank["id"], {"description": "Sofa 3 seater", "sku": "", "model_no": "",
                                          "rate": 52000}, user=A))
    assert later["sku"] == later["model_no"] == "MV-0003"
    item = run(db.virtual_items.find_one({"sku": "MV-0003"}, {"_id": 0}))
    assert item["name"] == "Sofa 3 seater" and item["mrp"] == 52000      # the item follows the line
    assert run(db.virtual_items.count_documents({"origin": "quote"})) == 1


def test_a_deleted_line_takes_its_own_item_unless_the_code_is_used_again(db):
    q = quote()
    gone = line(q["id"], description="Bar stool")
    run(delete_line(gone["id"], user=A))
    assert not run(db.virtual_items.find_one({"sku": gone["sku"]}))
    kept = line(q["id"], description="Coffee table")
    again = line(quote()["id"], sku=kept["sku"], description="Coffee table")   # quoted again on another quotation
    assert again["sku"] == kept["sku"]
    run(delete_line(kept["id"], user=A))
    assert run(db.virtual_items.find_one({"sku": kept["sku"]}))


def test_the_form_saving_its_lines_afresh_keeps_the_same_item(db):
    q = quote()
    first = line(q["id"], description="Ottoman")
    run(db.quote_lines.delete_many({"id": first["id"]}))          # the Quotations form re-saves its lines
    redo = line(q["id"], sku=first["sku"], description="Ottoman round")
    assert redo["sku"] == first["sku"] and stored(db, redo["id"])["hand_code"] is True
    assert redo["model_no"] == stored(db, redo["id"])["model_no"] == first["sku"]   # model number back too
    item = run(db.virtual_items.find_one({"sku": first["sku"]}, {"_id": 0}))
    assert item["source_line_id"] == redo["id"] and item["name"] == "Ottoman round"
    assert run(db.virtual_items.count_documents({"origin": "quote"})) == 1


def test_each_company_counts_its_own_codes(db):
    theirs = line(quote(user=B)["id"], user=B, description="Armchair")
    assert theirs["sku"] == "MV-0001"                              # the other company has no MV codes yet
    item = run(db.virtual_items.find_one({"sku": "MV-0001", "tenant_id": "other-co"}, {"_id": 0}))
    assert item["name"] == "Armchair"


def test_a_partner_product_prints_its_mv_code_as_model_number(db):
    products = run(server._products_by_sku(["MV-0001", "SOFA-1"], A, ("name", "mrp", "model_no")))
    assert products["MV-0001"]["model_no"] == "MV-0001" and products["MV-0001"]["virtual"] is True


def test_a_photo_taken_off_the_line_comes_off_the_item(db):
    q = quote()
    made = line(q["id"], description="Pouf", image_url=PNG)
    assert run(db.virtual_items.find_one({"sku": made["sku"]}, {"_id": 0}))["images"] == [PNG]
    run(update_line(made["id"], {"image_url": ""}, user=A))
    item = run(db.virtual_items.find_one({"sku": made["sku"]}, {"_id": 0}))
    assert item["images"] == [] and item["thumb"] == ""


def test_a_code_quoted_again_elsewhere_stops_following_the_first_line(db):
    first = line(quote()["id"], description="Rocking chair", rate=30000)
    line(quote()["id"], sku=first["sku"], description="Rocking chair")
    run(update_line(first["id"], {"description": "Rocking chair, walnut", "rate": 35000}, user=A))
    item = run(db.virtual_items.find_one({"sku": first["sku"]}, {"_id": 0}))
    assert item["name"] == "Rocking chair" and item["mrp"] == 30000
