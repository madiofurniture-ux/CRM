"""Leads one page at a time (build plan session 4, step 3b; docs/LEADS_PAGING.md).

`GET /leads?page=1&size=50&...` answers `{rows, total, page, size, value_total}` instead of every lead. Search, the
list view, the stage and division chips, the column filters, the custom-field filters and the sort all run on the
server, with the same rules the Leads page used to apply in the browser (pages/Leads.jsx before this change), so a
list view gives the same rows as before, page by page. Without `page` the route answers the old full list, so lead
pickers, the Daily Planner and exports keep working.

This module is pure: it turns the query string into a Mongo filter and a sort. server.py adds the tenant, financial
year, Role and division scope (make_crud's list) and runs the query.
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable

import lifecycle as lc

DEFAULT_SIZE = 50
MAX_SIZE = 200
# "Recently viewed" keeps the last 50 leads opened (hooks/useListViews.js); a few more are allowed, never a flood.
MAX_RECENT_IDS = 100
VIEWS = ("all", "mine_open", "not_contacted", "recent")

# The Leads page's column filters (pages/Leads.jsx baseColumns): key -> type. Nothing else can become a filter, so a
# caller can't turn an arbitrary field, or a Mongo operator, into one.
COLUMNS = {
    "date": "date",
    "name": "text",
    "phone": "text",
    "reference": "select",
    "architect_name": "select",
    "stage": "select",
    "division": "select",
    "priority": "select",
    "follow_up_date": "date",
    "assigned_to": "select",
    "location": "text",
    "value": "number",
}
SELECT_COLUMNS = tuple(k for k, t in COLUMNS.items() if t == "select")

# Columns a heading click can sort by (the table's sortable headings, hooks/useTableSort.js).
SORTABLE = ("date", "lead_id", "name", "phone", "reference", "architect_name", "stage", "division", "priority",
            "follow_up_date", "assigned_to", "location", "value", "response_due_at")

# What the search box looks in (pages/Leads.jsx before paging): name, every remark, email, location, and the phone
# by text or by digits however it was typed.
SEARCH_FIELDS = ("name", "remarks", "remarks_history.text", "email", "location")

_CUSTOM_KEY = re.compile(r"^[A-Za-z0-9_]{1,64}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# A filter no lead matches.
NOTHING = {"id": {"$in": []}}


class PagingError(ValueError):
    """A query string the list can't read: the route answers 400 with this text."""


def wants_page(params) -> bool:
    """A paged answer only when the caller asks for one; everyone else keeps the full list."""
    return bool(str(params.get("page") or "").strip())


def page_and_size(params) -> tuple[int, int]:
    try:
        page = int(str(params.get("page") or "1").strip())
        size = int(str(params.get("size") or DEFAULT_SIZE).strip())
    except ValueError:
        raise PagingError("page and size must be whole numbers")
    if page < 1:
        raise PagingError("page starts at 1")
    if size < 1:
        raise PagingError("size must be at least 1")
    return page, min(size, MAX_SIZE)


def _json_param(params, name: str) -> dict:
    raw = params.get(name)
    if raw in (None, ""):
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        raise PagingError(f"{name} must be JSON")
    if not isinstance(value, dict):
        raise PagingError(f"{name} must be an object")
    return value


def _ci_equals(value: str) -> dict:
    """The same text, any case, spaces around it ignored (the page compared trimmed, lower-cased text)."""
    return {"$regex": rf"^\s*{re.escape(str(value).strip())}\s*$", "$options": "i"}


def _contains(value: str) -> dict:
    return {"$regex": re.escape(str(value).strip()), "$options": "i"}


def blank_clause(field: str) -> dict:
    """The field missing, null or only spaces."""
    return {"$or": [{field: {"$exists": False}}, {field: None}, {field: {"$regex": r"^\s*$"}}]}


def stage_clause(stage: str) -> dict:
    """A lead with no stage is a New lead (the page showed `stage || "New"`)."""
    if str(stage).strip().lower() == "new":
        return {"$or": [{"stage": _ci_equals("New")}, blank_clause("stage")]}
    return {"stage": _ci_equals(stage)}


def division_clause(division: str) -> dict:
    """`divisions` when the lead has it, else `division` (components/DivisionPicker.jsx divisionsOf)."""
    return {"$or": [{"divisions": division}, {"division": division, "divisions.0": {"$exists": False}}]}


