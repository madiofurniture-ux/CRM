"""New-lead response clock (docs/LEAD_RESPONSE.md): every new lead gets a time by which someone should have called,
messaged or met the customer, counted in working hours (India time). Pure functions only, no database: server.py reads
the records and writes the results.

Salesforce: lead escalation rules with time-based actions on business hours. Dynamics 365: an SLA on the lead with a
warning and a failure time, counted against a customer-service calendar.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Iterable, Optional
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

DEFAULTS = {
    "enabled": True,
    "hours": 2.0,               # owner alerted this many working hours after the lead came in
    "escalate_hours": 4.0,      # the manager is told at this point
    "start": "10:00",           # working hours, India time
    "end": "20:00",
    "days": [0, 1, 2, 3, 4, 5],  # Monday to Saturday (Python weekday numbers)
    "holidays": [],             # "YYYY-MM-DD"
    "escalate_to": "",          # a staff account id; "" = the owner's manager (their Reports to)
}
DUE_SOON_MINUTES = 30
# What counts as reaching the customer in the lead's own follow-up log (POST /log kinds). A plain note doesn't.
CONTACT_LOG_KINDS = frozenset({"call", "visit", "meeting", "whatsapp", "email"})

# Fields only the server writes; a form or the API can't set them.
SERVER_FIELDS = ("first_contacted_at", "response_due_at", "response_escalate_at", "response_alerted_at",
                 "response_escalated_at")
STATES = ("waiting", "due_soon", "overdue", "contacted")
# What is written as the lead is made (a WhatsApp capture note, the "created" stage entry) isn't contact.
CREATION_GRACE = timedelta(seconds=5)


class ResponseSettingsError(ValueError):
    pass


def _hhmm(value: Any, label: str) -> str:
    s = str(value or "").strip()
    try:
        h, m = s.split(":")
        h, m = int(h), int(m)
    except (ValueError, AttributeError):
        raise ResponseSettingsError(f"{label} must be a time like 10:00")
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ResponseSettingsError(f"{label} must be a time like 10:00")
    return f"{h:02d}:{m:02d}"


def clean_settings(payload: Any) -> dict:
    """The company's settings, checked. Missing keys take the defaults; a wrong value is an error the screen shows."""
    raw = payload if isinstance(payload, dict) else {}
    out = dict(DEFAULTS)
    if "enabled" in raw:
        out["enabled"] = bool(raw["enabled"])
    for key, label in (("hours", "Alert after"), ("escalate_hours", "Tell the manager after")):
        if key in raw and raw[key] not in (None, ""):
            try:
                out[key] = round(float(raw[key]), 2)
            except (TypeError, ValueError):
                raise ResponseSettingsError(f"{label} must be a number of hours")
            if not 0.25 <= out[key] <= 72:
                raise ResponseSettingsError(f"{label} must be between 0.25 and 72 working hours")
    if out["escalate_hours"] <= out["hours"]:
        raise ResponseSettingsError("The manager should be told later than the owner")
    if "start" in raw:
        out["start"] = _hhmm(raw["start"], "Working hours start")
    if "end" in raw:
        out["end"] = _hhmm(raw["end"], "Working hours end")
    if out["end"] <= out["start"]:
        raise ResponseSettingsError("Working hours must end after they start")
    if "days" in raw:
        days = raw["days"] if isinstance(raw["days"], list) else []
        try:
            out["days"] = sorted({int(d) for d in days if 0 <= int(d) <= 6})
        except (TypeError, ValueError):
            raise ResponseSettingsError("Working days must be weekday numbers")
        if not out["days"]:
            raise ResponseSettingsError("Pick at least one working day")
    if "holidays" in raw:
        hols = []
        for h in raw["holidays"] if isinstance(raw["holidays"], list) else []:
            try:
                hols.append(date.fromisoformat(str(h).strip()).isoformat())
            except ValueError:
                raise ResponseSettingsError(f"Holiday {h!r} must be a date like 2026-12-25")
        out["holidays"] = sorted(set(hols))
    if "escalate_to" in raw:
        out["escalate_to"] = str(raw["escalate_to"] or "").strip()
    return out


def _parse(value: Any) -> Optional[datetime]:
    """An ISO time as an aware datetime; a naive one is taken as India time."""
    if isinstance(value, datetime):
        dt = value
    else:
        s = str(value or "").strip()
        if not s:
            return None
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            try:
                dt = datetime.combine(date.fromisoformat(s[:10]), time(0, 0))
            except ValueError:
                return None
    return dt if dt.tzinfo else dt.replace(tzinfo=IST)


def _working_day(d: date, s: dict) -> bool:
    return d.weekday() in s["days"] and d.isoformat() not in s["holidays"]


def _window(d: date, s: dict) -> tuple[datetime, datetime]:
    sh, sm = map(int, s["start"].split(":"))
    eh, em = map(int, s["end"].split(":"))
    return (datetime.combine(d, time(sh, sm), tzinfo=IST), datetime.combine(d, time(eh, em), tzinfo=IST))


