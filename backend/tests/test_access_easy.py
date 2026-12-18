"""Easier access management (docs/ROLE_ACCESS.md "Access until a date", "Access history"). Synthetic data only.

A permission set can be given until a day, after which it adds nothing by itself (Salesforce: permission set
assignment expiration). Every access change reads in the change log by name, and the access part of the log has its
own list. Nothing here can widen who sees landing prices or cash: an end date only narrows."""
import asyncio

import pytest

import access_review as ar
import permissions as perm

T = "zzco"
NONE = {"view": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False}
VIEW = {**NONE, "view": True}
VCE = {**NONE, "view": True, "create": True, "edit": True}
ROLE = {"id": "r1", "name": "ZZ Sales", "permissions": [{"module": "leads", **VCE, "scope": "own"}]}
SET_STOCK = {"id": "p1", "name": "ZZ Stock viewer", "kind": "permission_set",
             "permissions": [{"module": "inventory", **VIEW, "scope": "all"}], "special": ["view_supplier_names"]}
GUARDED = {"id": "p9", "name": "ZZ Landing prices and cash", "kind": "permission_set", "permissions": [],
           "special": sorted(perm.GUARDED_SPECIAL)}
PAST, FUTURE = "2000-01-01", "2999-12-31"


# ---- pure rules ----

def test_a_set_counts_through_its_last_day_and_not_after():
    u = {"role": "user", "role_id": "r1", "permission_set_ids": ["p1"], "permission_set_until": {"p1": "2026-12-20"}}
    roles = [ROLE, SET_STOCK]
    assert [s["id"] for s in perm.permission_sets_for(u, roles, today="2026-12-20")] == ["p1"]
    assert perm.permission_sets_for(u, roles, today="2026-12-21") == []
    assert perm.set_until(u, "p1") == "2026-12-20" and perm.set_until(u, "p2") == ""
    assert not perm.set_ended({"permission_set_until": {"p1": ""}}, "p1")


def test_an_ended_set_opens_nothing_and_shows_no_landing_prices_or_cash():
    roles = [ROLE, SET_STOCK, GUARDED]
    ended = {"role": "user", "role_id": "r1", "permission_set_ids": ["p1", "p9"],
             "permission_set_until": {"p1": PAST, "p9": PAST}}
    assert not perm.can(ended, roles, "inventory", "view")
    assert perm.special_access(ended, roles) == frozenset()
    live = {**ended, "permission_set_until": {"p1": FUTURE, "p9": FUTURE}}
    assert perm.can(live, roles, "inventory", "view")
    assert perm.GUARDED_SPECIAL <= perm.special_access(live, roles)
    assert perm.can({**ended, "permission_set_until": {}}, roles, "inventory", "view")      # no date: as before


def test_the_guarded_report_shows_end_dates_and_drops_ended_holders():
    users = [{"id": "a", "name": "Boss", "role": "admin"},
             {"id": "k", "name": "Kiran", "role": "user", "role_id": "r1", "permission_set_ids": ["p9"],
              "permission_set_until": {"p9": FUTURE}},
             {"id": "t", "name": "Temp", "role": "user", "role_id": "r1", "permission_set_ids": ["p9"],
              "permission_set_until": {"p9": PAST}}]
    out = perm.guarded_report(users, [ROLE, GUARDED])
    assert [h["name"] for h in out["holders"]] == ["Boss", "Kiran"]
    assert out["holders"][1]["until"] == {"ZZ Landing prices and cash": FUTURE}
    assert out["holders"][0]["until"] == {}


def test_the_review_says_when_access_ends_or_has_ended():
    rows = {p["id"]: p for p in ar.review(
        [{"id": "u1", "name": "ZZ One", "role_id": "r1", "permission_set_ids": ["p1", "p9"],
          "permission_set_until": {"p1": PAST, "p9": FUTURE}}], [ROLE, SET_STOCK, GUARDED], [])}
    one = rows["u1"]
    sets = {s["id"]: s for s in one["permission_sets"]}
    assert sets["p1"]["ended"] and sets["p1"]["until"] == PAST
    assert not sets["p9"]["ended"] and sets["p9"]["until"] == FUTURE
    assert any("ended" in n and "ZZ Stock viewer" in n for n in one["notes"])
    assert any("Ends by itself" in n and "ZZ Landing prices and cash" in n for n in one["notes"])
    assert not any("ZZ Stock viewer" in p for p in one["problems"])


