"""Work Scheduler (docs/WORK_SCHEDULER.md): one day's tasks and meetings laid out per person, for the people the
viewer looks after (admin and Roles with "all" task scope: everyone; "team" scope: their team; anyone else: just
themselves). Pure functions; the routes in server.py ("Work Scheduler" block) fetch and save.

A task belongs to a day by its planned `date`, or by its `due_date` when it has no planned date (tasks made on the
Tasks page). Its time is `time_slot`, else `due_time` when the task is due that day. Tasks are matched to people by
`assigned_to` (a display name, as everywhere in this codebase); anything that matches nobody goes to "Not assigned".
"""
import re

DAY_START, DAY_END = 9, 20          # hours shown even when the day is empty
PRIORITY_RANK = {"Urgent": 0, "High": 1, "Medium": 2, "Low": 3}
# A time, or the start of a range typed on the Daily Planner ("09:00 - 10:30").
_HHMM = re.compile(r"^\s*(\d{1,2})[:.](\d{2})\s*(am|pm)?\s*(?:(?:-|–|to)\s*\S.*)?$", re.I)


def hhmm(value) -> str:
    """"14:30", "2:30 pm", "09.15", "09:00 - 10:30" -> "HH:MM"; anything else ("Morning") -> ""."""
    m = _HHMM.match(str(value or ""))
    if not m:
        return ""
    h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return f"{h:02d}:{mi:02d}" if h < 24 and mi < 60 else ""


def key(name) -> str:
    """Names compared the forgiving way: case and extra spaces don't matter."""
    return " ".join(str(name or "").split()).lower()


def day_of(task: dict) -> str:
    return str(task.get("date") or task.get("due_date") or "")


def time_of(task: dict, day: str) -> str:
    return hhmm(task.get("time_slot")) or (hhmm(task.get("due_time")) if task.get("due_date") == day else "")


def is_open(task: dict) -> bool:
    return not task.get("done") and task.get("status") not in ("Completed", "Rolled Over")


def day_query(day: str) -> dict:
    """Tasks planned for `day`, or due that day with no planned date."""
    return {"$or": [{"date": day}, {"date": {"$in": ["", None]}, "due_date": day}]}


def days_query(days: list) -> dict:
    """The same for several days (a week)."""
    return {"$or": [{"date": {"$in": days}}, {"date": {"$in": ["", None]}, "due_date": {"$in": days}}]}


def week_days(start: str) -> list:
    """Monday to Sunday of the week holding `start` (an ISO date)."""
    from datetime import date, timedelta
    d = date.fromisoformat(start)
    monday = d - timedelta(days=d.weekday())
    return [(monday + timedelta(days=i)).isoformat() for i in range(7)]


def overdue_query(before: str) -> dict:
    """Open tasks whose day is before `before`."""
    return {"done": {"$ne": True}, "status": {"$nin": ["Completed", "Rolled Over"]},
            "$or": [{"date": {"$lt": before, "$nin": ["", None]}},
                    {"date": {"$in": ["", None]}, "due_date": {"$lt": before, "$nin": ["", None]}}]}


def _task_item(t: dict, day: str) -> dict:
    return {**t, "time": time_of(t, day), "day": day_of(t)}


def _sort_tasks(items: list) -> list:
    return sorted(items, key=lambda t: (t.get("time") or "99:99", PRIORITY_RANK.get(t.get("priority"), 2),
                                        str(t.get("created_at") or "")))


def _meet_item(m: dict) -> dict:
    return {"id": m.get("id"), "title": m.get("title", ""), "time": hhmm(m.get("start_time")),
            "end_time": hhmm(m.get("end_time")), "location": m.get("location", ""),
            "with_person": m.get("with_person") or m.get("ref_name") or "", "status": m.get("status", "Scheduled")}


