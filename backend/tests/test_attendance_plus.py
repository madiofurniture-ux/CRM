"""Attendance (docs/ATTENDANCE.md): shifts with late / half day / overtime, leave with CL/SL/EL balances, holidays,
the monthly muster (+ Excel), the today board, admin-set work locations, selfie rules and opt-in route tracking.
Synthetic people and places, in-memory database."""
import asyncio
import io
import sys
from datetime import date, timedelta
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import attendance_rules as ar  # noqa: E402
import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
H = lambda uid, name, role: {"Authorization": "Bearer " + auth.create_token(uid, name, role)}  # noqa: E731
ADMIN, STAFF, OTHER = H("a1", "boss", "admin"), H("s1", "ravi", "user"), H("o1", "oc", "admin")
SHIFT = ar.shift_for(ar.merged_settings({}), None)          # 10:00–19:00, grace 15, full 7.5 h, half 4 h, Sunday off


def utc(day: str, ist_hhmm: str) -> str:
    """An India-time clock reading on `day` as the UTC timestamp a punch is stored with."""
    h, m = (int(x) for x in ist_hhmm.split(":"))
    mins = h * 60 + m - 330
    d = date.fromisoformat(day) + timedelta(days=mins // 1440)
    mins %= 1440
    return f"{d.isoformat()}T{mins // 60:02d}:{mins % 60:02d}:00+00:00"


def punch(day, cin, cout=None, **kw):
    rec = {"check_in_at": utc(day, cin), "status": "present", **kw}
    if cout:
        rec["check_out_at"] = utc(day, cout)
        a, b = (int(x[:2]) * 60 + int(x[3:]) for x in (cin, cout))
        rec["duration_min"] = b - a
    return rec


# ── rules ─────────────────────────────────────────────────────────────────
def test_day_status_rules():
    today = date(2026, 9, 30)
    d = date(2026, 9, 1)                                                            # a Tuesday
    st = lambda rec, **kw: ar.day_status(d, rec, SHIFT, today=today, **kw)          # noqa: E731
    assert st(punch("2026-09-01", "09:58", "19:05"))["code"] == "P"
    late = st(punch("2026-09-01", "10:20", "19:30"))
    assert (late["code"], late["late"], late["in"]) == ("L", True, "10:20")
    assert st(punch("2026-09-01", "10:10", "15:00"))["code"] == "HD"               # 4 h 50 m
    short = st(punch("2026-09-01", "10:00", "12:00"))
    assert (short["code"], short["note"]) == ("A", "short day")
    eo = st(punch("2026-09-01", "09:00", "17:00"))                                  # 8 h, left at 17:00
    assert eo["code"] == "P" and eo["early_out"]
    ot = st(punch("2026-09-01", "09:30", "21:00"))
    assert ot["overtime_min"] == 150
    assert st(punch("2026-09-01", "10:00"))["code"] == "MC"                          # never checked out
    assert ar.day_status(today, punch("2026-09-30", "10:00"), SHIFT, today=today)["code"] == "IN"
    assert st(None)["code"] == "A"
    assert st(None, holiday="Ganesh Chaturthi")["code"] == "H"
    assert st(None, leave={"category": "SL"})["code"] == "LV"
    assert ar.day_status(date(2026, 9, 6), None, SHIFT, today=today)["code"] == "WO"  # Sunday
    assert ar.day_status(today, None, SHIFT, today=today, now_min=11 * 60)["code"] == ""   # not in yet
    assert [ar.payable(c) for c in ("P", "HD", "MC", "A", "H", "WO")] == [1, 0.5, 0.5, 0, 1, 1]
    assert ar.payable("LV", {"leave_type": "Unpaid"}) == 0


def test_leave_balances_and_route_summary():
    leaves = [{"category": "CL", "status": "Approved", "date_from": "2026-03-02", "date_to": "2026-03-04"},
              {"category": "SL", "status": "Pending", "date_from": "2026-05-10", "date_to": "2026-05-10"},
              {"leave_type": "Unpaid", "status": "Approved", "date_from": "2025-12-30", "date_to": "2026-01-02"}]
    b = {x["category"]: x for x in ar.leave_balances({"CL": 12, "SL": 6, "EL": 15}, leaves, 2026)}
    assert (b["CL"]["used"], b["CL"]["left"], b["SL"]["pending"], b["LOP"]["used"]) == (3, 9, 1, 2)
    pts = [{"lat": 17.4500, "lng": 78.3800, "at": utc("2026-09-01", f"10:{m:02d}")} for m in (0, 5, 10, 15)]
    pts += [{"lat": 17.4600, "lng": 78.3900, "at": utc("2026-09-01", "11:00")},
            {"lat": 17.4600, "lng": 78.3900, "at": utc("2026-09-01", "11:40")},
            {"lat": 19.0, "lng": 72.8, "at": utc("2026-09-01", "11:45"), "acc": 2500}]   # a GPS jump: ignored
    r = ar.route_summary(pts)
    assert r["points"] == 6 and 1.4 < r["distance_km"] < 1.6
    assert [(s["from"], s["to"]) for s in r["stops"]] == [("10:00", "10:15"), ("11:00", "11:40")]


# ── routes ────────────────────────────────────────────────────────────────
@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["attendance_plus"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user"},
            {"id": "s2", "tenant_id": T, "username": "meena", "name": "Meena", "role": "user"},
            {"id": "mf", "tenant_id": T, "username": "mf", "name": "MF login", "role": "user", "shared_login": True},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.sites.insert_many([
            {"id": "site1", "tenant_id": T, "site_name": "Kondapur showroom", "latitude": 17.4600, "longitude": 78.3600,
             "radius_meters": 150, "active": True},
            {"id": "sitex", "tenant_id": "othercorp", "site_name": "Elsewhere", "latitude": 0, "longitude": 0,
             "radius_meters": 150, "active": True}])
        sep = "2026-09-01"
        await db.attendance.insert_many([
            {"id": "r1", "tenant_id": T, "user_id": "s1", "name": "Ravi", "date": sep, **punch(sep, "10:25", "19:10")},
            {"id": "r2", "tenant_id": T, "user_id": "s2", "name": "Meena", "date": sep, **punch(sep, "10:00", "14:30")}])
        await db.leave_requests.insert_one({"id": "lv1", "tenant_id": T, "employee_id": "s2", "category": "CL",
                                            "leave_type": "Paid", "status": "Approved", "date_from": "2026-09-02",
                                            "date_to": "2026-09-03"})
    asyncio.run(seed())
    return TestClient(server.app), db


def test_settings_profiles_and_holidays(api):
    client, db = api
    assert client.put("/api/attendance/settings", headers=ADMIN, json={"shift_start": "11:00", "shift_end": "10:00"}
                      ).status_code == 400
    s = client.put("/api/attendance/settings", headers=ADMIN, json={"shift_start": "09:30", "grace_min": 10,
                                                                     "leave_quota": {"CL": 10}}).json()
    assert (s["shift_start"], s["grace_min"], s["leave_quota"]["CL"], s["shift_end"]) == ("09:30", 10, 10, "19:00")
    assert client.put("/api/attendance/settings", headers=STAFF, json={}).status_code == 403
    # Work location and tracking per person; another company's location is refused.
    bad = client.put("/api/attendance/profiles/s1", headers=ADMIN, json={"site_ids": ["sitex"]})
    assert bad.status_code == 400
    ok = client.put("/api/attendance/profiles/s1", headers=ADMIN,
                    json={"site_ids": ["site1"], "tracking": True, "shift_start": "11:00", "shift_end": "20:00"})
    assert ok.status_code == 200, ok.text
    me = client.get("/api/attendance/settings", headers=STAFF).json()["me"]
    assert (me["shift_start"], me["tracking"], me["site_ids"]) == ("11:00", True, ["site1"])
    # The check-in is judged against the location the admin chose.
    fence = client.get("/api/attendance/geofence?lat=17.46&lng=78.36", headers=STAFF).json()
    assert fence["site_name"] == "Kondapur showroom"
    staff = client.get("/api/attendance/profiles", headers=ADMIN).json()
    assert [p["name"] for p in staff] == ["Boss", "Meena", "Ravi"]                     # no shared login
    # Holidays
    h = client.post("/api/attendance/holidays", headers=ADMIN, json={"date": "2026-09-14", "name": "Ganesh Chaturthi"})
    assert h.status_code == 200
    assert client.post("/api/attendance/holidays", headers=ADMIN, json={"date": "2026-09-14", "name": "x"}).status_code == 409
    assert [x["name"] for x in client.get("/api/attendance/holidays?year=2026", headers=STAFF).json()] == ["Ganesh Chaturthi"]
    assert client.get("/api/attendance/holidays?year=2026", headers=OTHER).json() == []


def test_muster_and_excel(api):
    client, _ = api
    client.post("/api/attendance/holidays", headers=ADMIN, json={"date": "2026-09-14", "name": "Ganesh Chaturthi"})
    m = client.get("/api/attendance/muster?month=2026-09", headers=ADMIN).json()
    rows = {r["name"]: r for r in m["rows"]}
    ravi, meena = rows["Ravi"]["days"], rows["Meena"]["days"]
    assert ravi[0]["code"] == "L" and meena[0]["code"] == "HD"                         # 1st: late / 4 h 30
    assert meena[1]["code"] == "LV" and meena[2]["code"] == "LV"                       # approved CL
    assert ravi[13]["code"] == "H" and ravi[5]["code"] == "WO"                         # 14th holiday, 6th Sunday
    assert ravi[1]["code"] == "A"                                                      # no punch
    t = rows["Meena"]["totals"]
    assert (t["HD"], t["LV"], t["H"]) == (1, 2, 1)
    assert client.get("/api/attendance/muster?month=2026-09", headers=STAFF).status_code == 403
    x = client.get("/api/attendance/muster.xlsx?month=2026-09", headers=ADMIN)
    ws = openpyxl.load_workbook(io.BytesIO(x.content)).active
    assert ws["A1"].value == "Name" and [ws.cell(row=r, column=3).value for r in (2, 3, 4)] == ["A", "HD", "L"]
    me = client.get("/api/attendance/me?month=2026-09", headers=STAFF).json()
    assert me["days"][0]["code"] == "L" and {b["category"] for b in me["leave"]} == {"CL", "SL", "EL", "LOP"}


def test_days_before_joining_are_blank_not_absent(api):
    client, db = api
    # Login made on 10 Sep (IST): the 2nd–9th are blank; a punch before it still shows.
    asyncio.run(db.users.update_one({"id": "s1"}, {"$set": {"created_at": "2026-09-09T20:00:00+00:00"}}))
    ravi = {r["name"]: r for r in client.get("/api/attendance/muster?month=2026-09", headers=ADMIN).json()["rows"]}["Ravi"]
    assert ravi["from"] == "2026-09-10"
    assert ravi["days"][0]["code"] == "L" and ravi["days"][1]["code"] == "" and ravi["days"][10]["code"] == "A"
    assert all(d["code"] == "" for d in ravi["days"][1:9])
    # The admin can set the joining date instead.
    assert client.put("/api/attendance/profiles/s1", headers=ADMIN, json={"joined_on": "1 Sep"}).status_code == 400
    assert client.put("/api/attendance/profiles/s1", headers=ADMIN, json={"joined_on": "2026-09-01"}).status_code == 200
    ravi = {r["name"]: r for r in client.get("/api/attendance/muster?month=2026-09", headers=ADMIN).json()["rows"]}["Ravi"]
    assert ravi["days"][1]["code"] == "A"
    prof = {p["user_id"]: p for p in client.get("/api/attendance/profiles", headers=ADMIN).json()}["s1"]
    assert (prof["joined_on"], prof["counts_from"]) == ("2026-09-01", "2026-09-01")


def test_today_board_selfie_and_reminder(api):
    client, db = api
    asyncio.run(db.settings.insert_one({"tenant_id": T, "key": "office", "lat": 17.46, "lng": 78.36, "radius_m": 200}))
    asyncio.run(db.settings.insert_one({"tenant_id": T, "key": "attendance", "selfie_required": True}))
    r = client.post("/api/attendance/check-in", headers=STAFF, json={"lat": 17.46, "lng": 78.36})
    assert r.status_code == 400 and "selfie" in r.json()["detail"]
    selfie = "data:image/jpeg;base64," + "A" * 2000
    assert client.post("/api/attendance/check-in", headers=STAFF,
                       json={"lat": 17.46, "lng": 78.36, "photo_url": "javascript:alert(1)"}).status_code == 400
    r = client.post("/api/attendance/check-in", headers=STAFF, json={"lat": 17.46, "lng": 78.36, "photo_url": selfie})
    assert r.status_code == 200 and r.json()["date"] == lc.today_iso()                # India-time date
    board = client.get("/api/attendance/board", headers=ADMIN).json()
    ravi = next(x for x in board["rows"] if x["name"] == "Ravi")
    assert ravi["state"] in ("In", "Missed check-out") and ravi["selfie"]
    assert client.get("/api/attendance/board", headers=STAFF).status_code == 403
    items = client.get("/api/reminders", headers=STAFF).json()["items"]
    assert any(i["kind"] == "attendance" and i["title"] == "Check out" for i in items)


def test_route_tracking_is_opt_in_and_only_while_checked_in(api):
    client, db = api
    asyncio.run(db.settings.insert_one({"tenant_id": T, "key": "office", "lat": 17.46, "lng": 78.36, "radius_m": 200}))
    p = {"lat": 17.4601, "lng": 78.3601, "acc": 12}
    assert client.post("/api/attendance/track", headers=STAFF, json=p).status_code == 403     # not switched on
    client.put("/api/attendance/profiles/s1", headers=ADMIN, json={"tracking": True})
    assert client.post("/api/attendance/track", headers=STAFF, json=p).json()["kept"] is False  # not checked in
    client.post("/api/attendance/check-in", headers=STAFF, json={"lat": 17.46, "lng": 78.36})
    assert client.post("/api/attendance/track", headers=STAFF, json=p).json()["kept"] is True
    assert client.post("/api/attendance/track", headers=STAFF, json=p).json()["reason"] == "too soon"
    assert client.get("/api/attendance/track?user_id=s1", headers=STAFF).status_code == 403
    route = client.get("/api/attendance/track?user_id=s1", headers=ADMIN).json()
    assert route["points"] == 1 and route["path"][0]["lat"] == 17.4601
    assert asyncio.run(db.audit_log.count_documents({"action": "attendance_route_viewed"})) == 1
    assert client.get("/api/attendance/track?user_id=s1", headers=OTHER).json()["points"] == 0   # other company
    client.post("/api/attendance/check-out", headers=STAFF, json={"lat": 17.46, "lng": 78.36})
    assert client.post("/api/attendance/track", headers=STAFF, json=p).json()["kept"] is False   # checked out: stops
