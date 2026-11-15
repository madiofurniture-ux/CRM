"""One item in several places: 2 on display, 2 on the floor, the rest in the godown (docs/STOCK_PLACES.md)."""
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

T = "zzco"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}


def test_places_are_tidied_and_never_more_than_stock():
    assert lc.clean_places([{"location": "ground floor", "qty": 2}, {"location": "GROUND FLOOR", "qty": 1},
                            {"location": "1st floor", "qty": 2}, {"location": "Warehouse", "qty": 5},
                            {"location": "", "qty": 3}, {"location": "Dispatch", "qty": 0}], "Warehouse", 8) == [
        {"location": "Ground Floor", "qty": 3}, {"location": "1st Floor", "qty": 2}]       # added up, spelt as floors are,
    assert lc.clean_places(None, "Warehouse", 5) == [] and lc.clean_places([], "Warehouse", 0) == []   # the main place is "the rest"
    for bad, why in (([{"location": "Ground Floor", "qty": 7}], "add up to 7"), ([{"location": "A", "qty": -1}], "negative"),
                     ([{"location": "A", "qty": "x"}], "number"), ("nope", "list")):
        with pytest.raises(ValueError, match=why):
            lc.clean_places(bad, "Warehouse", 6)
    with pytest.raises(ValueError, match="at most"):
        lc.clean_places([{"location": f"Room {i}", "qty": 1} for i in range(13)], "Warehouse", 99)


def test_where_an_item_is_and_what_the_stock_falling_does_to_it():
    item = {"qty": 6, "location": "Warehouse", "places": [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}]}
    assert lc.stock_places(item) == [{"location": "Warehouse", "qty": 2}, {"location": "Ground Floor", "qty": 2},
                                     {"location": "1st Floor", "qty": 2}]
    assert lc.stock_places({"qty": 4, "location": "Warehouse"}) == [{"location": "Warehouse", "qty": 4}]
    assert [p["location"] for p in lc.stock_places({**item, "qty": 4})] == ["Ground Floor", "1st Floor"]     # no rest left at the godown
    assert lc.in_place(item, "ground  floor") and lc.in_place(item, "warehouse") and not lc.in_place(item, "Dispatch")
    assert lc.trim_places(item["places"], 5) == item["places"]                  # the godown's rest goes first
    assert lc.trim_places(item["places"], 3) == [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 1}]
    assert lc.trim_places(item["places"], 0) == []


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_places"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "ZZ Boss", "role": "admin"},
        {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}]))
    with TestClient(server.app) as client:
        yield client, db


def item(client, **kw):
    body = {"sku": "ZZ-CH1", "name": "ZZ Dining chair", "vendor_code": "V1", "qty": 6, "mrp": 1000, "location": "Warehouse", **kw}
    r = client.post("/api/inventory", headers=ADMIN, json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_a_chair_in_three_places_saves_and_reads_back(api):
    client, db = api
    made = item(client, places=[{"location": "ground floor", "qty": 2}, {"location": "1st Floor", "qty": 2}])
    assert made["places"] == [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}]
    assert [p["qty"] for p in lc.stock_places(made)] == [2, 2, 2]
    bad = client.post("/api/inventory", headers=ADMIN, json={"sku": "ZZ-CH2", "name": "x", "vendor_code": "V1", "qty": 3,
                                                               "location": "Warehouse", "places": [{"location": "Ground Floor", "qty": 5}]})
    assert bad.status_code == 400 and "add up to 5" in bad.json()["detail"]
    assert asyncio.run(db.inventory.count_documents({"sku": "ZZ-CH2"})) == 0
    # an item that was never split keeps working, and no places appear from nowhere
    plain = item(client, sku="ZZ-P1")
    assert plain.get("places") in ([], None)


def test_editing_the_quantity_or_the_main_place_keeps_the_pieces_honest(api):
    client, db = api
    made = item(client, places=[{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}])
    r = client.put(f"/api/inventory/{made['id']}", headers=ADMIN, json={**made, "qty": 3})        # places still say 4: the form must fix them
    assert r.status_code == 400 and "add up to 4" in r.json()["detail"]
    no_places = {k: v for k, v in made.items() if k != "places"}
    r = client.put(f"/api/inventory/{made['id']}", headers=ADMIN, json={**no_places, "qty": 3})   # quantity alone: pieces follow it
    assert r.status_code == 200 and r.json()["places"] == [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 1}]
    made = {**made, "qty": 6}
    r = client.put(f"/api/inventory/{made['id']}", headers=ADMIN, json={**made, "qty": 6, "location": "Ground Floor",
                                                                         "places": [{"location": "Ground Floor", "qty": 1}, {"location": "1st Floor", "qty": 2}]})
    assert r.json()["places"] == [{"location": "1st Floor", "qty": 2}]            # a piece at the main place is just "the rest"
    r = client.put(f"/api/inventory/{made['id']}", headers=ADMIN, json={**made, "qty": 6, "location": "Warehouse", "places": []})
    assert r.json()["places"] == []


def test_a_sale_taking_stock_down_takes_it_off_the_rest_first(api):
    client, db = api
    made = item(client, places=[{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}])
    for qty, want in ((2, [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}]),     # 6 -> 4: the godown's 2 go
                      (1, [{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 1}])):    # 4 -> 3: a piece goes
        r = client.post("/api/stock-movements", headers=ADMIN, json={"type": "Issue", "product_id": "ZZ-CH1", "qty": qty, "date": "2026-11-10",
                                                                       "warehouse": "Main", "reason": "ZZ sale"})
        assert r.status_code in (200, 201), r.text
        assert asyncio.run(db.inventory.find_one({"sku": "ZZ-CH1"}))["places"] == want


def test_the_product_lookup_finds_an_item_on_every_floor_it_stands_on(api):
    client, _ = api
    item(client, places=[{"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}])
    item(client, sku="ZZ-S2", name="ZZ Sofa", qty=1, location="2nd floor")
    for floor, want in (("Ground Floor", {"ZZ-CH1"}), ("1st Floor", {"ZZ-CH1"}), ("2nd Floor", {"ZZ-S2"}), ("Warehouse", {"ZZ-CH1"})):
        rows = client.get(f"/api/inventory/lookup?floor={floor}&limit=50", headers=ADMIN).json()
        assert {r["sku"] for r in rows} == want, floor
    chair = next(r for r in client.get("/api/inventory/lookup?floor=Ground%20Floor", headers=ADMIN).json() if r["sku"] == "ZZ-CH1")
    assert chair["places"] == [{"location": "Warehouse", "qty": 2}, {"location": "Ground Floor", "qty": 2}, {"location": "1st Floor", "qty": 2}]
    facets = client.get("/api/inventory/lookup/facets", headers=ADMIN).json()
    assert set(facets["floors"]) == {"Ground Floor", "1st Floor", "2nd Floor"}
    assert client.get("/api/inventory/lookup?floor=Ground%20Floor", headers=OTHER).json() == []      # another company sees none of it
