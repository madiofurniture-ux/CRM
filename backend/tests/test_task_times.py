"""A task with an end_time is a timed appointment (due_time is its start) — same rule Meet Planner had for
start/end. Mirrors test_meet_times.py."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import TaskCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Asha", "role": "admin", "username": "asha"}


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


create = _route("/api/tasks", "POST")
update = _route("/api/tasks/{item_id}", "PUT")


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["task_times"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def run(c):
    return asyncio.run(c)


@pytest.mark.parametrize("start,end", [("11:00", "10:00"), ("10:00", "10:00"), ("25:00", "26:00")])
def test_bad_times_are_refused(start, end):
    with pytest.raises(HTTPException) as e:
        run(create(TaskCreate(title="Site visit", due_date="2026-10-19", due_time=start, end_time=end), user=ADMIN))
    assert e.value.status_code == 400


def test_good_times_save_and_old_bad_rows_stay_editable(db):
    t = run(create(TaskCreate(title="Site visit", due_date="2026-10-19", due_time="10:00", end_time="10:30"), user=ADMIN))
    assert t["end_time"] == "10:30"
    with pytest.raises(HTTPException):
        run(update(t["id"], {**t, "end_time": "09:00"}, user=ADMIN))
    asyncio.run(db.tasks.update_one({"id": t["id"]}, {"$set": {"end_time": "09:00"}}))  # saved before the rule
    old = {**t, "end_time": "09:00"}
    assert run(update(t["id"], {**old, "notes": "Measure"}, user=ADMIN))["notes"] == "Measure"


def test_a_due_time_alone_is_fine_and_a_plain_to_do_is_fine():
    t = run(create(TaskCreate(title="Call vendor", due_date="2026-10-19", due_time="2:30 pm"), user=ADMIN))
    assert t["due_time"] == "2:30 pm" and t["end_time"] == ""
    t2 = run(create(TaskCreate(title="Follow up"), user=ADMIN))
    assert t2["due_time"] == "" and t2["end_time"] == ""


def test_location_and_attendees_round_trip():
    t = run(create(TaskCreate(title="Site walk", due_date="2026-10-19", due_time="10:00", end_time="11:00",
                               location="Kondapur showroom", attendees=["Asha", "Vendor"]), user=ADMIN))
    assert t["location"] == "Kondapur showroom"
    assert t["attendees"] == ["Asha", "Vendor"]
