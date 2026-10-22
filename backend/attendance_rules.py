"""Attendance rules (docs/ATTENDANCE.md): shifts, day status, muster totals, leave balances and route summaries.
Pure functions, no database: server.py's attendance routes load the records and settings and call these.

A day's status, from its punches and the person's shift:
- no check-in: Leave (approved leave), Holiday, Weekly off, Absent (a past or current working day), or nothing yet
  (a future day);
- checked in, not out: today "In"; a past day "Missed check-out" (counted as a half day, as payroll always has);
- worked at least the full-day minutes: Present; at least the half-day minutes: Half day; less: Absent (short day);
- flags on top: Late (in after shift start + grace), Early out (out before shift end − grace), overtime minutes
  (worked beyond the shift's length, when 30 minutes or more).
Times are India time; punches are stored as UTC timestamps."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

DEFAULT_SETTINGS = {
    "shift_start": "10:00",          # HH:MM, India time
    "shift_end": "19:00",
    "grace_min": 15,                 # late / early-out allowance
    "full_day_min": 450,             # 7.5 h worked = a full day
    "half_day_min": 240,             # 4 h = a half day
    "weekly_off": [6],               # 0 = Monday … 6 = Sunday
    "selfie_required": False,
    "track_interval_min": 5,         # route tracking: one point every N minutes
    "leave_quota": {"CL": 12, "SL": 6, "EL": 15},   # days per calendar year; LOP is unpaid, no quota
    "checkout_reminder_min": 30,     # remind to check out this long after shift end
}
LEAVE_CATEGORIES = {"CL": "Casual leave", "SL": "Sick leave", "EL": "Earned leave", "LOP": "Loss of pay"}
OVERTIME_MIN_THRESHOLD = 30
# Muster codes, one per day.
CODES = {"P": "Present", "L": "Late", "HD": "Half day", "A": "Absent", "LV": "Leave", "H": "Holiday",
         "WO": "Weekly off", "MC": "Missed check-out", "IN": "In", "": "—"}


def merged_settings(saved: Optional[dict]) -> dict:
    out = {**DEFAULT_SETTINGS, **{k: v for k, v in (saved or {}).items() if k in DEFAULT_SETTINGS and v is not None}}
    out["leave_quota"] = {**DEFAULT_SETTINGS["leave_quota"], **((saved or {}).get("leave_quota") or {})}
    return out


def clean_settings(payload: dict) -> dict:
    """The company's attendance settings from an admin's form. Raises ValueError with a message for the person."""
    s = merged_settings(payload)
    for f in ("shift_start", "shift_end"):
        if parse_hhmm(s[f]) is None:
            raise ValueError(f"{f.replace('_', ' ').capitalize()} must be a time like 10:00")
    if parse_hhmm(s["shift_end"]) <= parse_hhmm(s["shift_start"]):
        raise ValueError("Shift end must be after shift start")
    for f, lo, hi in (("grace_min", 0, 180), ("full_day_min", 60, 960), ("half_day_min", 30, 720),
                      ("track_interval_min", 1, 60), ("checkout_reminder_min", 0, 600)):
        try:
            s[f] = int(s[f])
        except (TypeError, ValueError):
            raise ValueError(f"{f.replace('_', ' ')} must be a number")
        if not lo <= s[f] <= hi:
            raise ValueError(f"{f.replace('_', ' ')} must be between {lo} and {hi}")
    if s["half_day_min"] >= s["full_day_min"]:
        raise ValueError("A half day must be shorter than a full day")
    s["weekly_off"] = sorted({int(d) for d in s["weekly_off"] if str(d).isdigit() and 0 <= int(d) <= 6})
    s["selfie_required"] = bool(s["selfie_required"])
    s["leave_quota"] = {k: max(0, min(60, int(float(v or 0)))) for k, v in s["leave_quota"].items()
                        if k in ("CL", "SL", "EL")}
    return s


def parse_hhmm(v) -> Optional[int]:
    """"09:30" → 570 minutes after midnight; None when not a time."""
    try:
        h, m = str(v or "").strip().split(":")[:2]
        h, m = int(h), int(m)
    except (ValueError, TypeError):
        return None
    return h * 60 + m if 0 <= h < 24 and 0 <= m < 60 else None


def shift_for(settings: dict, profile: Optional[dict]) -> dict:
    """The person's shift: their own timings / weekly off when set, else the company's."""
    p = profile or {}
    start = p.get("shift_start") if parse_hhmm(p.get("shift_start")) is not None else settings["shift_start"]
    end = p.get("shift_end") if parse_hhmm(p.get("shift_end")) is not None else settings["shift_end"]
    if parse_hhmm(end) <= parse_hhmm(start):
        start, end = settings["shift_start"], settings["shift_end"]
    off = p.get("weekly_off")
    return {"start": start, "end": end, "start_min": parse_hhmm(start), "end_min": parse_hhmm(end),
            "weekly_off": settings["weekly_off"] if off in (None, "") else list(off),
            "grace_min": settings["grace_min"], "full_day_min": settings["full_day_min"],
            "half_day_min": settings["half_day_min"]}


def ist_minutes(ts: str) -> Optional[int]:
    """A stored UTC timestamp as minutes after midnight, India time."""
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    t = t.astimezone(IST)
    return t.hour * 60 + t.minute


def ist_date(ts: str) -> str:
    """A stored UTC timestamp as its India-time date (YYYY-MM-DD), or "" when it can't be read."""
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(IST).date().isoformat()


