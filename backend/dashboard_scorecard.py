"""Dashboard scorecard (docs/SALES_DASHBOARDS.md "Scorecard"): the interactive top of the Dashboards page, for the
promoters and everyone who attends walk-ins. Lightning metric components (each against the period before), the
walk-in funnel, a trend chart and a scorecard per person, every number clickable down to its records.

Pure functions over rows the route has already read within the caller's Role (server.py `GET /dashboard/charts`,
`GET /dashboard/charts/metric`), filtered the same way as the donut charts (`dashboard_charts.keep`). The visitor
type filter follows the records' lineage, as a Salesforce report on a related object: the walk-ins of that type,
the leads made from them (`visitors.converted_lead_id`, or the lead's `visitor_id`) and the quotations on those leads (`quotes.lead_id`).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Callable, Iterable, Optional

import dashboard_charts as dc
import sales_dashboard as sdash
import visit_types as vt

# Each metric: label, the object it counts, and whether it is a "how many in the period" figure (compared with the
# period before) or a "right now" figure (follow-ups, which ignore the date filter).
METRICS = {
    "walkins": {"label": "Walk-ins", "obj": "visitors", "dated": True},
    "walkins_converted": {"label": "Walk-ins made leads", "obj": "visitors", "dated": True},
    # The funnel follows one group of walk-ins (a cohort): of the period's walk-ins, those whose lead got a quotation
    # (any date), and those with a won quotation. Not tiles of their own.
    "walkins_customers": {"label": "Customer walk-ins", "obj": "visitors", "dated": True, "tile": False},
    "walkins_quoted": {"label": "Walk-ins quoted", "obj": "visitors", "dated": True, "tile": False, "needs": "quotes"},
    "walkins_won": {"label": "Walk-ins won", "obj": "visitors", "dated": True, "tile": False, "needs": "quotes"},
    "leads": {"label": "Leads created", "obj": "leads", "dated": True},
    "leads_won": {"label": "Leads won", "obj": "leads", "dated": True},
    "quotes": {"label": "Quotations", "obj": "quotes", "dated": True},
    "quotes_won": {"label": "Quotations won", "obj": "quotes", "dated": True},
    "followups_overdue": {"label": "Follow-ups overdue", "obj": "followups", "dated": False},
    "followups_today": {"label": "Follow-ups due today", "obj": "followups", "dated": False},
}
FUNNEL = ("walkins_customers", "walkins_converted", "walkins_quoted", "walkins_won")
FUNNEL_LABELS = {"walkins_customers": "Customer walk-ins", "walkins_converted": "Became leads", "walkins_quoted": "Got a quotation",
                 "walkins_won": "Won"}
OWNER_OF = {"visitors": "attend_person", "leads": "assigned_to", "quotes": "by_user"}
FOLLOW_UP_FIELD = {"leads": "follow_up_date", "quotes": "next_follow_up"}
KIND = {"visitors": "visitor", "leads": "lead", "quotes": "quote"}


def _s(v) -> str:
    return str(v or "").strip()


def _date(v) -> Optional[date]:
    try:
        return date.fromisoformat(_s(v)[:10])
    except ValueError:
        return None


def lead_of(visitor: dict) -> str:
    """The lead a walk-in became: the conversion stamps `converted_lead_id` (older imports carry `lead_id`)."""
    return _s(visitor.get("converted_lead_id")) or _s(visitor.get("lead_id"))


def converted(visitor: dict) -> bool:
    """A walk-in that became a lead."""
    return bool(lead_of(visitor)) or _s(visitor.get("stage") or visitor.get("status")).lower() == "converted"


def customer_walkin(visitor: dict) -> bool:
    """An architect who came in on their own is footfall but never a lead (docs/VISITOR_TO_LEAD.md): kept out of the
    conversion rate's base."""
    return _s(visitor.get("visit_kind")).lower() != "architect"


