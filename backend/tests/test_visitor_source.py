"""Visitor gets its own Source field (Master Data → Lists → Lead sources, the same list Lead's
Source uses) — logging a walk-in had no way to record how they found the showroom at all, only Lead
did. Converting to a Lead now carries the visitor's real source through instead of guessing from the
free-text Reference field. Synthetic data, real app, in-memory database."""
import asyncio
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


def _client():
    db = AsyncMongoMockClient()["visitor_source"]
    server.db = db
    server.app.state.db = db
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    return TestClient(server.app), db


def test_logging_a_visitor_with_a_source_persists_it():
    c, _ = _client()
    r = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-07", "name": "Ravi Kumar", "phone": "9876500001", "source": "Instagram"})
    assert r.status_code == 200, r.text
    assert r.json()["source"] == "Instagram"


def test_a_source_not_on_the_list_is_rejected():
    c, _ = _client()
    r = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-07", "name": "X", "phone": "9876500002", "source": "Carrier Pigeon"})
    assert r.status_code == 400
    assert "lead sources" in r.text.lower()


def test_an_old_visitor_with_no_source_still_saves_and_edits_fine():
    c, _ = _client()
    v = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-07", "name": "Old Walk-in", "phone": "9876500003"}).json()
    assert v["source"] == ""
    e = c.put(f"/api/visitors/{v['id']}", headers=ADMIN, json={"requirement": "Sofa"})
    assert e.status_code == 200, e.text


def test_converting_to_a_lead_carries_the_real_source_through():
    c, _ = _client()
    v = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-07", "name": "Meera", "phone": "9876500004", "source": "Google"}).json()
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    assert lead["source"] == "Google"


def test_converting_a_sourceless_visitor_falls_back_to_the_old_heuristic():
    """Pre-existing behavior for visitors logged before Source existed: an architect reference wins
    ("Architect"), else the free-text reference, else "Walk-in"."""
    c, _ = _client()
    v = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-07", "name": "No Source", "phone": "9876500005"}).json()
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    assert lead["source"] == "Walk-in"