def test_a_backup_keeps_end_dates():
    snap = ar.snapshot([{"id": "u1", "name": "A", "permission_set_ids": ["p1"], "permission_set_until": {"p1": FUTURE}}],
                       [ROLE, SET_STOCK], [])
    assert snap["users"][0]["permission_set_until"] == {"p1": FUTURE}
    assert "permission_set_until" in ar.RESTORE_USER_FIELDS


# ---- through the API ----

@pytest.fixture()
def api(monkeypatch):
    from fastapi.testclient import TestClient
    from mongomock_motor import AsyncMongoMockClient
    import server
    db = AsyncMongoMockClient()["access_easy"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "ZZ Boss", "role": "admin"},
            {"id": "a2", "tenant_id": T, "username": "boss2", "name": "ZZ Boss Two", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "sales", "name": "ZZ Sales", "role": "user", "role_id": "r1"},
            {"id": "s2", "tenant_id": T, "username": "sales2", "name": "ZZ Sales Two", "role": "user", "role_id": "r1"}])
        await db.roles.insert_many([{**ROLE, "tenant_id": T, "active": True},
                                    {**SET_STOCK, "tenant_id": T, "active": True},
                                    {**GUARDED, "tenant_id": T, "active": True}])
        await db.teams.insert_one({"id": "t1", "tenant_id": T, "name": "ZZ Showroom"})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _h(uid, username, role):
    import auth as auth_mod
    return {"Authorization": "Bearer " + auth_mod.create_token(uid, username, role)}


def _log(db, action):
    return [r["detail"] for r in asyncio.run(db.audit_log.find({"action": action}, {"_id": 0}).to_list(50))]


def test_giving_a_set_until_a_day_stores_the_day_and_taking_it_away_clears_it(api):
    client, db = api
    admin = _h("a1", "boss", "admin")
    r = client.post("/api/admin/access/permission-sets/assign", headers=admin,
                    json={"user_ids": ["s1", "s2"], "set_id": "p1", "until": FUTURE})
    assert r.status_code == 200, r.text
    s1 = asyncio.run(db.users.find_one({"id": "s1"}))
    assert s1["permission_set_ids"] == ["p1"] and s1["permission_set_until"] == {"p1": FUTURE}
    assert any("ZZ Sales" in d and "ZZ Sales Two" in d and f"until {FUTURE}" in d for d in _log(db, "user_permission_sets"))
    # given again with no date: no end date any more
    client.post("/api/admin/access/permission-sets/assign", headers=admin, json={"user_ids": ["s1"], "set_id": "p1"})
    assert asyncio.run(db.users.find_one({"id": "s1"})).get("permission_set_until") == {}
    client.post("/api/admin/access/permission-sets/assign", headers=admin,
                json={"user_ids": ["s2"], "set_id": "p1", "remove": True})
    s2 = asyncio.run(db.users.find_one({"id": "s2"}))
    assert s2["permission_set_ids"] == [] and s2.get("permission_set_until") == {}


def test_a_past_or_odd_end_date_is_refused(api):
    client, _ = api
    admin = _h("a1", "boss", "admin")
    for bad in (PAST, "31-01-2027", "2027-02-30"):
        r = client.post("/api/admin/access/permission-sets/assign", headers=admin,
                        json={"user_ids": ["s1"], "set_id": "p1", "until": bad})
        assert r.status_code == 400, bad
    r = client.put("/api/auth/users/s1", headers=admin,
                   json={"permission_set_ids": ["p1"], "permission_set_until": {"p1": PAST}})
    assert r.status_code == 400


def test_the_edit_form_keeps_dates_only_for_sets_the_person_holds(api):
    client, db = api
    admin = _h("a1", "boss", "admin")
    r = client.put("/api/auth/users/s1", headers=admin,
                   json={"permission_set_ids": ["p1"], "permission_set_until": {"p1": FUTURE, "p9": FUTURE}})
    assert r.status_code == 200, r.text
    assert r.json()["permission_set_until"] == {"p1": FUTURE}
    assert any("ZZ Stock viewer until" in d for d in _log(db, "user_permission_set_until"))
    # taking the set away takes its date with it
    r = client.put("/api/auth/users/s1", headers=admin, json={"permission_set_ids": []})
    assert r.json().get("permission_set_until") == {}
    me = client.get("/api/auth/me", headers=_h("s1", "sales", "user")).json()
    assert me.get("permission_set_until") in ({}, None)


