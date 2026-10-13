"""DELETE /api/quote-lines/{id} used to ignore scope entirely for a Role limited to its own/
team's quotes. make_crud's generic delete route only narrows by `owner_field`, and quote_lines
carries no owner field of its own — a line's ownership lives on its *parent quote*'s `by_user` —
so a Role granted quotes:delete at scope "own"/"team" (not "all", which the Role Manager
explicitly allows configuring) could delete a line off ANYONE's quote in the tenant.

normalize_quote_line already enforces this same ownership rule, but only on create/update, never
on delete. Fixed with a `delete_guard` hook on make_crud that runs the identical check right
before the row is actually removed.

HTTP-level, real app, in-memory database, synthetic data."""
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
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
STRICT_ROLES = True


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _user(uid, username, role="user", **extra):
    return {"id": uid, "tenant_id": TENANT, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": None, "created_at": NOW, **extra}


async def _seed(db):
    await db.users.insert_many([
        _user("u-boss", "boss", "admin"),
        # A custom Role an admin could configure today: quotes delete, but scoped to "own" —
        # exactly the configuration the bug needed and no default seeded role has.
        _user("u-rep", "rep", role_id="role-rep", name="Rep One"),
        _user("u-other", "other", role_id="role-rep", name="Someone Else"),
    ])
    await db.roles.insert_one({"id": "role-rep", "tenant_id": TENANT, "name": "rep",
                              "permissions": [grant("quotes", "view", "create", "edit", "delete", scope="own")]})
    await db.quotes.insert_many([
        {"id": "q-mine", "tenant_id": TENANT, "quote_no": "AF-1", "date": "2026-10-01",
         "customer": "Acme", "by_user": "Rep One", "created_at": NOW},
        {"id": "q-theirs", "tenant_id": TENANT, "quote_no": "AF-2", "date": "2026-10-01",
         "customer": "Beta", "by_user": "Someone Else", "created_at": NOW},
    ])
    await db.quote_lines.insert_many([
        {"id": "ql-mine", "tenant_id": TENANT, "quote_id": "q-mine", "version": 1,
         "description": "Table", "qty": 1, "rate": 1000, "created_at": NOW},
        {"id": "ql-theirs", "tenant_id": TENANT, "quote_id": "q-theirs", "version": 1,
         "description": "Chair", "qty": 1, "rate": 500, "created_at": NOW},
    ])


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["quote_line_delete_scope"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _h(uid, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, uid, role)}


def test_a_role_scoped_to_own_quotes_cannot_delete_another_users_line(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-theirs", headers=_h("u-rep"))
    assert r.status_code == 404, r.text                          # looks absent, not forbidden — same as any out-of-scope record
    assert asyncio.run(db.quote_lines.count_documents({"id": "ql-theirs"})) == 1   # nothing was deleted


def test_the_same_role_can_still_delete_its_own_line(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-mine", headers=_h("u-rep"))
    assert r.status_code == 200, r.text
    assert asyncio.run(db.quote_lines.count_documents({"id": "ql-mine"})) == 0


def test_an_admin_is_unaffected(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-theirs", headers=_h("u-boss", "admin"))
    assert r.status_code == 200, r.text
    assert asyncio.run(db.quote_lines.count_documents({"id": "ql-theirs"})) == 0