def counts_from(profile: Optional[dict], created_at: str = "") -> str:
    """First day attendance is counted for a person: the date set on their profile, else the day their login was
    made. Earlier days are blank, not absent."""
    return (profile or {}).get("joined_on") or (ist_date(created_at) if created_at else "")


def hhmm(minutes: Optional[int]) -> str:
    return "" if minutes is None else f"{minutes // 60:02d}:{minutes % 60:02d}"


def day_status(day: date, rec: Optional[dict], shift: dict, *, today: date, holiday: str = "",
               leave: Optional[dict] = None, now_min: Optional[int] = None) -> dict:
    """{code, label, late, early_out, overtime_min, worked_min, in, out, note} for one person-day."""
    out = {"code": "", "late": False, "early_out": False, "overtime_min": 0, "worked_min": 0,
           "in": "", "out": "", "note": ""}
    status = (rec or {}).get("status") or ""
    if rec and rec.get("check_in_at") and status != "absent":
        ci = ist_minutes(rec["check_in_at"])
        co = ist_minutes(rec["check_out_at"]) if rec.get("check_out_at") else None
        out["in"], out["out"] = hhmm(ci), hhmm(co)
        out["late"] = ci is not None and ci > shift["start_min"] + shift["grace_min"]
        if not rec.get("check_out_at"):
            out["code"] = "IN" if day >= today else "MC"
        else:
            worked = int(rec.get("duration_min") or 0)
            out["worked_min"] = worked
            out["early_out"] = co is not None and co < shift["end_min"] - shift["grace_min"]
            ot = worked - (shift["end_min"] - shift["start_min"])
            out["overtime_min"] = ot if ot >= OVERTIME_MIN_THRESHOLD else 0
            if worked >= shift["full_day_min"] or status == "regularized":
                out["code"] = "L" if out["late"] else "P"
            elif worked >= shift["half_day_min"]:
                out["code"] = "HD"
            else:
                out["code"], out["note"] = "A", "short day"
        if status == "flagged_out_of_bounds":
            out["note"] = (out["note"] + "; " if out["note"] else "") + "outside the work location"
    elif leave:
        out["code"], out["note"] = "LV", leave.get("category") or leave.get("leave_type") or ""
    elif holiday:
        out["code"], out["note"] = "H", holiday
    elif day.weekday() in shift["weekly_off"]:
        out["code"] = "WO"
    elif status == "absent" or day < today or (day == today and now_min is not None
                                               and now_min > shift["end_min"]):
        out["code"] = "A"
    out["label"] = CODES[out["code"]]
    return out


def payable(code: str, leave: Optional[dict] = None) -> float:
    """Payable days for a code: a half day and a missed check-out count half; unpaid leave counts nothing."""
    if code in ("P", "L", "H", "WO"):
        return 1.0
    if code in ("HD", "MC"):
        return 0.5
    if code == "LV":
        return 0.0 if (leave or {}).get("leave_type") == "Unpaid" else 1.0
    return 0.0


def month_days(month: str) -> list:
    y, m = (int(x) for x in month.split("-"))
    d = date(y, m, 1)
    out = []
    while d.month == m:
        out.append(d)
        d += timedelta(days=1)
    return out


