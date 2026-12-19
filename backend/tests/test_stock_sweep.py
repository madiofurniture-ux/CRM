"""Stock sweep (Dec 2026): managing categories per division, colour and finish on stock items, the receive plan's
division for sets. docs/STOCK_CATEGORIES.md "Managing categories", docs/STOCK_COLOUR_FINISH.md."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import server
import stock_categories as sc
from tests.test_stock_categories import ADMIN, OTHER, T


def test_manage_rows_count_items_and_keep_the_lists_spelling():
    items = [{"category": "Sofas"}, {"category": "sofas"}, {"category": "Sofaa"}, {"category": ""}, {}]
    out = sc.manage_rows({"furniture": ["Sofas", "Beds"]}, "Furniture", items)
    rows = {r["name"]: r for r in out["rows"]}
    assert rows["Sofas"]["items"] == 2 and rows["Sofas"]["on_list"] is True
    assert rows["Beds"]["items"] == 0 and rows["Sofaa"]["on_list"] is False
    assert out["no_category"] == 2 and out["division"] == "furniture"
    # A division with no saved list shows what it offers today: the standard set.
    fresh = sc.manage_rows({}, "Furniture", [])
    assert any(r["name"] == "Sofas" and r["on_list"] for r in fresh["rows"])


def test_rename_merges_and_remove_takes_off_the_list():
    saved, name = sc.rename({"furniture": ["Sofas", "Sofaa"]}, "Furniture", "Sofaa", "sofas", [])
    assert name == "Sofas" and saved["furniture"] == ["Sofas"]
    saved, name = sc.rename(saved, "Furniture", "Sofas", "Sofa Sets", [])
    assert name == "Sofa Sets" and saved["furniture"] == ["Sofa Sets"]
    assert sc.remove({"map": ["Plasters", "Primers"]}, "MAP", "primers", []) == {"map": ["Plasters"]}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_sweep"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "MF-1", "name": "Aria sofa", "category": "Sofaa", "division": "Furniture", "qty": 1},
            {"id": "i2", "tenant_id": T, "sku": "MF-2", "name": "Milo sofa", "category": "Sofas", "division": "Furniture", "qty": 1},
            {"id": "i3", "tenant_id": T, "sku": "MAP-1", "name": "Lime wash", "category": "Sofaa", "division": "MAP", "qty": 1},
            {"id": "x1", "tenant_id": "othercorp", "sku": "OC-1", "name": "Theirs", "category": "Sofaa", "division": "Furniture", "qty": 1}])
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_renaming_a_typo_moves_only_that_divisions_items(api):
    client, db = api
    before = client.get("/api/stock-categories/manage?division=Furniture", headers=ADMIN).json()
    assert {r["name"]: r["items"] for r in before["rows"]}["Sofaa"] == 1
    r = client.post("/api/stock-categories/rename", headers=ADMIN,
                    json={"division": "Furniture", "name": "Sofaa", "to": "sofas"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Sofas" and r.json()["moved"] == 1
    assert {x["name"]: x["items"] for x in r.json()["rows"]}["Sofas"] == 2
    cats = {d["id"]: d["category"] for d in asyncio.run(db.inventory.find({}, {"_id": 0}).to_list(10))}
    assert cats["i1"] == "Sofas" and cats["i3"] == "Sofaa" and cats["x1"] == "Sofaa"   # MAP and the other company untouched
    log = asyncio.run(db.audit_log.find_one({"action": "stock_category_renamed"}))
    assert log and log["tenant_id"] == T
    # The new name is offered on the stock form for that division.
    assert "Sofas" in client.get("/api/stock-categories?division=Furniture", headers=ADMIN).json()["values"]


def test_a_category_in_use_cant_be_removed(api):
    client, _ = api
    busy = client.post("/api/stock-categories/remove", headers=ADMIN, json={"division": "Furniture", "name": "Sofas"})
    assert busy.status_code == 409 and "Rename it" in busy.json()["detail"]
    ok = client.post("/api/stock-categories/remove", headers=ADMIN, json={"division": "Furniture", "name": "Beds"})
    assert ok.status_code == 200
    assert not any(r["name"] == "Beds" for r in ok.json()["rows"])
    assert "Beds" not in client.get("/api/stock-categories?division=Furniture", headers=ADMIN).json()["values"]
    # The other company's lists are its own.
    assert "Beds" in client.get("/api/stock-categories?division=Furniture", headers=OTHER).json()["values"]


def test_managing_needs_stock_edit(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr(server.perm, "can", lambda user, roles, module, action: action == "view")
    assert client.get("/api/stock-categories/manage?division=Furniture", headers=ADMIN).status_code == 403
    assert client.post("/api/stock-categories/rename", headers=ADMIN,
                       json={"division": "Furniture", "name": "Sofaa", "to": "Sofas"}).status_code == 403
    assert client.post("/api/stock-categories/rename", headers=ADMIN,
                       json={"division": "Furniture", "name": "Sofaa", "to": "Sofas"}).status_code == 403


def test_rename_needs_a_real_name(api):
    client, _ = api
    r = client.post("/api/stock-categories/rename", headers=ADMIN, json={"division": "Furniture", "name": "Sofaa", "to": "123"})
    assert r.status_code == 400


def test_colour_and_finish_are_kept_and_found_by_the_product_picker(api):
    client, db = api
    made = client.post("/api/inventory", headers=ADMIN, json={
        "name": "Luna recliner", "division": "Furniture", "category": "Sofas", "qty": 1, "mrp": 30000,
        "colour": "Teal", "finish": "Velvet"})
    assert made.status_code in (200, 201), made.text
    doc = asyncio.run(db.inventory.find_one({"name": "Luna recliner"}))
    assert doc["colour"] == "Teal" and doc["finish"] == "Velvet"
    too_long = client.post("/api/inventory", headers=ADMIN, json={"name": "X", "colour": "x" * 61, "qty": 1})
    assert too_long.status_code == 422
    found = client.get("/api/inventory/lookup?q=teal", headers=ADMIN)
    assert found.status_code == 200, found.text
    body = found.json()
    rows = body if isinstance(body, list) else body.get("rows") or body.get("items") or []
    assert any(r.get("sku") == doc["sku"] for r in rows)
