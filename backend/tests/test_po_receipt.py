"""Purchase receipt (docs/PURCHASE_RECEIPT.md): half billing (the cash part of a purchase, seen only by people who may
see landing prices, counted in P&L and the PO's balance), pictures read off a vendor's PDF row by row, and receiving
goods into stock: a line goes to an existing item or a new one made from it, with its pictures and landing cost.
Synthetic documents and data, in-memory database."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import po_reader  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
STORE = {"Authorization": "Bearer " + auth.create_token("s1", "store", "user")}   # stock rights, no landing price


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["po_receipt"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "store", "name": "Store", "role": "user", "role_id": "r-store"}])
        grant = {"view": True, "create": True, "edit": True, "delete": False, "approve": False, "scope": "all"}
        await db.roles.insert_one({"id": "r-store", "tenant_id": T, "name": "Store", "active": True,
                                   "permissions": [{"module": "inventory", **grant}]})
        await db.vendors.insert_one({"id": "v1", "tenant_id": T, "name": "Demo Timber Works", "code": "V-01"})
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "MF-0010", "name": "Old sofa", "model_no": "LX-9", "qty": 2,
             "vendor_code": "V-01", "cost": 1000, "mrp": 2600},
            {"id": "i2", "tenant_id": T, "sku": "MF-0011", "name": "Pouf", "model_no": "C017", "qty": 0,
             "vendor_code": "V-01", "cost": 500, "mrp": 1300},
            {"id": "ix", "tenant_id": "othercorp", "sku": "OC-1", "name": "Elsewhere", "qty": 1}])
    asyncio.run(seed())
    return TestClient(server.app), db


def po_body(**kw):
    lines = [{"description": "SOFA 2516 3 STR : 132”X42” TAN", "qty": 2, "rate": 20000, "tax_pct": 18},
             {"description": "POUF C017 16”X16”X16”H BROWN", "qty": 3, "rate": 2000, "tax_pct": 18}]
    return {"vendor_id": "v1", "status": "Draft", "line_items": lines, **kw}


# ── half billing ──────────────────────────────────────────────────────────
def test_cash_part_of_a_half_billed_po(api):
    client, db = api
    po = client.post("/api/purchase-orders", headers=ADMIN, json=po_body(billing_pct=50)).json()
    assert (po["subtotal"], po["tax_total"], po["grand_total"]) == (46000, 8280, 54280)        # the vendor's bill
    assert (po["billing_pct"], po["cash_part"]) == (50, 46000)
    assert (po["landing_total"], po["payable_total"]) == (92000, 100280)
    stored = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}))
    assert lc.po_net(stored) == 92000 and lc.po_payable(stored) == 100280                     # P&L and balance
    assert lc.po_net({"subtotal": 46000}) == 46000                                             # older POs as before
    po2 = client.post("/api/purchase-orders", headers=ADMIN, json=po_body()).json()
    assert (po2["billing_pct"], po2["cash_part"]) == (100, 0)                                  # fully billed
    bad = client.post("/api/purchase-orders", headers=ADMIN, json=po_body(billing_pct=0.5))
    assert bad.status_code == 400


def test_cash_part_is_for_landing_price_holders_only(api):
    client, db = api
    po = client.post("/api/purchase-orders", headers=ADMIN, json=po_body(billing_pct=50)).json()
    seen = client.get("/api/purchase-orders", headers=STORE).json()[0]
    assert not {"billing_pct", "cash_part", "landing_total", "payable_total"} & set(seen)
    # Their edit can't change the billed share, and doesn't lose it.
    upd = client.put(f"/api/purchase-orders/{po['id']}", headers=STORE, json={**seen, "billing_pct": 100})
    assert upd.status_code == 200, upd.text
    assert asyncio.run(db.purchase_orders.find_one({"id": po["id"]}))["cash_part"] == 46000


# ── pictures read off the vendor's PDF ────────────────────────────────────
def _pdf_with_pictures():
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    def pic(colour):
        buf = io.BytesIO()
        Image.new("RGB", (240, 180), colour).save(buf, "PNG")
        buf.seek(0)
        return ImageReader(buf)

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawImage(pic((10, 10, 10)), 200, 770, 80, 50)                   # letterhead logo: no row
    c.drawString(40, 740, "QUOTATION   DEMO TIMBER WORKS PVT LTD   DATE :- 14/10/2026")
    rows = [(650, "1 SOFA 2516 2 132”X42” TAN 20,000 40,000", (150, 90, 40)),
            (560, "2 POUF C017 3 16”X16”X16”H BROWN 2,000 6,000", (40, 90, 150))]
    for y, text, colour in rows:
        c.drawString(20, y, text)
        c.drawImage(pic(colour), 420, y - 30, 90, 68)
    c.drawString(40, 480, "TAXABLE AMOUNT 46,000.00")
    c.save()
    return buf.getvalue()


def test_each_row_gets_its_own_pictures(api):
    client, db = api
    raw = _pdf_with_pictures()
    found = po_reader.pdf_row_pictures(raw)
    assert sorted(found) == [1, 2] and all(len(v) == 1 for v in found.values())
    colour = Image.open(io.BytesIO(found[2][0])).convert("RGB").getpixel((5, 5))
    assert colour == (40, 90, 150)                                     # the pouf's picture on the pouf's row
    body = client.post("/api/purchase-orders/read", headers=ADMIN,
                       files={"file": ("q.pdf", raw, "application/pdf")}).json()
    lines = body["po"]["line_items"]
    assert len(lines) == 2 and all(ln["picture_id"] and ln["thumb"].startswith("data:image/jpeg") for ln in lines)
    pics = client.get(f"/api/purchase-orders/pictures/{lines[0]['picture_id']}", headers=ADMIN).json()
    assert len(pics["images"]) == 1 and pics["images"][0].startswith("data:image/jpeg")
    # Another company can't read them, and a PO can't point at a picture it doesn't own.
    asyncio.run(db.users.insert_one({"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "O", "role": "admin"}))
    other = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
    assert client.get(f"/api/purchase-orders/pictures/{lines[0]['picture_id']}", headers=other).status_code == 404
    asyncio.run(db.vendors.insert_one({"id": "vo", "tenant_id": "othercorp", "name": "X", "code": "X"}))
    stolen = client.post("/api/purchase-orders", headers=other,
                         json={"vendor_id": "vo", "line_items": [{**lines[0]}]}).json()
    assert stolen["line_items"][0]["picture_id"] == "" and stolen["line_items"][0]["thumb"] == ""


def test_item_details_from_a_line():
    got = po_reader.item_from_line("SOFA SET ES0500/EC279 3 STR :- 92”X40”X17”H 3+1+1")
    assert (got["name"], got["model_no"]) == ("SOFA SET ES0500/EC279", "ES0500/EC279")
    assert (got["width_mm"], got["depth_mm"], got["height_mm"]) == (2337, 1016, 432)
    got = po_reader.item_from_line("ANIMAL SEATING FROG 16”X30”X14”H GREEN")
    assert (got["name"], got["model_no"], got["material_finish"]) == ("ANIMAL SEATING FROG", "", "GREEN")


# ── receiving into stock ──────────────────────────────────────────────────
def _issued_po(client, db, **kw):
    raw = _pdf_with_pictures()
    read = client.post("/api/purchase-orders/read", headers=ADMIN, files={"file": ("q.pdf", raw, "application/pdf")})
    po = client.post("/api/purchase-orders", headers=ADMIN,
                     json={**read.json()["po"], "billing_pct": 50, "status": "Issued", **kw})
    assert po.status_code == 200, po.text
    return po.json()


def test_receive_plan_suggests_items(api):
    client, db = api
    asyncio.run(db.settings.insert_one({"key": "quote_settings", "tenant_id": T,
                                        "catalogue_markup": {"Furniture": 2.5}}))
    po = _issued_po(client, db)
    plan = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=ADMIN).json()
    sofa, pouf = plan["lines"]
    assert sofa["landing_cost"] == 40000                                # billed 20,000 at 50% → 40,000
    assert sofa["new_item"]["sku"] == "MF-0012" and pouf["new_item"]["sku"] == "MF-0013"   # the series continues
    assert (sofa["new_item"]["name"], sofa["new_item"]["model_no"]) == ("SOFA 2516", "2516")
    assert sofa["new_item"]["mrp"] == 100000                           # 40,000 × 2.5, rounded up to ₹100
    assert pouf["match"]["id"] == "i2" and sofa["match"] is None       # same model number already in stock
    assert sofa["thumb"].startswith("data:image/")
    store = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=STORE).json()
    assert "landing_cost" not in store["lines"][0] and store["billing_pct"] is None


def test_receiving_creates_the_item_with_pictures_and_landing_cost(api):
    client, db = api
    po = _issued_po(client, db)
    r = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN, json={"lines": [
        {"index": 0, "qty": 1, "new_item": {"sku": "MF-0012", "name": "SOFA 2516", "model_no": "2516", "mrp": 99000}},
        {"index": 1, "qty": 3, "item_id": "i2"}]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created_items"][0]["sku"] == "MF-0012" and out["status"] == "Issued"          # sofa: 1 of 2 so far
    item = asyncio.run(db.inventory.find_one({"sku": "MF-0012"}))
    assert (item["qty"], item["cost"], item["mrp"], item["vendor_code"]) == (1, 40000, 99000, "V-01")
    assert item["image_url"].startswith("data:image/jpeg") and len(item["images"]) == 1 and item["thumb"]
    assert (item["width_mm"], item["depth_mm"], item["material_finish"]) == (3353, 1067, "TAN")
    assert asyncio.run(db.inventory.find_one({"id": "i2"}))["qty"] == 3                        # existing item topped up
    lines = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}))["line_items"]
    assert [ln["sku"] for ln in lines] == ["MF-0012", "MF-0011"]
    # The rest of the sofa goes to the same item, without asking again.
    r = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN, json={"lines": [{"index": 0, "qty": 1}]})
    assert r.json()["status"] == "Received" and asyncio.run(db.inventory.find_one({"sku": "MF-0012"}))["qty"] == 2
    assert asyncio.run(db.inventory.count_documents({"tenant_id": T})) == 3


def test_a_bad_line_saves_nothing(api):
    client, db = api
    po = _issued_po(client, db)
    before = asyncio.run(db.inventory.count_documents({}))
    for lines in ([{"index": 0, "qty": 1, "new_item": {"sku": "MF-0010", "name": "Dup"}}],          # code in use
                  [{"index": 0, "qty": 1, "new_item": {"sku": "N-1", "name": "A"}},
                   {"index": 1, "qty": 1, "new_item": {"sku": "n-1", "name": "B"}}],                # same new code twice
                  [{"index": 0, "qty": 1, "new_item": {"sku": "N-2", "name": "A"}},
                   {"index": 1, "qty": 9, "item_id": "i2"}],                                       # more than ordered
                  [{"index": 0, "qty": 1, "item_id": "ix"}]):                                       # another company's
        assert client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN,
                           json={"lines": lines}).status_code == 400, lines
    assert asyncio.run(db.inventory.count_documents({})) == before
    assert asyncio.run(db.stock_movements.count_documents({})) == 0


# ── topping up existing stock: average landing cost, the multiplier, unit conversion ────────
def _plain_issued_po(client, lines):
    r = client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "status": "Issued",
                                                                 "line_items": lines})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_top_up_averages_the_landing_cost_and_can_reprice(api):
    client, db = api
    po = _plain_issued_po(client, [{"description": "Old sofa LX-9", "qty": 2, "rate": 1600, "tax_pct": 18}])
    r = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN,
                    json={"lines": [{"index": 0, "qty": 2, "item_id": "i1"}], "markup": 2.5})
    assert r.status_code == 200, r.text
    item = asyncio.run(db.inventory.find_one({"id": "i1"}))
    assert (item["qty"], item["cost"], item["mrp"]) == (4, 1300, 2600)      # (2 × 1000 + 2 × 1600) / 4; MRP kept
    assert r.json()["repriced_items"] == []
    po2 = _plain_issued_po(client, [{"description": "Old sofa LX-9", "qty": 4, "rate": 1300, "tax_pct": 18}])
    r = client.post(f"/api/purchase-orders/{po2['id']}/receive", headers=ADMIN, json={
        "lines": [{"index": 0, "qty": 4, "item_id": "i1"}], "markup": 2.5, "reprice_existing": True})
    item = asyncio.run(db.inventory.find_one({"id": "i1"}))
    assert (item["qty"], item["cost"], item["mrp"]) == (8, 1300, 3300)      # 1,300 × 2.5 = 3,250 → ₹3,300
    assert r.json()["repriced_items"] == [{"sku": "MF-0010", "mrp_before": 2600, "mrp": 3300, "cost": 1300}]
    move = asyncio.run(db.stock_movements.find_one({"purchase_order_id": po2["id"], "type": "Receipt"}))
    assert move["unit_cost"] == 1300


def test_ordered_in_boxes_stocked_in_pieces(api):
    client, db = api
    po = _plain_issued_po(client, [{"description": "Dining chair CH-77 walnut", "qty": 3, "unit": "box",
                                    "rate": 12000, "tax_pct": 18}])
    bad = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN,
                      json={"lines": [{"index": 0, "qty": 1, "per_unit": 0, "new_item": {"sku": "CH-1", "name": "Chair"}}]})
    assert bad.status_code == 400
    r = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN, json={
        "lines": [{"index": 0, "qty": 2, "per_unit": 4, "stock_unit": "pcs",
                   "new_item": {"sku": "CH-1", "name": "Dining chair CH-77", "mrp": 0}}], "markup": 2})
    assert r.status_code == 200, r.text
    item = asyncio.run(db.inventory.find_one({"sku": "CH-1"}))
    assert (item["qty"], item["unit"], item["cost"]) == (8, "pcs", 3000)    # 2 boxes × 4; ₹12,000 a box / 4
    stored = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}))
    assert stored["received_qty"] == [2] and stored["line_items"][0]["per_unit"] == 4
    plan = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=ADMIN).json()["lines"][0]
    assert (plan["remaining"], plan["per_unit"], plan["stock_unit"]) == (1, 4, "pcs")
    # An ordinary edit of the PO resends its lines: the conversion stays on them.
    stored.pop("_id", None)
    edit = client.put(f"/api/purchase-orders/{po['id']}", headers=ADMIN,
                      json={"line_items": stored["line_items"], "remarks": "Deliver by the side gate"})
    assert edit.status_code == 200, edit.text
    kept = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}))["line_items"][0]
    assert (kept["per_unit"], kept["stock_unit"]) == (4, "pcs")
    client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN, json={"lines": [{"index": 0, "qty": 1}]})
    item = asyncio.run(db.inventory.find_one({"sku": "CH-1"}))
    assert (item["qty"], item["cost"]) == (12, 3000)                         # the last box: 4 more pieces


def test_a_converted_line_fills_its_order_line_in_stock_units(api):
    _client, db = api
    asyncio.run(db.sales_order_items.insert_one({"id": "soi1", "tenant_id": T, "sale_id": "sale-x", "qty": 8,
                                                 "received_qty": 0, "actual_unit_cost": 0}))
    po = {"id": "po-x", "line_items": [{"description": "Chair", "qty": 2, "rate": 12000, "per_unit": 4,
                                        "sales_order_item_id": "soi1"}]}
    boss = {"id": "a1", "tenant_id": T, "role": "admin", "name": "Boss"}
    out = asyncio.run(server._fulfilment_on_receipt(po, [(0, 1, 0.0)], "", boss))
    assert (out[0]["received_qty"], out[0]["actual_unit_cost"]) == (4, 3000)   # 1 box = 4 chairs at ₹3,000 each


def test_plan_matches_by_name_in_the_pos_division(api):
    client, db = api
    asyncio.run(db.inventory.insert_one({"id": "m1", "tenant_id": T, "sku": "MAP-1", "name": "Wall Texture Base 20kg",
                                         "qty": 5, "division": "MAP", "unit": "CONT"}))
    po = _plain_issued_po(client, [{"description": "Wall Texture Base 20kg", "qty": 10, "rate": 900, "tax_pct": 18}])
    plan = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=ADMIN).json()
    assert plan["lines"][0]["match"] is None                                 # a Furniture PO: not MAP's material
    asyncio.run(db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"division": "MAP"}}))
    plan = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=ADMIN).json()
    assert plan["lines"][0]["match"]["id"] == "m1" and plan["lines"][0]["match"]["unit"] == "CONT"


def test_a_new_item_takes_colour_and_finish_from_the_line_or_the_screen(api):
    """docs/STOCK_COLOUR_FINISH.md: an order-sheet line names its colour and finish; what is typed on the screen wins."""
    client, db = api
    po = _issued_po(client, db)
    asyncio.run(db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
        "line_items.0.colour": "Tan", "line_items.0.finish": "Leatherette", "division": "Furniture"}}))
    plan = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=ADMIN).json()
    assert plan["division"] == "Furniture"
    r = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN, json={"lines": [
        {"index": 0, "qty": 2, "new_item": {"sku": "MF-0012", "name": "SOFA 2516", "finish": "Matte"}},
        {"index": 1, "qty": 3, "new_item": {"sku": "MF-0013", "name": "POUF C017"}}]})
    assert r.status_code == 200, r.text
    sofa = asyncio.run(db.inventory.find_one({"sku": "MF-0012"}))
    assert (sofa["colour"], sofa["finish"]) == ("Tan", "Matte")
    pouf = asyncio.run(db.inventory.find_one({"sku": "MF-0013"}))
    assert (pouf.get("colour"), pouf.get("finish")) == ("", "")