def search_clause(text: str) -> dict:
    q = str(text or "").strip()
    if not q:
        return {}
    ors: list[dict] = [{f: _contains(q)} for f in SEARCH_FIELDS]
    ors.append({"phone": _contains(q)})
    digits = lc.phone_search_regex(q)
    if digits:
        ors.append({"phone": {"$regex": digits}})
    return {"$or": ors}


def _scalar_variants(value: Any) -> list:
    """The page compared custom fields as text; stored values may be numbers or yes/no."""
    text = str(value)
    out: list = [text]
    if text in ("true", "false"):
        out.append(text == "true")
    try:
        n = float(text)
        out.extend([n, int(n)] if n.is_integer() else [n])
    except ValueError:
        pass
    return out


def column_clauses(columns: dict) -> list[dict]:
    """The Filters panel (hooks/useColumnFilters.js): text contains, select equals or (blank), date from / to,
    number min / max. Unknown keys are refused rather than ignored, so a filter never silently does nothing."""
    out: list[dict] = []
    for key, want in (columns or {}).items():
        kind = COLUMNS.get(key)
        if kind is None:
            raise PagingError(f"Can't filter leads by {key}")
        if want in (None, "") or (isinstance(want, dict) and not any(v not in ("", None) for v in want.values())):
            continue
        if kind == "text":
            out.append({key: _contains(want)})
        elif kind == "select":
            if key == "stage":
                out.append(stage_clause(want) if want != "(blank)" else NOTHING)
            elif want == "(blank)":
                out.append(blank_clause(key))
            else:
                out.append({key: {"$in": _scalar_variants(want)}})
        elif kind == "date":
            if not isinstance(want, dict):
                raise PagingError(f"{key} needs from / to")
            rng = {}
            for bound, op in (("from", "$gte"), ("to", "$lte")):
                v = str(want.get(bound) or "").strip()
                if not v:
                    continue
                if not _DATE.match(v):
                    raise PagingError(f"{key} {bound} must be a date (YYYY-MM-DD)")
                # Stored dates may carry a time ("2026-12-14T10:00"); compare on the day, as the page did.
                rng[op] = v if op == "$gte" else v + "￿"
            if rng:
                rng.setdefault("$gt", "")      # a lead with no date is left out, as the page left it out
                out.append({key: rng})
        elif kind == "number":
            if not isinstance(want, dict):
                raise PagingError(f"{key} needs min / max")
            rng = {}
            for bound, op in (("min", "$gte"), ("max", "$lte")):
                v = want.get(bound)
                if v in ("", None):
                    continue
                try:
                    rng[op] = float(v)
                except (TypeError, ValueError):
                    raise PagingError(f"{key} {bound} must be a number")
            if rng:
                # A lead with no value counts as 0, as the page counted it.
                lo, hi = rng.get("$gte", float("-inf")), rng.get("$lte", float("inf"))
                cond = {key: rng}
                if lo <= 0 <= hi:
                    cond = {"$or": [cond, {key: {"$exists": False}}, {key: None}]}
                out.append(cond)
    return out


def custom_clauses(custom: dict) -> list[dict]:
    out = []
    for key, val in (custom or {}).items():
        if not _CUSTOM_KEY.match(str(key)):
            raise PagingError(f"Can't filter by custom field {key}")
        if val in (None, ""):
            continue
        out.append({f"custom_fields.{key}": {"$in": _scalar_variants(val)}})
    return out


def view_clause(view: str, user: dict, closed_stages: Iterable[str], recent_ids: list[str]) -> dict:
    """The list view's own rows, before the filters (pages/Leads.jsx `scoped`)."""
    closed = [s for s in closed_stages if s]
    not_closed = {"$nor": [{"stage": _ci_equals(s)} for s in closed]} if closed else {}
    if view == "mine_open":
        uid = str(user.get("id") or "")
        name = str(user.get("name") or "").strip()
        mine: list[dict] = [{"assigned_to_id": uid}] if uid else []
        if name:
            mine.append({"$and": [blank_clause("assigned_to_id"), {"assigned_to": _ci_equals(name)}]})
        if not mine:
            return NOTHING
        return {"$and": [{"$or": mine}] + ([not_closed] if not_closed else [])}
    if view == "not_contacted":
        clause = [{"response_due_at": {"$nin": [None, ""], "$exists": True}}, blank_clause("first_contacted_at")]
        return {"$and": clause + ([not_closed] if not_closed else [])}
    if view == "recent":
        return {"id": {"$in": recent_ids}}
    return {}


