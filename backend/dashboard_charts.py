"""Sales dashboards (docs/SALES_DASHBOARDS.md): Lightning-style dashboard components for leads, walk-ins and
quotations, each broken down by division, by the person handling it and by its current stage (walk-ins also by
visitor type), with a drill-down to the records behind a slice.

Pure functions over rows the route has already read within the caller's Role (server.py `GET /dashboard/charts`);
`mine` decides whose records count, as on the sales dashboard. Money is as stored (lead value / budget, quotation
value incl. GST).
"""
from __future__ import annotations

from datetime import date
from typing import Callable, Iterable, Optional

import lifecycle as lc
import sales_dashboard as sdash
import visit_types as vt

PERIODS = ("all",) + sdash.PERIODS + ("custom",)
STATES = ("all", "open", "won", "lost")
MAX_SLICES = 8            # a donut shows the biggest 8, then "Others" (as a Lightning dashboard's "Others" wedge)
OTHERS = "Others"
UNASSIGNED = "Unassigned"
NOT_WON = {"not converted", "not interested", "junk"}     # walk-ins that left without becoming a lead
NO_DIVISION = "No division"

# The record each object counts, how it names its owner and its stage, and what it is worth.
OBJECTS = {
    "leads": {"label": "Leads", "owner": "assigned_to", "owner_label": "Assigned to", "default_stage": "New",
              "value": lambda r: lc.money(r.get("value") or r.get("budget"))},
    "visitors": {"label": "Walk-ins", "owner": "attend_person", "owner_label": "Attended by", "default_stage": "New",
                 "value": lambda r: lc.money(r.get("ticket_value"))},
    "quotes": {"label": "Quotations", "owner": "by_user", "owner_label": "Prepared by", "default_stage": "Draft",
               # As the Quotations list shows it: the total with GST, else the stored value.
               "value": lambda r: lc.money(r.get("grand_total")) or lc.money(r.get("value"))},
}
GROUPS = {"division": "Division", "owner": "Person handling", "stage": "Status", "type": "Visitor type"}
OBJECT_GROUPS = {"leads": ("division", "owner", "stage"), "quotes": ("division", "owner", "stage"),
                 "visitors": ("division", "owner", "stage", "type")}


def _s(v) -> str:
    return str(v or "").strip()


def stage_of(obj: str, row: dict) -> str:
    return _s(row.get("stage") or row.get("status")) or OBJECTS[obj]["default_stage"]


def state_of(stage: str) -> str:
    s = str(stage or "").strip().lower()
    return "won" if s in sdash.WON else "lost" if s in sdash.LOST | NOT_WON else "open"


def record_state(obj: str, row: dict) -> str:
    """Open / won / lost. A quotation goes by its sales status (lc.quote_status: a converted one is Won even while its
    stage still says Quoted); the rest by their stage."""
    if obj == "quotes":
        return state_of(lc.quote_status(row))
    return state_of(stage_of(obj, row))


def group_value(obj: str, group: str, row: dict, navaki_phones: Iterable[str] = ()) -> str:
    """The slice a record falls in."""
    if group == "division":
        return _s(row.get("division")) or NO_DIVISION
    if group == "owner":
        return _s(row.get(OBJECTS[obj]["owner"])) or UNASSIGNED
    if group == "stage":
        return stage_of(obj, row)
    if group == "type":
        return vt.label(vt.type_of(row, navaki_phones))
    raise ValueError(f"unknown group {group}")


def bounds(period: str, today: date, date_from: str = "", date_to: str = "") -> tuple[Optional[date], Optional[date]]:
    """(from, to) of the period, None = open-ended. "custom" takes the typed dates."""
    if period == "custom":
        return lc.parse_date(_s(date_from)[:10]), lc.parse_date(_s(date_to)[:10])
    if period not in sdash.PERIODS:
        return None, None
    a, b, _, _ = sdash.period_bounds(period, today)
    return a, b


def _day(row: dict) -> Optional[date]:
    for k in ("date", "created_at"):
        d = lc.parse_date(_s(row.get(k))[:10])
        if d:
            return d
    return None


def keep(obj: str, rows: Iterable[dict], *, lo: Optional[date], hi: Optional[date], division: str = "",
         state: str = "all", mine: Optional[Callable[[str, dict], bool]] = None) -> list:
    """The records the dashboard's filters leave: whose, date range, division (any of a walk-in's divisions), and
    open / won / lost by their current stage."""
    division = _s(division).lower()
    out = []
    for r in rows:
        if mine and not mine(obj, r):
            continue
        if lo or hi:
            d = _day(r)
            if not d or (lo and d < lo) or (hi and d > hi):
                continue
        if division:
            divs = [_s(x).lower() for x in (r.get("divisions") or [])] + [_s(r.get("division")).lower()]
            if division == NO_DIVISION.lower():
                if any(divs):
                    continue
            elif division not in divs:
                continue
        if state in ("open", "won", "lost") and record_state(obj, r) != state:
            continue
        out.append(r)
    return out


