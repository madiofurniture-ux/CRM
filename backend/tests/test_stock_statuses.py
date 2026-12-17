"""One list of stock statuses (docs/INVENTORY_REVAMP_PLAN.md step 3): the save check uses lifecycle's list, and the
admin's Fix statuses review / apply / undo tidies older words on stored items. Synthetic data."""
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
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
STAFF = {"Authorization": "Bearer " + auth.create_token("s1", "staff", "sales")}


def test_the_server_checks_saves_against_the_one_list():
    assert list(server.INVENTORY_STATUSES) == lc.INVENTORY_STATUSES


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_statuses"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "staff", "name": "Staff", "role": "sales"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "ZZ-1", "name": "ZZ Sofa", "status": "Available", "qty": 1},
            {"id": "i2", "tenant_id": T, "sku": "ZZ-2", "name": "ZZ Chair", "status": "Available", "qty": 2},
            {"id": "i3", "tenant_id": T, "sku": "ZZ-3", "name": "ZZ Bed", "status": "Damaged", "qty": 1},
            {"id": "i4", "tenant_id": T, "sku": "ZZ-4", "name": "ZZ Lamp", "qty": 1},                      # no status
            {"id": "i5", "tenant_id": T, "sku": "ZZ-5", "name": "ZZ Table", "status": "In Stock", "qty": 1},
            {"id": "x1", "tenant_id": "othercorp", "sku": "OC-1", "name": "OC Sofa", "status": "Available", "qty": 1}])
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_review_groups_the_words_that_are_not_on_the_list(api):
    client, _ = api
    r = client.get("/api/inventory/statuses/review", headers=ADMIN)
    assert r.status_code == 200, r.text
    body = r.json()
    rows = {g["status"]: g for g in body["rows"]}
    assert set(rows) == {"Available", "Damaged", ""}
    assert rows["Available"]["items"] == 2 and rows["Available"]["suggested"] == "In Stock"
    assert rows["Damaged"]["suggested"] == ""             # no safe guess
    assert rows[""]["suggested"] == "In Stock"
    assert body["off_list"] == 4 and body["counts"]["In Stock"] == 1
    assert body["statuses"] == lc.INVENTORY_STATUSES


def test_apply_changes_only_the_status_and_undo_puts_it_back(api):
    client, db = api
    r = client.post("/api/inventory/statuses/apply", headers=ADMIN, json={"changes": [
        {"from_status": "Available", "to_status": "In Stock"}, {"from_status": "", "to_status": "Display"},
        {"from_status": "Damaged", "to_status": "Missing"}]})
    assert r.status_code == 200, r.text
    assert r.json()["changed"] == 4
    got = {i["id"]: i for i in asyncio.run(db.inventory.find({}, {"_id": 0}).to_list(20))}
    assert got["i1"]["status"] == "In Stock" and got["i2"]["qty"] == 2
    assert got["i4"]["status"] == "Display" and got["i3"]["status"] == "Missing"
    assert got["x1"]["status"] == "Available"              # another company untouched
    assert client.get("/api/inventory/statuses/review", headers=ADMIN).json()["rows"] == []

    # Someone sells the sofa before the undo: it keeps its new status.
    asyncio.run(db.inventory.update_one({"id": "i1"}, {"$set": {"status": "Sold"}}))
    u = client.post(f"/api/inventory/statuses/undo/{r.json()['run_id']}", headers=ADMIN)
    assert u.status_code == 200, u.text
    assert u.json() == {"restored": 3, "kept": 1}
    got = {i["id"]: i for i in asyncio.run(db.inventory.find({}, {"_id": 0}).to_list(20))}
    assert got["i1"]["status"] == "Sold" and got["i2"]["status"] == "Available"
    assert got["i3"]["status"] == "Damaged" and got["i4"]["status"] == ""
    assert client.post(f"/api/inventory/statuses/undo/{r.json()['run_id']}", headers=ADMIN).status_code == 409


def test_a_status_off_the_list_or_nothing_ticked_saves_nothing(api):
    client, db = api
    assert client.post("/api/inventory/statuses/apply", headers=ADMIN,
                       json={"changes": [{"from_status": "Available", "to_status": "Available"}]}).status_code == 400
    assert client.post("/api/inventory/statuses/apply", headers=ADMIN, json={"changes": []}).status_code == 400
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["status"] == "Available"


def test_another_company_and_non_admins_are_kept_out(api):
    client, db = api
    assert [g["status"] for g in client.get("/api/inventory/statuses/review", headers=OTHER).json()["rows"]] == ["Available"]
    run = client.post("/api/inventory/statuses/apply", headers=OTHER,
                      json={"changes": [{"from_status": "Available", "to_status": "In Stock"}]}).json()
    assert run["changed"] == 1
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["status"] == "Available"
    assert client.post(f"/api/inventory/statuses/undo/{run['run_id']}", headers=ADMIN).status_code == 404
    assert client.get("/api/inventory/statuses/review", headers=STAFF).status_code == 403
    assert client.post("/api/inventory/statuses/apply", headers=STAFF,
                       json={"changes": [{"from_status": "Available", "to_status": "In Stock"}]}).status_code == 403
