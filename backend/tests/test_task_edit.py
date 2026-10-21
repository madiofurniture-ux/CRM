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


def test_a_task_can_be_about_an_architect_and_the_name_comes_from_the_record(db):
    run(db.architects.insert_one({"id": "ar1", "tenant_id": "acme", "name": "Ar. Meera"}))
    run(db.architects.insert_one({"id": "ar9", "tenant_id": "other", "name": "Someone Else"}))
    t = run(create(TaskCreate(title="Share catalogue", architect_id="ar1", architect_name="typed"), user=ADMIN))
    assert t["architect_id"] == "ar1" and t["architect_name"] == "Ar. Meera"
    kept = run(update(t["id"], {**t, "title": "Share price list", "architect_name": "edited"}, user=ADMIN))
    assert kept["architect_name"] == "Ar. Meera"
    cleared = run(update(t["id"], {**kept, "architect_id": ""}, user=ADMIN))
    assert cleared["architect_id"] == "" and cleared["architect_name"] == ""
    with pytest.raises(server.HTTPException) as e:          # another company's architect reads as not found
        run(create(TaskCreate(title="x", architect_id="ar9"), user=ADMIN))
    assert e.value.status_code == 404


def test_a_task_can_be_about_a_project_that_has_no_customer(db):
    run(db.projects.insert_one({"id": "p1", "tenant_id": "acme", "project_name": "Villa 12", "customer_id": ""}))
    t = run(create(TaskCreate(title="Site check", project_id="p1", ref="p1", ref_type="project"), user=ADMIN))
    assert t["project_id"] == "p1" and not t.get("customer_id")


def test_a_task_can_move_from_a_customer_to_a_project_or_an_architect(db):
    run(db.customers.insert_many([{"id": "c1", "tenant_id": "acme", "name": "Ravi"},
                                  {"id": "c2", "tenant_id": "acme", "name": "Latha"}]))
    run(db.projects.insert_one({"id": "p2", "tenant_id": "acme", "project_name": "Office", "customer_id": "c2"}))
    run(db.architects.insert_one({"id": "ar1", "tenant_id": "acme", "name": "Ar. Meera"}))
    t = run(create(TaskCreate(title="Follow up", customer_id="c1"), user=ADMIN))
    assert t["customer_id"] == "c1"
    moved = run(update(t["id"], {**t, "customer_id": "", "project_id": "p2", "ref": "p2", "ref_type": "project"}, user=ADMIN))
    assert moved["project_id"] == "p2" and moved["customer_id"] == "c2"     # the project's own customer
    arch = run(update(t["id"], {**moved, "customer_id": "", "project_id": "", "ref": "", "ref_type": "",
                                "architect_id": "ar1"}, user=ADMIN))
    assert arch["architect_id"] == "ar1" and not arch.get("customer_id") and not arch.get("project_id")
    toggled = run(update(t["id"], {**arch, "done": True}, user=ADMIN))      # ticking it off changes no link
    assert toggled["architect_id"] == "ar1" and toggled["architect_name"] == "Ar. Meera"