def narrow_by_visit_type(rows: dict, visit_type: str, navaki_phones: Iterable[str] = ()) -> dict:
    """The rows a visitor type leaves: walk-ins of that type, the leads made from them and those leads' quotations.
    An unknown or empty type leaves everything."""
    try:
        want = vt.clean(visit_type)
    except ValueError:
        want = None
    if not want:
        return rows
    phones = set(navaki_phones or ())
    out = dict(rows)
    walkins = [v for v in rows.get("visitors") or [] if vt.type_of(v, phones) == want]
    lead_ids = {lead_of(v) for v in walkins if lead_of(v)}
    walkin_ids = {_s(v.get("id")) for v in walkins if _s(v.get("id"))}
    if rows.get("visitors") is not None:
        out["visitors"] = walkins
    if rows.get("leads") is not None:
        out["leads"] = [l for l in rows["leads"] if _s(l.get("id")) in lead_ids or _s(l.get("visitor_id")) in walkin_ids]
        lead_ids |= {_s(l.get("id")) for l in out["leads"]}
    if rows.get("quotes") is not None:
        out["quotes"] = [q for q in rows["quotes"] if _s(q.get("lead_id")) in lead_ids]
    return out


def previous_bounds(period: str, lo: Optional[date], hi: Optional[date], today: date):
    """The range a "vs before" compares with: the period before (as the Sales figures), or for a custom range the
    same number of days just before it. None when there is nothing to compare (all time, open-ended range)."""
    if period in sdash.PERIODS:
        _, _, pa, pb = sdash.period_bounds(period, today)
        return pa, pb
    if period == "custom" and lo and hi and hi >= lo:
        days = (hi - lo).days
        return lo - timedelta(days=days + 1), lo - timedelta(days=1)
    return None


def _in_range(obj: str, rows: list, lo, hi, division: str, mine) -> list:
    return dc.keep(obj, rows, lo=lo, hi=hi, division=division, state="all", mine=mine)


def _metric_rows(metric: str, rows: dict, lo, hi, *, division: str, mine, today: date) -> list:
    """[(obj, row)] counted by a metric over a range (follow-ups: as they stand today)."""
    spec = METRICS[metric]
    obj = spec["obj"]
    if obj == "followups":
        out = []
        for o in ("leads", "quotes"):
            if rows.get(o) is None:
                continue
            for r in _in_range(o, rows[o], None, None, division, mine):
                if dc.record_state(o, r) != "open":
                    continue
                d = _date(r.get(FOLLOW_UP_FIELD[o]))
                if d and ((metric == "followups_overdue" and d < today) or (metric == "followups_today" and d == today)):
                    out.append((o, r))
        return out
    if rows.get(obj) is None:
        return []
    kept = _in_range(obj, rows[obj], lo, hi, division, mine)
    if metric == "walkins_customers":
        kept = [v for v in kept if customer_walkin(v)]
    elif metric == "walkins_converted":
        kept = [v for v in kept if converted(v)]
    elif metric in ("walkins_quoted", "walkins_won"):
        quoted = {}
        for q in rows.get("quotes") or []:
            lid = _s(q.get("lead_id"))
            if lid:
                quoted[lid] = quoted.get(lid, False) or dc.record_state("quotes", q) == "won"
        kept = [v for v in kept if lead_of(v) in quoted
                and (metric == "walkins_quoted" or quoted[lead_of(v)])]
    elif metric in ("leads_won", "quotes_won"):
        kept = [r for r in kept if dc.record_state(obj, r) == "won"]
    return [(obj, r) for r in kept]


def _worth(obj: str, row: dict) -> float:
    return dc.OBJECTS[obj]["value"](row) if obj in dc.OBJECTS else 0.0


def _available(metric: str, rows: dict) -> bool:
    obj = METRICS[metric]["obj"]
    if obj == "followups":
        return rows.get("leads") is not None or rows.get("quotes") is not None
    need = METRICS[metric].get("needs")
    return rows.get(obj) is not None and (not need or rows.get(need) is not None)


def _change(now: float, before: Optional[float]) -> Optional[float]:
    if before is None or not before:
        return None
    return round((now - before) / before * 100, 1)


