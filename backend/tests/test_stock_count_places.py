"""Stock counts by place for an item kept in several places (docs/STOCK_PLACES.md): counting the Ground Floor counts
the pieces on the Ground Floor, and approving moves that place and the total together."""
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

T = server.DEFAULT_TENANT
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def _h(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


SANA, MEERA = _h("s1", "sana"), _h("m1", "meera")


def grant(module, *actions):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": "all"}


def test_the_helpers_find_a_place_and_move_its_piece():
    item = {"qty": 6, "location": "Warehouse", "places": [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}]}
    assert lc.place_of(item, "ground  floor") == "Ground Floor" and lc.place_of(item, "warehouse") == "Warehouse"
    assert lc.place_of(item, "Dispatch") == ""
    assert (lc.qty_at(item, "Ground Floor"), lc.qty_at(item, "Warehouse"), lc.qty_at(item, "Dispatch")) == (2, 2, 0)
    assert lc.move_piece(item, "Ground Floor", -1) == [{"location": "Ground Floor", "qty": 1}, {"location": "1st Floor", "qty": 2}]
    assert lc.move_piece(item, "Ground Floor", -2) == [{"location": "1st Floor", "qty": 2}]            # none left: the piece goes
    assert lc.move_piece(item, "Ground Floor", 3)[0]["qty"] == 5
    assert lc.move_piece(item, "Warehouse", -1) == item["places"]                                      # the rest follows the total
    assert lc.move_piece(item, "Dispatch", 2)[-1] == {"location": "Dispatch", "qty": 2}                # found somewhere new


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_count_places"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "s1", "tenant_id": T, "username": "sana", "name": "Sana", "role": "user", "role_id": "r-store"},
            {"id": "m1", "tenant_id": T, "username": "meera", "name": "Meera", "role": "user", "role_id": "r-mgr"}])
        await db.roles.insert_many([
            {"id": "r-store", "tenant_id": T, "name": "Store", "permissions": [grant("inventory", "view", "create", "edit"), grant("tasks", "view", "create", "edit")]},
            {"id": "r-mgr", "tenant_id": T, "name": "Mgr", "permissions": [grant("inventory", "view", "create", "edit", "approve")]}])
        base = {"tenant_id": T, "category": "Chairs", "division": "Furniture", "unit": "pcs", "mrp": 100, "cost": 50}
        await db.inventory.insert_many([
            {**base, "id": "i1", "sku": "ZZ-CHAIR", "name": "ZZ Chair", "qty": 6, "location": "Warehouse",
             "places": [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}]},
            {**base, "id": "i2", "sku": "ZZ-TABLE", "name": "ZZ Table", "qty": 3, "location": "Ground Floor"},
            {**base, "id": "i3", "sku": "ZZ-LAMP", "name": "ZZ Lamp", "qty": 4, "location": "Warehouse"}])
    asyncio.run(seed())
    return TestClient(server.app), db


def item(db, iid):
    return asyncio.run(db.inventory.find_one({"id": iid}))


def run_count(c, location, counts, approve=True):
    sc = c.post("/api/stock-counts", json={"location": location}, headers=SANA).json()
    r = c.put(f"/api/stock-counts/{sc['id']}/lines", json={"lines": counts(sc)}, headers=SANA)
    assert r.status_code == 200, r.text
    assert c.post(f"/api/stock-counts/{sc['id']}/stage", json={"stage": "Counted"}, headers=SANA).status_code == 200
    if approve:
        r = c.post(f"/api/stock-counts/{sc['id']}/stage", json={"stage": "Approved"}, headers=MEERA)
        assert r.status_code == 200, r.text
    return sc, r.json() if approve else None


def line(sc, sku):
    return next(l for l in sc["lines"] if l["sku"] == sku)