def recent_ids(params) -> list[str]:
    raw = str(params.get("ids") or "")
    ids = [i.strip() for i in raw.split(",") if i.strip()]
    return ids[:MAX_RECENT_IDS]


def build_filter(params, user: dict, closed_stages: Iterable[str], skip_stage: bool = False) -> tuple[dict, dict]:
    """The filter for this page of leads, and what it was read from (for the answer).

    `skip_stage` leaves the stage chip out, for the board: its columns ARE the stage split."""
    view = str(params.get("view") or "all").strip() or "all"
    if view not in VIEWS:
        raise PagingError(f"Unknown list view {view}")
    ids = recent_ids(params) if view == "recent" else []
    parts: list[dict] = []
    v = view_clause(view, user, closed_stages, ids)
    if v:
        parts.append(v)
    stage = str(params.get("stage") or "").strip()
    if stage and stage != "All" and not skip_stage:
        parts.append(stage_clause(stage))
    division = str(params.get("division") or "").strip()
    if division and division != "All":
        parts.append(division_clause(division))
    s = search_clause(params.get("q"))
    if s:
        parts.append(s)
    parts.extend(column_clauses(_json_param(params, "columns")))
    parts.extend(custom_clauses(_json_param(params, "custom")))
    return ({"$and": parts} if parts else {}), {"view": view, "ids": ids}


def sort_spec(params, view: str) -> tuple[str, int]:
    """("", 0) is the list's own order (newest date first, lifecycle.LIST_ORDER). "Not contacted" reads most urgent
    first, as the page sorted it."""
    key = str(params.get("sort") or "").strip()
    if not key:
        return ("response_due_at", 1) if view == "not_contacted" else ("", 0)
    if key not in SORTABLE:
        raise PagingError(f"Can't sort leads by {key}")
    direction = str(params.get("dir") or "asc").strip().lower()
    if direction not in ("asc", "desc"):
        raise PagingError("dir is asc or desc")
    return key, (1 if direction == "asc" else -1)


def pipeline(match: dict, sort_key: str, direction: int, skip: int, limit: int) -> list[dict]:
    """The aggregation that reads one page: empty values last whichever way a column is sorted (as
    hooks/useTableSort.js does), then the list's own order as the tie-break so pages never overlap or skip a row."""
    order = lc.list_order("leads")
    stages: list[dict] = [{"$match": match}]
    sort: dict = {}
    if sort_key:
        stages.append({"$addFields": {"_blank_sort": {"$cond": [
            {"$in": [{"$ifNull": [f"${sort_key}", ""]}, ["", None]]}, 1, 0]}}})
        sort["_blank_sort"] = 1
        sort[sort_key] = direction
    for field, d in order:
        sort.setdefault(field, d)
    stages += [{"$sort": sort}, {"$skip": skip}, {"$limit": limit}, {"$project": {"_id": 0, "_blank_sort": 0}}]
    return stages


def fold_stage_counts(groups: list[dict], labels: list[str]) -> list[dict]:
    """Per board column: count and value. Stages are matched trimmed and any case, a blank stage is New, and a
    stage the workflow no longer has keeps its own column (as the board showed it)."""
    by_key: dict[str, dict] = {}
    names: dict[str, str] = {}
    for label in labels:
        names.setdefault(label.strip().lower(), label)
    for g in groups:
        raw = str(g.get("_id") or "").strip() or "New"
        k = raw.lower()
        slot = by_key.setdefault(k, {"stage": names.get(k, raw), "count": 0, "value": 0.0})
        slot["count"] += int(g.get("count") or 0)
        slot["value"] += float(g.get("value") or 0)
    ordered = [by_key.pop(label.strip().lower()) for label in labels if label.strip().lower() in by_key]
    return ordered + sorted(by_key.values(), key=lambda s: s["stage"].lower())


def order_recent(rows: list[dict], ids: list[str]) -> list[dict]:
    rank = {i: n for n, i in enumerate(ids)}
    return sorted(rows, key=lambda r: rank.get(r.get("id"), len(rank)))


def distinct_options(values: Iterable[Any]) -> list[str]:
    """A select filter's choices, as the Filters panel lists them: sorted, then "(blank)" when some have none."""
    seen: set[str] = set()
    blank = False
    for v in values:
        items = v if isinstance(v, list) else [v]
        if isinstance(v, list) and not v:
            blank = True
        for x in items:
            if x is None or str(x).strip() == "":
                blank = True
            else:
                seen.add(str(x))
    return sorted(seen, key=str.lower) + (["(blank)"] if blank else [])