def _buckets(lo: Optional[date], hi: Optional[date], today: date) -> list:
    """Trend buckets: days up to a month, weeks up to six months, else months (the last 12 for all time)."""
    hi = min(hi or today, today)
    if not lo:
        lo = (hi.replace(day=1) - timedelta(days=330)).replace(day=1)
    if lo > hi:
        return []
    span = (hi - lo).days
    out = []
    if span <= 31:
        d = lo
        while d <= hi:
            out.append((d, d, d.strftime("%d %b")))
            d += timedelta(days=1)
    elif span <= 183:
        d = lo - timedelta(days=lo.weekday())
        while d <= hi:
            a, b = max(d, lo), min(d + timedelta(days=6), hi)
            out.append((a, b, a.strftime("%d %b")))
            d += timedelta(days=7)
    else:
        d = lo.replace(day=1)
        while d <= hi:
            nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
            out.append((max(d, lo), min(nxt - timedelta(days=1), hi), d.strftime("%b %y")))
            d = nxt
    return out


def _day_of(row: dict) -> Optional[date]:
    return _date(row.get("date")) or _date(row.get("created_at"))


def build(*, rows: dict, today: date, period: str = "month", date_from: str = "", date_to: str = "",
          division: str = "", mine: Optional[Callable[[str, dict], bool]] = None) -> dict:
    """Metrics, funnel, trend and the per-person scorecard for the dashboard's filters. `rows` as for
    dashboard_charts.build (already narrowed by visitor type, if one is picked)."""
    period = period if period in dc.PERIODS else "month"
    lo, hi = dc.bounds(period, today, date_from, date_to)
    prev = previous_bounds(period, lo, hi, today)
    args = {"division": division, "mine": mine, "today": today}

    metrics, cohort = [], {}
    for key, spec in METRICS.items():
        if not _available(key, rows):
            continue
        if spec.get("tile") is False:
            now = _metric_rows(key, rows, lo, hi, **args)
            cohort[key] = {"count": len(now)}
            continue
        now = _metric_rows(key, rows, lo, hi, **args)
        value = round(sum(_worth(o, r) for o, r in now), 2)
        before = len(_metric_rows(key, rows, *prev, **args)) if spec["dated"] and prev else None
        m = {"key": key, "label": spec["label"], "object": spec["obj"], "count": len(now), "value": value,
             "dated": spec["dated"], "before": before, "change": _change(len(now), before)}
        if key == "walkins_converted":
            base = [r for o, r in _metric_rows("walkins", rows, lo, hi, **args) if customer_walkin(r)]
            m["rate"] = round(len(now) / len(base) * 100, 1) if base else None
        metrics.append(m)
    by_key = {**cohort, **{m["key"]: m for m in metrics}}

    funnel = []
    for key in FUNNEL:
        if key not in by_key:
            continue
        step = {"key": key, "label": FUNNEL_LABELS[key], "count": by_key[key]["count"]}
        if funnel and funnel[-1]["count"]:
            step["rate"] = round(step["count"] / funnel[-1]["count"] * 100, 1)
        funnel.append(step)

    trend = []
    series = [o for o in ("visitors", "leads", "quotes") if rows.get(o) is not None]
    kept = {o: _in_range(o, rows[o], None, None, division, mine) for o in series}
    for a, b, label in _buckets(lo, hi, today):
        point = {"label": label, "from": a.isoformat(), "to": b.isoformat()}
        for o in series:
            point[o] = sum(1 for r in kept[o] if a <= (_day_of(r) or date.min) <= b)
        trend.append(point)

    return {"metrics": metrics, "funnel": funnel, "trend": {"series": series, "points": trend},
            "people": people(rows, lo, hi, **args)}


