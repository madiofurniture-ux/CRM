"""Hybrid quotations and order fulfilment (docs/HYBRID_FULFILMENT.md): one quotation mixing stocked furniture, a
specification (MAP finish) and custom vendor items; confirming the order holds the stock and raises one Draft PO per
vendor for the bought lines, never twice; goods receipt records the actual cost, the vendor's invoice and the margin
variance and moves the order's roll-up; vendor payments against a PO; purchase bills / payments for Tally keep goods
(HSN) and services (SAC) apart. Synthetic data, in-memory database."""
import asyncio
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import fulfilment as ffl  # noqa: E402
import server  # noqa: E402
import tally  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("b1", "other", "admin")}
SALES = {"Authorization": "Bearer " + auth.create_token("s1", "rep", "user")}     # sees orders, not landing prices

MAPPING = {"sales_ledger": "Sales", "cgst_ledger": "Output CGST", "sgst_ledger": "Output SGST",
           "igst_ledger": "Output IGST", "round_off_ledger": "Round Off", "default_receipt_ledger": "HDFC Bank",
           "purchase_ledger": "Purchase - Goods", "purchase_service_ledger": "Purchase - Services",
           "input_cgst_ledger": "Input CGST", "input_sgst_ledger": "Input SGST", "input_igst_ledger": "Input IGST"}


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["hybrid"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "b1", "tenant_id": "lucente", "username": "other", "name": "Other", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "rep", "name": "Rep", "role": "user", "role_id": "r-sales"}])
        grant = {"view": True, "create": False, "edit": False, "delete": False, "approve": False, "scope": "all"}
        await db.roles.insert_one({"id": "r-sales", "tenant_id": T, "name": "Sales", "active": True,
                                   "permissions": [{"module": "sales", **grant}]})
        await db.vendors.insert_many([
            {"id": "v1", "tenant_id": T, "name": "ZZ Bespoke Works", "code": "V-01"},
            {"id": "v2", "tenant_id": T, "name": "ZZ Applicators", "code": "V-02", "vendor_type": "Applicator"}])
        await db.inventory.insert_one({"id": "i1", "tenant_id": T, "sku": "MF-0001", "name": "Recliner", "qty": 5,
                                       "division": "Furniture", "cost": 6000, "mrp": 10000})
        await server.ensure_integrity_indexes()
        await db.sales_order_items.create_index([("tenant_id", 1), ("sale_id", 1), ("line_id", 1)], unique=True)
        await db.vendor_bills.create_index([("tenant_id", 1), ("purchase_order_id", 1), ("vendor_invoice_no", 1)],
                                           unique=True)
    asyncio.run(seed())
    return TestClient(server.app), db


def _quote(c):
    q = c.post("/api/quotes", headers=ADMIN, json={
        "date": "2026-12-07", "customer": "ZZ Hybrid Buyer", "phone": "9000000041", "division": "Furniture",
        "stage": "Quoted", "tax_pct": 18}).json()
    lines = [
        {"description": "Recliner (from stock)", "sku": "MF-0001", "qty": 2, "rate": 10000},
        {"description": "Bespoke dining table", "qty": 1, "rate": 50000, "behavior": "custom_requisition",
         "vendor_id": "v1", "cost_rate": 30000},
        {"description": "MAP Venetian finish, living wall", "qty": 100, "rate": 120, "behavior": "catalog_specification",
         "vendor_id": "v2", "cost_rate": 70, "sac": "9954", "specs": {"finish": "Venetian", "colour": "Ivory"}},
        {"description": "Custom cushions", "qty": 4, "rate": 1000, "behavior": "custom"},
    ]
    for ln in lines:
        r = c.post("/api/quote-lines", headers=ADMIN, json={"quote_id": q["id"], **ln})
        assert r.status_code == 200, r.text
    return q


def _convert(c, q):
    r = c.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ADMIN)
    assert r.status_code == 200, r.text
    return r.json()


