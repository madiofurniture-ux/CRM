"""Promoter Role (docs/ROLE_ACCESS.md "Promoter role"). Synthetic data only.

One Role, flagged by the server, opens every module company-wide. Landing prices and cash are two switches on it that
only an administrator flips. No other Role's landing-price or cash tick counts, a form can never flag a Role, and
editing the Promoter Role's modules never flips a switch."""
import asyncio

import pytest

import permissions as perm

T = "zzco"
PROMO = {"id": "rp", "name": "ZZ Promoter", "kind": "role", "promoter": True, "permissions": [],
         "special": sorted(perm.GUARDED_SPECIAL | {"view_company_analytics"})}
PLAIN = {"id": "r1", "name": "ZZ Sales", "permissions": [], "special": sorted(perm.GUARDED_SPECIAL)}


# ---- pure rules ----

def test_only_the_flagged_role_carries_landing_prices_and_cash():
    promoter = {"role": "user", "role_id": "rp"}
    sales = {"role": "user", "role_id": "r1"}
    assert perm.GUARDED_SPECIAL <= perm.special_access(promoter, [PROMO, PLAIN])
    assert not perm.GUARDED_SPECIAL & perm.special_access(sales, [PROMO, PLAIN])
    # a Role that only says "promoter" in some other way, or a switched-off Promoter Role, gives nothing
    assert not perm.is_promoter_role({**PROMO, "promoter": "yes"})
    off = {**PROMO, "active": False}
    assert perm.special_access(promoter, [off]) == frozenset()
    # a permission set is never the Promoter Role
    assert not perm.is_promoter_role({**PROMO, "kind": "permission_set"})


def test_switches_off_means_no_landing_prices_or_cash():
    role = {**PROMO, "special": ["view_company_analytics"]}
    got = perm.special_access({"role": "user", "role_id": "rp"}, [role])
    assert "view_company_analytics" in got and not perm.GUARDED_SPECIAL & got


def test_the_guarded_report_lists_promoter_role_holders_and_does_not_call_it_stale():
    users = [{"id": "a", "name": "Boss", "role": "admin"},
             {"id": "k", "name": "Kiran", "role": "user", "role_id": "rp"},
             {"id": "s", "name": "Sam", "role": "user", "role_id": "r1"}]
    out = perm.guarded_report(users, [PROMO, PLAIN])
    assert [h["name"] for h in out["holders"]] == ["Boss", "Kiran"]
    assert out["holders"][1]["via"] == ["ZZ Promoter role"]
    assert out["stale"]["roles"] == ["ZZ Sales"]


# ---- through the API ----

@pytest.fixture()
def api(monkeypatch):
    from fastapi.testclient import TestClient
    from mongomock_motor import AsyncMongoMockClient
    import server
    db = AsyncMongoMockClient()["promoter_role"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "ZZ Boss", "role": "admin"},
            {"id": "u1", "tenant_id": T, "username": "kiran", "name": "ZZ Kiran", "role": "user", "role_id": "r1"},
            {"id": "u2", "tenant_id": T, "username": "sam", "name": "ZZ Sam", "role": "user", "role_id": "r1"}])
        await db.roles.insert_one({"id": "r1", "tenant_id": T, "name": "ZZ Sales", "active": True, "kind": "role",
                                   "permissions": [], "special": []})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _h(uid, username, role):
    import auth as auth_mod
    return {"Authorization": "Bearer " + auth_mod.create_token(uid, username, role)}


ADMIN = ("a1", "boss", "admin")


def test_admin_makes_the_promoter_role_once_with_both_switches_on(api):
    client, db = api
    admin = _h(*ADMIN)
    r = client.get("/api/admin/access/promoter", headers=admin)
    assert r.status_code == 200 and r.json()["role"] is None
    r = client.post("/api/admin/access/promoter/setup", headers=admin)
    assert r.status_code == 200, r.text
    role = r.json()["role"]
    assert role["name"] == "Promoter" and role["landing_prices"] and role["cash"] and r.json()["people"] == []
    again = client.post("/api/admin/access/promoter/setup", headers=admin).json()["role"]
    assert again["id"] == role["id"]
    stored = asyncio.run(db.roles.find_one({"id": role["id"]}, {"_id": 0}))
    assert stored["promoter"] is True and stored["tenant_id"] == T
    assert {p["module"] for p in stored["permissions"]} >= {"leads", "sales", "cashbook", "inventory"}
    assert all(p["view"] and p["scope"] == "all" and not p["delete"] for p in stored["permissions"])
    assert asyncio.run(db.access_backups.count_documents({}))


