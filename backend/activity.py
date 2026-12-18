"""One activity timeline for a lead, quotation or project (docs/ACTIVITY_TIMELINE.md).

Pure: the route in server.py (`GET /activity/{entity}/{id}`) fetches what the caller may see — the record's own
follow-up log, remarks and stage history, the calls, tasks and WhatsApp messages that belong to it — and this module
turns them into one list of items, newest first, each with the same shape:

    {"id", "type", "at", "by", "title", "text", "meta"}

type is one of TYPES. Tasks still to do are also returned on their own (`upcoming`, soonest first), as on a
Salesforce record page ("Upcoming & overdue" above the history).
"""
from __future__ import annotations

import re
from typing import Any, Iterable

TYPES = ("note", "remark", "stage", "call", "task", "whatsapp")
LIMIT = 300
# Log entries written by the WhatsApp composer and the quotation link (docs/WHATSAPP.md "Composer").
LOG_TITLES = {"whatsapp": "WhatsApp sent", "quote-viewed": "Customer opened the quotation",
              "whatsapp-broadcast": "WhatsApp broadcast",
              # Line price / quantity / discount changes on a quotation (docs/LEAD_TO_CASH.md "Price changes are logged").
              "price-change": "Price changed",
              # A customer changed into an architect (Change record type, docs/CONTACTS.md).
              "record-type": "Record type changed",
              # A sales order amended after conversion (docs/SALE_AMENDMENTS.md).
              "amendment": "Order amended",
              # A quotation copied into a new one (docs/QUOTATIONS.md "Copying a quotation").
              "copy": "Quotation copied"}


def _s(v: Any) -> str:
    return str(v if v is not None else "").strip()


def phone_suffix(value: Any) -> str:
    """The last ten digits of a phone (how numbers are matched across the CRM), "" when there are fewer."""
    digits = re.sub(r"\D", "", _s(value))
    return digits[-10:] if len(digits) >= 10 else ""


def _notes(record: dict) -> list:
    out = []
    for i, e in enumerate(record.get("log") or []):
        if not isinstance(e, dict):
            continue
        kind = _s(e.get("kind"))
        out.append({"id": f"log-{e.get('rid') or i}", "type": "whatsapp" if kind in ("whatsapp", "whatsapp-broadcast") else "note",
                    "at": _s(e.get("at")), "by": _s(e.get("by")),
                    "title": LOG_TITLES.get(kind) or kind or "Note", "text": _s(e.get("text")),
                    "meta": {"kind": _s(e.get("kind")), "confidence_level": e.get("confidence_level")}})
    return out


def _remarks(record: dict) -> list:
    out = []
    for i, r in enumerate(record.get("remarks_history") or []):
        if not isinstance(r, dict) or not _s(r.get("text")):
            continue
        out.append({"id": f"remark-{r.get('id') or i}", "type": "remark", "at": _s(r.get("created_at")),
                    "by": _s(r.get("author_name")), "title": "Remark", "text": _s(r.get("text")), "meta": {}})
    return out


def _stages(record: dict) -> list:
    out = []
    for i, h in enumerate(record.get("stage_history") or []):
        if not isinstance(h, dict) or not _s(h.get("to")):
            continue
        frm, to = _s(h.get("from")), _s(h.get("to"))
        out.append({"id": f"stage-{i}", "type": "stage", "at": _s(h.get("at")), "by": _s(h.get("by")),
                    "title": f"Stage: {frm} → {to}" if frm else f"Created at stage {to}",
                    "text": "", "meta": {"from": frm, "to": to}})
    return out


def _call_item(c: dict) -> dict:
    kind, outcome = _s(c.get("call_type")) or "Call", _s(c.get("outcome"))
    return {"id": f"call-{c.get('id')}", "type": "call", "at": _s(c.get("created_at")) or _s(c.get("date")),
            "by": _s(c.get("by_user")), "title": f"{kind} · {outcome}" if outcome else kind, "text": _s(c.get("notes")),
            "meta": {"call_id": c.get("id"), "date": _s(c.get("date")), "outcome": outcome, "call_type": kind,
                     "duration_min": c.get("duration_min") or 0, "callback_date": _s(c.get("callback_date"))}}


def _task_item(t: dict) -> dict:
    done = bool(t.get("done")) or _s(t.get("status")) == "Completed"
    return {"id": f"task-{t.get('id')}", "type": "task",
            "at": (_s(t.get("completed_at")) if done else "") or _s(t.get("created_at")),
            "by": _s(t.get("created_by")) or _s(t.get("assigned_to")), "title": _s(t.get("title")) or "Task",
            "text": _s(t.get("notes")),
            "meta": {"task_id": t.get("id"), "done": done, "status": _s(t.get("status")),
                     "due_date": _s(t.get("due_date")) or _s(t.get("date")), "due_time": _s(t.get("due_time")),
                     "assigned_to": _s(t.get("assigned_to")), "priority": _s(t.get("priority"))}}


def _whatsapp_item(m: dict) -> dict:
    inbound = m.get("direction") == "inbound"
    text = _s(m.get("text")) or _s(m.get("media_caption"))
    if not text and m.get("media_type"):
        text = f"[{_s(m.get('media_file_name')) or m.get('media_type')}]"
    return {"id": f"wa-{m.get('id')}", "type": "whatsapp", "at": _s(m.get("created_at")),
            "by": "" if inbound else _s(m.get("by_user")),
            "title": "WhatsApp from customer" if inbound else "WhatsApp sent", "text": text,
            "meta": {"direction": _s(m.get("direction")), "status": _s(m.get("status")),
                     "conversation_id": _s(m.get("conversation_id")), "media_type": _s(m.get("media_type"))}}


def _due_key(item: dict) -> str:
    m = item["meta"]
    return (m.get("due_date") or "9999-99-99") + (m.get("due_time") or "99:99")


def build(record: dict, *, calls: Iterable[dict] = (), tasks: Iterable[dict] = (),
          whatsapp: Iterable[dict] = (), limit: int = LIMIT) -> dict:
    """{"items": history newest first, "upcoming": open tasks soonest first, "counts": per type}."""
    task_items = [_task_item(t) for t in tasks or []]
    upcoming = sorted((t for t in task_items if not t["meta"]["done"]), key=_due_key)
    history = (_notes(record) + _remarks(record) + _stages(record) + [_call_item(c) for c in calls or []]
               + [t for t in task_items if t["meta"]["done"]] + [_whatsapp_item(m) for m in whatsapp or []])
    seen, items = set(), []
    for it in history:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        items.append(it)
    items.sort(key=lambda it: it["at"], reverse=True)
    counts = {t: 0 for t in TYPES}
    for it in items + upcoming:
        counts[it["type"]] += 1
    return {"items": items[:limit], "upcoming": upcoming, "counts": counts}