def _items(c, sale_id, headers=ADMIN):
    r = c.get(f"/api/sales/{sale_id}/fulfilment", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


# ── pure rules ─────────────────────────────────────────────────────────────
def test_default_behaviour_for_lines_saved_before_types_existed():
    assert ffl.default_behavior({"sku": "MF-1"}, {"MF-1"}, "Furniture") == ffl.STOCKED
    assert ffl.default_behavior({"sku": "MV-0001"}, set(), "Furniture") == ffl.CUSTOM        # vendor catalogue item
    assert ffl.default_behavior({"description": "Sliding window"}, set(), "Doors & Windows") == ffl.SPEC
    assert ffl.default_behavior({"description": "Plaster"}, set(), "MAP") == ffl.SPEC
    assert ffl.default_behavior({"description": "Typed by hand"}, set(), "Furniture") == ffl.CUSTOM
    assert ffl.default_behavior({"sku": "MF-1", "behavior": ffl.CUSTOM}, {"MF-1"}, "") == ffl.CUSTOM
    with pytest.raises(ValueError):
        ffl.clean_behavior("teleport")


def test_rollup_moves_with_the_lines_and_the_order():
    ready, pending = {"status": ffl.READY}, {"status": ffl.PENDING_VENDOR}
    assert ffl.rollup([pending]) == "awaiting_procurement"
    assert ffl.rollup([ready, pending]) == "partially_ready"
    assert ffl.rollup([ready, {"status": ffl.CANCELLED}]) == "ready_for_dispatch"
    assert ffl.rollup([ready], {"delivery_status": "Dispatched"}) == "dispatched"
    assert ffl.rollup([ready], {"stage": "Completed"}) == "installed"
    assert ffl.rollup([]) == ""


def test_margin_variance_is_quoted_price_less_actual_cost():
    it = {"sell_unit_price": 50000, "unit_cost": 30000, "actual_unit_cost": 32000, "qty": 1}
    mv = ffl.margin_variance(it)
    assert (mv["planned_margin"], mv["actual_margin"], mv["margin_variance"]) == (20000, 18000, -2000)
    assert ffl.weighted_cost(2, 100, 2, 200) == 150


# ── quotation resolver ────────────────────────────────────────────────────
def test_fulfilment_plan_shows_stock_spec_and_vendor_costs(ctx):
    c, db = ctx
    q = _quote(c)
    plan = c.get(f"/api/quotes/{q['id']}/fulfilment-plan", headers=ADMIN).json()
    assert plan["hybrid"] is True
    assert plan["counts"] == {ffl.STOCKED: 1, ffl.SPEC: 1, ffl.CUSTOM: 2}
    by = {ln["description"]: ln for ln in plan["lines"]}
    assert by["Recliner (from stock)"]["stock"] == {"on_hand": 5, "reserved": 0, "available": 5, "short": 0}
    assert by["MAP Venetian finish, living wall"]["specification"]["finish"] == "Venetian"
    assert by["MAP Venetian finish, living wall"]["blocks_quote"] is False
    table = by["Bespoke dining table"]
    assert (table["unit_cost"], table["sell_unit_price"], table["margin"]["per_unit"]) == (30000, 50000, 20000)
    assert by["Custom cushions"]["needs_vendor"] is True
    assert c.get(f"/api/quotes/{q['id']}/fulfilment-plan", headers=OTHER).status_code == 404     # another company


# ── confirmation: stock held, one PO per vendor, once ────────────────────
def test_confirming_holds_stock_and_raises_one_po_per_vendor_once(ctx):
    c, db = ctx
    q = _quote(c)
    sale = _convert(c, q)
    f = _items(c, sale["id"])
    by = {i["description"]: i for i in f["items"]}
    assert by["Recliner (from stock)"]["status"] == ffl.READY and by["Recliner (from stock)"]["reserved_qty"] == 2
    assert by["Bespoke dining table"]["status"] == ffl.PENDING_VENDOR
    assert by["MAP Venetian finish, living wall"]["status"] == ffl.PENDING_VENDOR
    assert by["Custom cushions"]["status"] == ffl.NEEDS_VENDOR
    assert f["fulfilment_status"] == "partially_ready"
    pos = asyncio.run(db.purchase_orders.find({"sale_id": sale["id"]}, {"_id": 0}).to_list(50))
    assert sorted(p["vendor_id"] for p in pos) == ["v1", "v2"]
    assert all(p["status"] == "Draft" and p["auto_generated"] for p in pos)
    table_po = next(p for p in pos if p["vendor_id"] == "v1")
    ln = table_po["line_items"][0]
    assert (ln["rate"], ln["qty"], ln["sales_order_item_id"]) == (30000, 1, by["Bespoke dining table"]["id"])
    map_po = next(p for p in pos if p["vendor_id"] == "v2")
    assert map_po["line_items"][0]["sac"] == "9954" and map_po["line_items"][0]["hsn"] == ""
    assert map_po["line_items"][0]["rate"] == 70 and map_po["line_items"][0]["qty"] == 100
    # The stock line was held, the bought lines never touched the shelf.
    moves = asyncio.run(db.stock_movements.find({"ref_sale_id": sale["id"]}, {"_id": 0}).to_list(50))
    assert [(m["type"], m["product_id"], m["qty"]) for m in moves] == [("Reservation", "MF-0001", 2)]

    # Pressed again, the order edited, two runs at once: nothing bought twice.
    again = c.post(f"/api/sales/{sale['id']}/generate-pos", headers=ADMIN)
    assert again.status_code == 200 and again.json()["created"] == []
    stored = asyncio.run(db.sales.find_one({"id": sale["id"]}, {"_id": 0}))
    assert c.put(f"/api/sales/{sale['id']}", headers=ADMIN, json={**stored, "remarks": "Call before delivery"}).status_code == 200
    user = asyncio.run(db.users.find_one({"id": "a1"}, {"_id": 0}))

    async def both():
        return await asyncio.gather(server.generate_purchase_orders_for_sale(user, sale["id"]),
                                    server.generate_purchase_orders_for_sale(user, sale["id"]))
    asyncio.run(both())
    assert asyncio.run(db.purchase_orders.count_documents({"sale_id": sale["id"]})) == 2
    assert asyncio.run(db.sales_order_items.count_documents({"sale_id": sale["id"]})) == 4

    # Choosing a vendor for the cushions afterwards raises just that line.
    cushions = by["Custom cushions"]
    r = c.patch(f"/api/sales/{sale['id']}/items/{cushions['id']}", headers=ADMIN, json={"vendor_id": "v1", "unit_cost": 400})
    assert r.status_code == 200, r.text
    assert asyncio.run(db.purchase_orders.count_documents({"sale_id": sale["id"]})) == 3
    on_po = c.patch(f"/api/sales/{sale['id']}/items/{cushions['id']}", headers=ADMIN, json={"vendor_id": "v2"})
    assert on_po.status_code == 409                                    # already on a PO

    # Another company can't see the order's lines; a sales rep sees them without costs or vendors.
    assert c.get(f"/api/sales/{sale['id']}/fulfilment", headers=OTHER).status_code == 404
    rep = _items(c, sale["id"], SALES)
    assert not ({"unit_cost", "vendor_id", "actual_unit_cost"} & set(rep["items"][1]))


def test_a_half_finished_run_is_completed_with_its_own_po(ctx):
    c, db = ctx
    q = _quote(c)
    real = server._attach_items_to_po
    calls = {"n": 0}

    async def crash(*a, **k):                # the PO is saved, then the server stops before the lines are tied to it
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("restart")
        return await real(*a, **k)
    server._attach_items_to_po = crash
    try:
        sale = _convert(c, q)
        ev = asyncio.run(db.fulfilment_outbox.find_one({"sale_id": sale["id"]}, {"_id": 0}))
        assert ev["status"] == "failed" and ev["open_key"] == sale["id"]
        asyncio.run(server.fulfilment_outbox_sweep())
    finally:
        server._attach_items_to_po = real
    pos = asyncio.run(db.purchase_orders.find({"sale_id": sale["id"]}, {"_id": 0}).to_list(50))
    assert sorted(p["vendor_id"] for p in pos) == ["v1", "v2"]                 # still one per vendor
    ev = asyncio.run(db.fulfilment_outbox.find_one({"sale_id": sale["id"]}, {"_id": 0}, sort=[("created_at", -1)]))
    assert ev["status"] == "done" and "open_key" not in ev
    items = asyncio.run(db.sales_order_items.find({"sale_id": sale["id"]}, {"_id": 0}).to_list(50))
    assert all(not i.get("po_claim") for i in items)


# ── goods receipt, vendor bill, margin variance, roll-up ─────────────────
def _issue(c, db, po):
    stored = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0}))
    r = c.put(f"/api/purchase-orders/{po['id']}", headers=ADMIN, json={**stored, "status": "Issued"})
    assert r.status_code == 200, r.text


