"""Site visits (work orders) and their measurements (docs/DATA_MODEL_FIXES.md "Site visits").

A `site_visits` row is one trip to a site: a survey, a measurement, an installation, a Madio Architectural Plasters
application, a snag or a service call. It is scheduled for a time (IST, "YYYY-MM-DDTHH:MM"), has a crew (user ids),
goes Planned → In progress (check-in) → Done (check-out), or Cancelled, and keeps photos and notes. Measurements are
its children (`measurements`: an opening or an area, width × height in mm, sq ft). Existing surveys point at their visit
(`site_surveys.visit_id`, `dw_surveys.visit_id`); a service ticket can schedule a "service" visit. Nothing here reads or
writes the database.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

import lifecycle as lc

TYPES = ("survey", "measurement", "install", "application", "snag", "service")
PLANNED, IN_PROGRESS, DONE, CANCELLED = "Planned", "In progress", "Done", "Cancelled"
STATUSES = (PLANNED, IN_PROGRESS, DONE, CANCELLED)
CLOSED = {DONE, CANCELLED}
MOVES = {PLANNED: {PLANNED, IN_PROGRESS, DONE, CANCELLED}, IN_PROGRESS: {IN_PROGRESS, DONE, CANCELLED},
         DONE: {DONE}, CANCELLED: {CANCELLED}}
SQFT_PER_SQMM = 1 / 92903.04
_WHEN = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$")


def clean_when(value) -> str:
    """An IST date or date-time as "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM"; ValueError otherwise."""
    v = str(value or "").strip().replace(" ", "T")[:16]
    if not v:
        raise ValueError("Pick when the visit is")
    if not _WHEN.match(v) or not lc.parse_date(v[:10]):
        raise ValueError("The visit time reads as YYYY-MM-DD or YYYY-MM-DDTHH:MM")
    return v


def check_move(old: str, new: str) -> None:
    if new not in STATUSES:
        raise ValueError(f"Status is one of {', '.join(STATUSES)}")
    if new not in MOVES.get(old or PLANNED, {new}):
        raise ValueError(f"A visit that is {old} can't become {new}")


def next_no(existing: Iterable[str], today: str) -> str:
    """The next VIS-YYMM-NNN candidate for _claim_series_no (one running number across months)."""
    top = 0
    for no in existing or ():
        m = re.match(r"^VIS-\d{4}-(\d+)$", str(no or ""))
        if m:
            top = max(top, int(m.group(1)))
    return f"VIS-{today[2:4]}{today[5:7]}-{top + 1:03d}"


def measurement(row: dict) -> dict:
    """One measurement: an opening (D&W) or a named area, width × height in mm, sq ft worked out from them (or as
    typed when there are no sizes). ValueError when it names neither, or a size is negative."""
    opening_id = str(row.get("opening_id") or "").strip()
    area = str(row.get("area_name") or "").strip()[:120]
    if not opening_id and not area:
        raise ValueError("A measurement is for an opening or a named area")
    w, h = lc.money(row.get("w")), lc.money(row.get("h"))
    if w < 0 or h < 0 or lc.money(row.get("sqft")) < 0:
        raise ValueError("Sizes can't be negative")
    sqft = round(w * h * SQFT_PER_SQMM, 2) if w and h else round(lc.money(row.get("sqft")), 2)
    return {"opening_id": opening_id, "area_name": area, "w": w, "h": h, "sqft": sqft,
            "notes": str(row.get("notes") or "").strip()[:500]}


def from_survey(kind: str, survey: dict) -> dict:
    """The Done visit an existing survey gets in the backfill (it already happened)."""
    day = str(survey.get("survey_date") or survey.get("date") or survey.get("created_at") or "")[:10]
    return {"type": "measurement" if kind == "dw" else "survey", "status": DONE, "scheduled_at": day,
            "project_id": survey.get("project_id") or "", "lead_id": survey.get("lead_id") or "",
            "customer_id": survey.get("customer_id") or "", "division": survey.get("division") or "",
            "crew": [], "crew_names": [n for n in [str(survey.get("surveyor") or "").strip()] if n],
            "notes": f"From {'D&W survey' if kind == 'dw' else 'site survey'} "
                     f"{survey.get('survey_id') or survey.get('survey_no') or ''}".strip(),
            "photos": [], "check_in_at": "", "check_out_at": ""}


IST = timezone(timedelta(hours=5, minutes=30))


def ist_day(stamp) -> str:
    """The IST day ("YYYY-MM-DD") of a stored timestamp such as check_in_at; "" when there is none."""
    v = str(stamp or "").strip()
    if not v:
        return ""
    try:
        when = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return v[:10] if lc.parse_date(v[:10]) else ""
    if when.tzinfo is None:
        return when.date().isoformat()
    return when.astimezone(IST).date().isoformat()


def visit_day(visit: dict) -> str:
    """The day a visit is listed, sorted and counted on. A Done visit: the day it actually happened (`visited_on`, which
    staff can change when it was marked done later; older visits without one read the day they were checked in, else
    out, else the planned day). Any other visit: the day it is planned for."""
    planned = str(visit.get("scheduled_at") or "")[:10]
    if visit.get("status") != DONE:
        return planned
    return (str(visit.get("visited_on") or "")[:10] or ist_day(visit.get("check_in_at"))
            or ist_day(visit.get("check_out_at")) or planned)


def default_visited_on(visit: dict, today: str) -> str:
    """The day a visit being marked done is recorded against when nobody picks one: the day it was checked in, else the
    planned day if that has come, else today."""
    planned = str(visit.get("scheduled_at") or "")[:10]
    checked_in = ist_day(visit.get("check_in_at"))
    if checked_in and checked_in <= today:
        return checked_in
    return planned if planned and planned <= today else today


def clean_visited_on(value, today: str) -> str:
    """The day a visit actually happened, "YYYY-MM-DD", not after today (IST); ValueError otherwise."""
    v = str(value or "").strip()[:10]
    parsed = lc.parse_date(v) if v else None
    if not parsed or not re.match(r"^\d{4}-\d{2}-\d{2}$", v):
        raise ValueError("Pick the day the visit happened (YYYY-MM-DD)")
    if parsed.isoformat() > today:
        raise ValueError("The visit date can't be after today")
    return parsed.isoformat()


def in_window(visit: dict, date_from: Optional[str], date_to: Optional[str]) -> bool:
    day = visit_day(visit)
    return (not date_from or day >= date_from) and (not date_to or day <= date_to)
