"""Adding a stock category where stock is added, per division (docs/STOCK_CATEGORIES.md "Adding a category")."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import server
import stock_categories as sc
from tests.test_stock_categories import ADMIN, OTHER, T


def test_division_keys_and_starting_lists():
    assert sc.division_key(" Doors & Windows ") == "d&w" == sc.division_key("MDW")
    assert sc.division_key("Madio Architectural Plasters") == "map"
    assert sc.division_key("Furniture") == "furniture" and sc.division_key("") == ""
    assert sc.starter("map") == [sc.MAP_CATEGORY] and sc.starter("d&w") == [sc.DW_CATEGORY]
    assert "Sofas" in sc.starter("Furniture") and "Beds" in sc.starter("furniture")


def test_add_keeps_one_spelling_and_starts_from_what_is_offered():
    saved, name = sc.add({}, "Furniture", "  recliners ", ["Loungers"])
    assert name == "Recliners"                                   # the standard spelling
    assert "Loungers" in saved["furniture"] and "Sofas" in saved["furniture"]
    saved, name = sc.add(saved, "furniture", "Swing Chairs", [])
    assert name == "Swing Chairs" and "Swing Chairs" in saved["furniture"]
    saved2, again = sc.add(saved, "Furniture", "swing chairs", [])
    assert again == "Swing Chairs" and saved2["furniture"].count("Swing Chairs") == 1
    assert sc.for_division(saved2, "map", [], []) == [sc.MAP_CATEGORY]


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_category_add"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "staff", "name": "Staff", "role": "sales"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "MF-1", "name": "Sofa", "category": "Sofa Sets", "division": "Furniture", "qty": 2},
            {"id": "i2", "tenant_id": T, "sku": "MAP-1", "name": "Lime wash", "category": "Plasters", "division": "MAP", "qty": 5}])
        # A saved company list (Master Data): before this change only these were accepted.
        await db.settings.insert_one({"tenant_id": T, "key": "picklists",
                                      "lists": {"inventory_categories": ["Sofa Sets", "Plasters"]}})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_each_division_gets_its_own_list(api):
    client, _ = api
    furn = client.get("/api/stock-categories?division=Furniture", headers=ADMIN).json()
    assert "Sofa Sets" in furn["values"] and "Dining Tables" in furn["values"] and "Plasters" not in furn["values"]
    assert furn["can_add"] is True
    mp = client.get("/api/stock-categories?division=MAP", headers=ADMIN).json()
    assert mp["values"] == sorted(["Plasters", sc.MAP_CATEGORY], key=str.lower)
    every = client.get("/api/stock-categories", headers=ADMIN).json()["values"]
    assert {"Sofa Sets", "Plasters"} <= set(every)


def test_a_new_category_is_added_and_an_item_can_be_saved_with_it(api):
    client, db = api
    r = client.post("/api/stock-categories", headers=ADMIN, json={"name": "Swing Chairs", "division": "Furniture"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Swing Chairs" and r.json()["added"] is True
    assert "Swing Chairs" in client.get("/api/stock-categories?division=furniture", headers=ADMIN).json()["values"]
    assert "Swing Chairs" not in client.get("/api/stock-categories?division=MAP", headers=ADMIN).json()["values"]
    made = client.post("/api/inventory", headers=ADMIN, json={"name": "Jhula", "division": "Furniture",
                                                              "category": "swing chairs", "qty": 1, "mrp": 9000})
    assert made.status_code in (200, 201), made.text
    assert asyncio.run(db.inventory.find_one({"name": "Jhula"}))["category"] == "Swing Chairs"
    # A standard furniture category offered on the list saves too.
    std = client.post("/api/inventory", headers=ADMIN, json={"name": "Teak bed", "division": "Furniture",
                                                             "category": "Beds", "qty": 1, "mrp": 9000})
    assert std.status_code in (200, 201), std.text
    # Something nobody chose is still refused.
    bad = client.post("/api/inventory", headers=ADMIN, json={"name": "X", "division": "Furniture",
                                                             "category": "Random Thing", "qty": 1})
    assert bad.status_code == 400
    # Adding the same name again keeps one.
    again = client.post("/api/stock-categories", headers=ADMIN, json={"name": "SWING CHAIRS", "division": "Furniture"})
    assert again.json()["added"] is False and again.json()["name"] == "Swing Chairs"


def test_a_name_must_be_words_and_other_companies_never_see_it(api):
    client, db = api
    assert client.post("/api/stock-categories", headers=ADMIN, json={"name": "  ", "division": "Furniture"}).status_code in (400, 422)
    assert client.post("/api/stock-categories", headers=ADMIN, json={"name": "12345", "division": "Furniture"}).status_code == 400
    client.post("/api/stock-categories", headers=ADMIN, json={"name": "Swing Chairs", "division": "Furniture"})
    theirs = client.get("/api/stock-categories?division=Furniture", headers=OTHER).json()["values"]
    assert "Swing Chairs" not in theirs and "Sofa Sets" not in theirs
    doc = asyncio.run(db.settings.find_one({"key": "stock_categories"}))
    assert doc["tenant_id"] == T


def test_a_role_without_stock_access_cannot_add(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr(server.perm, "can", lambda user, roles, module, action: action == "view")
    assert client.post("/api/stock-categories", headers=ADMIN, json={"name": "Swings", "division": "Furniture"}).status_code == 403
    assert client.get("/api/stock-categories?division=Furniture", headers=ADMIN).json()["can_add"] is False