def test_grn_records_actual_cost_and_moves_the_order(ctx):
    c, db = ctx
    asyncio.run(db.tally_connections.insert_one({"id": "tc", "tenant_id": T, "company": "ZZ Co", "mapping": MAPPING}))
    q = _quote(c)
    sale = _convert(c, q)
    pos = {p["vendor_id"]: p for p in asyncio.run(db.purchase_orders.find({"sale_id": sale["id"]}, {"_id": 0}).to_list(50))}
    for po in pos.values():
        _issue(c, db, po)
    r = c.post(f"/api/purchase-orders/{pos['v1']['id']}/grn", headers=ADMIN, json={
        "vendor_invoice_no": "BW-77", "lines": [{"index": 0, "qty": 1, "actual_unit_cost": 32000}]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "Received" and out["vendor_bill"]["vendor_invoice_no"] == "BW-77"
    assert out["order_lines"][0]["margin_variance"] == -2000
    table = next(i for i in _items(c, sale["id"])["items"] if i["description"] == "Bespoke dining table")
    assert (table["status"], table["received_qty"], table["actual_unit_cost"]) == (ffl.READY, 1, 32000)
    assert table["vendor_invoice_nos"] == ["BW-77"] and table["margin_variance"] == -2000
    # Bought for the order: nothing went on the shelf.
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["qty"] == 5
    assert asyncio.run(db.stock_movements.count_documents({"type": "Receipt"})) == 0
    bill = asyncio.run(db.vendor_bills.find_one({"purchase_order_id": pos["v1"]["id"]}, {"_id": 0}))
    assert (bill["subtotal"], bill["tax_total"], bill["goods_value"]) == (32000, 5760, 32000)
    queued = asyncio.run(db.tally_outbox.find_one({"kind": "purchase_bill"}, {"_id": 0}))
    assert queued and queued["source_id"] == bill["id"]

    # The MAP batch in two parts; once all of it is in the order is ready to dispatch (cushions still need a vendor).
    for qty in (60, 40):
        assert c.post(f"/api/purchase-orders/{pos['v2']['id']}/receive", headers=ADMIN, json={
            "vendor_invoice_no": "AP-9", "lines": [{"index": 0, "qty": qty, "actual_unit_cost": 65}]}).status_code == 200
    f = _items(c, sale["id"])
    assert f["fulfilment_status"] == "partially_ready"
    cushions = next(i for i in f["items"] if i["description"] == "Custom cushions")
    c.patch(f"/api/sales/{sale['id']}/items/{cushions['id']}", headers=ADMIN, json={"self_supplied": True})
    assert _items(c, sale["id"])["fulfilment_status"] == "ready_for_dispatch"
    map_bill = asyncio.run(db.vendor_bills.find_one({"purchase_order_id": pos["v2"]["id"]}, {"_id": 0}))
    assert len(map_bill["lines"]) == 2 and map_bill["services_value"] == 6500 and map_bill["goods_value"] == 0


def test_cancelled_po_hands_its_lines_back(ctx):
    c, db = ctx
    sale = _convert(c, _quote(c))
    po = asyncio.run(db.purchase_orders.find_one({"sale_id": sale["id"], "vendor_id": "v1"}, {"_id": 0}))
    assert c.put(f"/api/purchase-orders/{po['id']}", headers=ADMIN, json={**po, "status": "Cancelled"}).status_code == 200
    table = asyncio.run(db.sales_order_items.find_one({"sale_id": sale["id"], "vendor_id": "v1"}, {"_id": 0}))
    assert table["purchase_order_id"] == "" and table["status"] == ffl.PENDING_VENDOR
    r = c.post(f"/api/sales/{sale['id']}/generate-pos", headers=ADMIN).json()
    assert len(r["created"]) == 1
    assert asyncio.run(db.purchase_orders.count_documents({"sale_id": sale["id"], "status": {"$ne": "Cancelled"}})) == 2


def test_a_client_cannot_tie_its_own_po_to_an_order_line(ctx):
    c, db = ctx
    r = c.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "line_items": [
        {"description": "x", "qty": 1, "rate": 1, "sales_order_item_id": "someone-elses"}]})
    assert r.status_code == 200 and r.json()["line_items"][0]["sales_order_item_id"] == ""


