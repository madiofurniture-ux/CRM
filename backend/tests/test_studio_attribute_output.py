"""Architect Studio slice 5: catalogue attributes on the moodboard PDF and on the lines of a draft quotation.

Furniture and MAP lines carry the attributes that describe the product; Doors & Windows details go to the internal timeline as an
unconfirmed reference and never onto a printed line or the estimator's `specs`. A board's chosen variant outranks the product's own
attribute of the same meaning. The PDF prints details, the primary picture's caption and architect-marked documents only."""
import asyncio
import io
import json
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import studio  # noqa: E402
import studio_catalogue as sc  # noqa: E402
from test_architect_studio import SECRET_VENDOR, TENANT, _add, _board, _do, STRICT_ROLES  # noqa: E402,F401
from test_studio_catalogue import (  # noqa: E402,F401
    LEAKS, PDF, _attrs, _doc, _img, _row, cat, raw_image, world,
)

STRICT_ROLES = True


def _quote(client, bid, who="rep1", division=None):
    r = _do(client, who, "POST", f"/api/moodboards/{bid}/request-quotation", {"division": division} if division else {})
    assert r.status_code == 200, r.text
    return r.json()


def _lines(db, qid):
    return asyncio.run(db.quote_lines.find({"quote_id": qid}, {"_id": 0}).to_list(50))


def _pdf_text(client, bid, who="rep1", prices=False):
    r = _do(client, who, "GET", f"/api/moodboards/{bid}/pdf" + ("?prices=true" if prices else ""))
    assert r.status_code == 200, r.text
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages), r.content


def _ready(client, skus, **variant_for):
    b = _board(client, "rep1", customer_id="c1", project_id="p1")
    for sku in skus:
        _add(client, b["id"], sku, variant=variant_for.get(sku))
    return b["id"]


def test_furniture_lines_carry_product_attributes_but_a_chosen_variant_wins(cat):
    client, db = cat
    _attrs(client, "MV-0001", {"room": "Dining", "material": ["Oak", "Steel"], "finish": "Matt", "colour": "Natural", "style": "Classic",
                               "width_mm": 1800, "height_mm": 750})
    bid = _ready(client, ["MV-0001"], **{"MV-0001": {"colour": "Walnut"}})
    q = _quote(client, bid)["quote"]
    [line] = _lines(db, q["id"])
    d = line["description"]
    assert "Oak dining table".lower() in d.lower() and "Size: 1800 × 900 mm" in d
    assert "Colour: Walnut" in d                                   # the architect's choice, printed once
    assert d.count("Colour") == 1 and "Natural" not in d           # not alongside the product's own colour
    assert "Material: Oak, Steel" in d and "Finish: Matt" in d
    assert "Room" not in d and "Classic" not in d and "1800.0" not in d and "750" not in d   # context and numeric sizes stay off the line
    assert not line.get("specs") and line["price_auto"] is True


def test_map_lines_carry_finish_texture_and_colour(cat):
    client, db = cat
    _attrs(client, "MV-0003", {"finish_type": "Cimento - WS", "texture": "Fine", "colour_name": "Sand", "colour_code": "AL-104",
                               "application": ["Interior", "Exterior"], "sample_available": True})
    q = _quote(client, _ready(client, ["MV-0003"]))["quote"]
    [line] = _lines(db, q["id"])
    for want in ("Finish type: Cimento - WS", "Texture: Fine", "Colour name: Sand", "Colour code: AL-104", "Application: Interior, Exterior"):
        assert want in line["description"], want
    assert "Sample" not in line["description"]
    # the board chose a finish: the product's own finish type is not repeated
    q2 = _quote(client, _ready(client, ["MV-0003"], **{"MV-0003": {"finish": "Lime wash"}}))["quote"]
    d2 = _lines(db, q2["id"])[0]["description"]
    assert "Finish: Lime wash" in d2 and "Finish type" not in d2 and "Colour name: Sand" in d2


def test_doors_and_windows_details_stay_off_the_printed_line_and_the_estimators_specs(cat):
    client, db = cat
    _attrs(client, "MV-0002", {"configuration": "sliding", "series": "Madio Core 40", "glass_spec": "5 mm Clear", "width_mm": 1500})
    out = _quote(client, _ready(client, ["MV-0002"]))
    q = out["quote"]
    [line] = _lines(db, q["id"])
    assert line["description"] == "Sliding Window 3 Track — Size: 1500 × 1200 mm"          # exactly what it was before attributes existed
    assert not line.get("specs") and not line.get("w") and not line.get("h") and line["rate"] == 0
    assert q["needs_estimator"] is True and q["needs_pricing"] is True
    quote = asyncio.run(db.quotes.find_one({"id": q["id"]}))
    ref = [e["text"] for e in quote["log"] if "Catalogue details for the estimator" in e["text"]]
    assert len(ref) == 1 and "MV-0002: Series / system: Madio Core 40; Configuration: Sliding; Glass: 5 mm Clear" in ref[0]
    assert "reference only, not confirmed" in ref[0] and "1500" not in ref[0]


def test_products_without_attributes_make_exactly_the_lines_they_made_before(cat):
    client, db = cat
    q = _quote(client, _ready(client, ["MV-0001"], **{"MV-0001": {"finish": "Matt"}}))["quote"]
    [line] = _lines(db, q["id"])
    assert line["description"] == "Oak Dining Table — Size: 1800 × 900 mm — Finish: Matt"
    quote = asyncio.run(db.quotes.find_one({"id": q["id"]}))
    assert not any("Catalogue details" in e["text"] for e in quote["log"])


