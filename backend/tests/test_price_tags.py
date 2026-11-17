"""Showroom price tags, and what loading stock now carries for them: material, dimensions as printed, and an MRP worked
out from the landing price and a multiplier typed at loading (docs/PRICE_TAGS.md). Synthetic data."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import price_tags as pt  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
GSTIN = "27AAACD1234E1Z5"
DOC = ("Quotation\nQuotation No: Q/26/77\nDate: 20/10/2026\nGSTIN: " + GSTIN + "\n"
       "Description,HSN,Qty,Rate,GST %,Amount\n"
       "Sofa 3 seater SF-100 brown,94018000,2,30000,18,60000\n"
       "Dining Chair CH-763 grey,94018000,6,5000,18,30000\n"
       "Total,,,,,90000\n").encode()


def test_indian_grouping_and_tag_fields():
    assert [pt.inr(n) for n in (480000, 46280, 999, 0, 12345678)] == ["4,80,000", "46,280", "999", "0", "1,23,45,678"]
    f = pt.tag_fields({"sku": "ZZ-1", "model_no": "RS-12794-PR", "name": "3+2 recliner sofa set", "material_finish": "Pure leather",
                       "dimensions": "L-8.9*W-3.2*H-1.7", "mrp": 480000, "cost": 100000})
    assert f == {"code": "ZZ-1", "model": "RS-12794-PR", "type": "3+2 recliner sofa set", "material": "Pure leather",
                 "dimensions": "L-8.9*W-3.2*H-1.7", "price": "4,80,000"}
    assert "cost" not in f
    bench = pt.tag_fields({"sku": "ZZ-2", "name": "Bench", "mrp": 1})
    assert (bench["code"], bench["model"]) == ("ZZ-2", "")                                      # no model number: just our code
    assert pt.tag_fields({"sku": "ZZ-3", "model_no": "zz-3", "name": "x"})["model"] == ""        # same as our code: not repeated
    assert pt.tag_fields({"model_no": "M-9", "name": "x"})["code"] == "M-9"                      # no stock code yet: the model
    assert pt.dimensions_text({"width_mm": 1410, "depth_mm": 520, "height_mm": 770}) == "141 x 52 x 77 cm"
    assert pt.dimensions_text({}) == ""


def test_six_tags_to_a_page():
    items = [{"id": str(i), "sku": f"ZZ-{i}", "name": f"ZZ Chair {i}", "model_no": f"C-{i}", "material_finish": "Vegan leather",
              "dimensions": "60 x 61 x 88.5 cm", "mrp": 32000 + i} for i in range(8)]
    reader = PdfReader(io.BytesIO(pt.render(items)))
    assert len(reader.pages) == 2
    first = reader.pages[0].extract_text()
    assert first.count("PRICE:") == 6 and "Product Code:" in first and "C-0" in first and "32,000/-" in first
    assert "DIMENSIONS:" in first and "Vegan leather" in first
    assert reader.pages[1].extract_text().count("PRICE:") == 2


@pytest.fixture()
def api(monkeypatch, tmp_path):
    db = AsyncMongoMockClient()["price_tags"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(server.storage, "UPLOAD_ROOT", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.vendors.insert_one({"id": "v1", "tenant_id": T, "name": "Demo Mobilia", "code": "V-01", "gstin": GSTIN,
                                     "division": "Furniture"})
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "MF-0100", "name": "ZZ Bench", "model_no": "B-1", "mrp": 46280, "cost": 9000,
             "material_finish": "Vegan leather", "dimensions": "141 x 52 x 77 cm", "qty": 1},
            {"id": "x1", "tenant_id": "othercorp", "sku": "OC-1", "name": "OC Secret Sofa", "mrp": 5, "qty": 1}])
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_tag_sheet_prints_only_this_companys_items_and_never_the_cost(api):
    client, _ = api
    r = client.post("/api/inventory/price-tags.pdf", headers=ADMIN, json={"ids": ["i1", "x1", "nope"]})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    text = _squash(PdfReader(io.BytesIO(r.content)).pages[0].extract_text())      # a tag wraps long values
    assert "B-1" in text and "ZZBench" in text and "46,280/-" in text and "141x52x77cm" in text
    assert "OCSecretSofa" not in text and "9,000" not in text
    assert client.post("/api/inventory/price-tags.pdf", headers=OTHER, json={"ids": ["i1"]}).status_code == 404
    assert client.post("/api/inventory/price-tags.pdf", headers=ADMIN, json={"ids": []}).status_code == 400


def _squash(text):
    return "".join(text.split())


def _lines(preview, **extra):
    return [{"description": ln["description"], "qty": ln["qty"], "rate": ln["rate"], "unit": ln["unit"], "hsn": ln["hsn"],
             "tax_pct": ln["tax_pct"], "discount_pct": ln["discount_pct"], "is_charge": ln["is_charge"],
             "picture_id": ln["picture_id"], "include": True, "sku": ln["new_item"]["sku"],
             "name": ln["new_item"].get("name") or ln["description"], "model_no": ln["new_item"].get("model_no") or "",
             "category": "", "mrp": ln["new_item"]["mrp"], **extra} for ln in preview["lines"]]


def _read(client):
    return client.post("/api/inventory/import-document/read", headers=ADMIN, data={},
                       files={"file": ("quote.csv", DOC, "text/csv")}).json()


def test_loading_with_a_multiplier_sets_the_mrp_from_the_landing_price(api):
    client, db = api
    p = _read(client)
    r = client.post("/api/inventory/import-document/apply", headers=ADMIN, json={
        "vendor_id": "v1", "markup": 3, "lines": _lines(p, mrp_auto=True, mrp=1)})
    assert r.status_code == 200, r.text
    sofa = asyncio.run(db.inventory.find_one({"sku": "MF-0101"}))
    assert sofa["cost"] == 30000 and sofa["mrp"] == 90000            # 30,000 x 3, not the 1 sent from the screen
    chair = asyncio.run(db.inventory.find_one({"sku": "MF-0102"}))
    assert chair["mrp"] == 15000


def test_a_typed_mrp_is_kept_and_a_wild_multiplier_is_refused(api):
    client, db = api
    p = _read(client)
    lines = _lines(p)
    lines[0]["mrp"] = 77777
    assert client.post("/api/inventory/import-document/apply", headers=ADMIN,
                       json={"vendor_id": "v1", "markup": 50, "lines": lines}).status_code == 400
    assert asyncio.run(db.inventory.count_documents({"tenant_id": T})) == 1
    r = client.post("/api/inventory/import-document/apply", headers=ADMIN, json={"vendor_id": "v1", "markup": 3, "lines": lines})
    assert r.status_code == 200, r.text
    assert asyncio.run(db.inventory.find_one({"sku": "MF-0101"}))["mrp"] == 77777


def test_material_and_dimensions_typed_at_loading_reach_the_item_and_its_tag(api):
    client, db = api
    p = _read(client)
    lines = _lines(p, material_finish="Pure leather (skin touch)", dimensions="L-8.9*W-3.2*H-1.7")
    assert client.post("/api/inventory/import-document/apply", headers=ADMIN,
                       json={"vendor_id": "v1", "lines": lines}).status_code == 200
    sofa = asyncio.run(db.inventory.find_one({"sku": "MF-0101"}))
    assert sofa["material_finish"] == "Pure leather (skin touch)" and sofa["dimensions"] == "L-8.9*W-3.2*H-1.7"
    text = _squash(PdfReader(io.BytesIO(client.post("/api/inventory/price-tags.pdf", headers=ADMIN,
                                                    json={"ids": [sofa["id"]]}).content)).pages[0].extract_text())
    assert "Pureleather(skintouch)" in text and "L-8.9*W-3.2*H-1.7" in text


def test_receive_goods_takes_the_multiplier_too(api):
    client, db = api
    po = client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "status": "Issued", "line_items": [
        {"description": "ZZ Side table ST-9", "qty": 1, "rate": 20000, "tax_pct": 18}]}).json()
    plan = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=ADMIN).json()
    item = {**plan["lines"][0]["new_item"], "mrp": 5, "mrp_auto": True, "material_finish": "Solid wood", "dimensions": "50 x 50 x 55 cm"}
    r = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN,
                    json={"markup": 2.5, "lines": [{"index": 0, "qty": 1, "new_item": item}]})
    assert r.status_code == 200, r.text
    made = asyncio.run(db.inventory.find_one({"sku": item["sku"]}))
    assert made["mrp"] == 50000 and made["material_finish"] == "Solid wood" and made["dimensions"] == "50 x 50 x 55 cm"
