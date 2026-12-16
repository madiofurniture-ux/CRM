"""Permission sets and special access (docs/ROLE_ACCESS.md "How access is decided"). Synthetic data only.

A Role is a person's base access; permission sets add to it and never take away; special access (landing price,
supplier names, project money, payroll, attendance) can now be ticked on a Role or a set instead of living only in
the "accountant" account type or a tick on the person. Nobody's existing access narrows."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import access_review as ar
import auth as auth_mod
import permissions as perm
import server

STRICT_ROLES = True
T = "zzco"


def tok(uid, username, role):
    return {"Authorization": "Bearer " + auth_mod.create_token(uid, username, role)}


ADMIN, SALES, ACCTS, OTHER = tok("a1", "boss", "admin"), tok("s1", "sales", "user"), tok("c1", "accts", "accountant"), tok("o1", "oc", "admin")
NONE = {"view": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False}
VIEW = {**NONE, "view": True}
VCE = {**NONE, "view": True, "create": True, "edit": True}

ROLE = {"id": "r1", "name": "ZZ Sales", "permissions": [{"module": "leads", **VCE, "scope": "own"}]}
SET_STOCK = {"id": "p1", "name": "ZZ Stock viewer", "kind": "permission_set",
             "permissions": [{"module": "inventory", **VIEW, "scope": "all"}, {"module": "leads", **VIEW, "scope": "all"}],
             "special": ["view_cost"]}
SET_OFF = {"id": "p2", "name": "ZZ Off", "kind": "permission_set", "active": False,
           "permissions": [{"module": "cashbook", **VIEW, "scope": "all"}]}


# ---- pure rules ----

def test_a_permission_set_adds_actions_and_widens_scope():
    roles = [ROLE, SET_STOCK]
    u = {"id": "u", "role": "user", "role_id": "r1", "permission_set_ids": ["p1"]}
    assert perm.can(u, roles, "inventory", "view")
    assert not perm.can(u, roles, "inventory", "edit")
    assert perm.can(u, roles, "leads", "create")              # from the Role
    assert perm.scope_for(u, roles, "leads") == "all"          # the set's wider scope wins
    assert perm.scope_for({**u, "permission_set_ids": []}, roles, "leads") == "own"


def test_a_permission_set_never_takes_away():
    narrow = {"id": "p3", "name": "ZZ narrow", "kind": "permission_set", "permissions": [{"module": "leads", **VIEW, "scope": "own"}]}
    wide_role = {"id": "r2", "name": "R", "permissions": [{"module": "leads", **VCE, "scope": "all"}]}
    u = {"role": "user", "role_id": "r2", "permission_set_ids": ["p3"]}
    assert perm.scope_for(u, [wide_role, narrow], "leads") == "all"
    assert perm.can(u, [wide_role, narrow], "leads", "edit")


def test_switched_off_sets_and_sets_without_a_role_grant_nothing():
    roles = [ROLE, SET_STOCK, SET_OFF]
    assert not perm.can({"role": "user", "role_id": "r1", "permission_set_ids": ["p2"]}, roles, "cashbook", "view")
    assert not perm.can({"role": "user", "role_id": "", "permission_set_ids": ["p1"]}, roles, "inventory", "view")
    assert not perm.can({"role": "user", "role_id": "gone", "permission_set_ids": ["p1"]}, roles, "inventory", "view")


def test_a_permission_set_is_never_anyones_role():
    assert perm.find_role([SET_STOCK], "p1") is None
    assert not perm.can({"role": "user", "role_id": "p1"}, [SET_STOCK], "inventory", "view")
    assert not perm.has_valid_role({"role": "user", "role_id": "p1"}, [SET_STOCK])


def test_special_access_keeps_what_accounts_had_and_adds_from_roles_and_sets():
    assert perm.special_access({"role": "admin"}) == frozenset(perm.SPECIAL_ACCESS)
    assert perm.special_access({"role": "accountant"}) == (frozenset(perm.SPECIAL_ACCESS) - perm.GUARDED_SPECIAL
                                                           - {"convert_quotes", "amend_sales", "view_company_analytics"})
    # the old tick shows no landing prices; it keeps the catalogue work it opened
    assert perm.special_access({"role": "user", "can_view_cost": True}) == {"manage_catalogue"}
    assert perm.special_access({"role": "user"}) == frozenset()
    u = {"role": "user", "role_id": "r1", "permission_set_ids": ["p1"]}
    assert perm.special_access(u, [ROLE, SET_STOCK]) == {"view_cost"}
    role_with = {**ROLE, "special": ["run_payroll", "not-a-thing"]}
    assert perm.special_access({"role": "user", "role_id": "r1"}, [role_with]) == {"run_payroll"}
    assert perm.special_access({"role": "admin", "active": False}) == frozenset()


def test_the_review_names_sets_and_special_access():
    people = {p["id"]: p for p in ar.review(
        [{"id": "u1", "name": "ZZ One", "role_id": "r1", "permission_set_ids": ["p1", "p2"]},
         {"id": "u2", "name": "ZZ Two", "role_id": "p1"}], [ROLE, SET_STOCK, SET_OFF], [])}
    one = people["u1"]
    assert [s["name"] for s in one["permission_sets"]] == ["ZZ Stock viewer", "ZZ Off"]
    assert one["special"] == ["view_cost"]
    assert any(o["module"] == "inventory" and o["from_sets"] == ["ZZ Stock viewer"] for o in one["opens"])
    assert any("switched off" in x for x in one["problems"])
    assert any("permission set, not a Role" in x for x in people["u2"]["problems"])


def test_landing_prices_and_cash_come_only_from_a_permission_set():
    role = {**ROLE, "special": ["view_cost", "view_cash", "split_payments", "run_payroll"]}
    promoters = {**SET_STOCK, "id": "p9", "name": "ZZ Landing prices and cash", "special": sorted(perm.GUARDED_SPECIAL)}
    in_role = {"role": "user", "role_id": "r1"}
    # a Role's guarded ticks count for nothing; its landing-price tick keeps catalogue work only
    assert perm.special_access(in_role, [role]) == {"run_payroll", "manage_catalogue"}
    promoter = {"role": "user", "role_id": "r1", "permission_set_ids": ["p9"]}
    assert perm.special_access(promoter, [ROLE, promoters]) >= perm.GUARDED_SPECIAL
    acct = {"role": "accountant", "role_id": "r1", "permission_set_ids": ["p9"]}
    assert perm.GUARDED_SPECIAL <= perm.special_access(acct, [ROLE, promoters])     # an administrator can give it back


def test_the_guarded_report_lists_who_sees_and_what_no_longer_counts():
    role = {**ROLE, "name": "ZZ Manager", "special": ["view_cost"]}
    promoters = {**SET_STOCK, "id": "p9", "name": "ZZ Landing prices and cash", "special": sorted(perm.GUARDED_SPECIAL)}
    users = [{"id": "a", "name": "Boss", "role": "admin"},
             {"id": "k", "name": "Kiran", "role": "user", "role_id": "r1", "permission_set_ids": ["p9"]},
             {"id": "m", "name": "Manager", "role": "user", "role_id": "r1", "can_view_cost": True},
             {"id": "c", "name": "Accounts", "role": "accountant", "role_id": "r1"},
             {"id": "x", "name": "Gone", "role": "user", "role_id": "r1", "permission_set_ids": ["p9"], "active": False}]
    out = perm.guarded_report(users, [role, promoters])
    assert [h["name"] for h in out["holders"]] == ["Boss", "Kiran"]
    assert out["holders"][1]["via"] == ["ZZ Landing prices and cash"]
    assert out["stale"] == {"roles": ["ZZ Manager"], "ticks": ["Manager"], "accountants": ["Accounts"]}


# ---- through the API ----

@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["permission_sets"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "ZZ Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "sales", "name": "ZZ Sales", "role": "user", "role_id": "r1"},
            {"id": "c1", "tenant_id": T, "username": "accts", "name": "ZZ Accts", "role": "accountant", "role_id": ""},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.roles.insert_many([
            {**ROLE, "tenant_id": T, "active": True},
            {**SET_STOCK, "tenant_id": T, "active": True},
            {"id": "x1", "tenant_id": "othercorp", "name": "OC set", "kind": "permission_set", "active": True, "permissions": []}])
        await db.inventory.insert_one({"id": "i1", "tenant_id": T, "division": "Furniture", "name": "ZZ Chair",
                                       "sku": "ZZ-1", "qty": 2, "mrp": 1000, "cost": 400})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _stock(client, headers):
    r = client.get("/api/inventory", headers=headers)
    assert r.status_code == 200, r.text
    rows = r.json()
    rows = rows.get("items", rows) if isinstance(rows, dict) else rows
    return next(x for x in rows if x["id"] == "i1")


def test_giving_a_set_opens_stock_and_landing_price_and_taking_it_away_closes_them(api):
    client, _ = api
    assert client.get("/api/inventory", headers=SALES).status_code == 403
    r = client.post("/api/admin/access/permission-sets/assign", headers=ADMIN, json={"user_ids": ["s1"], "set_id": "p1"})
    assert r.status_code == 200 and r.json()["changed"] == 1
    me = client.get("/api/auth/me", headers=SALES).json()
    assert me["special_access"] == ["view_cost"]
    assert _stock(client, SALES).get("cost") == 400
    client.post("/api/admin/access/permission-sets/assign", headers=ADMIN, json={"user_ids": ["s1"], "set_id": "p1", "remove": True})
    assert client.get("/api/inventory", headers=SALES).status_code == 403
    assert client.get("/api/auth/me", headers=SALES).json()["special_access"] == []


def test_the_accountant_keeps_everything_it_had(api):
    client, _ = api
    # Everything it had; "Convert quotations to sales" came later and is given by a Role, not the account type.
    # Landing prices and cash (GUARDED_SPECIAL) came off on Dec 16 2026; catalogue work stays without the prices.
    assert set(client.get("/api/auth/me", headers=ACCTS).json()["special_access"]) == \
        set(perm.SPECIAL_ACCESS) - {"convert_quotes", "amend_sales", "view_company_analytics"} - perm.GUARDED_SPECIAL


def test_a_stored_special_access_on_the_account_counts_for_nothing(api):
    client, db = api
    asyncio.run(db.users.update_one({"id": "s1"}, {"$set": {"special_access": list(perm.SPECIAL_ACCESS)}}))
    assert client.get("/api/auth/me", headers=SALES).json()["special_access"] == []


def test_a_set_cannot_be_a_role_and_another_companys_set_cannot_be_given(api):
    client, _ = api
    r = client.put("/api/auth/users/s1", headers=ADMIN, json={"role_id": "p1"})
    assert r.status_code == 400 and "permission set" in r.json()["detail"]
    r = client.put("/api/auth/users/s1", headers=ADMIN, json={"permission_set_ids": ["x1"]})
    assert r.status_code == 400
    assert client.post("/api/admin/access/permission-sets/assign", headers=ADMIN,
                       json={"user_ids": ["s1"], "set_id": "x1"}).status_code == 404
    r = client.put("/api/auth/users/s1", headers=ADMIN, json={"permission_set_ids": ["p1", "p1"]})
    assert r.status_code == 200 and r.json()["permission_set_ids"] == ["p1"]


def test_only_an_administrator_gives_sets_or_edits_them(api):
    client, _ = api
    assert client.post("/api/admin/access/permission-sets/assign", headers=SALES,
                       json={"user_ids": ["s1"], "set_id": "p1"}).status_code == 403
    assert client.put("/api/roles/p1", headers=SALES, json={"name": "x"}).status_code == 403


def test_making_a_set_keeps_its_kind_and_cleans_special_access(api):
    client, _ = api
    r = client.post("/api/roles", headers=ADMIN, json={"name": "ZZ Payroll", "kind": "permission_set",
                                                       "special": ["run_payroll", "bogus"], "permissions": []})
    assert r.status_code in (200, 201), r.text
    made = r.json()
    assert made["kind"] == "permission_set" and made["special"] == ["run_payroll"]
    r = client.put(f"/api/roles/{made['id']}", headers=ADMIN, json={"name": "ZZ Payroll", "kind": "role"})
    assert r.status_code == 200 and r.json()["kind"] == "permission_set"
    assert client.post("/api/roles", headers=ADMIN, json={"name": "ZZ div", "kind": "permission_set",
                                                          "divisions": ["Furniture"]}).status_code == 400


def test_deleting_a_set_takes_it_from_everyone(api):
    client, db = api
    client.put("/api/auth/users/s1", headers=ADMIN, json={"permission_set_ids": ["p1"]})
    assert client.delete("/api/roles/p1", headers=ADMIN).status_code == 200
    assert asyncio.run(db.users.find_one({"id": "s1"}))["permission_set_ids"] == []


def test_the_catalogue_lists_modules_and_special_access(api):
    client, _ = api
    body = client.get("/api/access/catalog", headers=SALES).json()
    assert {m["id"] for m in body["modules"]} == set(server.ROLE_MODULES)
    assert [s["id"] for s in body["special"]] == list(perm.SPECIAL_ACCESS)


def test_a_backup_puts_a_set_and_special_access_back_as_they_were(api):
    client, db = api
    client.put("/api/roles/r1", headers=ADMIN, json={"name": "ZZ Sales", "special": ["view_supplier_names"]})
    client.put("/api/auth/users/s1", headers=ADMIN, json={"permission_set_ids": ["p1"]})
    backup = client.post("/api/admin/access/backups", headers=ADMIN, json={"reason": "zz"}).json()
    client.put("/api/roles/r1", headers=ADMIN, json={"name": "ZZ Sales", "special": []})
    assert client.delete("/api/roles/p1", headers=ADMIN).status_code == 200
    r = client.post(f"/api/admin/access/backups/{backup['id']}/restore", headers=ADMIN)
    assert r.status_code == 200, r.text
    roles = {x["id"]: x for x in asyncio.run(db.roles.find({"tenant_id": T}, {"_id": 0}).to_list(50))}
    assert roles["p1"]["kind"] == "permission_set" and roles["p1"]["special"] == ["view_cost"]
    assert roles["r1"]["special"] == ["view_supplier_names"]
    assert asyncio.run(db.users.find_one({"id": "s1"}))["permission_set_ids"] == ["p1"]
    assert "view_cost" in client.get("/api/auth/me", headers=SALES).json()["special_access"]
