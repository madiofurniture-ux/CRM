"""Stock reception and delivery as step-by-step work (docs/STOCK_FLOW.md): a goods receipt per issued purchase order
(Expected -> Arrived -> Checked -> Received), delivery challans as a workflow, a task for the right person at each
step that closes itself when the job moves on, and goods in / out on the Work Scheduler and My day. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402
import stock_flow as sf  # noqa: E402

T = server.DEFAULT_TENANT
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def _h(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


ADMIN, SANA, DEV, OUT = _h("a1", "boss", "admin"), _h("s1", "sana"), _h("d1", "dev"), _h("o1", "oc", "admin")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_flow"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "sana", "name": "Sana", "role": "user", "role_id": "r-store"},
            {"id": "d1", "tenant_id": T, "username": "dev", "name": "Dev", "role": "user", "role_id": "r-drive"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.roles.insert_many([
            {"id": "r-store", "tenant_id": T, "name": "Store", "permissions": [
                grant("inventory", "view", "create", "edit"), grant("tasks", "view", "create", "edit", scope="own")]},
            {"id": "r-drive", "tenant_id": T, "name": "Delivery", "permissions": [
                grant("sales", "view", "create", "edit"), grant("tasks", "view", "create", "edit", scope="own")]}])
        await db.vendors.insert_one({"id": "v1", "tenant_id": T, "name": "Demo Timber Works", "code": "V-01"})
        await db.sales.insert_one({
            "id": "so1", "tenant_id": T, "sale_no": "SO-0001", "date": "2026-10-01", "customer": "Test Customer",
            "phone": "9000000001", "division": "Furniture", "by_user": "Boss", "value": 60000, "stage": "Confirmed",
            "line_items": [{"id": "l1", "description": "Sofa 3 seater", "qty": 2, "rate": 30000}]})
    asyncio.run(seed())
    return TestClient(server.app), db


def _tasks(db, **q):
    return asyncio.run(db.tasks.find({"category": "Workflow", **q}, {"_id": 0}).to_list(100))


def test_helpers():
    assert sf.grn_no("PO-2610-007") == "GRN-2610-007" and sf.grn_no("X1") == "GRN-X1"
    assert sf.items_text([{"qty": 2}, {"qty": 3}]) == "2 items, 5 pcs"
    assert sf.progress([{"qty": 2}, {"qty": 3}], [2, 1]) == {"ordered": 5, "received": 3}
    assert sf.can_move("Expected", "Arrived") and sf.can_move("Arrived", "Checked") and not sf.can_move("Checked", "Received")


def test_goods_receipt_steps_and_tasks(api):
    client, db = api
    r = client.put("/api/stock-flow/settings", headers=ADMIN, json={"receiver": "sana", "delivery_person": "Dev"})
    assert r.status_code == 200 and r.json() == {"receiver": "Sana", "delivery_person": "Dev", "count_approver": ""}
    assert client.put("/api/stock-flow/settings", headers=ADMIN, json={"receiver": "Nobody"}).status_code == 400
    assert client.put("/api/stock-flow/settings", headers=SANA, json={"receiver": "Sana"}).status_code == 403

    lines = [{"description": "Sofa", "qty": 2, "rate": 1000, "tax_pct": 18}, {"description": "Pouf", "qty": 3, "rate": 200}]
    draft = client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "status": "Draft",
                                                                       "line_items": lines}).json()
    assert client.get("/api/goods-receipts", headers=SANA).json() == []           # a draft is not expected yet
    po = client.put(f"/api/purchase-orders/{draft['id']}", headers=ADMIN,
                    json={**draft, "status": "Issued", "expected_date": "2026-11-05"}).json()
    grns = client.get("/api/goods-receipts", headers=SANA).json()
    assert len(grns) == 1
    g = grns[0]
    assert (g["status"], g["assigned_to"], g["expected_date"], g["items"]) == ("Expected", "Sana", "2026-11-05", "2 items, 5 pcs")
    assert g["grn_no"].startswith("GRN") and g["po_no"] == po["po_no"] and "vendor_name" not in g
    t = _tasks(db, ref=g["id"])
    assert [(x["title"], x["assigned_to"], x["due_date"], x["done"]) for x in t] == [
        (f"Receive goods: {po['po_no']} (2 items, 5 pcs)", "Sana", "2026-11-05", False)]

    # A new expected date moves the waiting task.
    client.put(f"/api/goods-receipts/{g['id']}", headers=SANA, json={"expected_date": "2026-11-07"})
    assert _tasks(db, ref=g["id"])[0]["due_date"] == "2026-11-07"

    r = client.post(f"/api/goods-receipts/{g['id']}/stage", headers=SANA, json={"stage": "arrived"})
    assert r.status_code == 200 and r.json()["status"] == "Arrived" and r.json()["arrived_by"] == "Sana"
    t = sorted(_tasks(db, ref=g["id"]), key=lambda x: x["created_at"])
    assert [(x["title"].split(" ")[0], x["done"]) for x in t] == [("Receive", True), ("Check", False)]
    assert t[1]["due_date"] == lc.today_iso()
    assert client.post(f"/api/goods-receipts/{g['id']}/stage", headers=SANA, json={"stage": "Received"}).status_code == 400
    r = client.post(f"/api/goods-receipts/{g['id']}/stage", headers=SANA, json={"stage": "Checked", "note": "1 pouf scratched"})
    assert r.json()["status"] == "Checked" and r.json()["check_note"] == "1 pouf scratched"
    assert client.post(f"/api/goods-receipts/{g['id']}/stage", headers=SANA, json={"stage": "Arrived"}).status_code == 400

    # Receiving part of it leaves the receipt open; the rest closes it and every step task.
    client.post(f"/api/purchase-orders/{po['id']}/receive", headers=SANA,
                json={"lines": [{"index": 0, "qty": 2, "new_item": {"sku": "MF-9001", "name": "Sofa"}}]})
    assert asyncio.run(db.goods_receipts.find_one({"id": g["id"]}))["status"] == "Checked"
    client.post(f"/api/purchase-orders/{po['id']}/receive", headers=SANA,
                json={"lines": [{"index": 1, "qty": 3, "new_item": {"sku": "MF-9002", "name": "Pouf"}}]})
    done = asyncio.run(db.goods_receipts.find_one({"id": g["id"]}, {"_id": 0}))
    assert done["status"] == "Received" and done["progress"] == {"ordered": 5, "received": 5}
    assert [s["to"] for s in done["stage_history"]] == ["Expected", "Arrived", "Checked", "Received"]
    assert all(x["done"] for x in _tasks(db, ref=g["id"]))
    assert client.get("/api/goods-receipts", headers=SANA).json() == []           # nothing open
    assert len(client.get("/api/goods-receipts?status=all", headers=SANA).json()) == 1
    assert client.get("/api/goods-receipts?status=all", headers=OUT).json() == []  # never another company's

    # A cancelled PO cancels its receipt and the waiting task.
    po2 = client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "status": "Issued",
                                                                     "expected_date": "2026-11-09", "line_items": lines}).json()
    g2 = next(x for x in client.get("/api/goods-receipts", headers=SANA).json() if x["purchase_order_id"] == po2["id"])
    client.put(f"/api/purchase-orders/{po2['id']}", headers=ADMIN, json={**po2, "status": "Cancelled"})
    assert asyncio.run(db.goods_receipts.find_one({"id": g2["id"]}))["status"] == "Cancelled"
    assert all(x["done"] for x in _tasks(db, ref=g2["id"]))


def test_delivery_steps_scheduler_and_my_day(api):
    client, db = api
    client.put("/api/stock-flow/settings", headers=ADMIN, json={"receiver": "Sana", "delivery_person": "Dev"})
    today = lc.today_iso()
    dc = client.post("/api/delivery-challans", headers=DEV, json={"sale_id": "so1", "date": today,
                                                                   "lines": [{"key": "l1", "qty": 1}]})
    assert dc.status_code == 200, dc.text
    dc = dc.json()
    assert dc["delivery_by"] == "Dev"
    t = _tasks(db, ref=dc["id"])
    assert [(x["title"], x["assigned_to"], x["due_date"]) for x in t] == [
        (f"Pack and load {dc['dc_no']} for Test Customer", "Dev", today)]

    # Goods coming in today too, for Sana.
    client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "status": "Issued", "expected_date": today,
                                                              "line_items": [{"description": "Lamp", "qty": 1, "rate": 100}]})
    board = client.get("/api/work-schedule", headers=ADMIN, params={"date": today}).json()
    assert sorted((i["kind"], i["person"]) for i in board["stock"]) == [("in", "Sana"), ("out", "Dev")]
    week = client.get("/api/work-schedule/week", headers=ADMIN, params={"start": today}).json()
    assert len(week["days"]) == 7 and today in week["days"] and len(week["stock"][today]) == 2
    dev_row = next(p for p in week["people"] if p["name"] == "Dev")
    assert [x["title"].split(" ")[0] for x in dev_row["days"][today]["tasks"]] == ["Pack"]

    mine = client.get("/api/my-day", headers=DEV, params={"date": today}).json()
    assert [i["kind"] for i in mine["stock"]] == ["out"]                          # Dev can't see goods receipts
    assert [x["title"].split(" ")[0] for x in mine["me"]["tasks"]] == ["Pack"]
    sana = client.get("/api/my-day", headers=SANA, params={"date": today}).json()
    assert [i["kind"] for i in sana["stock"]] == ["in"] and sana["me"]["name"] == "Sana"

    d = client.post(f"/api/delivery-challans/{dc['id']}/dispatch", headers=DEV, json={"vehicle_no": "TS09 1"}).json()
    assert d["status"] == "Dispatched"
    t = sorted(_tasks(db, ref=dc["id"]), key=lambda x: x["created_at"])
    assert [(x["title"].split(" ")[0], x["done"]) for x in t] == [("Pack", True), ("Deliver", False)]
    client.post(f"/api/delivery-challans/{dc['id']}/deliver", headers=DEV, data={"received_by": "Mr Test"})
    assert all(x["done"] for x in _tasks(db, ref=dc["id"]))
    out = next(i for i in client.get("/api/work-schedule", headers=ADMIN, params={"date": today}).json()["stock"]
               if i["kind"] == "out")
    assert out["done"] and out["status"] == "Delivered"


def test_workflows_show_the_starter_rules_and_a_company_can_switch_them_off(api):
    client, db = api
    view = client.get("/api/workflows/goods_receipt", headers=ADMIN).json()
    assert [s["label"] for s in view["stages"]] == ["Expected", "Arrived", "Checked", "Received", "Cancelled"]
    assert [r["stage"] for r in view["rules"]] == ["expected", "arrived", "checked"]
    assert view["rules"][0]["actions"][0]["due_from"] == "expected_date" and view["date_fields"] == ["expected_date"]
    assert client.get("/api/workflows", headers=ADMIN).json()["delivery_challan"]["label"] == "Delivery Challans"
    r = client.put("/api/workflows/goods_receipt", headers=ADMIN, json={"stages": view["stages"], "rules": [],
                                                                         "enforce": False})
    assert r.status_code == 200, r.text
    client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "status": "Issued",
                                                              "line_items": [{"description": "Lamp", "qty": 1, "rate": 100}]})
    assert _tasks(db, ref_type="goods_receipt") == []                             # switched off: no task
    bad = client.put("/api/workflows/delivery_challan", headers=ADMIN, json={"stages": client.get(
        "/api/workflows/delivery_challan", headers=ADMIN).json()["stages"], "rules": [{"name": "x", "stage": "draft",
        "actions": [{"type": "create_task", "title": "t", "due_from": "nope"}]}]})
    assert bad.status_code == 400 and "not a date" in bad.text
