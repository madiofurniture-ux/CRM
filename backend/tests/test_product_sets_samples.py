"""Product sets (sofa 3+1+1 stocked as its pieces) and the Sample Library (fabric / leather swatches, MAP finish
samples with check-outs). docs/PRODUCT_SETS_AND_SAMPLES.md. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import product_sets as psets  # noqa: E402
import samples as smp  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
SALES = {"Authorization": "Bearer " + auth.create_token("s1", "sam", "user")}
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
BOSS = {"id": "a1", "tenant_id": T, "role": "admin", "name": "Boss", "username": "boss"}


# ---------------------------------------------------------------- pure rules
def test_components_add_up_and_need_whole_pieces():
    rows = psets.clean_components([{"sku": "S3", "qty": 1, "label": "3 seater"}, {"sku": "S1", "qty": 1},
                                   {"sku": "S1", "qty": 1, "label": "1 seater"}, {"sku": "", "qty": 4}])
    assert rows == [{"sku": "S3", "qty": 1, "label": "3 seater"}, {"sku": "S1", "qty": 2, "label": "1 seater"}]
    assert psets.configuration(rows) == "3+1+1"
    with pytest.raises(ValueError):
        psets.clean_components([{"sku": "S3", "qty": 1.5}])
    with pytest.raises(ValueError):
        psets.clean_components([])


def test_sets_available_is_the_fewest_whole_sets():
    comps = [{"sku": "S3", "qty": 1}, {"sku": "S1", "qty": 2}]
    pos = {"S3": {"on_hand": 4, "available": 3}, "S1": {"on_hand": 5, "available": 3}}
    a = psets.available(comps, pos)
    assert a["available"] == 1 and a["on_hand"] == 2 and a["short"] == ["S1"]
    assert psets.available(comps, {"S3": {"on_hand": 4, "available": 4}})["available"] == 0


def test_expand_replaces_sets_with_pieces():
    sets = {"SET-1": [{"sku": "S3", "qty": 1}, {"sku": "S1", "qty": 2}]}
    assert psets.expand({"SET-1": 2, "S1": 1, "T": 1}, sets) == {"S3": 2, "S1": 5, "T": 1}


def test_sample_rules():
    s = smp.clean({"record_type": "finish", "finish": "Marmorino", "colour_name": "Ivory", "colour_code": "MR-12",
                   "width_mm": 300, "height_mm": 300, "copies": 2, "colour_hex": "#f5f0e1"})
    assert s["name"] == "Marmorino Ivory MR-12" and s["size"] == "300 × 300 mm" and s["colour_hex"] == "#F5F0E1"
    with pytest.raises(ValueError):
        smp.clean({"record_type": "vinyl", "name": "x"})
    with pytest.raises(ValueError):
        smp.clean({"name": "x", "copies": 1.5})
    st = smp.state({"copies": 2}, [{"status": "Out", "qty": 2}, {"status": "Returned", "qty": 1}])
    assert st == {"copies": 2, "out": 2, "free": 0, "status_shown": "Checked out"}
    assert smp.due_state({"status": "Out", "due_date": "2026-12-01"}, "2026-12-03") == "overdue"
    co = smp.clean_checkout({"to_type": "lead", "to_name": "Ravi", "out_date": "2026-12-03"}, "2026-12-03")
    assert co["due_date"] == "2026-12-10" and co["qty"] == 1
    with pytest.raises(ValueError):
        smp.clean_checkout({"to_type": "lead", "to_name": "R", "out_date": "2026-12-03", "due_date": "2026-12-01"},
                           "2026-12-03")


# ---------------------------------------------------------------- API
@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["setsamples"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "sam", "name": "Sam", "role": "user", "role_id": "r-sales"}])
        await db.roles.insert_one({"id": "r-sales", "tenant_id": T, "name": "Sales", "permissions": [
            {"module": "quotes", **{a: a in ("view", "create") for a in ACTIONS}, "scope": "all"}]})
        await db.inventory.insert_many([
            {"id": "i3", "tenant_id": T, "sku": "ARIA-3S", "name": "Aria 3 seater", "qty": 2, "mrp": 60000,
             "cost": 30000, "status": "In Stock"},
            {"id": "i1", "tenant_id": T, "sku": "ARIA-1S", "name": "Aria 1 seater", "qty": 3, "mrp": 25000,
             "cost": 12000, "status": "In Stock"},
            {"id": "x1", "tenant_id": "othercorp", "sku": "OC-1", "name": "OC Sofa", "qty": 5}])
        await db.leads.insert_one({"id": "l1", "tenant_id": T, "name": "Ravi", "phone": "9876543210",
                                   "customer_id": "c1"})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _make_set(client):
    r = client.post("/api/product-sets", headers=ADMIN, json={
        "name": "Aria sofa 3+1+1", "mrp": 100000, "category": "Sofa", "division": "furniture",
        "components": [{"sku": "ARIA-3S", "qty": 1, "label": "3 seater"}, {"sku": "ARIA-1S", "qty": 2,
                                                                           "label": "1 seater"}]})
    assert r.status_code == 200, r.text
    return r.json()


def test_set_made_from_stock_pieces(api):
    client, _ = api
    s = _make_set(client)
    assert s["sku"] == "SET-0001" and s["configuration"] == "3+1+1"
    assert s["available"] == 1 and s["pieces_mrp"] == 110000 and s["saving"] == 10000
    assert s["pieces_cost"] == 54000                      # admin sees landing cost
    bad = client.post("/api/product-sets", headers=ADMIN, json={"name": "X", "components": [{"sku": "OC-1", "qty": 1}]})
    assert bad.status_code == 400                         # another company's item is not a piece
    dup = client.post("/api/product-sets", headers=ADMIN, json={"name": "X", "sku": "ARIA-3S",
                                                                "components": [{"sku": "ARIA-1S", "qty": 1}]})
    assert dup.status_code == 409
    assert client.get("/api/product-sets", headers=OTHER).json() == []


def test_set_in_product_picker_and_stock_check(api):
    client, _ = api
    _make_set(client)
    rows = client.get("/api/inventory/lookup?q=aria", headers=SALES).json()
    st = next(r for r in rows if r.get("set"))
    assert st["sku"] == "SET-0001" and st["available"] == 1 and st["unit"] == "set" and "cost" not in st
    assert client.get("/api/inventory/lookup?skus=SET-0001", headers=SALES).json()[0]["set"] is True
    split = client.post("/api/quotes/stock-check", headers=SALES,
                        json={"lines": [{"sku": "SET-0001", "qty": 2}]}).json()["lines"][0]
    assert split["from_stock"] == 1 and split["to_order"] == 1


def test_order_holds_pieces_and_invoice_issues_them(api):
    client, db = api
    _make_set(client)

    async def run():
        sale = {"id": "so1", "sale_no": "SO-1", "tenant_id": T,
                "line_items": [{"sku": "SET-0001", "qty": 1, "rate": 100000}]}
        await db.sales.insert_one(dict(sale))
        await server._reserve_for_sale(sale, BOSS)
        held = server.lc.stock_reserved(await db.stock_movements.find({"type": "Reservation"}).to_list(50))
        assert held == {"ARIA-3S": 1, "ARIA-1S": 2}
        inv = {"id": "in1", "tenant_id": T, "invoice_no": "INV-1", "status": "Sent", "sale_id": "so1",
               "line_items": [{"sku": "SET-0001", "qty": 1}]}
        await db.invoices.insert_one(dict(inv))
        await server._sync_invoice_stock(inv, BOSS)
        items = {i["sku"]: i["qty"] async for i in db.inventory.find({"tenant_id": T})}
        assert items == {"ARIA-3S": 1, "ARIA-1S": 1}
        held = server.lc.stock_reserved(await db.stock_movements.find({"type": "Reservation"}).to_list(50))
        assert all(v == 0 for v in held.values())
    asyncio.run(run())
    # pieces can't change once an order carries the set
    sid = client.get("/api/product-sets", headers=ADMIN).json()[0]["id"]
    r = client.put(f"/api/product-sets/{sid}", headers=ADMIN, json={"components": [{"sku": "ARIA-3S", "qty": 1}]})
    assert r.status_code == 409
    assert client.put(f"/api/product-sets/{sid}", headers=ADMIN, json={"mrp": 95000}).json()["mrp"] == 95000
    assert client.delete(f"/api/product-sets/{sid}", headers=ADMIN).status_code == 409


def test_sample_library_checkout_and_return(api):
    client, db = api
    r = client.post("/api/samples", headers=ADMIN, json={
        "record_type": "fabric", "collection": "Velluto", "colour_name": "Emerald", "colour_code": "V-07",
        "material": "100% polyester velvet", "rub_count": 50000, "copies": 2, "location": "Book 3"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["sample_no"] == "SMP-0001" and s["free"] == 2
    assert client.post("/api/samples", headers=SALES, json={"name": "x"}).status_code == 403   # adding needs Stock
    co = client.post(f"/api/samples/{s['id']}/checkouts", headers=SALES,
                     json={"to_type": "lead", "to_id": "l1", "qty": 2, "purpose": "Sofa cover"})
    assert co.status_code == 200, co.text
    co = co.json()
    assert co["to_name"] == "Ravi" and co["lead_id"] == "l1" and co["customer_id"] == "c1"
    again = client.post(f"/api/samples/{s['id']}/checkouts", headers=SALES, json={"to_type": "staff", "to_name": "Raj"})
    assert again.status_code == 409                    # every copy is out
    lst = client.get("/api/samples?view=out", headers=SALES).json()
    assert lst[0]["status_shown"] == "Checked out" and lst[0]["with"] == ["Ravi"]
    rel = client.get("/api/sample-checkouts?ref_type=lead&ref_id=l1", headers=SALES).json()
    assert len(rel["checkouts"]) == 1
    kept = client.post(f"/api/sample-checkouts/{co['id']}/return", headers=SALES, json={"outcome": "kept"})
    assert kept.status_code == 200 and kept.json()["status"] == "Kept"
    ctx = client.get(f"/api/samples/{s['id']}/context", headers=SALES).json()
    assert ctx["sample"]["copies"] == 0 and len(ctx["history"]) >= 3
    assert client.post(f"/api/sample-checkouts/{co['id']}/return", headers=SALES, json={}).status_code == 409
    assert client.get("/api/samples", headers=OTHER).json() == []
    assert client.get(f"/api/samples/{s['id']}/context", headers=OTHER).status_code == 404
    summ = client.get("/api/samples/summary", headers=SALES).json()
    assert summ["samples"] == 1 and summ["by_type"][0]["type"] == "fabric"


def test_map_finish_sample_made_for_a_lead(api):
    client, _ = api
    r = client.post("/api/samples", headers=ADMIN, json={
        "record_type": "finish", "division": "map", "finish": "Metallic", "colour_name": "Copper",
        "colour_code": "MT-04", "width_mm": 600, "height_mm": 600, "substrate": "Cement board",
        "lead_id": "l1", "approval": "Pending"})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["size"] == "600 × 600 mm" and s["made_for_name"] == "Ravi" and s["customer_id"] == "c1"
    u = client.put(f"/api/samples/{s['id']}", headers=ADMIN, json={"approval": "Approved"}).json()
    assert u["approval"] == "Approved" and u["approval_by"] == "Boss"
    rel = client.get("/api/sample-checkouts?ref_type=lead&ref_id=l1", headers=ADMIN).json()
    assert [m["id"] for m in rel["made_for"]] == [s["id"]]


def test_project_related_list_makes_and_lends_samples(api):
    """The project page's Samples list: a MAP sample made for the project (as the form sends it) and a lend to it."""
    client, db = api
    asyncio.run(db.projects.insert_one({"id": "p1", "tenant_id": T, "name": "Villa 12", "customer_id": "c1"}))
    r = client.post("/api/samples", headers=ADMIN, json={
        "record_type": "finish", "division": "map", "finish": "Marmorino", "approval": "Pending",
        "project_id": "p1", "made_for_name": "Villa 12", "copies": 1})
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["project_id"] == "p1" and s["customer_id"] == "c1" and s["made_for_name"] == "Villa 12"
    co = client.post(f"/api/samples/{s['id']}/checkouts", headers=SALES,
                     json={"to_type": "project", "to_id": "p1", "to_name": "Villa 12"})
    assert co.status_code == 200, co.text
    rel = client.get("/api/sample-checkouts?ref_type=project&ref_id=p1", headers=SALES).json()
    assert len(rel["checkouts"]) == 1 and [m["id"] for m in rel["made_for"]] == [s["id"]]


