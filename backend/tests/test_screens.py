"""Screen ticks on Roles and permission sets (screens.py, docs/ROLE_ACCESS.md "Screens on a Role"): the two lists
match the menu, a tick is cleaned to known screens, and moving people's own ticks into permission sets changes nobody's
screens and can be put back. Synthetic data only."""
import asyncio
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import auth as auth_mod
import screens
import server

STRICT_ROLES = True
T = "zzco"
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"
ADMIN = {"Authorization": "Bearer " + auth_mod.create_token("a1", "boss", "admin")}
VIEW = {"view": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False}


def _read(path):
    return path.read_text(encoding="utf-8")


def _js_array(source, name):
    m = re.search(rf"const\s+{name}\s*=\s*\[(.*?)\];", source, re.S)
    assert m, f"{name} not found"
    return re.findall(r'"([^"]+)"', re.sub(r"//[^\n]*", "", m.group(1)))


def _nav():
    """(id, has perm, adminOnly) for each NAV row."""
    src = _read(FRONTEND / "lib" / "nav.js")
    rows = []
    for line in src.splitlines():
        m = re.search(r'\{\s*app:\s*"[a-z]+",\s*id:\s*"([a-z0-9-]+)"(.*)', line)
        if m:
            rows.append((m.group(1), "perm:" in m.group(2), "adminOnly: true" in m.group(2)))
    return rows


def test_the_lists_match_the_menu_and_the_frontend():
    modules = set(_js_array(_read(FRONTEND / "lib" / "access.js"), "MODULES"))
    rows = [r for r in _nav() if not r[2] and r[0] not in modules and r[0] not in ("start-here", "promoter-meetings", "email-campaigns")]
    assert sorted(i for i, has_perm, _ in rows if has_perm) == sorted(screens.RIDING)
    assert sorted(i for i, has_perm, _ in rows if not has_perm) == sorted(screens.PERSON)
    js = _read(FRONTEND / "lib" / "screens.js")
    assert _js_array(js, "RIDING_SCREENS") == list(screens.RIDING)
    assert _js_array(js, "PERSON_SCREENS") == list(screens.PERSON)


def test_ticks_are_cleaned():
    raw = {"deals": False, "pnl": True, "leads": True, "nope": True, "dashboard": "yes", "alerts": False}
    assert screens.clean_screens(raw) == {"deals": False, "pnl": True, "alerts": False}
    assert screens.clean_screens(raw, "permission_set") == {"pnl": True}
    assert screens.clean_screens(None) == {}


def test_the_move_plan_keeps_each_persons_screens():
    roles = [{"id": "r1", "name": "R"}, {"id": "ps", "name": "S", "kind": "permission_set"}]
    plan = {p["id"]: p for p in screens.move_plan([
        {"id": "u1", "name": "ZZ One", "role_id": "r1", "pages": ["pnl", "leads", "alerts"]},
        {"id": "u2", "name": "ZZ Two", "role_id": "r1", "pages": None},
        {"id": "u3", "name": "ZZ Three", "role_id": "r1", "screens_in_sets": True},
        {"id": "u4", "name": "ZZ Boss", "role": "admin", "role_id": "r1"},
        {"id": "u5", "name": "ZZ Five"},
        {"id": "u6", "name": "ZZ Six", "role_id": "ps"}], roles)}
    assert set(plan) == {"u1", "u2"}
    assert plan["u1"]["screens"] == ["alerts", "pnl"] and plan["u1"]["set_name"] == "Screens: ZZ One"
    assert plan["u2"]["screens"] == list(screens.PERSON)