def leave_by_day(leaves: list, days: list) -> dict:
    """{(employee_id, iso day): leave} for approved leave covering those days."""
    out = {}
    lo, hi = days[0].isoformat(), days[-1].isoformat()
    for lv in leaves:
        if lv.get("status") != "Approved":
            continue
        a, b = max(str(lv.get("date_from") or ""), lo), min(str(lv.get("date_to") or ""), hi)
        if not a or a > b:
            continue
        d = date.fromisoformat(a)
        while d.isoformat() <= b:
            out[(lv.get("employee_id"), d.isoformat())] = lv
            d += timedelta(days=1)
    return out


def leave_days(lv: dict, year: int) -> int:
    """Days of a leave request falling in `year`."""
    a = max(str(lv.get("date_from") or ""), f"{year}-01-01")
    b = min(str(lv.get("date_to") or ""), f"{year}-12-31")
    if not a or a > b:
        return 0
    return (date.fromisoformat(b) - date.fromisoformat(a)).days + 1


def leave_balances(quota: dict, leaves: list, year: int) -> list:
    """[{category, label, quota, used, pending, left}] for CL / SL / EL, plus LOP taken."""
    used, pending = {}, {}
    for lv in leaves:
        cat = lv.get("category") or ("LOP" if lv.get("leave_type") == "Unpaid" else "CL")
        n = leave_days(lv, year)
        if lv.get("status") == "Approved":
            used[cat] = used.get(cat, 0) + n
        elif lv.get("status") == "Pending":
            pending[cat] = pending.get(cat, 0) + n
    out = [{"category": c, "label": LEAVE_CATEGORIES[c], "quota": int(quota.get(c, 0)), "used": used.get(c, 0),
            "pending": pending.get(c, 0), "left": int(quota.get(c, 0)) - used.get(c, 0)} for c in ("CL", "SL", "EL")]
    out.append({"category": "LOP", "label": LEAVE_CATEGORIES["LOP"], "quota": None, "used": used.get("LOP", 0),
                "pending": pending.get("LOP", 0), "left": None})
    return out


def muster_totals(cells: list) -> dict:
    t = {"P": 0, "L": 0, "HD": 0, "A": 0, "LV": 0, "H": 0, "WO": 0, "MC": 0, "late": 0, "overtime_min": 0,
         "payable": 0.0}
    for c in cells:
        if c["code"] in t:
            t[c["code"]] += 1
        t["late"] += 1 if c.get("late") else 0
        t["overtime_min"] += c.get("overtime_min") or 0
        t["payable"] += c.get("payable", 0.0)
    t["payable"] = round(t["payable"], 1)
    return t


# ── route tracking ────────────────────────────────────────────────────────
def haversine_m(lat1, lng1, lat2, lng2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def route_summary(points: list, stop_radius_m: float = 120, stop_min: int = 10) -> dict:
    """Distance travelled and the places stayed at (≥ stop_min minutes within stop_radius_m), from tracked points
    [{lat, lng, at}] in time order. Jumps from poor GPS (accuracy over 200 m) are left out of the distance."""
    pts = [p for p in points if p.get("lat") is not None and p.get("lng") is not None
           and float(p.get("acc") or 0) <= 200]
    dist = sum(haversine_m(a["lat"], a["lng"], b["lat"], b["lng"]) for a, b in zip(pts, pts[1:]))
    stops, i = [], 0
    while i < len(pts):
        j = i
        while j + 1 < len(pts) and haversine_m(pts[i]["lat"], pts[i]["lng"], pts[j + 1]["lat"], pts[j + 1]["lng"]) <= stop_radius_m:
            j += 1
        a, b = ist_minutes(pts[i]["at"]), ist_minutes(pts[j]["at"])
        if a is not None and b is not None and b - a >= stop_min:
            stops.append({"lat": pts[i]["lat"], "lng": pts[i]["lng"], "from": hhmm(a), "to": hhmm(b),
                          "minutes": b - a})
        i = j + 1
    return {"points": len(pts), "distance_km": round(dist / 1000, 2), "stops": stops,
            "first": hhmm(ist_minutes(pts[0]["at"])) if pts else "", "last": hhmm(ist_minutes(pts[-1]["at"])) if pts else ""}
