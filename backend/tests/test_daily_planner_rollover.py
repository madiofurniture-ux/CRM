"""Daily Planner "Bring yesterday's unfinished" (POST /daily-planner/rollover) is the signed-in person's own button:
it carries only yesterday's unfinished tasks ASSIGNED TO THEM into today, whatever their role or what else they can
see. Before, an admin's press rolled over every staff member's tasks, and a creator's press moved tasks they had
given to someone else. Synthetic data."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
OTHER = "othercorp"


def _h(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


ADMIN, RAVI, OTHER_ADMIN = _h("a1", "boss", "admin"), _h("s1", "ravi"), _h("o1", "oboss", "admin")


def _task(tid, tenant, assigned_to, day, status="Pending", **kw):
    return {"id": tid, "tenant_id": tenant, "title": f"Task {tid}", "assigned_to": assigned_to, "date": day,
            "status": status, "done": status == "Completed", "priority": "High", "time_slot": "10:00",
            "notes": f"notes {tid}", "created_at": "2026-01-01T00:00:00+00:00", **kw}


def test_rollover_moves_only_the_pressers_own_unfinished_tasks(monkeypatch):
    db = AsyncMongoMockClient()["rollover"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    today = lc.today_iso()
    yday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    older = (date.fromisoformat(today) - timedelta(days=2)).isoformat()

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user"},
            {"id": "m1", "tenant_id": T, "username": "meena", "name": "Meena", "role": "user"},
            # Another company's admin with the same display name: names must never cross companies.
            {"id": "o1", "tenant_id": OTHER, "username": "oboss", "name": "Boss", "role": "admin"}])
        await db.tasks.insert_many([
            _task("b1", T, "Boss", yday),                                        # eligible
            _task("b2", T, "Boss", yday, "In Progress", stage_history=[{"to": "In Progress"}]),  # eligible
            _task("b3", T, "Boss", yday, "Completed", completed_at="2026-01-02T00:00:00+00:00"),
            _task("b4", T, "Boss", yday, "Rolled Over"),
            _task("b5", T, "Boss", older),                                       # not yesterday
            _task("b6", T, "Boss", yday, done=True),                             # ticked done, status not synced
            _task("r1", T, "Ravi", yday, created_by="Boss", created_by_id="a1"),  # Boss gave it to Ravi
            _task("r2", T, "Ravi", yday),                                        # Ravi's own
            _task("m1", T, "Meena", yday, created_by="Ravi", created_by_id="s1"),  # Ravi gave it to Meena
            _task("x1", OTHER, "Boss", yday),                                    # other company's "Boss"
        ])
    asyncio.run(seed())
    snapshot = lambda: {t["id"]: t for t in asyncio.run(db.tasks.find({}, {"_id": 0}).to_list(100))}  # noqa: E731
    before = snapshot()
    c = TestClient(server.app)

    # The admin's press: only their own two unfinished tasks from yesterday.
    r = c.post("/api/daily-planner/rollover", headers=ADMIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rolled_over"] == 2
    copies = sorted(body["tasks"], key=lambda t: t["title"])
    assert [t["title"] for t in copies] == ["Task b1", "Task b2"]
    for cp, src in zip(copies, ("b1", "b2")):
        assert cp["id"] not in before and cp["tenant_id"] == T and cp["assigned_to"] == "Boss"
        assert (cp["date"], cp["status"], cp["done"], cp["completed_at"]) == (today, "Pending", False, "")
        assert (cp["priority"], cp["time_slot"], cp["notes"]) == ("High", "10:00", f"notes {src}")   # details kept
    after = snapshot()
    for src in ("b1", "b2"):                     # the originals stay on yesterday as history, marked Rolled Over
        assert after[src]["status"] == "Rolled Over" and after[src]["date"] == yday
        assert {k: v for k, v in after[src].items() if k not in ("status", "updated_at")} == \
            {k: v for k, v in before[src].items() if k not in ("status", "updated_at")}
    for tid in ("b3", "b4", "b5", "b6", "r1", "r2", "m1", "x1"):     # ineligible, someone else's, other company
        assert after[tid] == before[tid], tid
    assert len(after) == len(before) + 2

    # Pressing again changes nothing: no duplicates, rolled-over tasks untouched.
    again = c.post("/api/daily-planner/rollover", headers=ADMIN).json()
    assert again == {"rolled_over": 0, "tasks": []}
    assert snapshot() == after

    # A salesperson's press: the tasks assigned to them (r1 was given to them by the admin, r2 is their own), never
    # the one they gave to Meena.
    rv = c.post("/api/daily-planner/rollover", headers=RAVI).json()
    assert sorted(t["title"] for t in rv["tasks"]) == ["Task r1", "Task r2"]
    later = snapshot()
    assert later["r1"]["status"] == later["r2"]["status"] == "Rolled Over" and later["m1"] == before["m1"]

    # The other company's admin (same name) moves only their own company's task.
    ox = c.post("/api/daily-planner/rollover", headers=OTHER_ADMIN).json()
    assert [(t["title"], t["tenant_id"]) for t in ox["tasks"]] == [("Task x1", OTHER)]
    final = snapshot()
    assert final["x1"]["status"] == "Rolled Over"
    assert all(final[t] == later[t] for t in later if t != "x1")

    assert c.post("/api/daily-planner/rollover").status_code in (401, 403)
