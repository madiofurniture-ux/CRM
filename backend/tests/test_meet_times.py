"""A meeting must end after it starts (server-side, same rule as the form); an older meeting with bad times can
still be edited without touching its times."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import MeetCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Asha", "role": "admin", "username": "asha"}


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


create = _route("/api/meets", "POST")
update = _route("/api/meets/{item_id}", "PUT")


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["meet_times"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def run(c):
    return asyncio.run(c)


@pytest.mark.parametrize("start,end", [("11:00", "10:00"), ("10:00", "10:00"), ("25:00", "26:00")])
def test_bad_times_are_refused(start, end):
    with pytest.raises(HTTPException) as e:
        run(create(MeetCreate(title="Site", date="2026-10-19", start_time=start, end_time=end), user=ADMIN))
    assert e.value.status_code == 400


def test_good_times_save_and_old_bad_rows_stay_editable(db):
    m = run(create(MeetCreate(title="Site", date="2026-10-19", start_time="10:00", end_time="10:30"), user=ADMIN))
    assert m["end_time"] == "10:30"
    with pytest.raises(HTTPException):
        run(update(m["id"], {**m, "end_time": "09:00"}, user=ADMIN))
    asyncio.run(db.meets.update_one({"id": m["id"]}, {"$set": {"end_time": "09:00"}}))   # saved before the rule
    old = {**m, "end_time": "09:00"}
    assert run(update(m["id"], {**old, "agenda": "Measure"}, user=ADMIN))["agenda"] == "Measure"


def test_a_start_time_alone_is_fine():
    m = run(create(MeetCreate(title="Call", date="2026-10-19", start_time="2:30 pm"), user=ADMIN))
    assert m["start_time"] == "2:30 pm" and m["end_time"] == ""
