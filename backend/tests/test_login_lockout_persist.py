"""The per-account login lockout survives a restart (the in-memory counters are lost; Mongo keeps the count)."""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import auth
import server

TENANT = server.DEFAULT_TENANT


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["login_lockout"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    server._login_fails.clear()
    server._login_fails_by_user.clear()
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": TENANT, "username": "boss", "name": "Boss",
                                     "role": "admin", "pin_hash": auth.hash_pin("4321"), "icon": "BO",
                                     "color": "#333333", "pages": None, "created_at": "2026-01-01T00:00:00+00:00"}))
    return TestClient(server.app), db


def _login(client, pin, ip):
    return client.post("/api/auth/login", json={"username": "boss", "pin": pin}, headers={"X-Forwarded-For": ip})


def _restart():
    server._login_fails.clear()
    server._login_fails_by_user.clear()


def test_lockout_survives_a_restart_and_a_new_ip(api):
    client, db = api
    for i in range(server.LOGIN_MAX_ATTEMPTS):
        assert _login(client, "0000", f"10.0.0.{i}").status_code == 401
    _restart()
    r = _login(client, "4321", "10.9.9.9")                 # right PIN, fresh process, fresh IP: still locked
    assert r.status_code == 429
    row = asyncio.run(db.login_throttle.find_one({"_id": "boss"}))
    assert row["count"] == server.LOGIN_MAX_ATTEMPTS and row["expires_at"]


def test_counts_add_up_across_restarts_and_a_good_pin_clears_them(api):
    client, db = api
    for _ in range(2):
        assert _login(client, "0000", "10.0.0.1").status_code == 401
    _restart()
    assert _login(client, "0000", "10.0.0.2").status_code == 401
    assert asyncio.run(db.login_throttle.find_one({"_id": "boss"}))["count"] == 3
    assert _login(client, "4321", "10.0.0.3").status_code == 200
    assert asyncio.run(db.login_throttle.find_one({"_id": "boss"})) is None


def test_an_expired_lockout_does_not_block(api):
    client, db = api
    asyncio.run(db.login_throttle.insert_one({"_id": "boss", "count": 99, "until": 1.0}))
    assert _login(client, "4321", "10.0.0.1").status_code == 200
