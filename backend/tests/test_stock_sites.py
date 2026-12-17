"""Stock sites and transfers (docs/STOCK_SITES.md): sites are a company setting with one main site; an item's `qty`
stays the stock of record, `site_stock` holds the pieces at the other sites, `in_transit` those on a dispatched
transfer, the main site the rest. A transfer goes Draft -> Dispatched -> Received (or Draft -> Cancelled), never
changes the total, and writes a net-zero Transfer + Receipt pair to the ledger at each step. Synthetic data."""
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
import stock_sites as ss  # noqa: E402

T = server.DEFAULT_TENANT
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
ADMIN, SANA, VIJAY, OUT = (
    {"Authorization": "Bearer " + auth.create_token(u, n, r)}
    for u, n, r in (("a1", "boss", "admin"), ("s1", "sana", "user"), ("v1", "vijay", "user"), ("o1", "oc", "admin")))
SITES = [{"id": "kondapur", "name": "Kondapur Showroom", "kind": "showroom", "default": True},
         {"id": "bollaram", "name": "Bollaram Godown", "kind": "godown"}]


def grant(module, *actions):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": "all"}


# ---------- pure helpers ----------

def test_sites_default_to_one_main_store_and_clean_keeps_ids_and_one_default():
    assert ss.sites_of(None) == ss.default_sites()
    rows = ss.clean_sites([{"name": " Kondapur  Showroom "}, {"name": "Bollaram Godown", "default": True}])
    assert [s["name"] for s in rows] == ["Kondapur Showroom", "Bollaram Godown"]
    assert [s["default"] for s in rows] == [False, True]
    again = ss.clean_sites([{"id": rows[0]["id"], "name": "Kondapur Store"}, {"name": "Bollaram Godown"}], rows)
    assert again[0]["id"] == rows[0]["id"] and again[1]["id"] == rows[1]["id"] and again[0]["default"]
    for bad in ([], [{"name": ""}], [{"name": "A"}, {"name": "a"}]):
        with pytest.raises(ValueError):
            ss.clean_sites(bad)


def test_main_site_holds_the_rest_and_split_never_exceeds_stock():
    item = {"qty": 10, "site_stock": [{"site_id": "bollaram", "qty": 6}], "in_transit": 1}
    assert [(r["site_id"], r["qty"]) for r in ss.by_site(item, SITES)] == [("kondapur", 3), ("bollaram", 6)]
    assert ss.clean_site_stock([{"site_id": "bollaram", "qty": 2}, {"site_id": "bollaram", "qty": 3},
                                {"site_id": "kondapur", "qty": 9}], SITES, 10) == [{"site_id": "bollaram", "qty": 5}]
    with pytest.raises(ValueError):
        ss.clean_site_stock([{"site_id": "bollaram", "qty": 10}], SITES, 10, in_transit=1)
    with pytest.raises(ValueError):
        ss.clean_site_stock([{"site_id": "nowhere", "qty": 1}], SITES, 10)
    assert ss.trim_site_stock([{"site_id": "bollaram", "qty": 6}], 4, 1) == [{"site_id": "bollaram", "qty": 3}]


def test_transfer_numbers_run_per_financial_year():
    assert ss.next_transfer_no([], "2026-27") == "TR/26-27/0001"
    assert ss.next_transfer_no([{"transfer_no": "TR/26-27/0009"}, {"transfer_no": "TR/25-26/0050"}],
                               "2026-27") == "TR/26-27/0010"


# ---------- API ----------

