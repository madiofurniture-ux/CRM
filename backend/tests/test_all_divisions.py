"""Everyone works in every division (jags, 2026-12-07): `users.all_divisions` lifts the Role's division limit for that
person only; new staff start ticked; a one-time run ticks every account but shared logins and can be undone.
docs/ROLE_DIVISIONS.md "People who work in every division"."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import permissions as perm  # noqa: E402
import server  # noqa: E402

TENANT = server.DEFAULT_TENANT
NOW = "2026-12-07T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
ROLE = {"id": "role-map", "tenant_id": TENANT, "name": "MAP sales", "divisions": ["MAP"],
        "permissions": [{"module": "leads", **{a: a in ("view", "create", "edit") for a in ACTIONS}, "scope": "all"}]}


def _user(uid, name, **kw):
    return {"id": uid, "tenant_id": TENANT, "username": uid, "name": name, "role": "user", "role_id": "role-map",
            "pin_hash": "x", "created_at": NOW, **kw}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["all_divisions"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.roles.insert_one(dict(ROLE))
        await db.users.insert_many([
            _user("u-gk", "GK"), _user("u-ravi", "Ravi", all_divisions=False),
            _user("u-map", "MAP login", shared_login=True),
            {"id": "u-admin", "tenant_id": TENANT, "username": "admin", "name": "Admin", "role": "admin",
             "pin_hash": "x", "created_at": NOW}])
        await db.leads.insert_many([
            {"id": "l-f", "tenant_id": TENANT, "name": "Furniture lead", "division": "Furniture", "created_at": NOW},
            {"id": "l-m", "tenant_id": TENANT, "name": "MAP lead", "division": "MAP", "created_at": NOW}])
    asyncio.run(seed())
    return TestClient(server.app), db


def _h(uid, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, uid, role)}


def test_the_person_flag_lifts_the_roles_division_limit():
    assert perm.divisions_for({"role": "user", "role_id": "role-map"}, [ROLE]) == ["MAP"]
    assert perm.divisions_for({"role": "user", "role_id": "role-map", "all_divisions": True}, [ROLE]) is None


def test_one_time_run_ticks_every_person_but_shared_logins_and_can_be_undone(world):
    client, db = world
    before = {l["id"] for l in client.get("/api/leads", headers=_h("u-gk")).json()}
    assert before == {"l-m"}                                     # MAP-only Role: Furniture hidden

    moved = asyncio.run(server.everyone_in_all_divisions())
    assert moved == {TENANT: 3}                                  # GK, Ravi, Admin; never the shared MAP login
    assert asyncio.run(server.everyone_in_all_divisions()) == {}   # once only
    users = {u["id"]: u for u in asyncio.run(db.users.find({}).to_list(10))}
    assert users["u-gk"]["all_divisions"] is True and users["u-ravi"]["all_divisions"] is True
    assert "all_divisions" not in users["u-map"]
    assert asyncio.run(db.roles.find_one({"id": "role-map"}))["divisions"] == ["MAP"]   # Roles untouched

    after = {l["id"] for l in client.get("/api/leads", headers=_h("u-gk")).json()}
    assert after == {"l-f", "l-m"}

    # An administrator sets Ravi by hand afterwards: the undo leaves him as set.
    r = client.put("/api/auth/users/u-ravi", json={"all_divisions": True}, headers=_h("u-admin", "admin"))
    assert r.status_code == 200, r.text
    asyncio.run(db.users.update_one({"id": "u-ravi"}, {"$set": {"all_divisions_set_by": "Admin"}}))

    status = client.get("/api/admin/all-divisions", headers=_h("u-admin", "admin")).json()
    assert status["ran"] is True and "GK" in status["people"]
    r = client.post("/api/admin/all-divisions/undo", headers=_h("u-admin", "admin"))
    assert r.status_code == 200, r.text
    users = {u["id"]: u for u in asyncio.run(db.users.find({}).to_list(10))}
    assert "all_divisions" not in users["u-gk"]                  # back to "not set" = limited by the Role
    assert users["u-ravi"]["all_divisions"] is True
    assert {l["id"] for l in client.get("/api/leads", headers=_h("u-gk")).json()} == {"l-m"}
    assert asyncio.run(server.everyone_in_all_divisions()) == {}   # an undo is not redone at the next start-up


def test_new_staff_start_in_every_division_but_shared_logins_do_not(world):
    client, db = world
    base = {"role": "user", "role_id": "role-map", "password": "Welcome12345", "icon": "N", "color": "#333333"}
    r = client.post("/api/auth/users", json={**base, "username": "newbie", "name": "  New  Person "},
                    headers=_h("u-admin", "admin"))
    assert r.status_code == 200, r.text
    r = client.post("/api/auth/users", json={**base, "username": "mf", "name": "MF login", "shared_login": True},
                    headers=_h("u-admin", "admin"))
    assert r.status_code == 200, r.text
    newbie = asyncio.run(db.users.find_one({"username": "newbie"}))
    assert newbie["all_divisions"] is True and newbie["name"] == "New Person"
    assert asyncio.run(db.users.find_one({"username": "mf"}))["all_divisions"] is False


def test_a_person_in_every_division_is_in_every_team(world):
    """jags, 2026-12-07 ("Yes"): the same tick puts the person in every team, so "team" reach covers everyone."""
    client, db = world

    async def setup():
        await db.roles.update_one({"id": "role-map"}, {"$set": {"divisions": [], "permissions": [
            {"module": "leads", **{a: a in ("view",) for a in ACTIONS}, "scope": "team"}]}})
        await db.users.update_one({"id": "u-gk"}, {"$set": {"team_id": "t-1"}})
        await db.leads.update_one({"id": "l-f"}, {"$set": {"assigned_to": "Ravi"}})
        await db.leads.update_one({"id": "l-m"}, {"$set": {"assigned_to": "GK"}})
    asyncio.run(setup())
    assert {l["id"] for l in client.get("/api/leads", headers=_h("u-gk")).json()} == {"l-m"}
    asyncio.run(db.users.update_one({"id": "u-gk"}, {"$set": {"all_divisions": True}}))
    assert {l["id"] for l in client.get("/api/leads", headers=_h("u-gk")).json()} == {"l-f", "l-m"}
