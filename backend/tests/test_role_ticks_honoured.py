"""Role ticks the server honours (docs/ROLE_ACCESS.md "Role ticks the server honours"). Synthetic data only.

Quotations "approve" signs off a discount and Projects "delete" deletes a project. Both used to be administrator-only
whatever the Role said, so ticking them did nothing. Now the tick decides, within the person's scope, and nobody but an
administrator approves a quotation they own."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import auth as auth_mod
import operations as ops
import server

T = "zzticks"
NOW = "2026-12-01T00:00:00+00:00"


def tok(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth_mod.create_token(uid, username, role)}


ADMIN, MGR, REP, VIEWER = tok("a1", "boss", "admin"), tok("m1", "mgr"), tok("r1", "rep"), tok("v1", "viewer")


def _perm(module, scope="all", **acts):
    base = {"view": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False}
    return {"module": module, **base, **acts, "scope": scope}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["role_ticks"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")

    async def seed():
        def u(uid, username, role="user", **x):
            return {"id": uid, "tenant_id": T, "username": username, "name": username.title(), "role": role,
                    "created_at": NOW, **x}
        await db.users.insert_many([u("a1", "boss", "admin"), u("m1", "mgr", role_id="rm"),
                                    u("r1", "rep", role_id="rs"), u("v1", "viewer", role_id="rv")])
        await db.roles.insert_many([
            {"id": "rm", "tenant_id": T, "name": "ZZ Approver", "active": True, "permissions": [
                _perm("quotes", create=True, edit=True, approve=True), _perm("projects", edit=True, delete=True)]},
            {"id": "rs", "tenant_id": T, "name": "ZZ Rep", "active": True, "permissions": [
                _perm("quotes", "own", create=True, edit=True), _perm("projects", "own", edit=True)]},
            {"id": "rv", "tenant_id": T, "name": "ZZ Viewer", "active": True, "permissions": [
                _perm("quotes", approve=True, scope="own"), _perm("projects")]},
        ])
        for qid, owner, owner_id in (("q-rep", "Rep", "r1"), ("q-mgr", "Mgr", "m1")):
            await db.quotes.insert_one({"id": qid, "tenant_id": T, "quote_no": f"ZZQ-{qid}", "date": "2026-12-01",
                                        "customer": "ZZ Delta", "phone": "9000000091", "division": "Furniture",
                                        "by_user": owner, "by_user_id": owner_id, "approval": "pending",
                                        "discount": 30000, "subtotal": 100000, "created_at": NOW})
        for pid in ("p1", "p2"):
            await db.projects.insert_one({"id": pid, "tenant_id": T, "project_no": f"ZZP-{pid}", "customer": "ZZ Delta",
                                          "division": "Furniture", "milestones": ops.division_milestones("Furniture"),
                                          "created_at": NOW, "lead_id": "", "sale_id": ""})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _reject(client, headers, qid):
    return client.post(f"/api/quotes/{qid}/approve", headers=headers, json={"approved": False})


def test_quotations_approve_tick_signs_off_a_discount(api):
    client, db = api
    r = _reject(client, MGR, "q-rep")
    assert r.status_code == 200, r.text
    assert asyncio.run(db.quotes.find_one({"id": "q-rep"}))["approval"] == "rejected"


def test_nobody_but_an_admin_approves_their_own_quotation(api):
    client, _ = api
    r = _reject(client, MGR, "q-mgr")
    assert r.status_code == 403 and "someone else" in r.json()["detail"]
    assert _reject(client, ADMIN, "q-mgr").status_code == 200


def test_without_the_tick_approval_is_refused(api):
    client, _ = api
    assert _reject(client, REP, "q-rep").status_code == 403


def test_approve_stays_inside_the_persons_scope(api):
    client, _ = api
    # The viewer ticks approve but sees only their own quotations: someone else's reads as not found.
    assert _reject(client, VIEWER, "q-rep").status_code == 404


def test_projects_delete_tick_deletes_a_project(api):
    client, db = api
    assert client.delete("/api/projects/p1", headers=REP).status_code == 403
    assert client.delete("/api/projects/p1", headers=VIEWER).status_code == 403
    r = client.delete("/api/projects/p1", headers=MGR)
    assert r.status_code == 200, r.text
    assert asyncio.run(db.projects.find_one({"id": "p1"})) is None
    assert asyncio.run(db.recycle_bin.count_documents({"collection": "projects", "record_id": "p1"})) == 1
    assert client.delete("/api/projects/p2", headers=ADMIN).status_code == 200


def test_project_with_children_is_still_refused_for_everyone(api):
    client, db = api
    asyncio.run(db.invoices.insert_one({"id": "i1", "tenant_id": T, "project_id": "p1", "invoice_no": "ZZ/1"}))
    assert client.delete("/api/projects/p1", headers=MGR).status_code == 409
    assert client.delete("/api/projects/p1", headers=ADMIN).status_code == 409
