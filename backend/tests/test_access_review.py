"""People and access: what each account can do and why not, assigning a Role to several people, and the backup /
restore of Roles and accounts' access. Synthetic data only."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import access_review as ar
import auth as auth_mod
import server

STRICT_ROLES = True
T = "zzco"


def tok(uid, username, role):
    return {"Authorization": "Bearer " + auth_mod.create_token(uid, username, role)}


ADMIN, STAFF, OTHER = tok("a1", "boss", "admin"), tok("s1", "staff", "user"), tok("o1", "oc", "admin")
VIEW_ALL = {"view": True, "create": True, "edit": True, "delete": False, "approve": False, "export": False}


def test_what_stands_in_a_persons_way():
    roles = [{"id": "r1", "name": "ZZ Tech", "permissions": [{"module": "leads", **VIEW_ALL, "scope": "team"},
                                                              {"module": "inventory", **VIEW_ALL, "view": False, "scope": "all"}]},
             {"id": "r2", "name": "ZZ Off", "active": False, "permissions": []},
             {"id": "r3", "name": "ZZ Empty", "permissions": []}]
    people = {p["id"]: p for p in ar.review([
        {"id": "u1", "name": "ZZ One", "role_id": "r1"}, {"id": "u2", "name": "ZZ Two", "role_id": "r2"},
        {"id": "u3", "name": "ZZ Three", "role_id": "gone"}, {"id": "u4", "name": "ZZ Four", "role_id": "r3"},
        {"id": "u5", "name": "ZZ Five"}, {"id": "u6", "name": "ZZ Boss", "role": "admin"},
        {"id": "u7", "name": "ZZ Seven", "role_id": "r1", "team_id": "t1"}], roles, [{"id": "t1", "name": "ZZ Team"}])}
    assert any("in no team" in x for x in people["u1"]["problems"])
    assert any("View is not" in x for x in people["u1"]["problems"])
    assert any("switched off" in x for x in people["u2"]["problems"])
    assert any("deleted" in x for x in people["u3"]["problems"])
    assert any("no boxes ticked" in x for x in people["u4"]["problems"])
    assert any("No Role" in x for x in people["u5"]["problems"])
    assert people["u6"]["problems"] == [] and people["u6"]["admin"]
    assert not any("in no team" in x for x in people["u7"]["problems"])
    assert any("ZZ Team" in x for x in people["u7"]["notes"])


def test_a_snapshot_holds_no_secret():
    snap = ar.snapshot([{"id": "u1", "name": "ZZ", "password_hash": "h", "pin_hash": "p", "google_sub": "g", "role_id": "r1"}],
                       [{"id": "r1", "name": "R", "permissions": [], "tenant_id": T}], [])
    assert snap["users"] == [{"id": "u1", "name": "ZZ", "role_id": "r1"}]
    assert "tenant_id" not in snap["roles"][0]


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["access_review"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "ZZ Boss", "role": "admin", "password_hash": "x"},
            {"id": "s1", "tenant_id": T, "username": "staff", "name": "ZZ Staff", "role": "user", "role_id": "r1", "pages": ["leads"]},
            {"id": "s2", "tenant_id": T, "username": "tech", "name": "ZZ Tech", "role": "user", "role_id": ""},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"},
            {"id": "o2", "tenant_id": "othercorp", "username": "oc2", "name": "OC Two", "role": "user"}])
        await db.roles.insert_many([
            {"id": "r1", "tenant_id": T, "name": "ZZ Sales", "active": True, "permissions": [{"module": "leads", **VIEW_ALL, "scope": "own"}]},
            {"id": "r2", "tenant_id": T, "name": "ZZ Tech team", "active": True, "permissions": [{"module": "inventory", **VIEW_ALL, "scope": "all"}]},
            {"id": "x1", "tenant_id": "othercorp", "name": "OC Role", "active": True, "permissions": []}])
        # these tests count Roles: the start-up "Partner analytics" permission set is not theirs to count
        await db.go_live_picture_runs.insert_many([{"tenant_id": t, "run_key": k} for t in (T, "othercorp")
                                                  for k in (server.PARTNER_SET_RUN, server.GUARDED_SET_RUN)])
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_the_review_lists_the_companys_own_people_only(api):
    client, _ = api
    body = client.get("/api/admin/access/review", headers=ADMIN).json()
    assert {p["id"] for p in body["people"]} == {"a1", "s1", "s2"}
    tech = next(p for p in body["people"] if p["id"] == "s2")
    assert tech["problems"] and body["with_problems"] == 1
    assert "password_hash" not in str(body)
    assert client.get("/api/admin/access/review", headers=STAFF).status_code == 403


def test_a_role_is_given_to_several_people_at_once(api):
    client, db = api
    r = client.post("/api/admin/access/assign", headers=ADMIN, json={"user_ids": ["s1", "s2"], "role_id": "r2"})
    assert r.status_code == 200 and r.json() == {"changed": 2}
    assert asyncio.run(db.users.find_one({"id": "s2"}))["role_id"] == "r2"
    # another company's Role, or another company's person, is refused and nothing changes
    assert client.post("/api/admin/access/assign", headers=ADMIN, json={"user_ids": ["s1"], "role_id": "x1"}).status_code == 400
    assert client.post("/api/admin/access/assign", headers=ADMIN, json={"user_ids": ["o2"], "role_id": "r2"}).status_code == 400
    assert not asyncio.run(db.users.find_one({"id": "o2"})).get("role_id")
    assert client.post("/api/admin/access/assign", headers=STAFF, json={"user_ids": ["s2"], "role_id": "r2"}).status_code == 403


def test_backup_then_restore_puts_roles_and_people_back(api):
    client, db = api
    made = client.post("/api/admin/access/backups", headers=ADMIN, json={"reason": "ZZ before changes"}).json()
    assert (made["roles"], made["users"]) == (2, 3)
    f = client.get(f"/api/admin/access/backups/{made['id']}/file", headers=ADMIN)
    assert f.status_code == 200 and "password_hash" not in f.text and "ZZ Sales" in f.text
    # change things: a Role loses its grants, one is deleted, people are moved
    client.put("/api/roles/r1", headers=ADMIN, json={"name": "ZZ Sales", "permissions": []})
    client.delete("/api/roles/r2", headers=ADMIN)
    client.post("/api/admin/access/assign", headers=ADMIN, json={"user_ids": ["s2"], "role_id": "r1"})
    asyncio.run(db.users.update_one({"id": "s1"}, {"$set": {"pages": [], "name": "ZZ Renamed"}}))
    r = client.post(f"/api/admin/access/backups/{made['id']}/restore", headers=ADMIN)
    assert r.status_code == 200 and r.json()["roles"] == 2 and r.json()["people"] == 2
    roles = {x["id"]: x for x in asyncio.run(db.roles.find({"tenant_id": T}).to_list(10))}
    assert roles["r1"]["permissions"][0]["module"] == "leads" and "r2" in roles
    s1, s2, boss = (asyncio.run(db.users.find_one({"id": i})) for i in ("s1", "s2", "a1"))
    assert s1["pages"] == ["leads"] and s1["name"] == "ZZ Renamed"          # access back; the name is not a backup's to set
    assert s2["role_id"] == "" and boss["role"] == "admin" and boss["password_hash"] == "x"
    assert len(client.get("/api/admin/access/backups", headers=ADMIN).json()) == 2     # today's set-up was kept first
    # another company cannot see, download or restore it
    assert client.get("/api/admin/access/backups", headers=OTHER).json() == []
    assert client.get(f"/api/admin/access/backups/{made['id']}/file", headers=OTHER).status_code == 404
    assert client.post(f"/api/admin/access/backups/{made['id']}/restore", headers=OTHER).status_code == 404
    assert asyncio.run(db.roles.count_documents({"tenant_id": "othercorp"})) == 1
    assert client.post("/api/admin/access/backups", headers=STAFF, json={}).status_code == 403
