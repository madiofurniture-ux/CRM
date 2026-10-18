"""Tasks: a new task is assigned to its creator unless someone is chosen; editing keeps when a done task was done;
division is stored and can be changed."""
import asyncio
import sys
from pathlib import Path

import pytest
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
    mock = AsyncMongoMockClient()["task_edit"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def run(c):
    return asyncio.run(c)


def test_assigned_on_save_and_division():
    t = run(create(TaskCreate(title="Call back", division="MAP"), user=ADMIN))
    assert t["assigned_to"] == "Asha" and t["division"] == "MAP"
    t2 = run(create(TaskCreate(title="Site visit", assigned_to="Ravi"), user=ADMIN))
    assert t2["assigned_to"] == "Ravi"


def test_editing_a_done_task_keeps_its_done_time(db):
    t = run(create(TaskCreate(title="Send quote"), user=ADMIN))
    done = run(update(t["id"], {**t, "done": True}, user=ADMIN))
    stamp = done["completed_at"]
    assert done["status"] == "Completed" and stamp
    edited = run(update(t["id"], {**done, "title": "Send revised quote", "division": "D&W"}, user=ADMIN))
    assert edited["title"] == "Send revised quote" and edited["division"] == "D&W" and edited["completed_at"] == stamp
    reopened = run(update(t["id"], {**edited, "done": False}, user=ADMIN))
    assert reopened["status"] == "Pending" and reopened["completed_at"] == ""