def add_working_hours(start: Any, hours: float, settings: dict) -> Optional[datetime]:
    """`start` plus `hours` of working time, in India time. Time outside working hours (evenings, closed days,
    holidays) doesn't count, so a lead at 7:30 pm with 2 hours is due at 11:30 the next working morning."""
    s = {**DEFAULTS, **(settings or {})}
    cur = _parse(start)
    if cur is None:
        return None
    cur = cur.astimezone(IST)
    left = timedelta(hours=float(hours))
    # Enough calendar days for the working days `hours` needs (a short window needs many), each of which can sit
    # in a week with one working day, plus a year of holidays. Only a calendar with no working day at all runs out.
    first, last = _window(cur.date(), s)
    per_day = max((last - first).total_seconds(), 60.0)
    for _ in range(int(left.total_seconds() / per_day + 2) * 7 + 400):
        d = cur.date()
        if _working_day(d, s):
            open_at, close_at = _window(d, s)
            if cur < open_at:
                cur = open_at
            if cur < close_at:
                room = close_at - cur
                if left <= room:
                    return cur + left
                left -= room
        cur = datetime.combine(d + timedelta(days=1), time(0, 0), tzinfo=IST)
    return None


def to_iso(dt: Optional[datetime]) -> str:
    return dt.astimezone(timezone.utc).isoformat() if dt else ""


def clock_for(created_at: Any, settings: dict) -> dict:
    """The two times a new lead is given: when its owner is alerted and when the manager is told."""
    s = {**DEFAULTS, **(settings or {})}
    return {"response_due_at": to_iso(add_working_hours(created_at, s["hours"], s)),
            "response_escalate_at": to_iso(add_working_hours(created_at, s["escalate_hours"], s))}


def state(lead: dict, now: Any = None) -> str:
    """Where a lead's first response stands: contacted / overdue / due_soon (last 30 minutes) / waiting, or '' for a
    lead with no clock (made before the feature, imported, or with the clock switched off)."""
    if (lead or {}).get("first_contacted_at"):
        return "contacted"
    due = _parse((lead or {}).get("response_due_at"))
    if due is None:
        return ""
    now_dt = _parse(now) or datetime.now(timezone.utc)
    if now_dt >= due:
        return "overdue"
    if due - now_dt <= timedelta(minutes=DUE_SOON_MINUTES):
        return "due_soon"
    return "waiting"


def _after(value: Any, since: Optional[datetime], grace: timedelta = timedelta(0)) -> Optional[datetime]:
    dt = _parse(value)
    if dt is None or (since is not None and dt < since + grace):
        return None
    return dt


def _names(values: Iterable[str]) -> set:
    return {str(v or "").strip().lower() for v in values or () if str(v or "").strip()}


def first_contact(lead: dict, *, calls: Iterable[dict] = (), messages: Iterable[dict] = (),
                  first_stages: Iterable[str] = (), closed_stages: Iterable[str] = ()) -> str:
    """When someone first reached the customer since the lead came in, or ''. Counts: a logged call, a WhatsApp
    message a person sent them (the caller passes only those, not auto-replies or broadcasts), a call / visit /
    meeting / WhatsApp / email entry in the lead's follow-up log, or the lead moved on from its first stage (a move
    straight to Won or Lost doesn't count). A plain note doesn't count, and nor does what was written as the lead was
    made (the WhatsApp capture note, the 'created' stage entry)."""
    since = _parse(lead.get("created_at"))
    found: list[datetime] = []
    for c in calls or ():
        t = _after(c.get("created_at") or c.get("date"), since)
        if t:
            found.append(t)
    for m in messages or ():
        if str(m.get("direction") or "") == "outbound":
            t = _after(m.get("created_at"), since)
            if t:
                found.append(t)
    for e in lead.get("log") or ():
        if str(e.get("kind") or "").lower() in CONTACT_LOG_KINDS:
            t = _after(e.get("at"), since, CREATION_GRACE)
            if t:
                found.append(t)
    first, closed = _names(first_stages), _names(closed_stages)
    if first:
        for h in lead.get("stage_history") or ():
            to = str(h.get("to") or "").strip().lower()
            if to and to not in first and to not in closed:
                t = _after(h.get("at"), since, CREATION_GRACE)
                if t:
                    found.append(t)
    return to_iso(min(found)) if found else ""


def moved_on(stage: Any, first_stages: Iterable[str] = (), closed_stages: Iterable[str] = ()) -> bool:
    """The lead is past its first stage and still open: someone has worked it."""
    s = str(stage or "").strip().lower()
    first = _names(first_stages)
    return bool(s and first and s not in first and s not in _names(closed_stages))


def due_actions(lead: dict, now: Any = None, closed_stages: Iterable[str] = ()) -> list:
    """What the check should do for this lead now: 'alert' (owner) and / or 'escalate' (manager), each once."""
    if not lead or lead.get("first_contacted_at") or not lead.get("response_due_at"):
        return []
    if str(lead.get("stage") or "").strip().lower() in (_names(closed_stages) or {"won", "lost"}):
        return []
    now_dt = _parse(now) or datetime.now(timezone.utc)
    out = []
    due = _parse(lead.get("response_due_at"))
    if due and now_dt >= due and not lead.get("response_alerted_at"):
        out.append("alert")
    esc = _parse(lead.get("response_escalate_at"))
    if esc and now_dt >= esc and not lead.get("response_escalated_at"):
        out.append("escalate")
    return out


def ist_label(value: Any) -> str:
    """A time for a message: '2:30 pm' today in India time, or '15 Dec, 2:30 pm'."""
    dt = _parse(value)
    if dt is None:
        return ""
    dt = dt.astimezone(IST)
    h = dt.strftime("%I:%M %p").lstrip("0").lower()
    return f"{dt.day} {dt.strftime('%b')}, {h}"
