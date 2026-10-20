"""Unassigned leads are the team's pool: a Sales account with an "own" or "team" leads Role sees them (leads loaded
from MADIO's sheets name no salesperson, and a shared division login such as MF is never anyone's "Assigned to"),
can open and pick them up, but still never sees another rep's lead or another company's. HTTP-level, synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _user(uid, username, name, role="user", tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": name, "role": role, "pin_hash": "x",
            "icon": "XX", "color": "#333333", "pages": [], "created_at": NOW, **extra}


def _lead(lid, name, tenant=TENANT, **extra):
    return {"id": lid, "tenant_id": tenant, "date": "2026-10-01", "name": name, "phone": f"98765{lid[-5:]}",
            "source": "Referral", "stage": "New", "division": "Furniture", "created_at": NOW, **extra}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["lead_pool"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            _user("mf", "mf", "MF", role_id="r-own", shared_login=True),
            _user("rep", "priya", "Priya", role_id="r-own"),
        ])
        await db.roles.insert_one({"id": "r-own", "tenant_id": TENANT, "name": "Sales",
                                   "permissions": [grant("leads", "view", "create", "edit", scope="own")]})
        await db.leads.insert_many([
            _lead("L-00001", "Imported, no assignee"),                       # go-live sheet: no assigned_to at all
            _lead("L-00002", "Blank assignee", assigned_to=""),
            _lead("L-00003", "Priya's lead", assigned_to="Priya"),
            _lead("L-00004", "Other company", tenant="other-co"),
        ])
    asyncio.run(seed())
    return TestClient(server.app), db


def _do(client, uid, method, path, body=None):
    headers = {"Authorization": "Bearer " + auth.create_token(uid, uid, "user")}
    return client.request(method, path, headers=headers, **({"json": body} if body is not None else {}))


def test_shared_division_login_sees_the_unassigned_pool_but_not_a_reps_lead(world):
    client, _ = world
    r = _do(client, "mf", "GET", "/api/leads")
    assert r.status_code == 200
    assert {x["name"] for x in r.json()} == {"Imported, no assignee", "Blank assignee"}


def test_a_rep_sees_their_own_and_the_pool(world):
    client, _ = world
    assert {x["name"] for x in _do(client, "rep", "GET", "/api/leads").json()} == \
        {"Imported, no assignee", "Blank assignee", "Priya's lead"}


def test_picking_up_a_pool_lead_makes_it_theirs_and_takes_it_out_of_the_pool(world):
    client, db = world
    r = _do(client, "rep", "PUT", "/api/leads/L-00001", {**_lead("L-00001", "Imported, no assignee"), "assigned_to": "Priya"})
    assert r.status_code == 200, r.text
    assert {x["name"] for x in _do(client, "mf", "GET", "/api/leads").json()} == {"Blank assignee"}
    # Someone else's lead stays out of reach: listing, editing and the timeline all answer as if it didn't exist.
    assert _do(client, "mf", "PUT", "/api/leads/L-00003", _lead("L-00003", "x", assigned_to="MF")).status_code == 404
    assert _do(client, "mf", "POST", "/api/log/lead/L-00003", {"text": "hi"}).status_code == 404
    assert _do(client, "mf", "POST", "/api/log/lead/L-00002", {"text": "Called, interested"}).status_code == 200