def build(day: str, people: list, tasks: list, overdue: list, meetings: list, attendance: dict, on_leave: dict,
          today: str, stock: list | None = None) -> dict:
    """The board. `people` [{id, name}], `attendance` {user_id: record}, `on_leave` {user_id: leave}."""
    rows, by_name = [], {}
    for p in people:
        row = {"id": p["id"], "name": p.get("name") or p.get("username") or "", "tasks": [], "meetings": [],
               "overdue": [], "attendance": _attendance_state(attendance.get(p["id"]), on_leave.get(p["id"]))}
        rows.append(row)
        by_name.setdefault(key(row["name"]), row)
    nobody = {"id": "", "name": "Not assigned", "tasks": [], "meetings": [], "overdue": [], "attendance": ""}
    for t in tasks:
        (by_name.get(key(t.get("assigned_to"))) or nobody)["tasks"].append(_task_item(t, day))
    for t in overdue:
        (by_name.get(key(t.get("assigned_to"))) or nobody)["overdue"].append(_task_item(t, day_of(t)))
    by_id = {r["id"]: r for r in rows}
    for m in meetings:
        seen = set()
        for r in [by_id.get(m.get("created_by_id")), by_name.get(key(m.get("created_by"))),
                  *[by_name.get(key(a)) for a in (m.get("attendees") or [])]]:
            if r is not None and r["id"] not in seen:
                seen.add(r["id"])
                r["meetings"].append(_meet_item(m))
    if nobody["tasks"] or nobody["overdue"]:
        rows.append(nobody)
    times = []
    for r in rows:
        r["tasks"] = _sort_tasks(r["tasks"])
        r["overdue"] = sorted(r["overdue"], key=lambda t: t.get("day") or "")
        r["meetings"] = sorted(r["meetings"], key=lambda m: m.get("time") or "99:99")
        done = sum(1 for t in r["tasks"] if t.get("status") == "Completed" or t.get("done"))
        r["stats"] = {"total": len(r["tasks"]), "done": done,
                      "open": sum(1 for t in r["tasks"] if is_open(t)), "meetings": len(r["meetings"]),
                      "overdue": len(r["overdue"])}
        times += [t["time"] for t in r["tasks"] if t.get("time")] + [m["time"] for m in r["meetings"] if m["time"]]
        times += [m["end_time"] for m in r["meetings"] if m["end_time"]]
    hours = [int(t[:2]) for t in times]
    start = min([DAY_START, *hours])
    end = min(24, max([DAY_END, *[h + 1 for h in hours]]))
    staff = [r for r in rows if r["id"]]
    total = sum(r["stats"]["total"] for r in rows)
    done = sum(r["stats"]["done"] for r in rows)
    return {
        "date": day, "is_today": day == today, "start_hour": start, "end_hour": end, "people": rows,
        "stock": sort_stock(stock or []),
        "stats": {"total": total, "done": done, "open": sum(r["stats"]["open"] for r in rows),
                  "overdue": sum(r["stats"]["overdue"] for r in rows),
                  "meetings": len({m.get("id") for m in meetings}),
                  "unassigned": len(nobody["tasks"]),
                  "free": sum(1 for r in staff if not r["tasks"] and not r["meetings"] and r["attendance"] != "leave"),
                  "completion_rate": round(done / total * 100, 1) if total else 0.0},
    }


def _attendance_state(rec: dict | None, leave: dict | None) -> str:
    """"leave" (approved leave), "in" (checked in), "out" (checked out) or "" (not checked in)."""
    if leave:
        return "leave"
    if rec and rec.get("check_in_at"):
        return "out" if rec.get("check_out_at") else "in"
    return ""


def sort_stock(items: list) -> list:
    """Goods coming in and going out: late first, then by date, deliveries after receipts."""
    return sorted(items, key=lambda i: (i.get("done", False), not i.get("late"), i.get("date") or "", i.get("kind"),
                                        i.get("no") or ""))


def build_week(days: list, people: list, tasks: list, meetings: list, on_leave: dict, today: str,
               stock: list | None = None) -> dict:
    """People x 7 days. `on_leave` {(user_id, day): leave}. Each cell: the day's tasks (by time) and meetings."""
    rows, by_name = [], {}

    def blank(pid, name):
        return {"id": pid, "name": name, "days": {d: {"tasks": [], "meetings": [], "leave": False} for d in days}}
    for p in people:
        row = blank(p["id"], p.get("name") or p.get("username") or "")
        for d in days:
            row["days"][d]["leave"] = (p["id"], d) in on_leave
        rows.append(row)
        by_name.setdefault(key(row["name"]), row)
    nobody = blank("", "Not assigned")
    for t in tasks:
        d = day_of(t)
        if d not in nobody["days"]:
            continue
        (by_name.get(key(t.get("assigned_to"))) or nobody)["days"][d]["tasks"].append(_task_item(t, d))
    by_id = {r["id"]: r for r in rows}
    for m in meetings:
        d = m.get("date")
        if d not in nobody["days"]:
            continue
        seen = set()
        for r in [by_id.get(m.get("created_by_id")), by_name.get(key(m.get("created_by"))),
                  *[by_name.get(key(a)) for a in (m.get("attendees") or [])]]:
            if r is not None and r["id"] not in seen:
                seen.add(r["id"])
                r["days"][d]["meetings"].append(_meet_item(m))
    if any(c["tasks"] for c in nobody["days"].values()):
        rows.append(nobody)
    per_day = {d: {"total": 0, "done": 0, "meetings": set()} for d in days}
    for r in rows:
        total = done = 0
        for d, c in r["days"].items():
            c["tasks"] = _sort_tasks(c["tasks"])
            c["meetings"] = sorted(c["meetings"], key=lambda m: m.get("time") or "99:99")
            n_done = sum(1 for t in c["tasks"] if t.get("status") == "Completed" or t.get("done"))
            total += len(c["tasks"])
            done += n_done
            per_day[d]["total"] += len(c["tasks"])
            per_day[d]["done"] += n_done
            per_day[d]["meetings"] |= {m["id"] for m in c["meetings"]}
        r["stats"] = {"total": total, "done": done, "open": total - done}
    total = sum(v["total"] for v in per_day.values())
    done = sum(v["done"] for v in per_day.values())
    stock_by_day = {d: [] for d in days}
    for i in stock or []:
        if i.get("date") in stock_by_day:
            stock_by_day[i["date"]].append(i)
    return {
        "start": days[0], "end": days[-1], "days": days, "today": today, "people": rows,
        "stock": {d: sort_stock(v) for d, v in stock_by_day.items()},
        "per_day": {d: {"total": v["total"], "done": v["done"], "meetings": len(v["meetings"])}
                    for d, v in per_day.items()},
        "stats": {"total": total, "done": done, "open": total - done,
                  "meetings": len({mid for v in per_day.values() for mid in v["meetings"]}),
                  "completion_rate": round(done / total * 100, 1) if total else 0.0},
    }
