"""Bulk actions on a list (docs/BULK_ACTIONS.md): pure rules, no database.

One call changes up to MAX_IDS records. The server applies the change to each record through the same path as a
single save (rules, stage gates, scope, automations, audit trail), so this module only checks the request and shapes
the per-record change and the answer.

Like Salesforce's Mass Transfer and Dynamics' Assign / Edit on selected rows: every record is tried, and the ones that
can't change are listed with the reason instead of stopping the rest.
"""
from __future__ import annotations

import re

MAX_IDS = 200                 # records in one call
MAX_SELECT_ALL = 2000         # "select all that match" reads at most this many ids
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

# action -> what the screen calls it
LEAD_ACTIONS = {
    "owner": "Change owner",
    "stage": "Change stage",
    "follow_up": "Set follow-up date",
    "team": "Set team",
}
# Walk-ins and quotations: give them to someone else, or move them to another stage.
VISITOR_ACTIONS = {"owner": "Change who attends", "stage": "Change stage"}
QUOTE_ACTIONS = {"owner": "Change owner", "stage": "Change stage"}
ACTIONS = {"lead": LEAD_ACTIONS, "visitor": VISITOR_ACTIONS, "quote": QUOTE_ACTIONS}


class BulkError(ValueError):
    """A request that can't be run at all (bad action, too many ids, missing value)."""


def clean_ids(raw) -> list[str]:
    """The ids to change, in the order sent, each once. Refuses an empty list, more than MAX_IDS, or a value that
    isn't a plain id (so an operator document can never reach a query)."""
    if not isinstance(raw, list) or not raw:
        raise BulkError("Pick at least one record.")
    out, seen = [], set()
    for v in raw:
        if not isinstance(v, str) or not _ID.match(v):
            raise BulkError("One of the selected records has a bad id.")
        if v not in seen:
            seen.add(v)
            out.append(v)
    if len(out) > MAX_IDS:
        raise BulkError(f"At most {MAX_IDS} records can be changed in one go.")
    return out


def clean_batch_id(raw) -> str:
    """A batch id the screen sends back to keep a long "select all" run as one batch; blank when none."""
    if raw in (None, ""):
        return ""
    if not isinstance(raw, str) or not _ID.match(raw):
        raise BulkError("Bad batch id.")
    return raw


def lead_change(action: str, value) -> dict:
    """The request's value, checked for the action. Owner and team carry an id the server resolves; stage carries
    the stage and, for a lost stage, the reason; follow-up carries a date or blank to clear it."""
    return change("lead", action, value)


def change(entity: str, action: str, value) -> dict:
    """`lead_change` for any list with bulk actions: the action must be one that list offers."""
    if action not in ACTIONS.get(entity, {}):
        raise BulkError("Unknown action.")
    if action == "owner":
        if not isinstance(value, str) or not _ID.match(value):
            raise BulkError("Pick the new owner.")
        return {"owner_id": value}
    if action == "team":
        if value in (None, ""):
            return {"team_id": ""}
        if not isinstance(value, str) or not _ID.match(value):
            raise BulkError("Pick a team.")
        return {"team_id": value}
    if action == "follow_up":
        v = "" if value is None else value
        if not isinstance(v, str) or (v and not _DATE.match(v)):
            raise BulkError("Pick a follow-up date.")
        return {"follow_up_date": v}
    # stage
    if isinstance(value, str):
        value = {"stage": value}
    if not isinstance(value, dict) or not isinstance(value.get("stage"), str) or not value["stage"].strip():
        raise BulkError("Pick a stage.")
    out = {"stage": value["stage"].strip()[:80]}
    for k in ("lost_reason", "lost_note"):
        if isinstance(value.get(k), str) and value[k].strip():
            out[k] = value[k].strip()[:500]
    return out


def skip_reason(detail) -> str:
    """A refused save's message, in words a person can read in the result list."""
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("detail") or ""
    if isinstance(detail, list):                       # pydantic validation errors
        detail = "; ".join(str((d or {}).get("msg", d)) for d in detail[:3])
    text = str(detail or "").strip()
    if text in ("", "Not found"):
        return "Not found, or outside what you can change"
    return text[:300]


def result(batch_id: str, action: str, done: list, skipped: list, held: list) -> dict:
    """The answer: what changed, what didn't and why, and the customer messages held back."""
    return {"batch_id": batch_id, "action": action, "done": done, "done_count": len(done),
            "skipped": skipped, "skipped_count": len(skipped), "held_messages": held}
