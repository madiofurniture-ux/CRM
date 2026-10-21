"""Changing someone's PIN ends the sessions they already have.

A PIN is changed because it leaked, a phone was lost, or someone left. Tokens last
seven days and used to survive the change, so the old PIN's holder stayed signed in
for a week. Now a token issued before the PIN last changed stops working at once;
one issued after it, and every account whose PIN never changed, are unaffected.

HTTP-level, real app, in-memory database, synthetic users."""
import asyncio
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

TENANT = server.DEFAULT_TENANT
PIN = "4321"


def _user(uid, username, role="user", **extra):
    return {"id": uid, "tenant_id": TENANT, "username": username, "name": username.title(), "role": role,
            "pin_hash": auth.hash_pin(PIN), "icon": "XX", "color": "#333333", "pages": None,
            "created_at": "2026-01-01T00:00:00+00:00", **extra}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["session_revocation"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    server._login_fails.clear()
    server._login_fails_by_user.clear()
    asyncio.run(db.users.insert_many([_user("a1", "boss", "admin"), _user("u1", "worker"),
                                      _user("u2", "other")]))
    return TestClient(server.app), db


def _login(client, username, pin=PIN):
    return client.post("/api/auth/login", json={"username": username, "pin": pin})


def _bearer(token):
    return {"Authorization": "Bearer " + token}


def _token_at(uid, username, issued_at):
    """A token as it would have been issued at `issued_at` (epoch seconds), or with no iat at all."""
    claims = {"sub": uid, "username": username, "role": "user", "exp": datetime.now(timezone.utc) + timedelta(days=7)}
    if issued_at is not None:
        claims["iat"] = int(issued_at)
    return jwt.encode(claims, auth._secret(), algorithm=auth.JWT_ALGORITHM)


def test_a_new_pin_ends_the_old_sessions(api):
    client, _ = api
    old = _login(client, "worker").json()["token"]
    boss = _bearer(_login(client, "boss").json()["token"])
    assert client.get("/api/auth/me", headers=_bearer(old)).status_code == 200

    time.sleep(1.1)                     # iat is in whole seconds
    assert client.put("/api/auth/users/u1", json={"pin": "9876"}, headers=boss).status_code == 200

    gone = client.get("/api/auth/me", headers=_bearer(old))
    assert gone.status_code == 401 and "sign in again" in gone.json()["detail"].lower()
    assert _login(client, "worker", PIN).status_code == 401                # the old PIN no longer works
    fresh = _login(client, "worker", "9876")
    assert fresh.status_code == 200
    assert client.get("/api/auth/me", headers=_bearer(fresh.json()["token"])).status_code == 200


def test_other_people_and_other_edits_do_not_sign_anyone_out(api):
    client, _ = api
    worker = _bearer(_login(client, "worker").json()["token"])
    other = _bearer(_login(client, "other").json()["token"])
    boss = _bearer(_login(client, "boss").json()["token"])
    time.sleep(1.1)
    assert client.put("/api/auth/users/u2", json={"pin": "1111"}, headers=boss).status_code == 200
    assert client.put("/api/auth/users/u1", json={"name": "Renamed"}, headers=boss).status_code == 200   # no PIN given
    assert client.get("/api/auth/me", headers=worker).status_code == 200
    assert client.get("/api/auth/me", headers=boss).status_code == 200            # the admin who changed it keeps theirs
    assert client.get("/api/auth/me", headers=other).status_code == 401           # only the one whose PIN changed


def test_tokens_from_before_this_existed_are_handled(api):
    client, db = api
    long_ago = time.time() - 3600
    no_iat = _bearer(_token_at("u1", "worker", None))
    assert client.get("/api/auth/me", headers=no_iat).status_code == 200          # PIN never changed: still fine
    asyncio.run(db.users.update_one({"id": "u1"}, {"$set": {"pin_changed_at": int(time.time())}}))
    assert client.get("/api/auth/me", headers=no_iat).status_code == 401          # PIN changed since: gone
    assert client.get("/api/auth/me", headers=_bearer(_token_at("u1", "worker", long_ago))).status_code == 401
    assert client.get("/api/auth/me", headers=_bearer(_token_at("u1", "worker", time.time()))).status_code == 200   # issued since


def test_login_tokens_carry_when_they_were_issued(api):
    client, _ = api
    claims = jwt.decode(_login(client, "worker").json()["token"], auth._secret(), algorithms=[auth.JWT_ALGORITHM])
    assert abs(claims["iat"] - time.time()) < 5
