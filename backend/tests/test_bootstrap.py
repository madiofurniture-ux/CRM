"""GET /api/bootstrap (docs/PERFORMANCE.md "One page-load call"): the six reads the app shell makes on a page load,
in one answer, each equal to its own route's and never carrying another company's data."""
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
STRICT_PASSWORDS = True          # the real rule: a temporary password may only choose a new one
PARTS = {"user": "/api/auth/me", "tenant": "/api/tenants/me", "roles": "/api/roles",
         "business_profile": "/api/settings/business-profile", "guide": "/api/me/guide",
         "linked_accounts": "/api/auth/linked-accounts"}


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["bootstrap"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.tenants.insert_many([{"id": T, "name": "ZZ One", "status": "active"},
                                      {"id": "other", "name": "ZZ Other", "status": "active"}])
        await db.users.insert_many([
            {"id": "s1", "tenant_id": T, "username": "zzravi", "name": "ZZ Ravi", "role": "user", "role_id": "r1", "password_hash": "x",
             "linked_user_ids": ["o1"], "guide": {"done": ["lead"], "start_on_login": False, "tips": True}},
            {"id": "o1", "tenant_id": "other", "username": "zzravi2", "name": "ZZ Ravi", "role": "user",
             "password_hash": "x", "linked_user_ids": ["s1"]},
            {"id": "new", "tenant_id": T, "username": "zznew", "name": "ZZ New", "role": "user",
             "must_change_password": True}])
        await db.roles.insert_many([
            {"id": "r1", "tenant_id": T, "name": "ZZ Sales", "permissions": [], "active": True},
            {"id": "r9", "tenant_id": "other", "name": "ZZ Secret Role", "permissions": [], "active": True}])
        await db.business_profiles.insert_many([
            {"tenant_id": T, "legal_name": "ZZ One Pvt", "division_label": "Division"},
            {"tenant_id": "other", "legal_name": "ZZ Other Secret Pvt"}])
    asyncio.run(seed())
    return db, TestClient(server.app)


def hdr(uid, name):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, "user")}


def test_each_part_equals_its_own_route(world):
    _, c = world
    h = hdr("s1", "zzravi")
    separate = {k: c.get(path, headers=h).json() for k, path in PARTS.items()}   # first: /roles may seed
    r = c.get("/api/bootstrap", headers=h)
    assert r.status_code == 200
    boot = r.json()
    assert set(boot) == set(PARTS)
    for k in PARTS:
        assert boot[k] == separate[k], k
    assert boot["guide"] == {"done": ["lead"], "start_on_login": False, "tips": True}
    assert [a["user_id"] for a in boot["linked_accounts"]] == ["o1"]


def test_another_companys_data_is_never_in_it_and_no_secrets(world):
    _, c = world
    text = c.get("/api/bootstrap", headers=hdr("s1", "zzravi")).text
    assert "ZZ Secret Role" not in text and "ZZ Other Secret Pvt" not in text
    for secret in ("password_hash", "pin_hash"):
        assert secret not in text


def test_an_account_still_choosing_its_password_gets_only_its_profile(world):
    _, c = world
    h = hdr("new", "zznew")
    r = c.get("/api/bootstrap", headers=h)
    assert r.status_code == 200
    assert set(r.json()) == {"user"} and r.json()["user"]["must_set_password"] is True
    assert c.get("/api/roles", headers=h).status_code == 403          # the separate routes still refuse it


def test_it_needs_a_sign_in(world):
    _, c = world
    assert c.get("/api/bootstrap").status_code in (401, 403)