def test_people_on_it_see_landing_prices_and_cash_until_the_admin_turns_them_off(api):
    client, db = api
    admin = _h(*ADMIN)
    role_id = client.post("/api/admin/access/promoter/setup", headers=admin).json()["role"]["id"]
    r = client.post("/api/admin/access/assign", headers=admin, json={"user_ids": ["u1"], "role_id": role_id})
    assert r.status_code == 200, r.text
    kiran = _h("u1", "kiran", "user")
    me = client.get("/api/auth/me", headers=kiran).json()
    assert perm.GUARDED_SPECIAL <= set(me["special_access"])
    assert [p["name"] for p in client.get("/api/admin/access/promoter", headers=admin).json()["people"]] == ["ZZ Kiran"]

    r = client.put("/api/admin/access/promoter/switches", headers=admin, json={"landing_prices": False})
    assert r.status_code == 200 and not r.json()["role"]["landing_prices"] and r.json()["role"]["cash"]
    me = set(client.get("/api/auth/me", headers=kiran).json()["special_access"])
    assert "view_cost" not in me and {"view_cash", "split_payments"} <= me
    client.put("/api/admin/access/promoter/switches", headers=admin, json={"cash": False})
    me = set(client.get("/api/auth/me", headers=kiran).json()["special_access"])
    assert not perm.GUARDED_SPECIAL & me and "view_company_analytics" in me
    client.put("/api/admin/access/promoter/switches", headers=admin, json={"landing_prices": True, "cash": True})
    assert perm.GUARDED_SPECIAL <= set(client.get("/api/auth/me", headers=kiran).json()["special_access"])
    # nobody else gains anything
    assert not perm.GUARDED_SPECIAL & set(client.get("/api/auth/me", headers=_h("u2", "sam", "user")).json()["special_access"])
    details = [d["detail"] for d in asyncio.run(db.audit_log.find({"action": "role_changed"}, {"_id": 0}).to_list(50))]
    assert any("landing prices off" in d for d in details) and any("cash off" in d for d in details)


def test_only_an_admin_can_see_or_flip_it(api):
    client, _ = api
    client.post("/api/admin/access/promoter/setup", headers=_h(*ADMIN))
    sam = _h("u2", "sam", "user")
    assert client.get("/api/admin/access/promoter", headers=sam).status_code == 403
    assert client.post("/api/admin/access/promoter/setup", headers=sam).status_code == 403
    assert client.put("/api/admin/access/promoter/switches", headers=sam, json={"cash": False}).status_code == 403


def test_a_form_can_never_flag_a_role_and_editing_the_promoter_role_keeps_its_switches(api):
    client, db = api
    admin = _h(*ADMIN)
    r = client.post("/api/roles", headers=admin, json={"name": "ZZ Sneaky", "promoter": True,
                                                       "special": sorted(perm.GUARDED_SPECIAL)})
    assert r.status_code == 200, r.text
    sneaky = asyncio.run(db.roles.find_one({"name": "ZZ Sneaky"}, {"_id": 0}))
    assert not sneaky.get("promoter")
    client.put(f"/api/roles/{sneaky['id']}", headers=admin, json={"promoter": True})
    assert not asyncio.run(db.roles.find_one({"name": "ZZ Sneaky"}, {"_id": 0})).get("promoter")

    role_id = client.post("/api/admin/access/promoter/setup", headers=admin).json()["role"]["id"]
    # the Role editor sends its ticks without the guarded ones: the switches stay as they are
    r = client.put(f"/api/roles/{role_id}", headers=admin, json={"special": ["view_company_analytics"]})
    assert r.status_code == 200, r.text
    stored = asyncio.run(db.roles.find_one({"id": role_id}, {"_id": 0}))
    assert perm.GUARDED_SPECIAL <= set(stored["special"]) and stored["promoter"] is True
    assert "view_supplier_names" not in stored["special"]               # its other ticks did change
    assert r.json()["promoter"] is True
    # and the other way: a form cannot turn a switch back on either
    client.put("/api/admin/access/promoter/switches", headers=admin, json={"landing_prices": False, "cash": False})
    client.put(f"/api/roles/{role_id}", headers=admin, json={"special": sorted(perm.GUARDED_SPECIAL)})
    assert not perm.GUARDED_SPECIAL & set(asyncio.run(db.roles.find_one({"id": role_id}, {"_id": 0}))["special"])


def test_a_company_role_already_called_promoter_is_left_alone(api):
    client, db = api
    asyncio.run(db.roles.insert_one({"id": "rx", "tenant_id": T, "name": "Promoter", "active": True, "kind": "role",
                                     "permissions": [], "special": ["view_cost"]}))
    role = client.post("/api/admin/access/promoter/setup", headers=_h(*ADMIN)).json()["role"]
    assert role["name"] == "Promoter (all data)" and role["id"] != "rx"
    assert not asyncio.run(db.roles.find_one({"id": "rx"}, {"_id": 0})).get("promoter")
