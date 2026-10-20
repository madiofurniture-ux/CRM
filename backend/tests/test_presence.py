"""Team status: heartbeat -> online, older than 3 minutes -> offline, a chosen status wins while online, a meeting on
right now shows "in a meeting", shared role logins and other companies are left out."""
import asyncio
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import presence  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
NOW = "2026-10-01T00:00:00+00:00"


def _user(uid, name, tenant=T, **extra):
    return {"id": uid, "tenant_id": tenant, "username": name.lower(), "name": name, "role": "admin", "pin_hash": "x",
            "icon": "XX", "color": "#333", "pages": None, "created_at": NOW, **extra}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["presence"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        _user("u1", "Asha"), _user("u2", "Ravi"), _user("u3", "Meena"),
        _user("s1", "Reception", shared_login=True), _user("x1", "Gone", active=False),
        _user("o1", "Elsewhere", tenant="other-co"),
    ]))
    return TestClient(server.app), db


def call(client, uid, method, path, body=None):
    h = {"Authorization": "Bearer " + auth.create_token(uid, uid, "admin")}
    return client.request(method, f"/api{path}", headers=h, **({"json": body} if body is not None else {}))


def by_name(rows):
    return {r["name"]: r["status"] for r in rows}


def test_heartbeat_status_and_who_is_listed(world):
    client, db = world
    assert call(client, "u1", "POST", "/presence/heartbeat").status_code == 200
    call(client, "u2", "POST", "/presence/heartbeat")
    assert call(client, "u2", "PUT", "/presence/me", {"status": "in_showroom"}).json() == {"status": "in_showroom"}
    rows = call(client, "u3", "GET", "/presence").json()
    assert by_name(rows) == {"Asha": "online", "Ravi": "in_showroom", "Meena": "offline"}   # no shared / inactive / other co
    assert [r["name"] for r in rows] == ["Asha", "Ravi", "Meena"]                        # online first
    old = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    asyncio.run(db.presence.update_one({"user_id": "u2"}, {"$set": {"last_seen": old}}))
    assert by_name(call(client, "u3", "GET", "/presence").json())["Ravi"] == "offline"   # gone quiet: offline
    assert call(client, "u1", "PUT", "/presence/me", {"status": "dancing"}).status_code == 400
    assert call(client, "u1", "PUT", "/presence/me", {"status": "online"}).json() == {"status": "online"}
    assert call(client, "o1", "GET", "/presence").json()[0]["name"] == "Elsewhere"       # their own company only


def test_a_meeting_on_now_shows_in_a_meeting(world):
    client, db = world
    now = datetime.now()                                   # IST wall clock (server TZ)
    start, end = (now - timedelta(minutes=10)).strftime("%H:%M"), (now + timedelta(minutes=20)).strftime("%H:%M")
    if end <= start:
        pytest.skip("too close to midnight")
    asyncio.run(db.meets.insert_one({"id": "m1", "tenant_id": T, "title": "Site", "date": date.today().isoformat(),
                                     "start_time": start, "end_time": end, "created_by_id": "u1", "attendees": ["Ravi"],
                                     "status": "Scheduled"}))
    for u in ("u1", "u2", "u3"):
        call(client, u, "POST", "/presence/heartbeat")
    assert by_name(call(client, "u3", "GET", "/presence").json()) == {"Asha": "in_meeting", "Ravi": "in_meeting", "Meena": "online"}


def test_rules():
    now = datetime(2026, 10, 18, 10, 0, tzinfo=timezone.utc)
    fresh = (now - timedelta(seconds=60)).isoformat()
    assert presence.status_of({"last_seen": fresh, "status": "away"}, now, in_meeting=True) == "away"
    assert presence.status_of({"last_seen": fresh}, now, in_meeting=True) == "in_meeting"
    assert presence.status_of(None, now) == "offline"
    hh = server._hhmm
    m = {"date": "2026-10-18", "start_time": "2:30 pm", "end_time": ""}
    assert presence.meeting_now(m, "2026-10-18", "15:10", hh) and not presence.meeting_now(m, "2026-10-18", "15:31", hh)
    assert not presence.meeting_now({**m, "status": "Cancelled"}, "2026-10-18", "15:00", hh)