def people(rows: dict, lo, hi, *, division: str, mine, today: date) -> list:
    """One row per person handling: walk-ins attended and made leads (with the rate), leads assigned and won,
    quotations made and their value, won value, follow-ups overdue. Busiest first."""
    acc: dict = {}

    def row_for(name: str) -> dict:
        n = _s(name) or dc.UNASSIGNED
        return acc.setdefault(n.lower(), {"name": n, "walkins": 0, "customer_walkins": 0, "converted": 0, "leads": 0,
                                          "leads_won": 0, "quotes": 0, "quote_value": 0.0, "won_value": 0.0,
                                          "overdue": 0})

    if rows.get("visitors") is not None:
        for v in _in_range("visitors", rows["visitors"], lo, hi, division, mine):
            x = row_for(v.get("attend_person"))
            x["walkins"] += 1
            if customer_walkin(v):
                x["customer_walkins"] += 1
            if converted(v):
                x["converted"] += 1
    if rows.get("leads") is not None:
        for l in _in_range("leads", rows["leads"], lo, hi, division, mine):
            x = row_for(l.get("assigned_to"))
            x["leads"] += 1
            if dc.record_state("leads", l) == "won":
                x["leads_won"] += 1
    if rows.get("quotes") is not None:
        for q in _in_range("quotes", rows["quotes"], lo, hi, division, mine):
            x = row_for(q.get("by_user"))
            x["quotes"] += 1
            x["quote_value"] += _worth("quotes", q)
            if dc.record_state("quotes", q) == "won":
                x["won_value"] += _worth("quotes", q)
    for o, r in _metric_rows("followups_overdue", rows, None, None, division=division, mine=mine, today=today):
        row_for(r.get(OWNER_OF[o]))["overdue"] += 1
    out = []
    for x in acc.values():
        base = x.pop("customer_walkins")
        x["rate"] = round(x["converted"] / base * 100, 1) if base else None
        x["quote_value"] = round(x["quote_value"], 2)
        x["won_value"] = round(x["won_value"], 2)
        out.append(x)
    out.sort(key=lambda x: (x["name"] == dc.UNASSIGNED, -x["walkins"], -x["leads"], -x["quotes"], x["name"].lower()))
    return out


def _owner_is(obj: str, row: dict, person: str) -> bool:
    name = _s(row.get(OWNER_OF[obj]))
    return (name or dc.UNASSIGNED).lower() == person.lower()


def metric_records(*, metric: str, rows: dict, today: date, period: str = "month", date_from: str = "",
                   date_to: str = "", division: str = "", mine: Optional[Callable[[str, dict], bool]] = None,
                   navaki_phones: Iterable[str] = (), person: str = "", day_from: str = "", day_to: str = "",
                   limit: int = 500) -> dict:
    """The records behind a metric, a funnel step, a trend bar (`day_from` / `day_to` narrow the range to the bar)
    or a scorecard cell (`person`: the person handling, "Unassigned" for none), newest first."""
    if metric not in METRICS:
        raise ValueError("unknown metric")
    period = period if period in dc.PERIODS else "month"
    lo, hi = dc.bounds(period, today, date_from, date_to)
    a, b = _date(day_from), _date(day_to)
    if a or b:
        lo, hi = (max(lo, a) if lo and a else a or lo), (min(hi, b) if hi and b else b or hi)
    hits = _metric_rows(metric, rows, lo, hi, division=division, mine=mine, today=today)
    person = _s(person)
    if person:
        hits = [(o, r) for o, r in hits if _owner_is(o, r, person)]
    if metric.startswith("followups"):
        hits.sort(key=lambda h: _s(h[1].get(FOLLOW_UP_FIELD[h[0]])))
    else:
        hits.sort(key=lambda h: (_day_of(h[1]) or date.min).isoformat(), reverse=True)
    phones = set(navaki_phones or ())
    out = []
    for o, r in hits[:limit]:
        d = _date(r.get(FOLLOW_UP_FIELD.get(o, ""))) if metric.startswith("followups") else _day_of(r)
        out.append({
            "id": r.get("id", ""), "kind": KIND[o], "date": d.isoformat() if d else "",
            "name": _s(r.get("name") or r.get("customer")), "number": _s(r.get("quote_no")),
            "phone": _s(r.get("phone")), "division": _s(r.get("division")), "owner": _s(r.get(OWNER_OF[o])),
            "stage": dc.stage_of(o, r), "value": _worth(o, r),
            "type": vt.label(vt.type_of(r, phones)) if o == "visitors" else "",
            "lead_id": lead_of(r) if o == "visitors" else "",
        })
    return {"metric": metric, "label": METRICS[metric]["label"], "object": METRICS[metric]["obj"],
            "count": len(hits), "total": round(sum(_worth(o, r) for o, r in hits), 2), "rows": out,
            "more": len(hits) > limit}
