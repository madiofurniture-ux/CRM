"""Website enquiries into leads (docs/WEB_ENQUIRIES.md): the public form post and the admin settings.
Synthetic data only (ZZ names, 90000000xx phones)."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import web_enquiry as webq  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
REP = {"Authorization": "Bearer " + auth.create_token("rep", "rep", "user")}
FORM = {"Content-Type": "application/x-www-form-urlencoded"}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["web_enquiry"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(server, "_WEBQ_LIMIT", webq.RateLimit(limit=3, window=600))
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "rep", "tenant_id": T, "username": "rep", "name": "Rep One", "role": "user"},
    ]))
    run(server.ensure_integrity_indexes())
    c = TestClient(server.app)
    r = c.put("/api/web-enquiries/settings", headers=ADMIN,
              json={"enabled": True, "assign_to": "Rep One", "default_division": "Furniture"})
    assert r.status_code == 200, r.text
    return c, db, r.json()


def test_only_admin_sees_settings(ctx):
    c, _db, s = ctx
    assert c.get("/api/web-enquiries/settings", headers=REP).status_code == 403
    assert s["path"].endswith(s["token"]) and s["enabled"] is True


def test_form_post_makes_a_website_lead_then_a_note(ctx):
    c, db, s = ctx
    body = "name=ZZ+Web&phone=%2B91+90000000 41&interestedIn=Furniture&message=Need+a+sofa&utm_source=google"
    r = c.post(s["path"], content=body, headers=FORM)
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}
    leads = run(db.leads.find({"phone": "9000000041"}, {"_id": 0}).to_list(10))
    assert len(leads) == 1
    lead = leads[0]
    assert lead["source"] == "Website" and lead["assigned_to"] == "Rep One" and lead["division"] == "Furniture"
    assert "Need a sofa" in lead["remarks"] and lead["web_tracking"] == {"utm_source": "google"}
    r = c.post(s["path"], json={"name": "ZZ Web", "phone": "9000000041", "message": "Again"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    leads = run(db.leads.find({"phone": "9000000041"}, {"_id": 0}).to_list(10))
    assert len(leads) == 1 and "Again" in leads[0]["log"][-1]["text"]
    row = run(db.settings.find_one({"key": webq.SETTINGS_KEY}))
    assert row["received"] == 2


def test_bad_key_bot_bad_phone_and_rate_limit(ctx):
    c, db, s = ctx
    assert c.post("/api/public/web-enquiry/" + "x" * 30, json={"name": "ZZ", "phone": "9000000042"}).status_code == 404
    assert c.post(s["path"], json={"name": "ZZ Bot", "phone": "9000000043", "website": "spam"}).json() == {"ok": True}
    assert run(db.leads.count_documents({"phone": "9000000043"})) == 0
    assert c.post(s["path"], json={"name": "ZZ", "phone": "12"}).status_code == 400
    assert c.post(s["path"], json={"name": "ZZ", "phone": "9000000044"}).status_code == 200
    assert c.post(s["path"], json={"name": "ZZ", "phone": "9000000045"}).status_code == 429


def test_new_key_and_switch_off(ctx):
    c, _db, s = ctx
    new = c.put("/api/web-enquiries/settings", headers=ADMIN, json={"new_key": True}).json()
    assert new["token"] != s["token"]
    assert c.post(s["path"], json={"name": "ZZ", "phone": "9000000046"}).status_code == 404
    c.put("/api/web-enquiries/settings", headers=ADMIN, json={"enabled": False})
    assert c.post(new["path"], json={"name": "ZZ", "phone": "9000000046"}).status_code == 404
