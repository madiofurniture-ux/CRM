"""Looks (docs/THEMES.md): the company's look set by an admin, and each person's own pick on their user record."""
import asyncio
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT


def _setup(monkeypatch, name):
    db = AsyncMongoMockClient()[name]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user"},
        {"id": "x1", "tenant_id": "other-co", "username": "omar", "name": "Omar", "role": "admin"}]))
    h = lambda uid, un, role: {"Authorization": "Bearer " + auth.create_token(uid, un, role)}  # noqa: E731
    return db, TestClient(server.app), h("a1", "boss", "admin"), h("s1", "ravi", "user"), h("x1", "omar", "admin")


def test_personal_look_is_kept_checked_and_can_be_cleared(monkeypatch):
    db, c, _boss, ravi, _omar = _setup(monkeypatch, "skins1")
    r = c.put("/api/me/preferences", headers=ravi, json={"skin": "midnight"})
    assert r.status_code == 200 and r.json() == {"skin": "midnight"}
    assert c.get("/api/auth/me", headers=ravi).json()["ui_prefs"] == {"skin": "midnight"}
    assert c.put("/api/me/preferences", headers=ravi, json={"skin": "neon"}).status_code == 400
    assert c.put("/api/me/preferences", headers=ravi, json={"menu_layout": None}).status_code == 400  # only a look clears
    r = c.put("/api/me/preferences", headers=ravi, json={"menu_layout": "left"})
    assert r.json() == {"skin": "midnight", "menu_layout": "left"}               # one choice leaves the other alone
    assert c.put("/api/me/preferences", headers=ravi, json={"skin": None}).json() == {"menu_layout": "left"}


def test_company_look_defaults_to_pebble_and_only_an_admin_sets_it(monkeypatch):
    db, c, boss, ravi, omar = _setup(monkeypatch, "skins2")
    assert c.get("/api/settings/business-profile", headers=ravi).json()["ui_skin"] == "pebble"
    assert c.put("/api/settings/ui-skin", headers=ravi, json={"skin": "sage"}).status_code == 403
    assert c.put("/api/settings/ui-skin", headers=boss, json={"skin": "neon"}).status_code == 400
    assert c.put("/api/settings/ui-skin", headers=boss, json={"skin": "heritage"}).json() == {"skin": "heritage"}
    assert c.get("/api/settings/business-profile", headers=ravi).json()["ui_skin"] == "heritage"
    assert c.get("/api/bootstrap", headers=ravi).json()["business_profile"]["ui_skin"] == "heritage"
    assert c.get("/api/settings/business-profile", headers=omar).json()["ui_skin"] == "pebble"   # other company untouched
    # Saving Business Settings keeps the look
    prof = c.get("/api/settings/business-profile", headers=boss).json()
    body = {k: prof[k] for k in ("divisions", "division_label") if k in prof}
    assert c.put("/api/settings/business-profile", headers=boss, json=body).status_code == 200
    assert c.get("/api/settings/business-profile", headers=boss).json()["ui_skin"] == "heritage"
