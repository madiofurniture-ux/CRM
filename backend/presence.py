"""Team status for the Discussions board and the Team panel: online / in a meeting / in the showroom / on site /
away / offline. Pure rules; the routes are the "Presence" block of server.py.

Each open CRM tab sends a heartbeat (POST /presence/heartbeat) about once a minute. Someone whose last heartbeat is
older than ONLINE_SECONDS is offline, whatever they set. While online, a status they chose themselves wins
(PUT /presence/me), then a meeting of theirs in the Meet Planner that is on right now, then plain "online".
"""
from __future__ import annotations

from datetime import datetime, timezone

ONLINE_SECONDS = 180
MANUAL = {"in_showroom": "In showroom", "in_meeting": "In a meeting", "on_site": "On site", "away": "Away"}
LABELS = {"online": "Online", **MANUAL, "offline": "Offline"}


def _parse(ts: str):
    try:
        dt = datetime.fromisoformat(str(ts or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def is_online(last_seen: str, now: datetime) -> bool:
    seen = _parse(last_seen)
    return bool(seen) and 0 <= (now - seen).total_seconds() <= ONLINE_SECONDS


def status_of(row: dict | None, now: datetime, in_meeting: bool = False) -> str:
    row = row or {}
    if not is_online(row.get("last_seen", ""), now):
        return "offline"
    manual = row.get("status") or ""
    if manual in MANUAL:
        return manual
    return "in_meeting" if in_meeting else "online"


def clean_status(value) -> str:
    v = str(value or "").strip()
    if v in ("", "online", "auto"):
        return ""
    if v not in MANUAL:
        raise ValueError(f"Status must be one of: online, {', '.join(MANUAL)}")
    return v


def meeting_now(meet: dict, today: str, hhmm_now: str, hhmm) -> bool:
    """Is this Meet Planner entry on right now (IST wall clock)? `hhmm` reads "2:30 pm"-style times."""
    if meet.get("date") != today or meet.get("status") in ("Cancelled", "Done"):
        return False
    start, end = hhmm(meet.get("start_time")), hhmm(meet.get("end_time"))
    if not start:
        return False
    if not end:                                      # an open-ended meeting counts for an hour
        h, m = int(start[:2]), int(start[3:])
        end = f"{min(h + 1, 23):02d}:{m:02d}"
    return start <= hhmm_now < end