# ── vendor payments ───────────────────────────────────────────────────────
def test_vendor_payments_advance_then_balance_never_past_payable(ctx):
    c, db = ctx
    asyncio.run(db.tally_connections.insert_one({"id": "tc", "tenant_id": T, "company": "ZZ Co", "mapping": MAPPING}))
    sale = _convert(c, _quote(c))
    po = asyncio.run(db.purchase_orders.find_one({"sale_id": sale["id"], "vendor_id": "v1"}, {"_id": 0}))
    draft = c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN, json={"amount": 100})
    assert draft.status_code == 400                                     # pay against an issued PO
    _issue(c, db, po)
    adv = c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN,
                 json={"amount": 10000, "mode": "Bank", "request_id": "rq-1"})
    assert adv.status_code == 200 and adv.json()["kind"] == "advance"
    same = c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN,
                  json={"amount": 10000, "mode": "Bank", "request_id": "rq-1"})
    assert same.json()["id"] == adv.json()["id"]                         # a retry records once
    too_much = c.post(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN, json={"amount": 30000})
    assert too_much.status_code == 400                                   # 35,400 payable, 10,000 paid
    s = c.get(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN).json()
    assert (s["value"], s["paid"], s["balance"]) == (35400, 10000, 25400)
    item = asyncio.run(db.tally_outbox.find_one({"kind": "vendor_payment"}, {"_id": 0}))
    assert "Advance" in item["xml"] and "HDFC Bank" in item["xml"]
    assert c.post(f"/api/vendor-payments/{adv.json()['id']}/cancel", headers=ADMIN).status_code == 200
    assert c.get(f"/api/purchase-orders/{po['id']}/vendor-payments", headers=ADMIN).json()["paid"] == 0