# ---------------------------------------------------------------- stock tied to invoices and purchases
def test_invoice_taking_last_piece_marks_sold_and_item_shows_lineage(api):
    client, db = api

    async def run():
        await db.inventory.insert_one({"id": "i9", "tenant_id": T, "sku": "LONE-1", "name": "Lone chair", "qty": 1,
                                       "status": "Display"})
        await db.purchase_orders.insert_one({"id": "po1", "tenant_id": T, "po_no": "AF/26-27/1", "status": "Received",
                                             "grand_total": 1000, "cash_part": 0})
        await server._post_stock_move({"type": "Receipt", "product_id": "LONE-1", "qty": 1, "purchase_order_id": "po1",
                                       "source_doc": "AF/26-27/1"}, BOSS, apply_qty=False)
        await db.cashbook_entries.insert_one({"id": "c1", "tenant_id": T, "purchase_order_id": "po1", "type": "CASH_OUT",
                                              "status": "Approved", "amount": 400})
        inv = {"id": "in9", "tenant_id": T, "invoice_no": "INV-9", "status": "Sent", "customer_name": "Asha",
               "line_items": [{"sku": "LONE-1", "qty": 1}]}
        await db.invoices.insert_one(dict(inv))
        await server._sync_invoice_stock(inv, BOSS)
        item = await db.inventory.find_one({"id": "i9"})
        assert item["qty"] == 0 and item["status"] == "Sold" and item["status_before_sold"] == "Display"
        # a cancelled invoice brings the piece back and the item goes back on display
        inv["status"] = "Cancelled"
        inv["stock_posted"] = True
        await server._sync_invoice_stock(inv, BOSS)
        item = await db.inventory.find_one({"id": "i9"})
        assert item["qty"] == 1 and item["status"] == "Display"
        inv.update(status="Sent", stock_posted=False)
        await server._sync_invoice_stock(inv, BOSS)
    asyncio.run(run())
    ctx = client.get("/api/inventory/i9/context", headers=ADMIN).json()
    assert ctx["purchases"][0]["po_no"] == "AF/26-27/1" and ctx["purchases"][0]["payment"] == "Part paid"
    assert ctx["purchases"][0]["balance"] == 600
    assert ctx["sales"][0]["invoice_no"] == "INV-9" and ctx["sales"][0]["qty"] == 1
