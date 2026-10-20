"""POST /log/{entity}/{id} (record timelines) must apply the same rights, own/team scope and financial redaction as the
record itself. Before 2026-10-17 the quote and project timelines only checked the company, so any signed-in user could
write to any quote or project and the response carried the whole project, costing included."""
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
T = server.DEFAULT_TENANT
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _u(uid, name, role="user", tenant=T, **x):
    return {"id": uid, "tenant_id": tenant, "username": name, "name": name.title(), "role": role, "pin_hash": "x",
            "pages": [], "created_at": "2026-10-01", **x}


WHO = {"boss": ("adm", "admin"), "rep": ("rep", "user"), "other": ("oth", "user"), "sales": ("sal", "user"),
       "pm": ("pm", "user"), "outsider": ("out", "admin")}


@pytest.fixture()
def client(monkeypatch):
    db = AsyncMongoMockClient()["timeline"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([_u("adm", "boss", "admin"), _u("rep", "rep", role_id="r-own"), _u("oth", "other", role_id="r-own"),
                                    _u("sal", "sales", role_id="r-leads"), _u("pm", "pm", role_id="r-pm"),
                                    _u("out", "outsider", "admin", tenant="other-co")])
        await db.roles.insert_many([
            {"id": "r-own", "tenant_id": T, "name": "Own", "permissions": [grant("quotes", "view", "create", "edit", scope="own"),
                                                                           grant("projects", "view", scope="own")]},
            {"id": "r-leads", "tenant_id": T, "name": "Leads only", "permissions": [grant("leads", "view", "create", "edit")]},
            {"id": "r-pm", "tenant_id": T, "name": "PM", "permissions": [grant("projects", "view", "edit")]},
        ])
        await db.quotes.insert_one({"id": "q1", "tenant_id": T, "quote_no": "Q-1", "customer": "Synthetic", "by_user": "Rep",
                                    "stage": "Draft", "log": [], "created_at": "2026-10-01"})
        await db.projects.insert_one({"id": "p1", "tenant_id": T, "project_no": "P-1", "customer": "Synthetic", "division": "Furniture",
                                      "assigned_engineer": "Rep", "costing": {"estimated": {"material": 99999}}, "incentive_total": 5000,
                                      "budgeted_petty_cash": 2000, "log": [], "created_at": "2026-10-01"})
    asyncio.run(seed())
    return TestClient(server.app), db


def post(c, who, path, body):
    uid, role = WHO[who]
    return c.post(path, json=body, headers={"Authorization": "Bearer " + auth.create_token(uid, who, role)})


def test_quote_timeline_needs_quote_rights_and_scope(client):
    c, db = client
    assert post(c, "sales", "/api/log/quote/q1", {"text": "x"}).status_code == 403          # no quotes right at all
    assert post(c, "other", "/api/log/quote/q1", {"text": "x"}).status_code == 404          # another rep's quote
    assert post(c, "outsider", "/api/log/quote/q1", {"text": "x"}).status_code == 404       # another company
    r = post(c, "rep", "/api/log/quote/q1", {"text": "Called", "next_follow_up": "2026-11-01"})
    assert r.status_code == 200 and r.json()["next_follow_up"] == "2026-11-01"
    assert len(asyncio.run(db.quotes.find_one({"id": "q1"}))["log"]) == 1


def test_project_timeline_needs_project_rights_and_scope_and_hides_costing(client):
    c, db = client
    assert post(c, "sales", "/api/log/project/p1", {"text": "x"}).status_code == 403
    assert post(c, "other", "/api/log/project/p1", {"text": "x"}).status_code == 404       # not a participant
    r = post(c, "rep", "/api/log/project/p1", {"text": "Site visit done"})
    assert r.status_code == 200
    body = r.json()
    assert not {"costing", "incentive_total", "budgeted_petty_cash"} & set(body)              # no financials for a non-finance role
    assert len(asyncio.run(db.projects.find_one({"id": "p1"}))["log"]) == 1
    boss = post(c, "boss", "/api/log/project/p1", {"text": "ok"}).json()
    assert boss["incentive_total"] == 5000                                                    # an administrator still sees them
