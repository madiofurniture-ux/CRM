"""Material stock (docs/MATERIAL_STOCK.md): a manufacturing partner's invoice read into a receipt preview, saved as
stock with its batch and landing cost, material used on a project (and brought back), and that cost in the project's
costing and Deal P&L. Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import material_stock as ms  # noqa: E402
import po_reader  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
GSTIN = "27AAACD1234E1Z5"

# How Tally lays out a partner's tax invoice (pypdf layout mode), with made-up names and figures.
TALLY_TEXT = """                                                            Tax Invoice
                    ACME COLOUR WORKS                                  Invoice No.        e-Way Bill No. Dated
                    Unit 4, Test Estate                                AC/26-27/101       1111 2222 3333 23-Nov-26
                    UDYAM : UDYAM-XX-00-0000000 (Micro/Mfgr)           Reference No. & Date.             Other References
                    GSTIN/UIN: 27AAACD1234E1Z5                         AF/26-27/77  dt. 23-Nov-26
Buyer (Bill to)
Demo Furniture
GSTIN/UIN             : 36AAACD9999E1Z1
Sl            Description of Goods                    HSN/SAC          Quantity          Rate         per  Disc. %          Amount
No.
1  WALL TEXTURE Base- 20kg                           32091010           10 CONT           1,000.00   CONT                      10,000.00
      Batch      : 261029TEST01                                          10 CONT
2  Clear Coat Matt 1 Kg                              3209               12 CONT             250.50   CONT                       3,006.00
      Batch      : 261117TEST02                                          12 CONT
3  MASKING TAPE                                      48114100              2 PCS            100.00   PCS                           200.00
                                                                                                                               13,206.00
                                            IGST                                                                                2,377.08
                                Rounding Off                                                                                         -0.08
                                             Total                      24 CONT                                           ī 15,583.00
                               HSN/SAC                                          Taxable                  IGST                   Total