def test_later_changes_to_attributes_never_alter_a_quote_that_exists(cat):
    client, db = cat
    _attrs(client, "MV-0001", {"material": ["Oak"]})
    bid = _ready(client, ["MV-0001"])
    q = _quote(client, bid)["quote"]
    asyncio.run(db.quotes.update_one({"id": q["id"]}, {"$set": {"approval": "approved", "approved_by": "Boss"}}))
    snap = lambda: (asyncio.run(db.quotes.find({}, {"_id": 0}).to_list(50)), asyncio.run(db.quote_lines.find({}, {"_id": 0}).to_list(50)))  # noqa: E731
    before = snap()
    _attrs(client, "MV-0001", {"material": ["Teak"], "finish": "Gloss"})
    again = _quote(client, bid)
    assert again["created"] is False and again["quote"]["id"] == q["id"]
    assert snap() == before and "Oak" in _lines(db, q["id"])[0]["description"] and "Teak" not in _lines(db, q["id"])[0]["description"]


def test_the_pdf_prints_details_the_caption_and_architect_documents_only(cat):
    client, db = cat
    _attrs(client, "MV-0001", {"room": "Dining", "material": ["Oak"], "finish": "Matt", "colour": "Natural", "width_mm": 1800})
    client_img = _img(client, "MV-0001", name="c.png", content=raw_image("PNG", (90, 60), (5, 5, 5)), data={"caption": "Natural daylight"})
    assert client_img.status_code == 200
    # the caption belongs to the PRIMARY picture, so make that one primary
    pid = client_img.json()["added_image_id"]
    assert _do(client, "curator", "PUT", "/api/studio/products/MV-0001/images", {"primary": pid}).status_code == 200
    _doc(client, "MV-0001", title="Public spec", audience="architect", revision="B")
    _doc(client, "MV-0001", title="Supplier terms INTERNAL", audience="internal")
    bid = _ready(client, ["MV-0001"], **{"MV-0001": {"colour": "Walnut"}})
    for who in ("rep1", "boss"):                                         # whoever exports gets the same, architect-safe, PDF
        text, raw = _pdf_text(client, bid, who)
        assert "Material: Oak" in text and "Finish: Matt" in text and "Room: Dining" in text
        assert "Colour: Walnut" in text and "Natural" not in text.replace("Natural daylight", "")      # variant wins over the product's colour
        assert "Natural daylight" in text
        assert "Public spec (rev B)" in text and "INTERNAL" not in text and "Supplier terms" not in text
        assert "1800" in text and "1800.0" not in text                                                    # the printed size only, never the numeric attribute
        assert SECRET_VENDOR not in text and b"12345.0" not in raw


def test_the_pdf_keeps_notes_and_never_overflows_when_there_are_many_details(cat):
    client, db = cat
    _attrs(client, "MV-0003", {"finish_type": "Cimento - WS", "texture": "T" * 55, "colour_name": "C" * 55, "colour_code": "AL-104",
                               "application": [f"Area{i}" for i in range(8)], "sample_available": True})
    for n in range(6):
        _doc(client, "MV-0003", title=f"Architect document number {n} with a long title", audience="architect")
    bid = _ready(client, ["MV-0003", "MV-0001"])
    _do(client, "rep1", "GET", f"/api/moodboards/{bid}")
    board = _do(client, "rep1", "GET", f"/api/moodboards/{bid}").json()
    item = next(i["id"] for i in board["items"] if i["sku"] == "MV-0003")
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{bid}/items/{item}", {"note": "Keep this note on the page"}).status_code == 200
    text, _ = _pdf_text(client, bid)
    assert "Keep this note on the page" in text and "Finish type: Cimento - WS" in text
    assert "Area0" in text


def test_the_pdf_shows_doors_and_windows_details_as_indicative(cat):
    client, db = cat
    _attrs(client, "MV-0002", {"configuration": "Fixed", "series": "Madio Core 40", "width_mm": 1500})
    text, _ = _pdf_text(client, _ready(client, ["MV-0002"]))
    assert "Configuration: Fixed" in text and "Series / system: Madio Core 40" in text and "Indicative" in text and "1500.0" not in text


def test_display_pairs_is_pure_and_respects_the_schema():
    attrs = {"room": "Dining", "material": ["Oak"], "width_mm": 1800, "series": "Not a furniture attribute", "colour": ""}
    assert sc.display_pairs("Furniture", attrs) == [("Room", "Dining"), ("Material", "Oak")]
    assert sc.display_pairs("Furniture", attrs, {"material": "Teak"}) == [("Room", "Dining")]
    assert sc.display_pairs("Furniture", attrs, None, ("material",)) == [("Material", "Oak")]
    assert sc.display_pairs("Doors & Windows", {"configuration": "Sliding", "sample_available": True}) == [("Configuration", "Sliding")]
    assert sc.display_pairs("MAP", {"sample_available": True, "colour_code": "AL-1"}) == [("Colour code", "AL-1"), ("Sample available", "Yes")]
    assert sc.display_pairs("Unknown", attrs) == sc.display_pairs("Furniture", attrs)       # an unknown division reads as Furniture, as the quote engine does
    plan = studio.quote_plan([{"sku": "A", "name": "Door", "variant": {}}], {"A": {"attributes": {"series": "S"}, "mrp": 10}}, "D&W")
    assert "S" not in plan["lines"][0]["description"] and plan["reference"] == ["A: Series / system: S"]
