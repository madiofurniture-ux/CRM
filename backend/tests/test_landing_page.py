"""Where a person lands after login is a per-account choice, not just whatever
Dashboard-or-not their Role works out to.

Role Manager's "Launch page" field (users.landing_page, a lib/nav.js page id such
as "leads") is set by an admin so they don't have to keep asking for a redirect
to be special-cased. It flows through create, update, login and /auth/me like any
other field on the user document; the frontend (ProtectedRoute) is what actually
honors it or falls back when the chosen page is no longer open to them.

Over HTTP against the real app, in-memory database."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

TENANT = server.DEFAULT_TENANT
NOW = "2026-10-01T00:00:00+00:00"


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["landing_page"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({
        "id": "u-boss", "tenant_id": TENANT, "username": "boss", "name": "Boss", "role": "admin",
        "pin_hash": auth.hash_pin("4321"), "icon": "XX", "color": "#333", "pages": None, "created_at": NOW,
    }))
    return TestClient(server.app), db


def _boss():
    return {"Authorization": "Bearer " + auth.create_token("u-boss", "boss", "admin")}


def test_a_new_user_can_be_given_a_launch_page(world):
    client, db = world
    r = client.post("/api/auth/users", headers=_boss(), json={
        "username": "gk", "name": "GK", "pin": "1234", "role": "user", "landing_page": "leads"})
    assert r.status_code == 200, r.text
    assert r.json()["landing_page"] == "leads"
    stored = asyncio.run(db.users.find_one({"username": "gk"}, {"_id": 0}))
    assert stored["landing_page"] == "leads"


def test_left_unset_it_defaults_to_empty_not_missing(world):
    client, _ = world
    r = client.post("/api/auth/users", headers=_boss(), json={
        "username": "gk2", "name": "GK2", "pin": "1234", "role": "user"})
    assert r.status_code == 200, r.text
    assert r.json()["landing_page"] == ""


def test_it_can_be_set_and_cleared_on_an_existing_user(world):
    client, db = world
    r = client.post("/api/auth/users", headers=_boss(), json={
        "username": "gk3", "name": "GK3", "pin": "1234", "role": "user"})
    uid = r.json()["id"]

    r = client.put(f"/api/auth/users/{uid}", headers=_boss(), json={"landing_page": "quotes"})
    assert r.status_code == 200, r.text
    assert r.json()["landing_page"] == "quotes"

    r = client.put(f"/api/auth/users/{uid}", headers=_boss(), json={"landing_page": ""})
    assert r.status_code == 200, r.text
    assert r.json()["landing_page"] == ""
    stored = asyncio.run(db.users.find_one({"id": uid}, {"_id": 0}))
    assert stored["landing_page"] == ""


def test_login_and_me_carry_it_through_for_the_frontend_to_act_on(world):
    client, _ = world
    client.post("/api/auth/users", headers=_boss(), json={
        "username": "gk4", "name": "GK4", "pin": "1234", "role": "user", "landing_page": "architects"})

    r = client.post("/api/auth/login", json={"username": "gk4", "pin": "1234"})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["landing_page"] == "architects"

    me = client.get("/api/auth/me", headers={"Authorization": "Bearer " + r.json()["token"]})
    assert me.json()["landing_page"] == "architects"


def test_a_pre_existing_account_with_no_field_at_all_still_logs_in_fine(world, monkeypatch):
    # Accounts created before this feature existed have no landing_page key in
    # Mongo at all — model_config extra="ignore" / the default must not break them.
    client, db = world
    asyncio.run(db.users.insert_one({
        "id": "u-old", "tenant_id": TENANT, "username": "old", "name": "Old Timer", "role": "user",
        "pin_hash": auth.hash_pin("4321"), "icon": "XX", "color": "#333", "pages": None, "created_at": NOW,
    }))
    r = client.post("/api/auth/login", json={"username": "old", "pin": "4321"})
    assert r.status_code == 200, r.text
    assert r.json()["user"].get("landing_page", "") == ""