def test_the_move_plan_leaves_out_screens_the_role_switches_off():
    # A set's tick wins over the Role's Off, so copying a closed screen into the set would reopen it.
    roles = [{"id": "r1", "name": "R", "screens": {"pnl": False, "alerts": True}}]
    plan = screens.move_plan([{"id": "u1", "name": "ZZ One", "role_id": "r1", "pages": ["pnl", "alerts", "dashboard"]}], roles)
    assert plan[0]["screens"] == ["dashboard", "alerts"]


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["screens"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "ZZ Boss", "role": "admin", "password_hash": "x"},
            {"id": "s1", "tenant_id": T, "username": "staff", "name": "ZZ Staff", "role": "user", "role_id": "r1",
             "pages": ["dashboard", "pnl", "leads"], "permission_set_ids": []},
            {"id": "s2", "tenant_id": T, "username": "none", "name": "ZZ None", "role": "user", "role_id": "r1", "pages": [], "permission_set_ids": []},
            {"id": "o2", "tenant_id": "othercorp", "username": "oc2", "name": "OC Two", "role": "user", "role_id": "x1", "pages": None}])
        await db.roles.insert_many([
            {"id": "r1", "tenant_id": T, "name": "ZZ Sales", "active": True, "permissions": [{"module": "leads", **VIEW, "scope": "own"}]},
            {"id": "x1", "tenant_id": "othercorp", "name": "OC Role", "active": True, "permissions": []}])
        await db.go_live_picture_runs.insert_many([{"tenant_id": t, "run_key": k} for t in (T, "othercorp")
                                                  for k in (server.PARTNER_SET_RUN, server.GUARDED_SET_RUN)])
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_a_role_keeps_only_known_screen_ticks(api):
    client, db = api
    r = client.put("/api/roles/r1", headers=ADMIN, json={"screens": {"deals": False, "pnl": True, "bogus": True, "leads": True}})
    assert r.status_code == 200, r.text
    assert r.json()["screens"] == {"deals": False, "pnl": True}
    made = client.post("/api/roles", headers=ADMIN, json={"name": "ZZ Extra", "kind": "permission_set", "permissions": [],
                                                          "screens": {"deals": False, "pnl": True}}).json()
    assert made["screens"] == {"pnl": True}


def test_moving_own_ticks_into_sets_and_back(api):
    client, db = api
    preview = client.get("/api/admin/access/screens/move", headers=ADMIN).json()
    assert {p["username"] for p in preview["people"]} == {"staff", "none"}
    out = client.post("/api/admin/access/screens/move", headers=ADMIN).json()
    assert out == {"moved": 2, "sets": 1}

    async def read():
        staff = await db.users.find_one({"id": "s1"}, {"_id": 0})
        none = await db.users.find_one({"id": "s2"}, {"_id": 0})
        other = await db.users.find_one({"id": "o2"}, {"_id": 0})
        sets = await db.roles.find({"tenant_id": T, "kind": "permission_set", "name": {"$regex": "^Screens:"}}, {"_id": 0}).to_list(10)
        return staff, none, other, sets
    staff, none, other, sets = asyncio.run(read())
    assert len(sets) == 1 and sets[0]["name"] == "Screens: ZZ Staff" and sets[0]["screens"] == {"dashboard": True, "pnl": True}
    assert staff["screens_in_sets"] and sets[0]["id"] in staff["permission_set_ids"]
    assert staff["pages"] == ["dashboard", "pnl", "leads"]          # own ticks are left as they were
    assert none["screens_in_sets"] and not none.get("permission_set_ids")
    assert not other.get("screens_in_sets")                           # another company is untouched
    assert client.post("/api/admin/access/screens/move", headers=ADMIN).json() == {"moved": 0, "sets": 0}

    backups = client.get("/api/admin/access/backups", headers=ADMIN).json()
    before = next(b for b in backups if "screen ticks" in b["reason"])
    assert client.post(f"/api/admin/access/backups/{before['id']}/restore", headers=ADMIN).status_code == 200
    staff, none, _, _ = asyncio.run(read())
    assert not staff["screens_in_sets"] and sets[0]["id"] not in staff["permission_set_ids"]
    assert not none["screens_in_sets"]


def test_only_administrators_move_ticks(api):
    client, _ = api
    staff = {"Authorization": "Bearer " + auth_mod.create_token("s1", "staff", "user")}
    assert client.get("/api/admin/access/screens/move", headers=staff).status_code == 403
    assert client.post("/api/admin/access/screens/move", headers=staff).status_code == 403