# ── Tally serialisation ───────────────────────────────────────────────────
def test_purchase_bill_keeps_goods_and_services_apart_and_balances():
    mapping = tally.validate_mapping(MAPPING)
    bill = {"id": "b1", "vendor_invoice_no": "INV-5", "date": "2026-12-07", "po_no": "PO-2612-001", "lines": [
        {"description": "Plaster", "qty": 10, "rate": 100, "tax_pct": 18, "hsn": "3214"},
        {"description": "Application", "qty": 1, "rate": 500, "tax_pct": 18, "sac": "9954"}]}
    xml = tally.build_purchase_bill_xml(bill, "ZZ Applicators", mapping, "ZZ Co")
    root = ET.fromstring(xml)
    entries = {e.findtext("LEDGERNAME"): e.findtext("AMOUNT") for e in root.iter("ALLLEDGERENTRIES.LIST")}
    assert entries["Purchase - Goods"] == "-1000.00" and entries["Purchase - Services"] == "-500.00"
    assert entries["Input CGST"] == "-135.00" and entries["Input SGST"] == "-135.00"
    assert entries["ZZ Applicators"] == "1770.00"
    assert "HSN 3214" in xml and "SAC 9954" in xml and "madio-crm:purchase_bill:b1" in xml
    # A mapping saved before purchases still validates, and purchases wait until their ledgers are named.
    old = tally.validate_mapping({k: v for k, v in MAPPING.items() if not k.startswith(("purchase", "input"))})
    assert not tally.purchase_mapping_ready(old)
    with pytest.raises(ValueError):
        tally.build_purchase_bill_xml(bill, "ZZ Applicators", old)


def test_saving_the_ledger_mapping_keeps_the_purchase_ledgers(ctx):
    c, db = ctx
    asyncio.run(db.tally_connections.insert_one({"id": "tc", "tenant_id": T, "company": "ZZ Co", "mapping": MAPPING}))
    screen = {k: v for k, v in MAPPING.items() if not k.startswith(("purchase", "input"))}   # the older form
    r = c.put("/api/finance/tally/mapping", headers=ADMIN, json={"mapping": screen})
    assert r.status_code == 200, r.text
    assert r.json()["mapping"]["purchase_ledger"] == "Purchase - Goods"


def test_an_order_from_before_types_existed_gets_sensible_defaults_and_no_surprise_pos(ctx):
    c, db = ctx
    asyncio.run(db.sales.insert_one({
        "id": "old-1", "tenant_id": T, "sale_no": "SO-OLD-1", "date": "2026-10-01", "customer": "ZZ Old", "value": 1,
        "division": "Furniture", "stage": "Confirmed", "line_items": [
            {"description": "Recliner", "sku": "MF-0001", "qty": 1, "rate": 10000},
            {"description": "Made to order wardrobe", "qty": 1, "rate": 90000}]}))
    f = _items(c, "old-1")
    by = {i["description"]: i for i in f["items"]}
    assert by["Recliner"]["behavior"] == ffl.STOCKED and by["Recliner"]["status"] == ffl.AWAITING_STOCK   # nothing held
    assert by["Made to order wardrobe"]["behavior"] == ffl.CUSTOM and by["Made to order wardrobe"]["status"] == ffl.NEEDS_VENDOR
    assert f["fulfilment_status"] == "awaiting_procurement"
    assert asyncio.run(db.purchase_orders.count_documents({})) == 0
