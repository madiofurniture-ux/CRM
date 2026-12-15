"""The promoters' weekly meeting (docs/PROMOTER_MEETINGS.md): one shared record per meeting, where the promoters write
the minutes as points, the topics and what came of each, the decisions and the action items (owner, due date), and
each promoter present agrees to the minutes from their own login.

Rules kept here (no database, so they can be tested on their own):
- Agreeing is to one version of the minutes. Any change to the content after someone agreed clears every agreement,
  so nobody's name ever stands under words they didn't see (Salesforce unlocks a record and asks for resubmission;
  Dynamics / Power Automate restarts an "everyone must approve" approval).
- The minutes are agreed when every promoter marked present has agreed. They then lock, and each action item becomes
  a task for its owner (server.py does that part).
"""
from __future__ import annotations

import re
from datetime import date as _date

KINDS = ("note", "topic", "decision", "action")
KIND_LABELS = {"note": "Minutes", "topic": "Topics", "decision": "Decisions", "action": "Action items"}
TOPIC_STATES = ("agreed", "open", "parked")
DRAFT, AGREED = "Draft", "Agreed"
TEXT_MAX = 2000
TITLE_MAX = 120
HISTORY_KEEP = 200
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def clean_text(value, limit: int = TEXT_MAX) -> str:
    return re.sub(r"[ \t]+", " ", str(value or "")).strip()[:limit]


def clean_date(value, *, required: bool = False) -> str:
    s = str(value or "").strip()
    if not s:
        if required:
            raise ValueError("Pick a date")
        return ""
    if not _DATE.match(s):
        raise ValueError("A date must be YYYY-MM-DD")
    try:
        _date.fromisoformat(s)
    except ValueError:
        raise ValueError("That date doesn't exist")
    return s


def clean_time(value) -> str:
    s = str(value or "").strip()
    if s and not _TIME.match(s):
        raise ValueError("A time must be HH:MM")
    return s


def default_title(day: str) -> str:
    try:
        d = _date.fromisoformat(day)
        return f"Promoters' weekly meeting, {d.day} {d.strftime('%b %Y')}"
    except (TypeError, ValueError):
        return "Promoters' weekly meeting"


def clean_item(kind: str, body: dict, people: dict, existing: dict | None = None) -> dict:
    """The fields of one point / topic / decision / action from what a screen sent. `people` maps a promoter's user id
    to their name: an action's owner must be one of them. `existing` = the stored item when editing (only the fields
    sent change)."""
    if kind not in KINDS:
        raise ValueError("Unknown kind of item")
    body = body or {}
    out = dict(existing or {})
    if "text" in body or existing is None:
        text = clean_text(body.get("text"))
        if not text:
            raise ValueError("Write something first")
        out["text"] = text
    if kind == "topic" and ("state" in body or existing is None):
        state = str(body.get("state") or "open").strip().lower()
        if state not in TOPIC_STATES:
            raise ValueError("A topic is agreed, open or parked")
        out["state"] = state
    if kind == "topic" and "outcome" in body:
        out["outcome"] = clean_text(body.get("outcome"))
    if kind == "action":
        if "owner_id" in body or existing is None:
            owner_id = str(body.get("owner_id") or "").strip()
            if not owner_id:
                raise ValueError("Pick who will do it")
            if owner_id not in people:
                raise ValueError("The owner must be one of the promoters")
            out["owner_id"], out["owner"] = owner_id, people[owner_id]
        if "due_date" in body or existing is None:
            out["due_date"] = clean_date(body.get("due_date"))
    return out


def present_ids(meeting: dict) -> list[str]:
    return [a["user_id"] for a in meeting.get("attendees") or [] if a.get("present", True) and a.get("user_id")]


def signed_ids(meeting: dict) -> list[str]:
    return [s["user_id"] for s in meeting.get("signoffs") or [] if s.get("user_id")]


def waiting_on(meeting: dict) -> list[str]:
    signed = set(signed_ids(meeting))
    return [uid for uid in present_ids(meeting) if uid not in signed]


def all_agreed(meeting: dict) -> bool:
    present = present_ids(meeting)
    return bool(present) and not waiting_on(meeting)


def counts(meeting: dict) -> dict:
    items = meeting.get("items") or []
    out = {k: sum(1 for i in items if i.get("kind") == k) for k in KINDS}
    out["topics_agreed"] = sum(1 for i in items if i.get("kind") == "topic" and i.get("state") == "agreed")
    return out


def summary(meeting: dict) -> dict:
    """One row of the meetings list."""
    return {
        "id": meeting.get("id"), "title": meeting.get("title", ""), "date": meeting.get("date", ""),
        "status": meeting.get("status", DRAFT), "counts": counts(meeting),
        "agreed": len(signed_ids(meeting)), "needed": len(present_ids(meeting)),
        "updated_at": meeting.get("updated_at") or meeting.get("created_at", ""),
    }


def has_content(meeting: dict) -> bool:
    return bool(meeting.get("items"))


def task_fields(meeting: dict, item: dict) -> dict:
    """What an action item puts on its owner's task."""
    return {"title": item.get("text", "")[:300], "assigned_to": item.get("owner", ""),
            "due_date": item.get("due_date", ""), "category": "Meeting",
            "ref": meeting.get("id", ""), "ref_type": "promoter_meeting",
            "linked_entity_name": meeting.get("title", ""),
            "notes": f"Agreed at {meeting.get('title') or 'the promoters meeting'}"}