@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_sites"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "sana", "name": "Sana", "role": "user", "role_id": "r-store"},
            {"id": "v1", "tenant_id": T, "username": "vijay", "name": "Vijay", "role": "user", "role_id": "r-view"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.roles.insert_many([
            {"id": "r-store", "tenant_id": T, "name": "Store", "permissions": [
                grant("inventory", "view", "create", "edit")]},
            {"id": "r-view", "tenant_id": T, "name": "Viewer", "permissions": [grant("inventory", "view")]}])
        base = {"tenant_id": T, "unit": "pcs", "division": "Furniture", "category": "Chairs", "cost": 1000, "mrp": 2000}
        await db.inventory.insert_many([
            {**base, "id": "i1", "sku": "ZZ-CHAIR", "name": "ZZ chair", "qty": 10},
            {**base, "id": "i2", "sku": "ZZ-TABLE", "name": "ZZ table", "qty": 3},
            {**base, "id": "x1", "tenant_id": "othercorp", "sku": "ZZ-CHAIR", "name": "Their chair", "qty": 40}])
    asyncio.run(seed())
    return TestClient(server.app), db


def _item(db, iid):
    return asyncio.run(db.inventory.find_one({"id": iid}, {"_id": 0}))


def _set_sites(c):
    r = c.put("/api/stock-sites", json={"sites": SITES}, headers=ADMIN)
    assert r.status_code == 200, r.text
    return r.json()["sites"]


def test_only_an_admin_saves_sites_and_each_company_sees_its_own(api):
    c, _ = api
    assert c.get("/api/stock-sites", headers=SANA).json()["sites"] == ss.default_sites()
    assert c.put("/api/stock-sites", json={"sites": SITES}, headers=SANA).status_code == 403
    _set_sites(c)
    assert [s["id"] for s in c.get("/api/stock-sites", headers=VIJAY).json()["sites"]] == ["kondapur", "bollaram"]
    assert c.get("/api/stock-sites", headers=OUT).json()["sites"] == ss.default_sites()


def test_dispatch_and_receive_move_pieces_between_sites_without_changing_the_total(api):
    c, db = api
    _set_sites(c)
    r = c.post("/api/stock-transfers", headers=SANA, json={
        "from_site": "kondapur", "to_site": "bollaram", "lines": [{"inventory_id": "i1", "qty": 4}],
        "request_id": "rq-1"})
    assert r.status_code == 200, r.text
    tr = r.json()
    assert tr["transfer_no"].startswith("TR/") and tr["status"] == "Draft" and tr["lines"][0]["sku"] == "ZZ-CHAIR"
    # The same request saves once.
    assert c.post("/api/stock-transfers", headers=SANA, json={
        "from_site": "kondapur", "to_site": "bollaram", "lines": [{"inventory_id": "i1", "qty": 4}],
        "request_id": "rq-1"}).json()["id"] == tr["id"]
    assert _item(db, "i1")["qty"] == 10 and not _item(db, "i1").get("in_transit")      # a draft moves nothing

    r = c.post(f"/api/stock-transfers/{tr['id']}/stage", json={"stage": "Dispatched"}, headers=SANA)
    assert r.status_code == 200, r.text
    it = _item(db, "i1")
    assert it["qty"] == 10 and it["in_transit"] == 4
    assert [x["qty"] for x in ss.by_site(it, SITES)] == [6, 0]

    r = c.post(f"/api/stock-transfers/{tr['id']}/stage", json={"stage": "Received"}, headers=SANA)
    assert r.status_code == 200, r.text
    it = _item(db, "i1")
    assert it["qty"] == 10 and it["in_transit"] == 0 and it["site_stock"] == [{"site_id": "bollaram", "qty": 4}]
    moves = asyncio.run(db.stock_movements.find({"stock_transfer_id": tr["id"]}, {"_id": 0}).to_list(10))
    assert len(moves) == 4 and sum(lc.signed_qty(m) for m in moves) == 0
    assert {m["warehouse"] for m in moves} == {"Kondapur Showroom", "In transit", "Bollaram Godown"}

    ctx = c.get("/api/inventory/i1/context", headers=SANA).json()
    assert [(s["name"], s["qty"]) for s in ctx["by_site"]] == [("Kondapur Showroom", 6), ("Bollaram Godown", 4)]


def test_dispatch_is_refused_when_the_source_site_has_too_few(api):
    c, db = api
    _set_sites(c)
    tr = c.post("/api/stock-transfers", headers=SANA, json={
        "from_site": "bollaram", "to_site": "kondapur", "lines": [{"inventory_id": "i2", "qty": 1}]}).json()
    r = c.post(f"/api/stock-transfers/{tr['id']}/stage", json={"stage": "Dispatched"}, headers=SANA)
    assert r.status_code == 400 and "Bollaram Godown has 0" in r.json()["detail"]
    assert _item(db, "i2").get("site_stock") in (None, [])


def test_only_a_draft_changes_or_cancels_and_a_viewer_cannot_move_stock(api):
    c, _ = api
    _set_sites(c)
    body = {"from_site": "kondapur", "to_site": "bollaram", "lines": [{"inventory_id": "i1", "qty": 2}]}
    assert c.post("/api/stock-transfers", headers=VIJAY, json=body).status_code == 403
    tr = c.post("/api/stock-transfers", headers=SANA, json=body).json()
    assert c.put(f"/api/stock-transfers/{tr['id']}", headers=SANA,
                 json={**body, "lines": [{"inventory_id": "i1", "qty": 3}]}).json()["pieces"] == 3
    assert c.post(f"/api/stock-transfers/{tr['id']}/stage", json={"stage": "Received"},
                  headers=SANA).status_code == 400
    c.post(f"/api/stock-transfers/{tr['id']}/stage", json={"stage": "Dispatched"}, headers=SANA)
    assert c.put(f"/api/stock-transfers/{tr['id']}", headers=SANA, json=body).status_code == 409
    assert c.post(f"/api/stock-transfers/{tr['id']}/stage", json={"stage": "Cancelled"},
                  headers=SANA).status_code == 400
    for bad in ({**body, "to_site": "kondapur"}, {**body, "lines": []}, {**body, "from_site": "mars"},
                {**body, "lines": [{"inventory_id": "x1", "qty": 1}]}):
        assert c.post("/api/stock-transfers", headers=SANA, json=bad).status_code == 400
    assert c.get(f"/api/stock-transfers/{tr['id']}", headers=OUT).status_code == 404


def test_item_form_sets_site_stock_but_never_in_transit_and_a_sale_trims_the_other_sites(api):
    c, db = api
    _set_sites(c)
    r = c.put("/api/inventory/i1", headers=ADMIN, json={"site_stock": [{"site_id": "bollaram", "qty": 7}],
                                                         "in_transit": 99})
    assert r.status_code == 200, r.text
    it = _item(db, "i1")
    assert it["site_stock"] == [{"site_id": "bollaram", "qty": 7}] and not it.get("in_transit")
    assert c.put("/api/inventory/i1", headers=ADMIN,
                 json={"site_stock": [{"site_id": "bollaram", "qty": 11}]}).status_code == 400
    # 8 go out at the main site: its 3 go first, then 5 come off Bollaram's 7.
    asyncio.run(server._bump_item_qty("ZZ-CHAIR", -8, {"tenant_id": T, "name": "Boss", "role": "admin"}))
    assert _item(db, "i1")["site_stock"] == [{"site_id": "bollaram", "qty": 2}]


def test_a_site_with_stock_cannot_be_removed_and_the_main_site_stays_while_stock_is_split(api):
    c, _ = api
    _set_sites(c)
    c.put("/api/inventory/i1", headers=ADMIN, json={"site_stock": [{"site_id": "bollaram", "qty": 1}]})
    assert c.put("/api/stock-sites", json={"sites": SITES[:1]}, headers=ADMIN).status_code == 400
    swapped = [{**SITES[0], "default": False}, {**SITES[1], "default": True}]
    assert c.put("/api/stock-sites", json={"sites": swapped}, headers=ADMIN).status_code == 400
    renamed = [{**SITES[0], "name": "Kondapur Store"}, SITES[1]]
    assert c.put("/api/stock-sites", json={"sites": renamed}, headers=ADMIN).json()["sites"][0]["id"] == "kondapur"


def test_a_line_may_name_the_stock_code_and_only_this_companys_item_is_found(api):
    c, _ = api
    _set_sites(c)
    r = c.post("/api/stock-transfers", headers=SANA, json={
        "from_site": "kondapur", "to_site": "bollaram", "lines": [{"sku": "ZZ-CHAIR", "qty": 2}]})
    assert r.status_code == 200, r.text
    assert [(l["inventory_id"], l["sku"], l["qty"]) for l in r.json()["lines"]] == [("i1", "ZZ-CHAIR", 2)]
    r = c.post("/api/stock-transfers", headers=SANA, json={
        "from_site": "kondapur", "to_site": "bollaram", "lines": [{"sku": "NOPE-1", "qty": 2}]})
    assert r.status_code == 400 and "wasn't found" in r.json()["detail"]
