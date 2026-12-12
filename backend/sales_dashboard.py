"""The sales dashboard (docs/SALES_DASHBOARD.md): one person's (or their team's) walk-ins, leads, quotations,
follow-ups and sales for a period, against the period before, with the funnel between them.

Pure functions over rows the route has already read within the caller's Role (server.py `GET /dashboard/sales`);
`mine` decides whose records count. Money is as stored (quotation value and order value include GST).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Callable, Iterable, Optional

import lifecycle as lc

WON = {"won", "converted", "booked", "delivered", "completed"}
LOST = {"lost", "rejected", "cancelled", "dropped", "closed lost"}
PERIODS = ("today", "week", "month", "quarter", "year")


def period_bounds(period: str, today: date) -> tuple[date, date, date, date]:
    """(start, end, previous start, previous end) for the period containing `today`, end = today (to date).
    The previous range is the same number of days just before (a month to date compares with the last month's
    same days)."""
    if period == "today":
        start = today
    elif period == "week":
        start = today - timedelta(days=today.weekday())
    elif period == "quarter":
        start = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1)
    elif period == "year":                                   # Indian financial year, from 1 April
        start = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    else:
        start = today.replace(day=1)
    days = (today - start).days
    if period == "month":
        prev_start = (start - timedelta(days=1)).replace(day=1)
    elif period == "quarter":
        prev_start = date(start.year - (1 if start.month == 1 else 0), (start.month - 4) % 12 + 1, 1)
    elif period == "year":
        prev_start = date(start.year - 1, 4, 1)
    else:
        prev_start = start - timedelta(days=days + 1 if period == "today" else 7)
    prev_end = prev_start + timedelta(days=days)
    return start, today, prev_start, min(prev_end, start - timedelta(days=1))


def _day(row: dict, *keys: str) -> Optional[date]:
    for k in keys:
        d = lc.parse_date(str(row.get(k) or "")[:10])
        if d:
            return d
    return None


def _between(d: Optional[date], a: date, b: date) -> bool:
    return bool(d) and a <= d <= b


def _stage(row: dict) -> str:
    return str(row.get("stage") or row.get("status") or "").strip().lower()


def _pct(now: float, before: float) -> Optional[float]:
    return None if not before else round((now - before) / before * 100, 1)


def build(*, visitors: Iterable[dict], leads: Iterable[dict], quotes: Iterable[dict], sales: Iterable[dict],
          today: date, period: str = "month", mine: Optional[Callable[[str, dict], bool]] = None,
          opportunities: Optional[Iterable[dict]] = None) -> dict:
    """Everything the dashboard shows. `mine(kind, row)` keeps the records that count (kind: visitor / lead / quote /
    sale); None keeps all. `opportunities` (one per lead and division) decide which quotation each deal counts by and
    which deals are closed (docs/DATA_MODEL_FIXES.md "Opportunities")."""
    keep = mine or (lambda kind, row: True)
    # An architect who came in on their own is not a customer walk-in (docs/VISITOR_TO_LEAD.md).
    visitors = [v for v in visitors if keep("visitor", v) and str(v.get("visit_kind") or "").lower() != "architect"]
    leads = [l for l in leads if keep("lead", l)]
    quotes = [q for q in quotes if keep("quote", q)]
    sales = [s for s in sales if keep("sale", s) and _stage(s) != "cancelled"]
    a, b, pa, pb = period_bounds(period if period in PERIODS else "month", today)

    def count(rows, *keys, lo=a, hi=b):
        return [r for r in rows if _between(_day(r, *keys), lo, hi)]

    v_now, v_before = count(visitors, "date", "created_at"), count(visitors, "date", "created_at", lo=pa, hi=pb)
    l_now, l_before = count(leads, "date", "created_at"), count(leads, "date", "created_at", lo=pa, hi=pb)
    q_now, q_before = count(quotes, "date", "created_at"), count(quotes, "date", "created_at", lo=pa, hi=pb)
    s_now, s_before = count(sales, "date", "created_at"), count(sales, "date", "created_at", lo=pa, hi=pb)
    money = lambda rows, k="value": round(sum(lc.money(r.get(k)) for r in rows), 2)   # noqa: E731

    open_leads = [l for l in leads if _stage(l) not in WON | LOST]
    open_quotes = [q for q in quotes if _stage(q) not in WON | LOST]
    # The pipeline counts each deal once: one primary quotation per lead, none for a lead already won or lost
    # (docs/LEAD_TO_CASH.md "One primary quotation per lead"). Follow-ups still list every open quotation.
    # Won per division (docs/DATA_MODEL_FIXES.md): a lead won in one division keeps its other divisions' deals open.
    closed_leads = lc.closed_deals([{**l, "stage": _stage(l)} for l in leads],
                                   [q for q in quotes if _stage(q) in WON], WON, LOST)
    pipeline = lc.one_per_lead(open_quotes, closed_leads, opportunities)
    won_quotes = [q for q in q_now if _stage(q) in WON]
    converted = sum(1 for v in v_now if v.get("lead_id") or _stage(v) not in ("", "new"))

    # Follow-ups: open leads by their follow-up date, open quotations by their next follow-up.
    due = []
    for l in open_leads:
        d = _day(l, "follow_up_date")
        if d and d <= today + timedelta(days=7):
            due.append({"kind": "lead", "id": l.get("id", ""), "name": l.get("name") or l.get("customer") or "",
                        "phone": l.get("phone", ""), "date": d.isoformat(), "days": (d - today).days,
                        "what": l.get("next_action") or l.get("requirement") or "", "division": l.get("division", ""),
                        "value": lc.money(l.get("value") or l.get("budget"))})
    for q in open_quotes:
        d = _day(q, "next_follow_up")
        if d and d <= today + timedelta(days=7):
            due.append({"kind": "quote", "id": q.get("id", ""), "name": q.get("customer", ""), "phone": q.get("phone", ""),
                        "date": d.isoformat(), "days": (d - today).days, "what": q.get("quote_no", ""),
                        "division": q.get("division", ""), "value": lc.money(q.get("value"))})
    due.sort(key=lambda r: (r["days"], -r["value"]))
    overdue = [r for r in due if r["days"] < 0]
    today_rows = [r for r in due if r["days"] == 0]
    week = [r for r in due if r["days"] > 0]

    by_stage: dict = {}
    for q in pipeline:
        st = str(q.get("stage") or "Open")
        x = by_stage.setdefault(st, {"stage": st, "count": 0, "value": 0.0})
        x["count"] += 1
        x["value"] += lc.money(q.get("value"))
    lead_stages: dict = {}
    for l in open_leads:
        st = str(l.get("stage") or "New")
        lead_stages[st] = lead_stages.get(st, 0) + 1

    # Six months of booked sales and quotations raised, oldest first.
    months = []
    first = today.replace(day=1)
    for i in range(5, -1, -1):
        y, m = first.year, first.month - i
        while m <= 0:
            y, m = y - 1, m + 12
        lo = date(y, m, 1)
        hi = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        months.append({"month": lo.strftime("%b %y"), "sales": money(count(sales, "date", "created_at", lo=lo, hi=hi)),
                       "quotes": len(count(quotes, "date", "created_at", lo=lo, hi=hi))})

    by_division: dict = {}
    for s in s_now:
        dv = s.get("division") or "Other"
        by_division[dv] = round(by_division.get(dv, 0) + lc.money(s.get("value")), 2)

    return {
        "period": period, "from": a.isoformat(), "to": b.isoformat(), "previous": {"from": pa.isoformat(), "to": pb.isoformat()},
        "visits": {"count": len(v_now), "before": len(v_before), "change": _pct(len(v_now), len(v_before)),
                   "to_lead": converted},
        "leads": {"new": len(l_now), "before": len(l_before), "change": _pct(len(l_now), len(l_before)),
                  "open": len(open_leads), "by_stage": [{"stage": k, "count": n} for k, n in lead_stages.items()],
                  "won": sum(1 for l in l_now if _stage(l) in WON), "lost": sum(1 for l in l_now if _stage(l) in LOST)},
        "quotes": {"count": len(q_now), "value": money(q_now), "before": len(q_before),
                   "value_before": money(q_before), "change": _pct(money(q_now), money(q_before)),
                   "won": len(won_quotes), "won_value": money(won_quotes),
                   "open": len(pipeline), "open_value": money(pipeline),
                   "open_alternatives": len(open_quotes) - len(pipeline),
                   "by_stage": sorted(({**x, "value": round(x["value"], 2)} for x in by_stage.values()),
                                      key=lambda x: -x["value"])},
        "sales": {"count": len(s_now), "value": money(s_now), "before": money(s_before),
                  "change": _pct(money(s_now), money(s_before)), "collected": money(s_now, "paid"),
                  "balance": money([s for s in sales if lc.money(s.get("balance")) > 0], "balance"),
                  "by_division": [{"division": k, "value": v} for k, v in sorted(by_division.items(), key=lambda x: -x[1])]},
        "followups": {"overdue": len(overdue), "today": len(today_rows), "this_week": len(week),
                      "items": (overdue + today_rows + week)[:40]},
        "funnel": [{"step": "Walk-ins", "count": len(v_now)}, {"step": "Leads", "count": len(l_now)},
                   {"step": "Quotations", "count": len(q_now)}, {"step": "Orders", "count": len(s_now)}],
        "conversion": {"quote_to_order": round(len(s_now) / len(q_now) * 100, 1) if q_now else None,
                       "lead_to_quote": round(len(q_now) / len(l_now) * 100, 1) if l_now else None},
        "trend": months,
    }
