"""List views on Leads and Customers (docs/LIST_VIEWS.md): saved views (create, rename, share, delete) and
"Recently viewed" (POST/GET /recent-views).

Over HTTP against the real app, in-memory database, synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["list_views"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "u1", "tenant_id": T, "username": "rep", "name": "Rep", "role": "user"},
            {"id": "u2", "tenant_id": T, "username": "rep2", "name": "Rep Two", "role": "user"},
            {"id": "x1", "tenant_id": "othercorp", "username": "other", "name": "Other", "role": "admin"}])
    asyncio.run(seed())
    client = TestClient(server.app)
    client.db = db
    return client


def h(uid, name, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


REP, REP2, BOSS, OTHER = h("u1", "rep"), h("u2", "rep2"), h("a1", "boss", "admin"), h("x1", "other", "admin")


def test_saved_view_keeps_filters_and_layout_and_is_private(api):
    r = api.post("/api/saved-views", headers=REP, json={
        "entity": "leads", "name": " Hot Furniture ", "layout": "board",
        "filters": {"scope": "mine_open", "division": "Furniture", "columns": {"priority": "Hot"}}})
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["name"] == "Hot Furniture" and v["layout"] == "board" and v["shared"] is False and v["mine"]
    mine = api.get("/api/saved-views?entity=leads", headers=REP).json()
    assert [x["id"] for x in mine] == [v["id"]]
    assert mine[0]["filters"]["columns"] == {"priority": "Hot"} and mine[0]["can_edit"]
    assert api.get("/api/saved-views?entity=leads", headers=REP2).json() == []
    assert api.get("/api/saved-views?entity=customers", headers=REP).json() == []


def test_unknown_layout_falls_back_to_table(api):
    v = api.post("/api/saved-views", headers=REP, json={"entity": "leads", "name": "x", "layout": "gantt"}).json()
    assert v["layout"] == "table"


def test_only_an_admin_shares_a_view(api):
    r = api.post("/api/saved-views", headers=REP, json={"entity": "leads", "name": "All mine", "shared": True})
    assert r.status_code == 403
    v = api.post("/api/saved-views", headers=REP, json={"entity": "leads", "name": "All mine"}).json()
    assert api.put(f"/api/saved-views/{v['id']}", headers=REP, json={"shared": True}).status_code == 403
    shared = api.post("/api/saved-views", headers=BOSS, json={"entity": "leads", "name": "Team", "shared": True}).json()
    seen = api.get("/api/saved-views?entity=leads", headers=REP2).json()
    assert [(x["name"], x["mine"], x["can_edit"]) for x in seen] == [("Team", False, False)]
    # Someone else's shared view can't be renamed or deleted by a non-admin.
    assert api.put(f"/api/saved-views/{shared['id']}", headers=REP2, json={"name": "Mine now"}).status_code == 404
    assert api.delete(f"/api/saved-views/{shared['id']}", headers=REP2).status_code == 404


def test_rename_and_overwrite_filters_then_delete(api):
    v = api.post("/api/saved-views", headers=REP, json={"entity": "customers", "name": "Due", "filters": {"a": 1}}).json()
    r = api.put(f"/api/saved-views/{v['id']}", headers=REP, json={"name": "Balance due", "filters": {"b": 2}, "layout": "board"})
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["name"], got["filters"], got["layout"], got["shared"]) == ("Balance due", {"b": 2}, "board", False)
    assert api.put(f"/api/saved-views/{v['id']}", headers=REP, json={"name": "  "}).status_code == 422
    assert api.put(f"/api/saved-views/{v['id']}", headers=REP2, json={"name": "Hijack"}).status_code == 404
    assert api.delete(f"/api/saved-views/{v['id']}", headers=REP).status_code == 200
    assert api.get("/api/saved-views?entity=customers", headers=REP).json() == []


def test_saved_views_never_cross_companies(api):
    v = api.post("/api/saved-views", headers=BOSS, json={"entity": "leads", "name": "Ours", "shared": True}).json()
    assert api.get("/api/saved-views?entity=leads", headers=OTHER).json() == []
    assert api.put(f"/api/saved-views/{v['id']}", headers=OTHER, json={"name": "Theirs"}).status_code == 404
    assert api.delete(f"/api/saved-views/{v['id']}", headers=OTHER).status_code == 404


def test_recently_viewed_is_per_person_newest_first_and_moves_to_top(api):
    for rid in ("L1", "L2", "L3", "L1"):
        assert api.post("/api/recent-views", headers=REP, json={"entity": "leads", "record_id": rid}).status_code == 200
    ids = [x["record_id"] for x in api.get("/api/recent-views?entity=leads", headers=REP).json()]
    assert ids[0] == "L1" and sorted(ids) == ["L1", "L2", "L3"]          # one row per record, reopened on top
    assert api.get("/api/recent-views?entity=leads", headers=REP2).json() == []
    assert api.get("/api/recent-views?entity=customers", headers=REP).json() == []
    assert api.get("/api/recent-views?entity=leads", headers=OTHER).json() == []
    stored = asyncio.run(api.db.recent_views.find({}, {"_id": 0}).to_list(50))
    assert {d["tenant_id"] for d in stored} == {T}


def test_recently_viewed_keeps_only_the_latest(api, monkeypatch):
    monkeypatch.setattr(server, "RECENT_VIEWS_KEPT", 3)
    for i in range(5):
        api.post("/api/recent-views", headers=REP, json={"entity": "customers", "record_id": f"C{i}"})
    assert asyncio.run(api.db.recent_views.count_documents({"user_id": "u1"})) == 3


def test_recently_viewed_refuses_unknown_lists_and_blank_ids(api):
    assert api.post("/api/recent-views", headers=REP, json={"entity": "payroll", "record_id": "P1"}).status_code == 400
    assert api.post("/api/recent-views", headers=REP, json={"entity": "leads", "record_id": " "}).status_code == 400
    assert api.get("/api/recent-views?entity=payroll", headers=REP).json() == []
    assert api.post("/api/recent-views", json={"entity": "leads", "record_id": "L1"}).status_code in (401, 403)


def test_board_stage_move_sends_only_the_stage_and_keeps_newer_fields(api):
    # The board (and the table's stage select) PUT {stage} alone, so a row loaded before someone else's edit can't
    # write its old phone / custom fields back.
    c = api.post("/api/customers", headers=BOSS, json={"name": "ZZ Board", "phone": "9000000021"})
    assert c.status_code == 200, c.text
    cid = c.json()["id"]
    assert api.put(f"/api/customers/{cid}", headers=BOSS, json={"email": "zz@example.com"}).status_code == 200
    r = api.put(f"/api/customers/{cid}", headers=BOSS, json={"stage": "Active"})
    assert r.status_code == 200, r.text
    got = asyncio.run(api.db.customers.find_one({"id": cid}, {"_id": 0}))
    assert got["stage"] == "Active" and got["email"] == "zz@example.com" and got["name"] == "ZZ Board"
