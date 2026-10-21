"""Delivery challans: raised against a sales order (partial deliveries), staff confirm dispatch,
the customer confirms receipt, quantity-only PDF and the WhatsApp link. Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import delivery_challans as dcx  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
OTHER = "other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
       b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _user(uid, username, role="user", tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": [], "created_at": NOW, **extra}


WHO = {"boss": ("adm", "admin"), "store": ("sto", "user"), "viewer": ("vie", "user"), "nobody": ("nob", "user"),
       "outsider": ("out", "admin")}


async def _seed(db):
    await db.users.insert_many([
        _user("adm", "boss", "admin", pages=None),
        _user("sto", "store", role_id="r-store"),
        _user("vie", "viewer", role_id="r-view"),
        _user("nob", "nobody", role_id="r-none"),
        _user("out", "outsider", "admin", tenant=OTHER, pages=None),
    ])
    await db.roles.insert_many([
        {"id": "r-store", "tenant_id": TENANT, "name": "Store", "permissions": [grant("sales", "view", "create", "edit")]},
        {"id": "r-view", "tenant_id": TENANT, "name": "View", "permissions": [grant("sales", "view")]},
        {"id": "r-none", "tenant_id": TENANT, "name": "None", "permissions": [grant("leads", "view")]},
    ])
    await db.sales.insert_many([
        {"id": "s1", "tenant_id": TENANT, "sale_no": "SO-0001", "date": "2026-10-01", "customer": "Test Customer",
         "phone": "9000000001", "division": "Furniture", "by_user": "Boss", "value": 100000, "stage": "Confirmed",
         "line_items": [{"id": "l1", "description": "Sofa 3 seater", "qty": 2, "rate": 40000, "unit": "Nos",
                         "specs": {"Colour": "Grey"}},
                        {"id": "l2", "description": "Coffee table", "qty": 1, "rate": 20000}]},
        {"id": "s2", "tenant_id": TENANT, "sale_no": "SO-0002", "date": "2026-10-01", "customer": "Old Order",
         "division": "Furniture", "by_user": "Boss", "value": 5000, "stage": "Confirmed", "line_items": []},
        {"id": "sx", "tenant_id": OTHER, "sale_no": "SO-0001", "date": "2026-10-01", "customer": "Other Co",
         "division": "Furniture", "by_user": "Outsider", "value": 1, "line_items": [{"id": "x", "description": "X", "qty": 1}]},
    ])


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["dc"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _do(client, who, method, path, body=None, **kw):
    uid, role = WHO[who]
    headers = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, path, headers=headers, **({"json": body} if body is not None else {}), **kw)


def _sale(db, sid="s1"):
    return asyncio.run(db.sales.find_one({"id": sid}, {"_id": 0}))


# ── helpers ───────────────────────────────────────────────────────────────

def test_order_lines_pending_and_status():
    lines = dcx.order_lines([{"id": "a", "description": "Bed", "qty": 2}, {"description": "", "qty": 1},
                             {"description": "Chair", "qty": 4, "w": 2, "h": 3}])
    assert [l["key"] for l in lines] == ["a", "L2"] and lines[1]["size"] == "2 × 3 ft"
    chs = [{"id": "c1", "status": "Dispatched", "lines": [{"key": "a", "qty": 1}]},
           {"id": "c2", "status": "Cancelled", "lines": [{"key": "a", "qty": 1}]}]
    rows = {r["key"]: r for r in dcx.pending(lines, chs)}
    assert rows["a"]["pending"] == 1 and rows["L2"]["pending"] == 4
    with pytest.raises(dcx.ChallanError):
        dcx.build_lines([{"key": "a", "qty": 2}], list(rows.values()), allow_manual=False)
    assert dcx.order_delivery_status(lines, chs) == "Partly dispatched"
    done = [{"status": "Delivered", "lines": [{"key": "a", "qty": 2}, {"key": "L2", "qty": 4}]}]
    assert dcx.order_delivery_status(lines, done) == "Delivered"
    assert dcx.next_dc_no([{"dc_no": "DC/26-27/0009"}, {"dc_no": "DC/25-26/0040"}], "DC", "2026-27") == "DC/26-27/0010"


# ── the flow ──────────────────────────────────────────────────────────────

def test_partial_deliveries_dispatch_receipt_and_order_status(world):
    client, db = world
    o = _do(client, "store", "GET", "/api/delivery-challans/order/s1").json()
    assert [(l["key"], l["pending"]) for l in o["lines"]] == [("l1", 2), ("l2", 1)]
    r = _do(client, "store", "POST", "/api/delivery-challans",
            {"sale_id": "s1", "date": "2026-10-21", "lines": [{"key": "l1", "qty": 1}], "delivery_address": "Site 1"})
    assert r.status_code == 200, r.text
    dc = r.json()
    assert dc["status"] == "Draft" and dc["dc_no"] == "DC/26-27/0001" and dc["lines"][0]["specs"] == "Colour: Grey"
    assert "rate" not in dc["lines"][0] and "amount" not in dc["lines"][0]           # quantities only

    over = _do(client, "store", "POST", "/api/delivery-challans", {"sale_id": "s1", "lines": [{"key": "l1", "qty": 2}]})
    assert over.status_code == 400 and "only 1" in over.json()["detail"]             # the draft holds one sofa

    assert _do(client, "store", "POST", f"/api/delivery-challans/{dc['id']}/dispatch", {}).status_code == 400
    d = _do(client, "store", "POST", f"/api/delivery-challans/{dc['id']}/dispatch",
            {"vehicle_no": "ts09 ab 1234", "driver_name": "Ravi"}).json()
    assert d["status"] == "Dispatched" and d["vehicle_no"] == "TS09 AB 1234" and d["share_token"].startswith("dc_")
    assert _sale(db)["delivery_status"] == "Partly dispatched"

    pdf = client.get(f"/api/public/delivery-challans/{d['share_token']}")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.get("/api/public/delivery-challans/dc_nottherealtoken").status_code == 404

    assert _do(client, "store", "POST", f"/api/delivery-challans/{dc['id']}/deliver", data={"received_by": " "}).status_code == 400
    got = _do(client, "store", "POST", f"/api/delivery-challans/{dc['id']}/deliver",
              data={"received_by": "Mr Test", "delivered_date": "2026-10-22", "receipt_remarks": "OK"},
              files={"file": ("signed.png", PNG, "image/png")})
    assert got.status_code == 200, got.text
    assert got.json()["status"] == "Delivered" and got.json()["has_proof"] and "proof_url" not in got.json()
    assert _sale(db)["delivery_status"] == "Partly delivered"
    proof = _do(client, "viewer", "GET", f"/api/delivery-challans/{dc['id']}/proof")
    assert proof.status_code == 200 and proof.content == PNG

    rest = _do(client, "store", "POST", "/api/delivery-challans",
               {"sale_id": "s1", "lines": [{"key": "l1", "qty": 1}, {"key": "l2", "qty": 1}],
                "dispatch": True, "driver_name": "Ravi"}).json()
    assert rest["status"] == "Dispatched" and rest["dc_no"].endswith("/0002")
    assert _sale(db)["delivery_status"] == "Partly delivered"
    _do(client, "store", "POST", f"/api/delivery-challans/{rest['id']}/deliver", data={"received_by": "Mr Test"})
    assert _sale(db)["delivery_status"] == "Delivered"
    assert all(l["pending"] == 0 for l in _do(client, "store", "GET", "/api/delivery-challans/order/s1").json()["lines"])

    assert _do(client, "store", "POST", f"/api/delivery-challans/{rest['id']}/cancel", {}).status_code == 400
    assert _do(client, "viewer", "GET", f"/api/delivery-challans/{dc['id']}/pdf").content.startswith(b"%PDF")


def test_cancel_releases_quantity_and_kills_the_link(world):
    client, db = world
    dc = _do(client, "store", "POST", "/api/delivery-challans",
             {"sale_id": "s1", "lines": [{"key": "l2", "qty": 1}], "dispatch": True, "vehicle_no": "X1"}).json()
    assert _do(client, "store", "POST", f"/api/delivery-challans/{dc['id']}/cancel", {"reason": "wrong item"}).json()["status"] == "Cancelled"
    assert client.get(f"/api/public/delivery-challans/{dc['share_token']}").status_code == 404
    assert _sale(db)["delivery_status"] == ""
    again = _do(client, "store", "POST", "/api/delivery-challans", {"sale_id": "s1", "lines": [{"key": "l2", "qty": 1}]})
    assert again.status_code == 200


def test_draft_edit_and_order_without_lines_takes_typed_items(world):
    client, _ = world
    dc = _do(client, "store", "POST", "/api/delivery-challans", {"sale_id": "s1", "lines": [{"key": "l1", "qty": 1}]}).json()
    ed = _do(client, "store", "PUT", f"/api/delivery-challans/{dc['id']}", {"lines": [{"key": "l1", "qty": 2}], "remarks": "fragile"})
    assert ed.status_code == 200 and ed.json()["lines"][0]["qty"] == 2 and ed.json()["remarks"] == "fragile"
    typed = _do(client, "store", "POST", "/api/delivery-challans", {"sale_id": "s1", "lines": [{"description": "Extra", "qty": 1}]})
    assert typed.status_code == 400                                       # an order with lines: pick from it
    old = _do(client, "store", "POST", "/api/delivery-challans",
              {"sale_id": "s2", "lines": [{"description": "Wardrobe 2 door", "qty": 1, "unit": "Set"}]})
    assert old.status_code == 200 and old.json()["lines"][0]["unit"] == "Set"


def test_permissions_and_company_walls(world):
    client, db = world
    dc = _do(client, "store", "POST", "/api/delivery-challans", {"sale_id": "s1", "lines": [{"key": "l2", "qty": 1}]}).json()
    assert _do(client, "viewer", "POST", "/api/delivery-challans", {"sale_id": "s1", "lines": [{"key": "l1", "qty": 1}]}).status_code == 403
    assert _do(client, "viewer", "POST", f"/api/delivery-challans/{dc['id']}/dispatch", {"vehicle_no": "X"}).status_code == 403
    assert _do(client, "nobody", "GET", "/api/delivery-challans").status_code == 403
    assert _do(client, "outsider", "GET", "/api/delivery-challans").json() == []
    assert _do(client, "outsider", "GET", f"/api/delivery-challans/{dc['id']}/pdf").status_code == 404
    assert _do(client, "outsider", "POST", "/api/delivery-challans", {"sale_id": "s1", "lines": [{"key": "l1", "qty": 1}]}).status_code == 404
    # The order's delivery status is the server's: an order edit cannot set it.
    sale = _sale(db)
    assert _do(client, "boss", "PUT", "/api/sales/s1", {**sale, "delivery_status": "Delivered"}).status_code == 200
    assert _sale(db).get("delivery_status", "") == ""
