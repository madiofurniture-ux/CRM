"""Work Scheduler (docs/WORK_SCHEDULER.md): admin sees everyone's day, a team manager their team, anyone else only
themselves; tasks can be moved between people, days and times, or ticked done, by the people who plan them.
Synthetic data."""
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
import work_schedule as ws  # noqa: E402

T = server.DEFAULT_TENANT


def _h(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


ADMIN, MONA, RAVI, MEENA = _h("a1", "boss", "admin"), _h("m1", "mona"), _h("s1", "ravi"), _h("s2", "meena")
OTHER = _h("o1", "oc", "admin")


def _role(rid, scope):
    return {"id": rid, "tenant_id": T, "name": rid, "permissions": [
        {"module": "tasks", "view": True, "create": True, "edit": True, "delete": False, "approve": False,
         "export": False, "scope": scope}]}


def test_times_and_days():
    assert [ws.hhmm(x) for x in ("9:05", "2:30 pm", "12.00 am", "09:00 - 10:30", "25:00", "Morning", "")] == [
        "09:05", "14:30", "00:00", "09:00", "", "", ""]
    assert ws.time_of({"time_slot": "", "due_date": "2026-10-22", "due_time": "15:30"}, "2026-10-22") == "15:30"
    assert ws.time_of({"due_date": "2026-10-21", "due_time": "15:30"}, "2026-10-22") == ""   # due another day
    assert ws.day_of({"date": "", "due_date": "2026-10-20"}) == "2026-10-20"


def test_board_permissions_and_moves(monkeypatch):
    db = AsyncMongoMockClient()["work_schedule"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    day = lc.today_iso()
    yesterday = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    tomorrow = (date.fromisoformat(day) + timedelta(days=1)).isoformat()

    async def seed():
        await db.roles.insert_many([_role("mgr", "team"), _role("sales", "own")])
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "m1", "tenant_id": T, "username": "mona", "name": "Mona", "role": "user", "role_id": "mgr", "team_id": "t1"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user", "role_id": "sales", "team_id": "t1"},
            {"id": "s2", "tenant_id": T, "username": "meena", "name": "Meena", "role": "user", "role_id": "sales", "team_id": "t2"},
            {"id": "mf", "tenant_id": T, "username": "mf", "name": "MF", "role": "user", "shared_login": True},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.tasks.insert_many([
            {"id": "t1", "tenant_id": T, "title": "Call Mr Rao", "assigned_to": "Ravi", "date": day, "time_slot": "10:00",
             "status": "Pending", "priority": "High"},
            {"id": "t2", "tenant_id": T, "title": "Site visit", "assigned_to": "meena ", "date": "", "due_date": day,
             "due_time": "15:30", "status": "Pending"},
            {"id": "t3", "tenant_id": T, "title": "Unpack samples", "assigned_to": "", "date": day, "status": "Pending"},
            {"id": "t4", "tenant_id": T, "title": "Send quote", "assigned_to": "Ravi", "date": yesterday, "status": "Pending"},
            {"id": "t5", "tenant_id": T, "title": "Old one", "assigned_to": "Meena", "date": yesterday, "status": "Rolled Over"},
            {"id": "t6", "tenant_id": "othercorp", "title": "Theirs", "assigned_to": "Ravi", "date": day, "status": "Pending"}])
        await db.meets.insert_one({"id": "mt1", "tenant_id": T, "title": "Architect meet", "date": day, "start_time": "11:00",
                                   "end_time": "12:00", "created_by_id": "s1", "created_by": "Ravi",
                                   "attendees": ["Meena"], "status": "Scheduled"})
        await db.attendance.insert_one({"id": "at1", "tenant_id": T, "user_id": "s1", "date": day, "check_in_at": "x"})
        await db.leave_requests.insert_one({"id": "l1", "tenant_id": T, "employee_id": "s2", "date_from": day,
                                            "date_to": day, "status": "Approved"})
    asyncio.run(seed())
    c = TestClient(server.app)

    board = c.get("/api/work-schedule", headers=ADMIN, params={"date": day})
    assert board.status_code == 200, board.text
    b = board.json()
    rows = {r["name"]: r for r in b["people"]}
    assert b["scope"] == "all" and list(rows) == ["Boss", "Meena", "Mona", "Ravi", "Not assigned"]   # no shared login
    assert [(t["id"], t["time"]) for t in rows["Ravi"]["tasks"]] == [("t1", "10:00")]
    assert [t["id"] for t in rows["Ravi"]["overdue"]] == ["t4"]                 # rolled-over t5 is not "open"
    assert [(t["id"], t["time"]) for t in rows["Meena"]["tasks"]] == [("t2", "15:30")]
    assert [t["id"] for t in rows["Not assigned"]["tasks"]] == ["t3"]
    assert [m["id"] for m in rows["Ravi"]["meetings"]] == ["mt1"] == [m["id"] for m in rows["Meena"]["meetings"]]
    assert (rows["Ravi"]["attendance"], rows["Meena"]["attendance"], rows["Mona"]["attendance"]) == ("in", "leave", "")
    assert b["stats"]["total"] == 3 and b["stats"]["overdue"] == 1 and b["stats"]["unassigned"] == 1
    assert b["stats"]["free"] == 2                                              # Boss and Mona have nothing yet

    mona = c.get("/api/work-schedule", headers=MONA, params={"date": day}).json()
    assert mona["scope"] == "team" and [r["name"] for r in mona["people"]] == ["Mona", "Ravi"]
    assert [t["id"] for r in mona["people"] for t in r["tasks"]] == ["t1"]
    ravi = c.get("/api/work-schedule", headers=RAVI, params={"date": day}).json()
    assert ravi["scope"] == "own" and [r["name"] for r in ravi["people"]] == ["Ravi"]
    other = c.get("/api/work-schedule", headers=OTHER, params={"date": day}).json()
    assert [t["id"] for r in other["people"] for t in r["tasks"]] == ["t6"]      # their own, never ours
    assert c.get("/api/work-schedule", params={"date": day}).status_code in (401, 403)
    assert c.get("/api/work-schedule", headers=ADMIN, params={"date": "22/10"}).status_code == 400

    # Ravi ticks his own task; he cannot touch Meena's.
    r = c.patch("/api/work-schedule/tasks/t1", headers=RAVI, json={"done": True})
    assert r.status_code == 200 and r.json()["status"] == "Completed" and r.json()["completed_at"]
    assert c.patch("/api/work-schedule/tasks/t2", headers=RAVI, json={"done": True}).status_code == 404
    # A team manager can only hand work to their team.
    assert c.patch("/api/work-schedule/tasks/t4", headers=MONA, json={"assigned_to": "Meena"}).status_code == 400
    r = c.patch("/api/work-schedule/tasks/t4", headers=MONA, json={"date": day, "time": "4:00 pm"})
    assert r.status_code == 200 and (r.json()["date"], r.json()["time_slot"]) == (day, "16:00")
    # Admin moves Meena's task to Ravi, tomorrow, 9:30; the reminder time moves with it.
    r = c.patch("/api/work-schedule/tasks/t2", headers=ADMIN, json={"assigned_to": "ravi", "date": tomorrow, "time": "9:30"})
    assert r.status_code == 200
    assert (r.json()["assigned_to"], r.json()["date"], r.json()["time_slot"], r.json()["due_time"]) == (
        "Ravi", tomorrow, "09:30", "09:30")
    assert c.patch("/api/work-schedule/tasks/t5", headers=ADMIN, json={"date": day}).status_code == 400
    assert c.patch("/api/work-schedule/tasks/t1", headers=ADMIN, json={"time": "later"}).status_code == 400
    assert c.patch("/api/work-schedule/tasks/t1", headers=OTHER, json={"done": False}).status_code == 404

    # Adding straight onto someone's day.
    r = c.post("/api/work-schedule/tasks", headers=MONA, json={"title": "Measure site", "assigned_to": "Ravi",
                                                                "date": day, "time": "2:30 pm"})
    assert r.status_code == 200, r.text
    t = r.json()
    assert (t["assigned_to"], t["time_slot"], t["remind_minutes"], t["created_by_id"], t["tenant_id"]) == (
        "Ravi", "14:30", 15, "m1", T)
    assert c.post("/api/work-schedule/tasks", headers=MONA, json={"title": "X", "assigned_to": "Meena"}).status_code == 400
    assert c.post("/api/work-schedule/tasks", headers=MONA, json={"title": "  "}).status_code == 400
    untimed = c.post("/api/work-schedule/tasks", headers=RAVI, json={"title": "Tidy desk"}).json()
    assert (untimed["assigned_to"], untimed["time_slot"], untimed["remind_minutes"], untimed["date"]) == ("Ravi", "", None, day)
    # The new task shows on the board and in Ravi's reminders.
    after = {r["name"]: r for r in c.get("/api/work-schedule", headers=ADMIN, params={"date": day}).json()["people"]}
    assert [x["title"] for x in after["Ravi"]["tasks"]] == ["Call Mr Rao", "Measure site", "Send quote", "Tidy desk"]
    rem = c.get("/api/reminders", headers=RAVI).json()
    assert any(x.get("title") == "Measure site" and x.get("time") == "14:30" for x in rem.get("items", rem))
