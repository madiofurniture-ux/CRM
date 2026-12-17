"""Sales orders and goods received pick a stock site (docs/STOCK_SITES.md "Orders and goods received"): an order names
the site its stock goes out from (blank = the main site); its invoices take the pieces out of that site, a cancelled
invoice or a credit note puts them back where they came from; a purchase order is received at a chosen site, which it
remembers. A company with one site sees nothing new. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import stock_sites as ss  # noqa: E402

T = server.DEFAULT_TENANT
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
ADMIN, SANA, VIJAY, OUT = (
    {"Authorization": "Bearer " + auth.create_token(u, n, r)}
    for u, n, r in (("a1", "boss", "admin"), ("s1", "sana", "user"), ("v1", "vijay", "user"), ("o1", "oc", "admin")))
BOSS = {"id": "a1", "tenant_id": T, "role": "admin", "name": "Boss", "username": "boss"}
SITES = [{"id": "kondapur", "name": "Kondapur Showroom", "kind": "showroom", "default": True},
         {"id": "bollaram", "name": "Bollaram Godown", "kind": "godown"}]


def grant(module, *actions):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": "all"}


# ---------- pure helpers ----------

def test_a_blank_or_removed_site_means_the_main_site():
    assert ss.site_or_default(SITES, "bollaram")["id"] == "bollaram"
    assert ss.site_or_default(SITES, "")["id"] == "kondapur"
    assert ss.site_or_default(SITES, "gone")["id"] == "kondapur"


def test_shortfall_lists_only_pieces_the_site_does_not_have():
    items = {"A": {"sku": "A", "name": "Chair", "qty": 10, "site_stock": [{"site_id": "bollaram", "qty": 2}]},
             "B": {"sku": "B", "name": "Table", "qty": 5}}
    assert ss.order_shortfall({"A": 3, "B": 1, "C": 4}, items, SITES, "bollaram") == [
        {"sku": "A", "name": "Chair", "wanted": 3, "there": 2},
        {"sku": "B", "name": "Table", "wanted": 1, "there": 0}]
    assert ss.order_shortfall({"A": 3, "B": 1}, items, SITES, "kondapur") == []


# ---------- API ----------

@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_site_orders"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "sana", "name": "Sana", "role": "user", "role_id": "r-sales"},
            {"id": "v1", "tenant_id": T, "username": "vijay", "name": "Vijay", "role": "user", "role_id": "r-view"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.roles.insert_many([
            {"id": "r-sales", "tenant_id": T, "name": "Sales", "permissions": [
                grant("sales", "view", "create", "edit"), grant("inventory", "view", "create", "edit")]},
            {"id": "r-view", "tenant_id": T, "name": "Viewer", "permissions": [
                grant("sales", "view"), grant("inventory", "view")]}])
        base = {"tenant_id": T, "unit": "pcs", "division": "Furniture", "category": "Chairs", "cost": 1000, "mrp": 2000}
        await db.inventory.insert_many([
            {**base, "id": "i1", "sku": "ZZ-CHAIR", "name": "ZZ chair", "qty": 10},
            {**base, "id": "i2", "sku": "ZZ-TABLE", "name": "ZZ table", "qty": 3}])
        await db.sales.insert_one({"id": "so1", "tenant_id": T, "sale_no": "SO-1", "customer": "Asha",
                                   "division": "Furniture", "by_user": "Sana", "value": 6000,
                                   "line_items": [{"sku": "ZZ-CHAIR", "qty": 3, "rate": 2000},
                                                  {"sku": "ZZ-TABLE", "qty": 1, "rate": 0}]})
    asyncio.run(seed())
    return TestClient(server.app), db


def _set_sites(c):
    """Kondapur (main) and Bollaram; 6 of the 10 chairs sit at Bollaram."""
    r = c.put("/api/stock-sites", json={"sites": SITES}, headers=ADMIN)
    assert r.status_code == 200, r.text
    r = c.put("/api/inventory/i1", headers=ADMIN, json={"site_stock": [{"site_id": "bollaram", "qty": 6}]})
    assert r.status_code == 200, r.text


def _item(db, iid):
    return asyncio.run(db.inventory.find_one({"id": iid}, {"_id": 0}))


def _bollaram(db, iid):
    return ss.qty_at(_item(db, iid), SITES, "bollaram")


def test_order_site_is_picked_with_edit_rights_and_shows_what_the_site_lacks(api):
    c, db = api
    _set_sites(c)
    asyncio.run(server._reserve_for_sale(asyncio.run(db.sales.find_one({"id": "so1"}, {"_id": 0})), BOSS))
    ctx = c.get("/api/sales/so1/context", headers=SANA).json()
    # Kondapur has 4 chairs and 3 tables: everything held for the order is there.
    assert ctx["stock_site"]["site_id"] == "kondapur" and ctx["stock_site"]["short"] == []
    assert [s["id"] for s in ctx["stock_site"]["sites"]] == ["kondapur", "bollaram"]

    assert c.put("/api/sales/so1/site", json={"site_id": "bollaram"}, headers=VIJAY).status_code == 403
    assert c.put("/api/sales/so1/site", json={"site_id": "mars"}, headers=SANA).status_code == 400
    assert c.put("/api/sales/so1/site", json={"site_id": "bollaram"}, headers=OUT).status_code == 404
    r = c.put("/api/sales/so1/site", json={"site_id": "bollaram"}, headers=SANA)
    assert r.status_code == 200, r.text
    assert r.json()["site_id"] == "bollaram"
    # Bollaram has 6 chairs but no table: the table is the one piece it lacks.
    assert r.json()["stock_site"]["short"] == [{"sku": "ZZ-TABLE", "name": "ZZ table", "wanted": 1, "there": 0}]
    assert asyncio.run(db.sales.find_one({"id": "so1"}))["site_id"] == "bollaram"
    # A form save of the order keeps the site.
    r = c.put("/api/sales/so1", json={"customer": "Asha R"}, headers=SANA)
    assert r.status_code == 200, r.text
    assert asyncio.run(db.sales.find_one({"id": "so1"}))["site_id"] == "bollaram"


def test_an_invoice_takes_stock_from_the_orders_site_and_a_cancel_puts_it_back_there(api):
    c, db = api
    _set_sites(c)
    c.put("/api/sales/so1/site", json={"site_id": "bollaram"}, headers=SANA)

    async def run():
        inv = {"id": "in1", "tenant_id": T, "invoice_no": "INV-1", "status": "Sent", "sale_id": "so1",
               "line_items": [{"sku": "ZZ-CHAIR", "qty": 4}]}
        await db.invoices.insert_one(dict(inv))
        await server._sync_invoice_stock(inv, BOSS)
        moves = await db.stock_movements.find({"ref_invoice_id": "in1"}, {"_id": 0}).to_list(10)
        assert [(m["type"], m["site_id"], m["warehouse"]) for m in moves] == [("Issue", "bollaram", "Bollaram Godown")]
        return inv
    inv = asyncio.run(run())
    it = _item(db, "i1")
    assert it["qty"] == 6 and _bollaram(db, "i1") == 2 and ss.qty_at(it, SITES, "kondapur") == 4

    async def cancel():
        inv.update(status="Cancelled", stock_posted=True)
        await server._sync_invoice_stock(inv, BOSS)
    asyncio.run(cancel())
    assert _item(db, "i1")["qty"] == 10 and _bollaram(db, "i1") == 6


def test_a_credit_note_returns_pieces_to_the_site_they_left(api):
    c, db = api
    _set_sites(c)

    async def at_bollaram():
        return ss.qty_at(await db.inventory.find_one({"id": "i1"}, {"_id": 0}), SITES, "bollaram")

    async def run():
        inv = {"id": "in2", "tenant_id": T, "invoice_no": "INV-2", "status": "Sent", "site_id": "bollaram",
               "line_items": [{"sku": "ZZ-CHAIR", "qty": 5}]}
        await db.invoices.insert_one(dict(inv))
        await server._sync_invoice_stock(inv, BOSS)
        inv["stock_posted"] = True
        assert await at_bollaram() == 1
        note = {"id": "cn1", "credit_note_no": "CN-1", "line_items": [{"sku": "ZZ-CHAIR", "qty": 2, "restock": True}]}
        assert await server._credit_stock(inv, note, 1, BOSS)
        assert (await db.inventory.find_one({"id": "i1"}))["qty"] == 7 and await at_bollaram() == 3
        assert await server._credit_stock(inv, note, -1, BOSS)
        assert (await db.inventory.find_one({"id": "i1"}))["qty"] == 5 and await at_bollaram() == 1
    asyncio.run(run())


def test_goods_are_received_at_the_chosen_site_which_the_po_remembers(api):
    c, db = api
    _set_sites(c)
    asyncio.run(db.purchase_orders.insert_one({
        "id": "po1", "tenant_id": T, "po_no": "AF/26-27/9", "status": "Issued", "vendor": "Acme", "division": "Furniture",
        "line_items": [{"sku": "ZZ-TABLE", "description": "ZZ table", "qty": 4, "rate": 1000, "unit": "pcs"}]}))
    plan = c.get("/api/purchase-orders/po1/receive-plan", headers=ADMIN).json()
    assert plan["site_id"] == "kondapur" and [s["id"] for s in plan["sites"]] == ["kondapur", "bollaram"]
    assert c.post("/api/purchase-orders/po1/receive", headers=ADMIN,
                  json={"site_id": "mars", "lines": [{"index": 0, "qty": 1}]}).status_code == 400
    r = c.post("/api/purchase-orders/po1/receive", headers=ADMIN,
               json={"site_id": "bollaram", "lines": [{"index": 0, "qty": 2}]})
    assert r.status_code == 200, r.text
    it = _item(db, "i2")
    assert it["qty"] == 5 and _bollaram(db, "i2") == 2
    assert asyncio.run(db.purchase_orders.find_one({"id": "po1"}))["receive_site_id"] == "bollaram"
    assert c.get("/api/purchase-orders/po1/receive-plan", headers=ADMIN).json()["site_id"] == "bollaram"
    # The next receipt, with no site named, goes to the same place.
    c.post("/api/purchase-orders/po1/receive", headers=ADMIN, json={"lines": [{"index": 0, "qty": 2}]})
    assert _item(db, "i2")["qty"] == 7 and _bollaram(db, "i2") == 4
    rows = asyncio.run(db.stock_movements.find({"purchase_order_id": "po1"}, {"_id": 0}).to_list(10))
    assert {(m["site_id"], m["warehouse"]) for m in rows} == {("bollaram", "Bollaram Godown")}


def test_a_company_with_one_site_sees_nothing_new(api):
    c, db = api

    async def run():
        inv = {"id": "in3", "tenant_id": T, "invoice_no": "INV-3", "status": "Sent", "sale_id": "so1",
               "line_items": [{"sku": "ZZ-TABLE", "qty": 1}]}
        await server._sync_invoice_stock(inv, BOSS)
    asyncio.run(run())
    assert _item(db, "i2")["qty"] == 2
    assert c.get("/api/sales/so1/context", headers=SANA).json()["stock_site"] is None
    asyncio.run(db.purchase_orders.insert_one({
        "id": "po2", "tenant_id": T, "po_no": "AF/26-27/10", "status": "Issued", "vendor": "Acme",
        "line_items": [{"sku": "ZZ-TABLE", "qty": 1, "rate": 1000}]}))
    c.post("/api/purchase-orders/po2/receive", headers=ADMIN, json={"lines": [{"index": 0, "qty": 1}]})
    po = asyncio.run(db.purchase_orders.find_one({"id": "po2"}))
    assert "receive_site_id" not in po
    move = asyncio.run(db.stock_movements.find_one({"purchase_order_id": "po2"}))
    assert move["warehouse"] == "Main"
