"""Add stock from a vendor document (docs/STOCK_DOCUMENT_IMPORT.md): read into a preview, then create the ticked items
and put their quantities on the shelf. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
GSTIN = "27AAACD1234E1Z5"

DOC = ("Quotation\nQuotation No: Q/26/55\nDate: 20/10/2026\nGSTIN: " + GSTIN + "\n"
       "Description,HSN,Qty,Rate,GST %,Amount\n"
       "Sofa 3 seater SF-100 brown,94018000,2,30000,18,60000\n"
       "Dining Chair CH-763 grey,94018000,6,5000,18,30000\n"
       "Transport charges,,1,9000,18,9000\n"
       "Total,,,,,99000\n").encode()


@pytest.fixture()
def api(monkeypatch, tmp_path):
    db = AsyncMongoMockClient()["stock_doc"]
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
        await db.inventory.insert_one({"id": "i1", "tenant_id": T, "sku": "MF-0100", "name": "Old table", "qty": 4,
                                       "model_no": "TB-9", "category": "", "division": "Furniture"})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _read(client, raw=DOC, headers=ADMIN, **data):
    return client.post("/api/inventory/import-document/read", headers=headers, data=data,
                       files={"file": ("quote.csv", raw, "text/csv")})


def _lines(preview):
    return [{"description": ln["description"], "qty": ln["qty"], "rate": ln["rate"], "unit": ln["unit"],
             "hsn": ln["hsn"], "tax_pct": ln["tax_pct"], "discount_pct": ln["discount_pct"], "is_charge": ln["is_charge"],
             "picture_id": ln["picture_id"], "include": not ln["is_charge"],
             "sku": ln["new_item"]["sku"], "name": ln["new_item"].get("name") or ln["description"],
             "model_no": ln["new_item"].get("model_no") or "", "category": ln["new_item"].get("category") or "",
             "mrp": ln["new_item"]["mrp"]} for ln in preview["lines"]]


def test_read_previews_without_saving(api):
    client, db = api
    r = _read(client)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["vendor"]["id"] == "v1" and p["division"] == "Furniture"
    assert [ln["is_charge"] for ln in p["lines"]] == [False, False, True]
    skus = [ln["new_item"]["sku"] for ln in p["lines"]]
    assert skus[:2] == ["MF-0101", "MF-0102"] and skus[2] == ""      # continues the company's series; a charge is not stock
    assert p["lines"][0]["landing_cost"] > 30000                       # the transport is spread over the two products
    assert asyncio.run(db.inventory.count_documents({})) == 1          # nothing saved


def test_apply_creates_items_and_puts_the_quantities_on_the_shelf(api):
    client, db = api
    p = _read(client).json()
    r = client.post("/api/inventory/import-document/apply", headers=ADMIN, json={
        "vendor_id": "v1", "division": "Furniture", "billing_pct": 100, "reference": p["reference"], "lines": _lines(p)})
    assert r.status_code == 200, r.text
    assert [c["sku"] for c in r.json()["created"]] == ["MF-0101", "MF-0102"]
    sofa = asyncio.run(db.inventory.find_one({"sku": "MF-0101"}))
    assert sofa["qty"] == 2 and sofa["vendor_id"] == "v1" and sofa["tenant_id"] == T
    assert sofa["cost"] > 30000 and sofa["gst_pct"] == 18               # landing cost worked out on the server
    moves = asyncio.run(db.stock_movements.find({"type": "Receipt"}).to_list(10))
    assert sorted(m["product_id"] for m in moves) == ["MF-0101", "MF-0102"]
    assert all(m["tenant_id"] == T for m in moves)


def test_a_cost_typed_on_the_screen_is_never_used(api):
    client, db = api
    p = _read(client).json()
    lines = _lines(p)
    lines[0]["cost"] = 1                                                # not a field: ignored
    client.post("/api/inventory/import-document/apply", headers=ADMIN, json={"vendor_id": "v1", "lines": lines})
    sofa = asyncio.run(db.inventory.find_one({"sku": "MF-0101"}))
    assert sofa["cost"] > 30000


def test_without_adding_stock_the_items_start_at_zero(api):
    client, db = api
    p = _read(client).json()
    r = client.post("/api/inventory/import-document/apply", headers=ADMIN,
                    json={"vendor_id": "v1", "add_stock": False, "lines": _lines(p)})
    assert r.status_code == 200 and r.json()["stock_added"] is False
    assert asyncio.run(db.inventory.find_one({"sku": "MF-0101"}))["qty"] == 0
    assert asyncio.run(db.stock_movements.count_documents({})) == 0


def test_a_code_already_in_stock_saves_nothing(api):
    client, db = api
    p = _read(client).json()
    lines = _lines(p)
    lines[1]["sku"] = "mf-0100"                                         # the old table's code, typed in lower case
    r = client.post("/api/inventory/import-document/apply", headers=ADMIN, json={"vendor_id": "v1", "lines": lines})
    assert r.status_code == 400 and "already in stock" in r.json()["detail"]
    assert asyncio.run(db.inventory.count_documents({})) == 1           # the first line was not made either


def test_two_new_items_cannot_share_a_code(api):
    client, db = api
    lines = _lines(_read(client).json())
    lines[1]["sku"] = lines[0]["sku"]
    r = client.post("/api/inventory/import-document/apply", headers=ADMIN, json={"vendor_id": "v1", "lines": lines})
    assert r.status_code == 400 and "same code" in r.json()["detail"]
    assert asyncio.run(db.inventory.count_documents({})) == 1


def test_an_item_already_in_stock_is_topped_up(api):
    client, db = api
    lines = _lines(_read(client).json())
    lines[0]["item_id"] = "i1"
    r = client.post("/api/inventory/import-document/apply", headers=ADMIN, json={"vendor_id": "v1", "lines": lines[:1]})
    assert r.status_code == 200, r.text
    assert r.json()["created"] == [] and r.json()["topped_up"][0]["sku"] == "MF-0100"
    assert asyncio.run(db.inventory.find_one({"sku": "MF-0100"}))["qty"] == 6       # 4 + 2
    assert asyncio.run(db.inventory.count_documents({})) == 1


def test_untick_leaves_a_line_out_and_nothing_ticked_is_refused(api):
    client, db = api
    lines = _lines(_read(client).json())
    lines[0]["include"] = False
    r = client.post("/api/inventory/import-document/apply", headers=ADMIN, json={"vendor_id": "v1", "lines": lines})
    assert [c["sku"] for c in r.json()["created"]] == ["MF-0102"] and r.json()["created"][0]["name"].startswith("Dining")
    for ln in lines:
        ln["include"] = False
    assert client.post("/api/inventory/import-document/apply", headers=ADMIN,
                       json={"vendor_id": "v1", "lines": lines}).status_code == 400


def test_another_company_cannot_use_this_companys_vendor(api):
    client, db = api
    lines = _lines(_read(client).json())
    r = client.post("/api/inventory/import-document/apply", headers=OTHER, json={"vendor_id": "v1", "lines": lines})
    assert r.status_code == 400
    assert asyncio.run(db.inventory.count_documents({"tenant_id": "othercorp"})) == 0


def test_an_unreadable_document_is_refused(api):
    client, _ = api
    assert _read(client, raw=b"nothing useful here\n").status_code in (400, 415, 422)
