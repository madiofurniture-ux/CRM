"""One timeline store (docs/DATA_MODEL_FIXES.md "Timeline events").

`timeline_events` holds a record's timeline as rows: one per note, remark, stage change, call, task and WhatsApp
message that belongs to a lead, quotation, project, sales order or vendor order (entity, entity_id, kind, at, by,
by_user_id, summary, text, ref_id, source_key, meta). The rows are written from their sources (`derive`, the same
items activity.py has always shown) when a note is added, a call or task is saved, by the admin backfill, and whenever
the timeline is opened (so a writer that doesn't write through yet is caught up). The Activity timeline route reads the
rows back (`assemble`) with the caller's grants applied, in the response shape the screens already use. The
`activities` audit log is a different thing and is not touched. Nothing here reads or writes the database.
"""
from __future__ import annotations

from typing import Iterable

import activity

ENTITIES = ("lead", "quote", "project", "sale", "vendor_order")
KINDS = ("note", "remark", "stage", "call", "task", "whatsapp", "visit", "email")
EVENT_FIELDS = ("kind", "at", "by", "by_user_id", "summary", "text", "ref_id", "meta")


def derive(record: dict, *, calls: Iterable[dict] = (), tasks: Iterable[dict] = (),
           whatsapp: Iterable[dict] = ()) -> list:
    """Every timeline item of a record (open tasks included), as activity.py shapes them, deduplicated by id."""
    calls, tasks = list(calls or ()), list(tasks or ())
    by_id = {}
    for c in calls:
        by_id[f"call-{c.get('id')}"] = c.get("by_user_id") or ""
    for t in tasks:
        by_id[f"task-{t.get('id')}"] = t.get("created_by_id") or t.get("assigned_to_id") or ""
    items = (activity._notes(record) + activity._remarks(record) + activity._stages(record)
             + [activity._call_item(c) for c in calls] + [activity._task_item(t) for t in tasks]
             + [activity._whatsapp_item(m) for m in whatsapp or ()])
    out, seen = [], set()
    for it in items:
        if it["id"] in seen:
            continue
        seen.add(it["id"])
        it = dict(it)
        it["_by_user_id"] = by_id.get(it["id"], "")
        out.append(it)
    log_ids = {f"log-{e.get('rid') or i}": e.get("by_id") or "" for i, e in enumerate(record.get("log") or [])
               if isinstance(e, dict)}
    for it in out:
        it["_by_user_id"] = it["_by_user_id"] or log_ids.get(it["id"], "")
    return out


def to_event(entity: str, record: dict, item: dict) -> dict:
    """The stored row for one item (no id / tenant / timestamps yet)."""
    meta = item.get("meta") or {}
    ref = meta.get("call_id") or meta.get("task_id") or ""
    if item["type"] == "whatsapp" and item["id"].startswith("wa-"):
        ref = item["id"][3:]
    return {"entity": entity, "entity_id": record.get("id", ""), "division": record.get("division", "") or "",
            "source_key": item["id"], "kind": item["type"], "at": item.get("at", ""), "by": item.get("by", ""),
            "by_user_id": item.get("_by_user_id", ""), "summary": item.get("title", ""), "text": item.get("text", ""),
            "ref_id": str(ref or ""), "meta": meta}


def changed(old: dict, new: dict) -> bool:
    return any(old.get(k) != new.get(k) for k in EVENT_FIELDS + ("division",))


def to_item(event: dict) -> dict:
    return {"id": event["source_key"], "type": event["kind"], "at": event.get("at", ""), "by": event.get("by", ""),
            "title": event.get("summary", ""), "text": event.get("text", ""), "meta": event.get("meta") or {}}


def assemble(items: Iterable[dict], limit: int = activity.LIMIT) -> dict:
    """{"items", "upcoming", "counts"} exactly as activity.build gives them, from stored items."""
    items = [dict(it) for it in items or ()]
    upcoming = sorted((it for it in items if it["type"] == "task" and not (it.get("meta") or {}).get("done")),
                      key=activity._due_key)
    history = [it for it in items if not (it["type"] == "task" and not (it.get("meta") or {}).get("done"))
               and it["type"] in activity.TYPES]
    history.sort(key=lambda it: it["at"], reverse=True)
    counts = {t: 0 for t in activity.TYPES}
    for it in history + upcoming:
        counts[it["type"]] += 1
    return {"items": history[:limit], "upcoming": upcoming, "counts": counts}
