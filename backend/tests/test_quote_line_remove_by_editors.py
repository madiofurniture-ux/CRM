"""Anyone who may create or edit quotations may remove a row (line item) from one, without the separate
quotations Delete grant: removing a line is editing the quotation, as in Salesforce, where editing a Quote edits
its Quote Line Items. The Delete grant still decides whether a whole quotation can be deleted.

What stays: scope / divisions (a line off someone else's quotation reads as not found), lines of a quotation
that became an order or of an earlier version stay locked, and every removal is on the quotation's Activity.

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
OTHER = "zz-other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
STRICT_ROLES = True


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _user(uid, name, tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": uid, "name": name, "role": "user", "pin_hash": "x",
            "icon": "XX", "color": "#333333", "pages": None, "created_at": NOW, **extra}


def _quote(qid, by="Zz Editor", tenant=TENANT, version=1):
    return {"id": qid, "tenant_id": tenant, "quote_no": qid.upper(), "date": "2026-10-01", "customer": "ZZ Test",
            "by_user": by, "version": version, "created_at": NOW}


def _line(lid, qid, tenant=TENANT, version=1):
    return {"id": lid, "tenant_id": tenant, "quote_id": qid, "version": version, "description": "ZZ Chair",
            "qty": 2, "rate": 500, "created_at": NOW}


async def _seed(db):
    await db.users.insert_many([
        _user("u-editor", "Zz Editor", role_id="role-edit"),
        _user("u-maker", "Zz Maker", role_id="role-create"),
        _user("u-viewer", "Zz Viewer", role_id="role-view"),
        _user("u-own", "Zz Own", role_id="role-own"),
        _user("u-far", "Zz Far", tenant=OTHER, role_id="role-far"),
    ])
    await db.roles.insert_many([
        {"id": "role-edit", "tenant_id": TENANT, "name": "edit", "permissions": [grant("quotes", "view", "edit")]},
        {"id": "role-create", "tenant_id": TENANT, "name": "create",
         "permissions": [grant("quotes", "view", "create")]},
        {"id": "role-view", "tenant_id": TENANT, "name": "view", "permissions": [grant("quotes", "view")]},
        {"id": "role-own", "tenant_id": TENANT, "name": "own",
         "permissions": [grant("quotes", "view", "edit", scope="own")]},
        {"id": "role-far", "tenant_id": OTHER, "name": "far",
         "permissions": [grant("quotes", "view", "create", "edit", "delete")]},
    ])
    await db.quotes.insert_many([_quote("q-1"), _quote("q-2"), _quote("q-won"), _quote("q-v2", version=2)])
    await db.quote_lines.insert_many([
        _line("ql-1", "q-1"), _line("ql-1b", "q-1"), _line("ql-2", "q-2"), _line("ql-won", "q-won"),
        _line("ql-old", "q-v2", version=1),
    ])
    await db.sales.insert_one({"id": "s-1", "tenant_id": TENANT, "sale_no": "SO-1", "quote_id": "q-won",
                               "created_at": NOW})


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["quote_line_remove_by_editors"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _h(uid, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, uid, role)}


def _left(db, lid):
    return asyncio.run(db.quote_lines.count_documents({"id": lid}))


def test_an_editor_without_delete_can_remove_a_line_and_it_is_logged(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-1", headers=_h("u-editor"))
    assert r.status_code == 200, r.text
    assert _left(db, "ql-1") == 0
    quote = asyncio.run(db.quotes.find_one({"id": "q-1"}))
    assert any(e.get("text", "").startswith("Removed ZZ Chair") and e.get("by") == "Zz Editor"
               for e in quote.get("log") or [])
    assert asyncio.run(db.activities.count_documents(
        {"entity": "quote", "entity_id": "q-1", "action": "line_delete", "by_id": "u-editor"})) == 1


def test_a_creator_without_edit_or_delete_can_remove_a_line(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-2", headers=_h("u-maker"))
    assert r.status_code == 200, r.text
    assert _left(db, "ql-2") == 0


def test_view_only_is_still_refused(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-1b", headers=_h("u-viewer"))
    assert r.status_code == 403, r.text
    assert _left(db, "ql-1b") == 1


def test_the_quotation_itself_still_needs_the_delete_grant(world):
    client, db = world
    r = client.delete("/api/quotes/q-1", headers=_h("u-editor"))
    assert r.status_code == 403, r.text
    assert asyncio.run(db.quotes.count_documents({"id": "q-1"})) == 1


def test_scope_still_applies(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-1b", headers=_h("u-own"))      # q-1 belongs to Zz Editor
    assert r.status_code == 404, r.text
    assert _left(db, "ql-1b") == 1


def test_lines_of_a_quotation_that_became_an_order_stay_locked(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-won", headers=_h("u-editor"))
    assert r.status_code == 409, r.text
    assert _left(db, "ql-won") == 1


def test_lines_of_an_earlier_version_stay_locked(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-old", headers=_h("u-editor"))
    assert r.status_code == 409, r.text
    assert _left(db, "ql-old") == 1


def test_another_company_cannot_remove_the_line(world):
    client, db = world
    r = client.delete("/api/quote-lines/ql-1b", headers=_h("u-far"))
    assert r.status_code == 404, r.text
    assert _left(db, "ql-1b") == 1