def test_an_already_ended_date_can_stay_when_the_form_is_saved_again(api):
    client, db = api
    asyncio.run(db.users.update_one({"id": "s1"}, {"$set": {"permission_set_ids": ["p1"],
                                                            "permission_set_until": {"p1": PAST}}}))
    r = client.put("/api/auth/users/s1", headers=_h("a1", "boss", "admin"),
                   json={"name": "ZZ Sales", "permission_set_ids": ["p1"], "permission_set_until": {"p1": PAST}})
    assert r.status_code == 200, r.text


def test_access_changes_read_by_name_in_the_change_log(api):
    client, db = api
    admin = _h("a1", "boss", "admin")
    client.put("/api/auth/users/s1", headers=admin, json={"permission_set_ids": ["p1", "p9"], "team_id": "t1"})
    client.put("/api/auth/users/s1", headers=admin, json={"permission_set_ids": ["p1"]})
    sets = _log(db, "user_permission_sets")
    assert any("given ZZ Stock viewer, ZZ Landing prices and cash" in d for d in sets)
    assert any("taken away ZZ Landing prices and cash" in d for d in sets)
    assert any("team ZZ Showroom" in d for d in _log(db, "user_team_assigned"))
    client.put("/api/auth/users/s2", headers=admin, json={"role": "admin"})
    assert any("ZZ Sales Two: account type user -> admin" in d for d in _log(db, "user_account_type"))
    r = client.post("/api/auth/users", headers=admin, json={"username": "zznew", "name": "ZZ New", "role": "user",
                                                           "role_id": "r1", "password": "Temporary1234pass"})
    assert r.status_code in (200, 201), r.text
    assert any("ZZ New (zznew)" in d and "role ZZ Sales" in d for d in _log(db, "user_created"))
    assert client.delete(f"/api/auth/users/{r.json()['id']}", headers=admin).status_code == 200
    assert any("ZZ New (zznew)" in d for d in _log(db, "user_deleted"))
    # saving the form without changing the Role writes no Role line
    before = len(_log(db, "user_role_assigned"))
    client.put("/api/auth/users/s1", headers=admin, json={"role_id": "r1"})
    assert len(_log(db, "user_role_assigned")) == before


def test_access_history_lists_only_access_changes_for_administrators(api):
    client, db = api
    admin = _h("a1", "boss", "admin")
    client.put("/api/auth/users/s1", headers=admin, json={"permission_set_ids": ["p1"]})
    asyncio.run(db.audit_log.insert_one({"id": "x", "tenant_id": T, "action": "quote_reopen", "detail": "ZZ Sales",
                                         "created_at": "2026-01-01T00:00:00"}))
    r = client.get("/api/admin/access/history", headers=admin)
    assert r.status_code == 200, r.text
    rows = r.json()
    assert rows and all(x["action"] != "quote_reopen" for x in rows)
    assert {x["kind"] for x in rows} <= {"people", "roles", "sign-in"}
    assert client.get("/api/admin/access/history?q=nobody-zz", headers=admin).json() == []
    assert client.get("/api/admin/access/history?q=zz%20sales", headers=admin).json()
    assert client.get("/api/admin/access/history", headers=_h("s1", "sales", "user")).status_code == 403


def test_deleting_a_set_takes_its_end_dates_too(api):
    client, db = api
    admin = _h("a1", "boss", "admin")
    client.post("/api/admin/access/permission-sets/assign", headers=admin,
                json={"user_ids": ["s1"], "set_id": "p1", "until": FUTURE})
    assert client.delete("/api/roles/p1", headers=admin).status_code == 200
    s1 = asyncio.run(db.users.find_one({"id": "s1"}))
    assert s1["permission_set_ids"] == [] and "p1" not in (s1.get("permission_set_until") or {})
    assert any("deleted" in d for d in _log(db, "role_changed"))