def test_a_floor_count_lists_every_item_with_pieces_there_and_counts_only_those(api):
    c, db = api
    sc = c.post("/api/stock-counts", json={"location": "ground floor"}, headers=SANA).json()
    assert [l["sku"] for l in sc["lines"]] == ["ZZ-CHAIR", "ZZ-TABLE"]                       # the lamp is only in the Warehouse
    assert line(sc, "ZZ-CHAIR")["place"] == "Ground Floor" and line(sc, "ZZ-TABLE")["place"] == ""   # a plain item counts as a whole
    r = c.put(f"/api/stock-counts/{sc['id']}/lines", json={"lines": [{"inventory_id": "i1", "counted_qty": 1}, {"inventory_id": "i2", "counted_qty": 3}]}, headers=SANA)
    chair = line(r.json(), "ZZ-CHAIR")
    assert (chair["system_qty"], chair["counted_qty"], chair["difference"]) == (2, 1, -1)    # 2 were on the floor, not the 6 in all
    assert line(r.json(), "ZZ-TABLE")["system_qty"] == 3


def test_approving_a_floor_count_moves_that_floor_and_the_total_together(api):
    c, db = api
    sc, done = run_count(c, "Ground Floor", lambda s: [{"inventory_id": "i1", "counted_qty": 1}])
    assert [(a["sku"], a["qty"]) for a in done["adjustments"]] == [("ZZ-CHAIR", -1)]
    chair = item(db, "i1")
    assert chair["qty"] == 5 and chair["places"] == [{"location": "Ground Floor", "qty": 1}, {"location": "1st Floor", "qty": 2}]
    assert lc.qty_at(chair, "Warehouse") == 2                                               # the other places are untouched
    (adj,) = asyncio.run(db.stock_movements.find({"type": "Adjustment"}).to_list(5))
    assert adj["qty"] == -1 and "at Ground Floor" in adj["reason"]


def test_no_piece_is_trimmed_off_another_floor_when_the_godown_holds_none(api):
    c, db = api
    asyncio.run(db.inventory.update_one({"id": "i1"}, {"$set": {"qty": 4}}))                 # 2 + 2 on floors, nothing in the godown
    run_count(c, "Ground Floor", lambda s: [{"inventory_id": "i1", "counted_qty": 1}])
    chair = item(db, "i1")
    assert chair["qty"] == 3 and chair["places"] == [{"location": "Ground Floor", "qty": 1}, {"location": "1st Floor", "qty": 2}]


def test_finding_more_none_or_more_at_the_main_place(api):
    c, db = api
    run_count(c, "Ground Floor", lambda s: [{"inventory_id": "i1", "counted_qty": 5}])        # three more than the 2 listed
    assert item(db, "i1")["qty"] == 9 and lc.qty_at(item(db, "i1"), "Ground Floor") == 5
    run_count(c, "Ground Floor", lambda s: [{"inventory_id": "i1", "counted_qty": 0}])        # none left on the floor
    chair = item(db, "i1")
    assert chair["places"] == [{"location": "1st Floor", "qty": 2}] and chair["qty"] == 4
    run_count(c, "Warehouse", lambda s: [{"inventory_id": "i1", "counted_qty": 6}])           # the godown's rest: 2 -> 6
    assert item(db, "i1")["qty"] == 8 and item(db, "i1")["places"] == [{"location": "1st Floor", "qty": 2}]


def test_a_count_of_everything_and_a_plain_item_work_as_before(api):
    c, db = api
    sc, _ = run_count(c, "", lambda s: [{"inventory_id": "i1", "counted_qty": 3}, {"inventory_id": "i3", "counted_qty": 3}])
    assert line(sc, "ZZ-CHAIR")["place"] == ""                                              # no place: the whole item
    assert item(db, "i1")["qty"] == 3 and item(db, "i3")["qty"] == 3
    assert item(db, "i1")["places"] == [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 1}]   # trimmed from the end
    run_count(c, "Ground Floor", lambda s: [{"inventory_id": "i2", "counted_qty": 2}])
    assert item(db, "i2")["qty"] == 2 and not item(db, "i2").get("places")
