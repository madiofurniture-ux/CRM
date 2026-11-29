"""Convert to sale for the Sales Manager (docs/ROLE_ACCESS.md "Convert quotations to sales"). Synthetic data only.

POST /convert/quote-to-sale was administrator-only, so a Sales Manager saw the button greyed out. It is now a
Salesforce-style custom permission, special access "convert_quotes", ticked on a Role or a permission set; the
Sales Manager Role is given it once at start-up. Nobody else's access changes."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import auth as auth_mod
import permissions as perm
import role_access
import server

STRICT_ROLES = True
T = "zzconv"
NOW = "2026-11-01T00:00:00+00:00"
ALL = {"view": True, "create": True, "edit": True, "delete": False, "approve": True, "export": False}
SALES_MODULES = ("leads", "customers", "quotes", "sales", "projects")


def tok(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth_mod.create_token(uid, username, role)}


ADMIN, MGR, REP, ACCTS = tok("a1", "boss", "admin"), tok("m1", "mgr"), tok("r1", "rep"), tok("c1", "accts", "accountant")


def _role(rid, name, scope, **extra):
    return {"id": rid, "tenant_id": T, "name": name, "active": True,
            "permissions": [{"module": m, **ALL, "scope": scope} for m in SALES_MODULES], **extra}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["convert_quotes"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")

    async def seed():
        def u(uid, username, role="user", **x):
            return {"id": uid, "tenant_id": T, "username": username, "name": username.title(), "role": role,
                    "created_at": NOW, **x}
        await db.users.insert_many([
            u("a1", "boss", "admin"), u("m1", "mgr", role_id="rm"), u("r1", "rep", role_id="rs"),
            u("c1", "accts", "accountant")])
        await db.roles.insert_many([
            _role("rm", "Sales Manager", "all"),
            _role("rs", "Salesperson", "own"),
            _role("rmg", "Manager", "all"),
            {"id": "ps", "tenant_id": T, "name": "Sales Manager", "kind": "permission_set", "active": True,
             "permissions": []},
            _role("other", "Sales Manager", "all", tenant_id="othercorp")])
    asyncio.run(seed())
    with TestClient(server.app) as client:          # start-up gives the Sales Manager Role the access
        yield client, db


def _quote(client, headers, no, by=None):
    body = {"quote_no": no, "date": "2026-11-01", "customer": "ZZ Gamma", "phone": "9988776655",
            "division": "Furniture", "subtotal": 100000, "discount": 0, "value": 100000}
    r = client.post("/api/quotes", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _special(db, rid, tid=T):
    return asyncio.run(db.roles.find_one({"id": rid, "tenant_id": tid})).get("special") or []


# ---- start-up grant ----

def test_start_up_gives_only_the_sales_manager_role_convert_quotes(api):
    _, db = api
    assert _special(db, "rm") == ["convert_quotes"]
    assert _special(db, "other", "othercorp") == ["convert_quotes"]      # its own company's Sales Manager
    assert _special(db, "rs") == []                                       # Salesperson: unchanged
    assert _special(db, "rmg") == []                                      # plain "Manager": unchanged
    assert _special(db, "ps") == []                                       # a permission set is never touched


def test_the_grant_runs_once_so_an_admins_untick_stays(api):
    _, db = api
    asyncio.run(db.roles.update_one({"id": "rm"}, {"$set": {"special": []}}))
    assert asyncio.run(server.grant_sales_manager_convert_quotes()) == {}
    assert _special(db, "rm") == []


def test_only_the_role_named_sales_manager_matches():
    assert role_access.is_sales_manager_role("Sales Manager")
    assert role_access.is_sales_manager_role("sales  manager")
    assert not role_access.is_sales_manager_role("Manager")
    assert not role_access.is_sales_manager_role("Salesperson")


# ---- the route ----

def test_a_sales_manager_converts_a_quotation(api):
    client, db = api
    me = client.get("/api/auth/me", headers=MGR).json()
    assert "convert_quotes" in me["special_access"]
    q = _quote(client, MGR, "ZQ-1")
    r = client.post(f"/api/convert/quote-to-sale/{q['id']}", headers=MGR)
    assert r.status_code == 200, r.text
    assert r.json()["quote_id"] == q["id"]
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"], "tenant_id": T})) == 1


def test_a_salesperson_and_the_accountant_still_cannot_convert(api):
    client, db = api
    q = _quote(client, REP, "ZQ-2")
    assert client.post(f"/api/convert/quote-to-sale/{q['id']}", headers=REP).status_code == 403
    assert client.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ACCTS).status_code == 403
    assert "convert_quotes" not in client.get("/api/auth/me", headers=ACCTS).json()["special_access"]
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 0


def test_the_access_on_a_permission_set_works_too(api):
    client, db = api
    asyncio.run(db.roles.insert_one({"id": "pc", "tenant_id": T, "name": "ZZ Closer", "kind": "permission_set",
                                     "active": True, "permissions": [], "special": ["convert_quotes"]}))
    asyncio.run(db.users.update_one({"id": "r1"}, {"$set": {"permission_set_ids": ["pc"]}}))
    q = _quote(client, REP, "ZQ-3")
    assert client.post(f"/api/convert/quote-to-sale/{q['id']}", headers=REP).status_code == 200


def test_the_access_converts_only_quotations_the_person_can_see(api):
    client, db = api
    asyncio.run(db.roles.update_one({"id": "rs"}, {"$set": {"special": ["convert_quotes"]}}))
    q = _quote(client, ADMIN, "ZQ-4")                # the boss's own quote: outside the salesperson's "own" scope
    assert client.post(f"/api/convert/quote-to-sale/{q['id']}", headers=REP).status_code == 404
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 0


def test_a_discount_awaiting_approval_still_needs_the_admin(api):
    client, db = api
    r = client.post("/api/quotes", headers=MGR, json={"quote_no": "ZQ-5", "date": "2026-11-01", "customer": "ZZ Delta",
                                                      "phone": "9988776655", "division": "Furniture",
                                                      "subtotal": 1000000, "discount": 400000, "value": 600000})
    q = r.json()
    assert q["approval"] == "pending"
    r = client.post(f"/api/convert/quote-to-sale/{q['id']}", headers=MGR)
    assert r.status_code == 400 and "approval" in r.json()["detail"].lower()


def test_an_admin_converts_as_before(api):
    client, _ = api
    q = _quote(client, ADMIN, "ZQ-6")
    assert client.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ADMIN).status_code == 200


def test_a_new_company_seeds_its_sales_manager_with_the_access():
    seeded = next(r for r in server.DEFAULT_ROLES if r["name"] == "Sales Manager")
    assert seeded.get("special") == ["convert_quotes"]
    assert all(not r.get("special") for r in server.DEFAULT_ROLES if r["name"] != "Sales Manager")
    assert "convert_quotes" in perm.SPECIAL_ACCESS
