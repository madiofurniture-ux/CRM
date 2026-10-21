"""A deactivated account is locked out of everything.

An admin deactivates someone in Role Manager (`active: false`) when they leave.
That has to end their access, not just hide some screens: they must not be able
to sign in, a token they already hold must stop working on the next request, and
a deactivated administrator must lose the admin routes too (permissions.can()
used to wave an admin through before it looked at `active`). Accounts created
before the flag existed have no `active` key and stay usable.

Everything runs over HTTP against the real app with an in-memory database and
synthetic users."""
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
PIN = "4321"


def _user(uid, username, role="user", **extra):
    return {"id": uid, "tenant_id": TENANT, "username": username, "name": username.title(), "role": role,
            "pin_hash": auth.hash_pin(PIN), "icon": "XX", "color": "#333333", "pages": None,
            "created_at": "2026-01-01T00:00:00+00:00", **extra}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["inactive_users"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    server._login_fails.clear()
    server._login_fails_by_user.clear()
    asyncio.run(db.users.insert_many([
        _user("a1", "boss", "admin"),
        _user("a2", "gone-admin", "admin", active=False),
        _user("u1", "worker"),
        _user("u2", "gone-worker", active=False),
        _user("u3", "legacy"),                       # no `active` key at all
    ]))
    return TestClient(server.app)


def login(api, username, pin=PIN):
    return api.post("/api/auth/login", json={"username": username, "pin": pin})


def bearer(uid, username, role):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


def test_a_deactivated_account_cannot_sign_in(api):
    for who in ("gone-worker", "gone-admin"):
        r = login(api, who)
        assert r.status_code == 403, (who, r.status_code, r.text)
        assert "deactivated" in r.json()["detail"].lower()
        assert "token" not in r.text
    # The wrong PIN still gets the same generic answer for everyone: a deactivated
    # account is only revealed to someone who knows its PIN (or password).
    for who in ("gone-worker", "worker", "nobody"):
        r = login(api, who, "0000")
        assert (r.status_code, r.json()["detail"]) == (401, "Invalid username or password"), who


def test_active_and_legacy_accounts_still_sign_in(api):
    for who in ("boss", "worker", "legacy"):
        r = login(api, who)
        assert r.status_code == 200 and r.json()["token"], (who, r.text)


def test_a_token_issued_before_deactivation_stops_working_at_once(api):
    token = login(api, "worker").json()["token"]
    headers = {"Authorization": "Bearer " + token}
    assert api.get("/api/auth/me", headers=headers).status_code == 200
    assert api.get("/api/leads", headers=headers).status_code == 200

    boss = {"Authorization": "Bearer " + login(api, "boss").json()["token"]}
    assert api.put("/api/auth/users/u1", json={"active": False}, headers=boss).status_code == 200
    for path in ("/api/auth/me", "/api/leads", "/api/vendors", "/api/staff"):
        r = api.get(path, headers=headers)
        assert r.status_code == 401, (path, r.status_code)
        assert "deactivated" in r.json()["detail"].lower()

    assert api.put("/api/auth/users/u1", json={"active": True}, headers=boss).status_code == 200
    assert api.get("/api/auth/me", headers=headers).status_code == 200      # reactivated: usable again


def test_a_deactivated_admin_loses_the_admin_routes(api):
    gone = bearer("a2", "gone-admin", "admin")
    for path in ("/api/auth/users", "/api/auth/me", "/api/leads"):
        assert api.get(path, headers=gone).status_code == 401, path
    assert api.put("/api/auth/users/u1", json={"role": "admin"}, headers=gone).status_code == 401
    assert api.get("/api/auth/users", headers=bearer("a1", "boss", "admin")).status_code == 200   # the live admin is fine


def test_a_deactivated_admin_is_denied_by_the_permission_engine_too():
    assert perm.can({"role": "admin", "active": False}, [], "leads", "view") is False
    assert perm.can({"role": "admin", "active": True}, [], "leads", "view") is True
    assert perm.can({"role": "admin"}, [], "leads", "view") is True        # legacy admin without the key


def test_the_login_screen_lists_nobody(api):
    # The profile tiles told anyone who opened the login screen which usernames to guess at; staff now
    # type their username or email (test_login_security). The route stays, empty, for older app copies.
    r = api.get("/api/auth/roles")
    assert r.status_code == 200 and r.json() == []


def test_authority_comes_from_the_database_not_the_token(api):
    # A token minted with role=admin for someone who is a plain user in the database
    # (e.g. demoted since) has no admin rights.
    stale = bearer("u1", "worker", "admin")
    assert api.get("/api/auth/users", headers=stale).status_code == 403
    assert api.get("/api/auth/me", headers=stale).json()["role"] == "user"


def test_missing_bad_and_expired_tokens_are_refused(api):
    assert api.get("/api/leads").status_code == 401
    assert api.get("/api/leads", headers={"Authorization": "Bearer not-a-token"}).status_code == 401
    assert api.get("/api/leads", headers={"Authorization": "Basic abc"}).status_code == 401
    gone = {"Authorization": "Bearer " + auth.create_token("no-such-user", "x", "admin")}
    assert api.get("/api/leads", headers=gone).status_code == 401