def slices(obj: str, group: str, rows: list, navaki_phones: Iterable[str] = ()) -> list:
    """[{label, count, value, state}] biggest first; past MAX_SLICES the rest are one "Others" slice."""
    worth = OBJECTS[obj]["value"]
    acc: dict = {}
    for r in rows:
        k = group_value(obj, group, r, navaki_phones)
        x = acc.setdefault(k, {"label": k, "count": 0, "value": 0.0})
        x["count"] += 1
        x["value"] += worth(r)
    out = sorted(acc.values(), key=lambda x: (-x["count"], -x["value"], x["label"].lower()))
    if len(out) > MAX_SLICES + 1:
        rest = out[MAX_SLICES:]
        out = out[:MAX_SLICES] + [{"label": OTHERS, "count": sum(x["count"] for x in rest),
                                   "value": sum(x["value"] for x in rest), "others": [x["label"] for x in rest]}]
    for x in out:
        x["value"] = round(x["value"], 2)
        if group == "stage":
            x["state"] = state_of(x["label"])
    return out


def build(*, rows: dict, today: date, period: str = "month", date_from: str = "", date_to: str = "",
          division: str = "", state: str = "all", mine: Optional[Callable[[str, dict], bool]] = None,
          navaki_phones: Iterable[str] = ()) -> dict:
    """Every dashboard component. `rows` = {"leads": [...], "visitors": [...], "quotes": [...]}, already limited to
    what the caller's Role may open; an object missing from `rows` (module closed) is left out."""
    period = period if period in PERIODS else "month"
    state = state if state in STATES else "all"
    lo, hi = bounds(period, today, date_from, date_to)
    phones = set(navaki_phones or ())
    objects = {}
    for obj, source in rows.items():
        if source is None or obj not in OBJECTS:
            continue
        kept = keep(obj, source, lo=lo, hi=hi, division=division, state=state, mine=mine)
        spec = OBJECTS[obj]
        states = {"open": 0, "won": 0, "lost": 0}
        for r in kept:
            states[record_state(obj, r)] += 1
        objects[obj] = {
            "label": spec["label"], "count": len(kept),
            "value": round(sum(spec["value"](r) for r in kept), 2), "states": states,
            "charts": [{"group": g, "title": f"{spec['label']} by {GROUPS[g].lower()}",
                        "group_label": spec["owner_label"] if g == "owner" else GROUPS[g],
                        "slices": slices(obj, g, kept, phones)} for g in OBJECT_GROUPS[obj]],
        }
    divisions = sorted({_s(r.get("division")) for src in rows.values() if src for r in src if _s(r.get("division"))},
                       key=str.lower)
    return {"period": period, "from": lo.isoformat() if lo else "", "to": hi.isoformat() if hi else "",
            "state": state, "division": _s(division), "divisions": divisions, "objects": objects}


def records(*, obj: str, group: str, value: str, rows: list, today: date, period: str = "month",
            date_from: str = "", date_to: str = "", division: str = "", state: str = "all",
            mine: Optional[Callable[[str, dict], bool]] = None, navaki_phones: Iterable[str] = (),
            limit: int = 500) -> dict:
    """The records behind one slice (a Lightning dashboard's click-through to its source report), newest first.
    "Others" is every label folded into that slice."""
    if obj not in OBJECTS or group not in OBJECT_GROUPS[obj]:
        raise ValueError("unknown chart")
    period = period if period in PERIODS else "month"
    lo, hi = bounds(period, today, date_from, date_to)
    kept = keep(obj, rows, lo=lo, hi=hi, division=division, state=state if state in STATES else "all", mine=mine)
    phones = set(navaki_phones or ())
    want = {_s(value)}
    if value == OTHERS:
        folded = next((x.get("others") for x in slices(obj, group, kept, phones) if x.get("others")), None)
        if folded:
            want = set(folded)
    spec = OBJECTS[obj]
    hits = [r for r in kept if group_value(obj, group, r, phones) in want]
    hits.sort(key=lambda r: (_day(r) or date.min).isoformat(), reverse=True)
    out = []
    for r in hits[:limit]:
        out.append({
            "id": r.get("id", ""), "date": _day(r).isoformat() if _day(r) else "",
            "name": _s(r.get("name") or r.get("customer")), "number": _s(r.get("quote_no")),
            "phone": _s(r.get("phone")), "division": _s(r.get("division")), "owner": _s(r.get(spec["owner"])),
            "stage": stage_of(obj, r), "value": spec["value"](r),
            "type": vt.label(vt.type_of(r, phones)) if obj == "visitors" else "",
        })
    return {"object": obj, "group": group, "value": value, "count": len(hits),
            "total": round(sum(spec["value"](r) for r in hits), 2), "rows": out, "more": len(hits) > limit}
