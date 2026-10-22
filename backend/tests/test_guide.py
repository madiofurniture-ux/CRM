"""Guidance (docs/GUIDANCE.md): each person's own Start here progress and choices, kept on their user record."""
import asyncio
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT


def test_guide_progress_is_per_person(monkeypatch):
    db = AsyncMongoMockClient()["guide"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user"},
        {"id": "s2", "tenant_id": T, "username": "meena", "name": "Meena", "role": "user"}]))
    ravi = {"Authorization": "Bearer " + auth.create_token("s1", "ravi", "user")}
    meena = {"Authorization": "Bearer " + auth.create_token("s2", "meena", "user")}
    c = TestClient(server.app)
    assert c.get("/api/me/guide", headers=ravi).json() == {"done": [], "start_on_login": True, "tips": True}
    r = c.put("/api/me/guide", headers=ravi, json={"done": ["walkin", "lead", "walkin", "<script>"], "tips": False})
    assert r.status_code == 200
    assert r.json() == {"done": ["walkin", "lead"], "start_on_login": True, "tips": False}   # cleaned, no repeats
    c.put("/api/me/guide", headers=ravi, json={"start_on_login": False})
    assert c.get("/api/me/guide", headers=ravi).json() == {"done": ["walkin", "lead"], "start_on_login": False, "tips": False}
    assert c.get("/api/me/guide", headers=meena).json()["done"] == []                  # someone else's is untouched
    assert c.get("/api/me/guide").status_code in (401, 403)