32091010                                                                          10,000.00        18%        1,800.00         1,800.00
"""

CSV = ("Tax Invoice\nInvoice No: AC/26-27/9\nDate: 20/11/2026\nGSTIN: " + GSTIN + "\n"
       "Reference No. & Date.\nAF/26-27/77 dt. 20-Nov-26\n"
       "Description,HSN,Qty,Rate,GST %,Amount\n"
       "Wall Texture Base 20kg,32091010,10,1000,18,10000\n"
       "Clear Coat Matt 1 Kg,3209,4,250,18,1000\n"
       "Total,,,,,11000\n").encode()


# ── reading a partner's invoice ─────────────────────────────────────────────────────────────
def test_tally_invoice_rows_units_batches_and_totals():
    d = po_reader.read_text(TALLY_TEXT)
    assert d["vendor_name"] == "ACME COLOUR WORKS"                     # the letterhead, not "Tax Invoice"
    assert d["document_no"] == "AC/26-27/101" and d["date"] == "2026-11-23"
    rows = d["lines"]
    assert [r["description"] for r in rows] == ["WALL TEXTURE Base- 20kg", "Clear Coat Matt 1 Kg", "MASKING TAPE"]
    assert po_reader.is_charge_description("Tinting")                   # a paint maker's charge, spread over the paint
    assert [r["unit"] for r in rows] == ["CONT", "CONT", "PCS"]          # the "per" column is not part of the name
    assert [r.get("batch") for r in rows] == ["261029TEST01", "261117TEST02", None]
    assert [r["qty"] for r in rows] == [10, 12, 2] and rows[1]["rate"] == 250.5
    assert all(r["gst_pct"] == 18 for r in rows)                        # IGST 18% read off the tax charged
    assert d["subtotal"] == 13206.0 and d["tax_total"] == 2377.08
    assert d["grand_total"] == 15583.0                                  # Tally's rounding off taken in
    assert ms.po_reference(TALLY_TEXT) == "AF/26-27/77"


def test_a_pdf_with_stray_nul_bytes_is_cleaned_outside_its_streams_only():
    raw = b"1 0 obj << /ProcSet [/PDF /Text \x00\x00/ImageB] >>\nstream\r\nAB\x00CD\nendstream\nendobj\x00"
    clean = po_reader._scrub_pdf(raw)
    assert len(clean) == len(raw)                                       # cross-reference offsets still hold
    assert b"/Text   /ImageB" in clean and b"AB\x00CD" in clean and not clean.endswith(b"\x00")


def test_an_empty_reading_is_tried_again_cleaned(monkeypatch):
    calls = []

    def fake(raw, layout):
        calls.append(raw)
        return "text" if b"\x00" not in raw else ""
    monkeypatch.setattr(po_reader, "_pdf_text", fake)
    assert po_reader.pdf_text(b"<< /A \x00 >>") == "text" and len(calls) == 2
    calls.clear()
    monkeypatch.setattr(po_reader, "_pdf_text", lambda raw, layout: calls.append(raw) or "")
    assert po_reader.pdf_text(b"<< /A >>") == "" and len(calls) == 1     # nothing to clean: not read twice


def test_average_cost_and_usage_rows():
    assert ms.average_cost(10, 100, 10, 200) == 150
    assert ms.average_cost(0, 100, 5, 120) == 120 and ms.average_cost(4, 0, 5, 120) == 120
    moves = [{"id": "m1", "type": "Issue", "project_use": True, "project_id": "p1", "qty": 5, "unit_cost": 100,
              "cost_value": 500, "date": "2026-11-20", "product_id": "S1"},
             {"id": "m2", "type": "Return", "project_use": True, "project_id": "p1", "qty": 2, "unit_cost": 100,
              "cost_value": 200, "returns_move_id": "m1", "date": "2026-11-21", "product_id": "S1"},
             {"id": "m3", "type": "Issue", "qty": 9, "product_id": "S1"}]          # an invoice's issue: not project use
    assert ms.used_cost(moves) == 300 and ms.used_by_project(moves) == {"p1": 300}
    rows = ms.usage_lines(moves)
    assert [r["id"] for r in rows] == ["m2", "m1"]
    assert rows[1]["still_out"] == 3 and rows[0]["cost"] == -200
    assert "cost" not in ms.usage_lines(moves, show_cost=False)[0]


def test_receipt_numbers_and_invoice_keys():
    assert ms.receipt_no(["MR-2611-004", "MR-2610-009"], "2026-11-27") == "MR-2611-005"
    assert ms.invoice_key("v1", "", "ac/26-27/ 9") == ms.invoice_key("v1", "Other", "AC/26-27/9")
    assert ms.invoice_key("", "Acme Colour Works", "1") == ms.invoice_key("", "ACME colour-works", "1")


# ── through the API ──────────────────────────────────────────────────────────────────────────
@pytest.fixture()
def api(monkeypatch, tmp_path):
    db = AsyncMongoMockClient()["material_stock"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(server.storage, "UPLOAD_ROOT", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.vendors.insert_one({"id": "v1", "tenant_id": T, "name": "Acme Colour Works", "code": "V-09",
                                     "gstin": GSTIN, "division": "MAP"})
        await db.inventory.insert_one({"id": "i1", "tenant_id": T, "sku": "MAP-0001", "name": "Clear Coat Matt 1 Kg",
                                       "qty": 6, "cost": 200, "unit": "CONT", "division": "MAP", "category": ""})
        await db.purchase_orders.insert_one({"id": "po1", "tenant_id": T, "po_no": "AF/26-27/77", "status": "Issued",
                                             "vendor_id": "v1"})
        await db.projects.insert_one({"id": "p1", "tenant_id": T, "project_no": "PRJ-001", "name": "Villa texture",
                                      "division": "MAP", "value": 100000, "customer_id": "c1"})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _read(client, headers=ADMIN):
    return client.post("/api/material-receipts/read", headers=headers, data={"division": "MAP"},
                       files={"file": ("invoice.csv", CSV, "text/csv")})


def _save_body(p, **over):
    lines = [{"description": ln["description"], "qty": ln["qty"], "rate": ln["rate"], "unit": ln["unit"] or "CONT",
              "hsn": ln["hsn"], "tax_pct": ln["tax_pct"], "is_charge": ln["is_charge"], "include": True,
              "batch": "B-%d" % i, "item_id": (ln["match"] or {}).get("id", ""),
              "sku": ln["new_item"]["sku"], "name": ln["new_item"].get("name") or ln["description"],
              "category": ln["new_item"].get("category") or "", "mrp": ln["new_item"]["mrp"]}
             for i, ln in enumerate(p["lines"])]
    return {"draft_id": p["draft_id"], "vendor_id": (p["vendor"] or {}).get("id", ""), "division": "MAP",
            "invoice_no": p["invoice_no"], "invoice_date": p["invoice_date"], "po_id": (p["po"] or {}).get("id", ""),
            "po_reference": p["po_reference"], "lines": lines, **over}


def _receive(client):
    p = _read(client).json()
    r = client.post("/api/material-receipts", headers=ADMIN, json=_save_body(p))
    assert r.status_code == 200, r.text
    return p, r.json()


def test_read_previews_the_invoice_without_stocking_it(api):
    client, db = api
    r = _read(client)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["vendor"]["id"] == "v1" and p["division"] == "MAP" and p["invoice_no"] == "AC/26-27/9"
    assert p["po"]["po_no"] == "AF/26-27/77" and any("AF/26-27/77" in n for n in p["notes"])
    assert p["lines"][1]["match"]["id"] == "i1"                        # same name, same division: top it up
    assert p["lines"][0]["match"] is None and p["lines"][0]["new_item"]["sku"]
    assert p["duplicate"] is None and p["draft_id"] and p["grand_total"] == 11000
    assert asyncio.run(db.stock_movements.count_documents({})) == 0
    assert asyncio.run(db.documents.count_documents({"entity_type": "material_receipt", "entity_id": ""})) == 1


def test_saving_stocks_the_lines_with_batch_and_average_cost_and_keeps_the_file(api):
    client, db = api
    p, rec = _receive(client)
    assert rec["receipt_no"].startswith("MR-") and rec["status"] == "Received"
    assert rec["purchase_order_id"] == "po1" and rec["subtotal"] == 11000 and rec["grand_total"] == 12980
    coat = asyncio.run(db.inventory.find_one({"id": "i1"}))
    assert coat["qty"] == 10 and coat["cost"] == 220                    # (6 × 200 + 4 × 250) / 10
    new = asyncio.run(db.inventory.find_one({"sku": p["lines"][0]["new_item"]["sku"]}))
    assert new["qty"] == 10 and new["cost"] == 1000 and new["division"] == "MAP"
    moves = asyncio.run(db.stock_movements.find({"type": "Receipt"}).to_list(10))
    assert {m["batch"] for m in moves} == {"B-0", "B-1"} and all(m["receipt_id"] == rec["id"] for m in moves)
    assert asyncio.run(db.documents.count_documents({"entity_type": "material_receipt", "entity_id": rec["id"]})) == 1
    again = client.post("/api/material-receipts", headers=ADMIN, json=_save_body(_read(client).json()))
    assert again.status_code == 409 and rec["receipt_no"] in again.json()["detail"]
    assert _read(client).json()["duplicate"]["receipt_no"] == rec["receipt_no"]
    stock = client.get("/api/material-stock?division=MAP", headers=ADMIN).json()
    assert stock["count"] == 2 and stock["value"] == 10 * 1000 + 10 * 220


def test_material_used_on_a_project_goes_into_its_costing_and_deal_pnl(api):
    client, db = api
    _receive(client)
    too_much = client.post("/api/projects/p1/material-usage", headers=ADMIN,
                           json={"lines": [{"item_id": "i1", "qty": 11}]})
    assert too_much.status_code == 400 and "on hand" in too_much.json()["detail"]
    r = client.post("/api/projects/p1/material-usage", headers=ADMIN,
                    json={"date": "2026-11-25", "note": "first coat", "lines": [{"item_id": "i1", "qty": 5}]})
    assert r.status_code == 200, r.text
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["qty"] == 5
    usage = client.get("/api/projects/p1/material-usage", headers=ADMIN).json()
    issue = usage["rows"][0]
    assert issue["cost"] == 1100 and usage["total_cost"] == 1100 and issue["still_out"] == 5
    back = client.post(f"/api/projects/p1/material-usage/{issue['id']}/return", headers=ADMIN, json={"qty": 2})
    assert back.status_code == 200, back.text
    over = client.post(f"/api/projects/p1/material-usage/{issue['id']}/return", headers=ADMIN, json={"qty": 4})
    assert over.status_code == 400
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["qty"] == 7
    costing = client.get("/api/projects/p1/costing", headers=ADMIN).json()
    assert costing["stock_material"] == 660 and costing["actual_total"] == 660 and costing["basis"] == "actual"
    deal = client.get("/api/finance/deal-pnl?project_id=p1", headers=ADMIN).json()
    assert deal["pnl"]["material_cost"] == 660
    assert deal["pnl"]["gross_margin"] == deal["pnl"]["revenue"] - 660
    assert any(n["key"] == "materials" and n["amount"] == 660 for n in deal["chain"])
    listing = client.get("/api/material-usage?division=MAP", headers=ADMIN).json()
    assert listing["by_project"][0]["project_no"] == "PRJ-001" and listing["total_cost"] == 660


def test_undo_is_refused_once_material_is_used_and_works_before(api):
    client, db = api
    _, rec = _receive(client)
    client.post("/api/projects/p1/material-usage", headers=ADMIN, json={"lines": [{"item_id": "i1", "qty": 9}]})
    r = client.post(f"/api/material-receipts/{rec['id']}/undo", headers=ADMIN)
    assert r.status_code == 409 and "used or sold" in r.json()["detail"]
    usage = client.get("/api/projects/p1/material-usage", headers=ADMIN).json()["rows"][0]
    client.post(f"/api/projects/p1/material-usage/{usage['id']}/return", headers=ADMIN, json={"qty": 9})
    r = client.post(f"/api/material-receipts/{rec['id']}/undo", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["qty"] == 6
    assert client.get(f"/api/material-receipts/{rec['id']}", headers=ADMIN).json()["status"] == "Undone"
    assert _read(client).json()["duplicate"] is None                    # an undone invoice can be loaded again


def test_another_company_sees_none_of_it(api):
    client, _ = api
    _, rec = _receive(client)
    assert client.get("/api/material-receipts", headers=OTHER).json() == []
    assert client.get(f"/api/material-receipts/{rec['id']}", headers=OTHER).status_code == 404
    assert client.get("/api/material-stock?division=MAP", headers=OTHER).json()["count"] == 0
    assert client.post("/api/projects/p1/material-usage", headers=OTHER,
                       json={"lines": [{"item_id": "i1", "qty": 1}]}).status_code == 404


def test_invoice_units_become_the_companys_own():
    units = ["pcs", "nos", "kg", "ltr", "cont"]
    assert ms.unit_for("CONT", units) == "cont" and ms.unit_for("PCS", units) == "pcs"
    assert ms.unit_for("Bucket", units) == "cont" and ms.unit_for("Litres", units) == "ltr"
    assert ms.unit_for("CONT", ["pcs", "Container"]) == "Container"
    assert ms.unit_for("CONT", ["pcs"]) == "" and ms.unit_for("CONT", []) == "cont"


def test_the_kept_invoice_file_opens_for_stock_viewers(api):
    client, _ = api
    _, rec = _receive(client)
    r = client.get(f"/api/documents/{rec['document_id']}/file", headers=ADMIN)
    assert r.status_code == 200 and r.content.startswith(b"Tax Invoice")
    assert client.get(f"/api/documents/{rec['document_id']}/file", headers=OTHER).status_code == 404


def test_a_pdf_the_library_refuses_is_tried_again_cleaned(monkeypatch):
    def fake(raw, layout):
        if b"\x00" in raw:
            raise po_reader.ReadError("This file is not a PDF the CRM can open.")
        return "text"
    monkeypatch.setattr(po_reader, "_pdf_text", fake)
    assert po_reader.pdf_text(b"<< /A \x00 >>") == "text"


def test_cost_rules():
    assert ms.remove_from_average(10, 220, 4, 250) == 200            # undoes average_cost(6, 200, 4, 250)
    assert ms.remove_from_average(4, 250, 4, 250) == 250             # nothing left: unchanged
    assert ms.margin_pct(300, 200) == 50 and ms.margin_pct(0, 200) == 0
    assert ms.same_division("MAP", "map") and ms.same_division("", "MAP") and not ms.same_division("Furniture", "MAP")


def test_two_lines_into_one_item_average_together_and_undo_restores_the_cost(api):
    client, db = api
    p = _read(client).json()
    body = _save_body(p)
    body["lines"][0].update(item_id="i1", sku="", name="")            # both lines top up i1: 10 @ 1000 and 4 @ 250
    r = client.post("/api/material-receipts", headers=ADMIN, json=body)
    assert r.status_code == 200, r.text
    coat = asyncio.run(db.inventory.find_one({"id": "i1"}))
    assert coat["qty"] == 20 and coat["cost"] == round((6 * 200 + 10 * 1000 + 4 * 250) / 20, 2)
    assert client.post(f"/api/material-receipts/{r.json()['id']}/undo", headers=ADMIN).status_code == 200
    coat = asyncio.run(db.inventory.find_one({"id": "i1"}))
    assert coat["qty"] == 6 and coat["cost"] == 200


def test_material_goes_only_to_a_project_of_its_division(api):
    client, db = api
    asyncio.run(db.inventory.insert_one({"id": "f1", "tenant_id": T, "sku": "MF-0001", "name": "Sofa", "qty": 3,
                                         "cost": 100, "division": "Furniture"}))
    r = client.post("/api/projects/p1/material-usage", headers=ADMIN, json={"lines": [{"item_id": "f1", "qty": 1}]})
    assert r.status_code == 400 and "Furniture" in r.json()["detail"]


# ── an invoice loaded against a PO: the PO knows, so its goods aren't received twice ─────────────
def test_invoice_against_a_po_completes_it_and_blocks_receive_goods(api):
    client, db = api
    asyncio.run(db.purchase_orders.update_one({"id": "po1"}, {"$set": {"line_items": [
        {"description": "Wall Texture Base 20kg", "qty": 10, "rate": 1000}], "received_qty": [0]}}))
    p = _read(client).json()
    r = client.post("/api/material-receipts", headers=ADMIN, json=_save_body(p, po_complete=True))
    assert r.status_code == 200, r.text
    rec = r.json()
    po = asyncio.run(db.purchase_orders.find_one({"id": "po1"}))
    assert po["status"] == "Received" and po["received_qty"] == [10]
    assert po["material_receipts"][0]["receipt_no"] == rec["receipt_no"]
    again = client.post("/api/purchase-orders/po1/receive", headers=ADMIN, json={"lines": [{"index": 0, "qty": 1}]})
    assert again.status_code in (400, 409)
    plan = client.get("/api/purchase-orders/po1/receive-plan", headers=ADMIN).json()
    assert plan["loaded_by_invoice"] == rec["receipt_no"]
    # Undo puts the PO back as it was.
    assert client.post(f"/api/material-receipts/{rec['id']}/undo", headers=ADMIN).status_code == 200
    po = asyncio.run(db.purchase_orders.find_one({"id": "po1"}))
    assert po["status"] == "Issued" and po["received_qty"] == [0] and po["material_receipts"] == []
    # The goods receipt the invoice closed goes back to waiting for the goods too.
    grn = asyncio.run(db.goods_receipts.find_one({"purchase_order_id": "po1"}))
    assert grn is None or grn["status"] == "Expected"


def test_invoice_against_a_po_without_completing_leaves_it_open(api):
    client, db = api
    asyncio.run(db.purchase_orders.update_one({"id": "po1"}, {"$set": {"line_items": [
        {"description": "Wall Texture Base 20kg", "qty": 30, "rate": 1000}], "received_qty": [0]}}))
    _receive(client)
    po = asyncio.run(db.purchase_orders.find_one({"id": "po1"}))
    assert po["status"] == "Issued" and len(po["material_receipts"]) == 1
    asyncio.run(db.purchase_orders.update_one({"id": "po1"}, {"$set": {"material_receipts": [],
                                                                       "received_qty": [5]}}))
    p = _read(client).json()
    body = _save_body(p, invoice_no="AC/OTHER/1")
    r = client.post("/api/material-receipts", headers=ADMIN, json=body)
    assert r.status_code == 409 and "Receive goods" in r.json()["detail"]
