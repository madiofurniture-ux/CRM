"""A new quotation's "Prepared by" (by_user) is optional on the Quotations form and is left blank more often
than not. A Role-scoped (non-admin, scope "own") salesperson who does that used to get "Quote not found" while
the form tried to save their own line items: _form_lines_to_quote_lines (server.py) converts the form's
line_items into real quote_lines through the normal /quote-lines route, and normalize_quote_line scopes that
write to quotes whose by_user is in the creator's own/team owners — a blank by_user is never in that list (only
"leads" treats unassigned as in scope, UNASSIGNED_IN_SCOPE), so every line failed even though the quote had just
been created by that same person. Fixed by defaulting by_user to the creator on create (normalize_quote_template),
the same way Tasks default assigned_to. Over HTTP, same pattern as test_role_gates.py."""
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


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


async def _seed(db):
    role = {"id": "role-rep-own", "tenant_id": TENANT, "name": "rep-own",
            "permissions": [grant("quotes", "view", "create", "edit", scope="own")]}
    user = {"id": "u-rep", "tenant_id": TENANT, "username": "rep", "name": "Rep", "role": "user",
            "role_id": "role-rep-own", "pin_hash": "x", "icon": "RE", "color": "#333333", "pages": None,
            "created_at": NOW}
    await db.roles.insert_one(role)
    others = [{**user, "id": "u-asha", "username": "asha", "name": "Asha", "role_id": ""},
              {**user, "id": "u-gone", "username": "gone", "name": "Gone", "active": False}]
    await db.users.insert_one(user)
    await db.users.insert_many(others)


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["quote_prepared_by"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _headers():
    return {"Authorization": "Bearer " + auth.create_token("u-rep", "rep", "user")}


FORM_PAYLOAD = {
    "quote_no": "", "date": "2026-11-04", "customer": "ZZ Smoke Customer", "customer_id": "", "reference": "",
    "phone": "9000000097", "division": "Furniture", "by_user": "", "stage": "Quoted", "value": 0, "other": 0,
    "bank": 0, "mode": "Walk-in", "remarks": "", "terms": [],
    "line_items": [{"name": "Sofa", "unit_price": 45000, "qty": 1, "discount_pct": 0, "total_amount": 45000}],
}


def test_a_rep_scoped_to_their_own_quotes_can_create_one_with_blank_prepared_by(world):
    client, db = world
    r = client.post("/api/quotes", json=FORM_PAYLOAD, headers=_headers())
    assert r.status_code == 200, r.text
    quote = r.json()
    assert quote["by_user"] == "Rep"                              # defaulted to the creator, not left blank
    lines = asyncio.run(db.quote_lines.find({"quote_id": quote["id"]}).to_list(10))
    assert len(lines) == 1 and lines[0]["description"] == "Sofa"  # the form line actually saved, not dropped
    stored = asyncio.run(db.quotes.find_one({"id": quote["id"]}))
    assert stored["line_items"] == [] and stored["priced_by_lines"] is True   # converted, not left in the old shape


def test_prepared_by_is_not_overwritten_when_given(world):
    client, _db = world
    r = client.post("/api/quotes", json={**FORM_PAYLOAD, "by_user": "Someone Else", "line_items": []},
                     headers=_headers())
    assert r.status_code == 200, r.text
    assert r.json()["by_user"] == "Someone Else"


def test_prepared_by_is_never_forced_on_an_edit(world):
    client, db = world
    created = client.post("/api/quotes", json={**FORM_PAYLOAD, "line_items": []}, headers=_headers()).json()
    assert created["by_user"] == "Rep"
    r = client.put(f"/api/quotes/{created['id']}", json={**created, "by_user": ""}, headers=_headers())
    assert r.status_code == 200, r.text
    assert r.json()["by_user"] == ""                               # an edit can still clear it; only create defaults it


def _admin_headers():
    return {"Authorization": "Bearer " + auth.create_token("u-admin", "admin", "admin")}


@pytest.fixture()
def admin_world(world):
    client, db = world
    asyncio.run(db.users.insert_one({"id": "u-admin", "tenant_id": TENANT, "username": "admin", "name": "Admin",
                                     "role": "admin", "pin_hash": "x", "created_at": NOW}))
    return client, db


def test_prepared_by_can_be_changed_to_another_team_member(admin_world):
    client, db = admin_world
    created = client.post("/api/quotes", json={**FORM_PAYLOAD, "line_items": []}, headers=_headers()).json()
    r = client.put(f"/api/quotes/{created['id']}", json={"by_user": "Asha"}, headers=_admin_headers())
    assert r.status_code == 200, r.text
    assert r.json()["by_user"] == "Asha"
    assert asyncio.run(db.quotes.find_one({"id": created["id"]}))["by_user"] == "Asha"


def test_prepared_by_must_be_an_active_team_member(admin_world):
    client, _db = admin_world
    created = client.post("/api/quotes", json={**FORM_PAYLOAD, "line_items": []}, headers=_headers()).json()
    for name in ("Nobody Here", "Gone"):
        r = client.put(f"/api/quotes/{created['id']}", json={"by_user": name}, headers=_admin_headers())
        assert r.status_code == 400, r.text
        assert "active team member" in r.text


def test_an_unchanged_older_prepared_by_name_is_kept(admin_world):
    client, db = admin_world
    created = client.post("/api/quotes", json={**FORM_PAYLOAD, "by_user": "Old Staff", "line_items": []},
                          headers=_admin_headers()).json()
    r = client.put(f"/api/quotes/{created['id']}", json={**created, "remarks": "edited"}, headers=_admin_headers())
    assert r.status_code == 200, r.text
    assert r.json()["by_user"] == "Old Staff"


def test_a_rep_handing_a_quote_to_someone_else_keeps_its_form_lines(world):
    """Own-scope rep edits on the Quotations form, changes Prepared by and saves the lines in the same save: the lines
    are rebuilt after the owner moved, and must not be refused for being on someone else's quote (Codex P1, PR #71)."""
    client, db = world
    created = client.post("/api/quotes", json=FORM_PAYLOAD, headers=_headers()).json()
    item = {"name": "Sofa", "unit_price": 50000, "qty": 2, "discount_pct": 0, "total_amount": 100000}
    r = client.put(f"/api/quotes/{created['id']}", json={**created, "by_user": "Asha", "line_items": [item]},
                   headers=_headers())
    assert r.status_code == 200, r.text
    stored = asyncio.run(db.quotes.find_one({"id": created["id"]}))
    assert stored["by_user"] == "Asha"
    lines = asyncio.run(db.quote_lines.find({"quote_id": created["id"]}).to_list(10))
    assert len(lines) == 1 and lines[0]["qty"] == 2 and lines[0]["description"] == "Sofa"


def test_prepared_by_matches_a_name_saved_with_extra_spaces(admin_world):
    """jags, 2026-12-07: picking GK on a MAP quotation said "isn't an active team member". His account name carried
    a stray space; the Change owner dialog trims what it sends, so the exact lookup missed him. Now spacing and
    capitals don't matter, and the quotation keeps the account's own spelling (own scope compares names exactly)."""
    client, db = admin_world
    asyncio.run(db.users.insert_one({"id": "u-gk", "tenant_id": TENANT, "username": "gk", "name": "Ganesh  Kumar ",
                                     "role": "user", "role_id": "role-rep-own", "pin_hash": "x", "created_at": NOW}))
    created = client.post("/api/quotes", json={**FORM_PAYLOAD, "division": "MAP", "line_items": []},
                          headers=_admin_headers()).json()
    r = client.put(f"/api/quotes/{created['id']}", json={"by_user": "ganesh kumar"}, headers=_admin_headers())
    assert r.status_code == 200, r.text
    assert r.json()["by_user"] == "Ganesh  Kumar "


def test_prepared_by_ignores_the_persons_role_divisions(admin_world):
    """A person whose Role works only in Furniture can still be Prepared by on a MAP quotation."""
    client, db = admin_world
    asyncio.run(db.roles.update_one({"id": "role-rep-own"}, {"$set": {"divisions": ["Furniture"]}}))
    created = client.post("/api/quotes", json={**FORM_PAYLOAD, "division": "MAP", "line_items": []},
                          headers=_admin_headers()).json()
    r = client.put(f"/api/quotes/{created['id']}", json={"by_user": "Rep"}, headers=_admin_headers())
    assert r.status_code == 200, r.text
    assert r.json()["by_user"] == "Rep"
