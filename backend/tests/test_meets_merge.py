"""Tasks now carries end_time/location/attendees, so a meeting is just a task with an end_time
(docs/WORK_SCHEDULER.md). /meets/merge-into-tasks moves every one of a tenant's meetings into Tasks and archives
the originals; /meets/merge-into-tasks/undo puts them back. Same pattern as test_meet_times.py: real route
functions, server.db monkeypatched to mongomock."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import MeetCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Asha", "role": "admin"}
OTHER_TENANT_ADMIN = {"id": "u2", "tenant_id": "globex", "name": "Globex Admin", "role": "admin"}


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


create_meet = _route("/api/meets", "POST")
preview = _route("/api/meets/merge-into-tasks/preview", "GET")
apply_merge = _route("/api/meets/merge-into-tasks", "POST")
undo = _route("/api/meets/merge-into-tasks/undo", "POST")


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["meets_merge"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def run(c):
    return asyncio.run(c)


def test_preview_counts_without_changing_anything(db):
    run(create_meet(MeetCreate(title="Site visit", date="2026-10-19", start_time="10:00", end_time="11:00",
                                location="Kondapur", with_person="Ramesh", agenda="Measure the hall"), user=ADMIN))
    out = run(preview(user=ADMIN))
    assert out["count"] == 1
    assert run(db.meets.count_documents({})) == 1       # preview changed nothing


def test_apply_moves_fields_and_empties_meets(db):
    m = run(create_meet(MeetCreate(title="Site visit", date="2026-10-19", start_time="10:00", end_time="11:00",
                                    location="Kondapur", with_person="Ramesh", agenda="Measure the hall",
                                    remind_minutes=30), user=ADMIN))
    result = run(apply_merge(user=ADMIN))
    assert result["merged"] == 1
    assert run(db.meets.count_documents({})) == 0
    tasks = asyncio.run(db.tasks.find({}).to_list(10))
    assert len(tasks) == 1
    t = tasks[0]
    assert t["title"] == "Site visit"
    assert t["due_date"] == "2026-10-19" and t["due_time"] == "10:00" and t["end_time"] == "11:00"
    assert t["location"] == "Kondapur"
    assert t["category"] == "Meeting"
    assert t["remind_minutes"] == 30
    assert "With: Ramesh" in t["notes"] and "Measure the hall" in t["notes"]
    assert t["merged_from_meet_id"] == m["id"]
    archived = asyncio.run(db.meets_merge_archive.find({}).to_list(10))
    assert len(archived) == 1 and archived[0]["doc"]["id"] == m["id"]


def test_apply_with_nothing_to_merge_is_a_no_op(db):
    assert run(apply_merge(user=ADMIN))["merged"] == 0


def test_undo_restores_the_meeting_and_removes_the_task(db):
    m = run(create_meet(MeetCreate(title="Site visit", date="2026-10-19", start_time="10:00", end_time="11:00"),
                         user=ADMIN))
    run(apply_merge(user=ADMIN))
    out = run(undo(user=ADMIN))
    assert out["restored"] == 1
    assert run(db.meets.count_documents({})) == 1
    restored = asyncio.run(db.meets.find({}).to_list(10))[0]
    assert restored["id"] == m["id"]
    assert run(db.tasks.count_documents({})) == 0
    assert run(db.meets_merge_archive.count_documents({})) == 0


def test_undo_with_nothing_archived_is_refused(db):
    with pytest.raises(HTTPException) as e:
        run(undo(user=ADMIN))
    assert e.value.status_code == 400


def test_merge_never_touches_another_tenants_meetings(db):
    run(create_meet(MeetCreate(title="Acme visit", date="2026-10-19", start_time="10:00"), user=ADMIN))
    run(create_meet(MeetCreate(title="Globex visit", date="2026-10-19", start_time="10:00"), user=OTHER_TENANT_ADMIN))
    result = run(apply_merge(user=ADMIN))
    assert result["merged"] == 1
    remaining = asyncio.run(db.meets.find({}).to_list(10))
    assert len(remaining) == 1 and remaining[0]["title"] == "Globex visit"
    tasks = asyncio.run(db.tasks.find({}).to_list(10))
    assert len(tasks) == 1 and tasks[0]["tenant_id"] == "acme"
