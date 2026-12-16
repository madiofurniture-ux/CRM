"""Sales & collections pulse (pure functions, no DB): one screen for the promoters on how the three divisions sell
and get paid, from MADIO's own records. docs/BUSINESS_PULSE.md

Compared with Salesforce (a Lightning dashboard of report charts over Opportunities and a custom Payments object) and
Dynamics 365 (the Sales Hub "Sales Pipeline" and "Collections" dashboards over Orders / Invoices): both show a
booked-vs-collected trend, a division split, an ageing bucket chart and a short owing list, and both let each tile open
its records. This follows that shape, reading the same `sales` and `payments` the Analytics hub reads, so the figures
match the Collections and Sales tabs.

Cash: whoever does not hold view_cash (administrators and the "Landing prices and cash" set, owner's rule of Dec 16
2026) sees money received in cash (mode Other / Direct Settlement, or Cash) left out of every figure, and only the non-cash modes listed; the response says so
(`cash_hidden`), so the screen can say "Cash receipts are not shown".
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Iterable, Optional

import analytics as an
import analytics_plus as ap
import lifecycle as lc

DIVISIONS = list(lc.DIVISIONS)          # Furniture, MAP, D&W
AGE_BUCKETS = ap.AGE_BUCKETS


CASH_MODES = {"other", "cash", "direct settlement", "other (direct settlement)"}


def is_cash(p: dict) -> bool:
    """The cash / Direct Settlement part of a receipt: mode Other (docs/PAYMENT_SPLIT.md), or Cash typed in."""
    mode = str(p.get("mode") or "").strip().lower()
    return mode in CASH_MODES or "cash" in mode


def _fy_start(today: date) -> date:
    return date(today.year if today.month >= 4 else today.year - 1, 4, 1)


def _month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def _months_back(today: date, n: int) -> list[date]:
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append(date(y, m, 1))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(out))


def _quote_value(q: dict) -> float:
    return lc.money(q.get("grand_total")) or lc.money(q.get("value"))


def _div(doc: dict) -> str:
    return lc.norm_division(doc.get("division"))


def _dated(docs: Iterable[dict], field: str = "date") -> list[tuple[date, dict]]:
    out = []
    for d in docs:
        when = lc.parse_date(d.get(field))
        if when:
            out.append((when, d))
    return out


def _change(cur: float, prev: float) -> Optional[float]:
    if not prev:
        return None
    return round((cur - prev) / abs(prev) * 100, 1)


def build(sales: list, payments: list, quotes: list, leads: list, visitors: list, *, today: date,
          division: str = "", show_cash: bool = True, months: int = 12, quote_stages: Optional[list] = None) -> dict:
    sales = [s for s in ap._live(sales) if an._division_ok(s, division)]
    payments = [p for p in payments if not division or lc.norm_division(p.get("division")) == division]
    cash_hidden = not show_cash
    if cash_hidden:
        payments = [p for p in payments if not is_cash(p)]
    quotes = [q for q in quotes if an._division_ok(q, division)]
    leads = [x for x in leads if an._division_ok(x, division)]
    visitors = [v for v in visitors if an._division_ok(v, division)
                and str(v.get("visit_kind") or "").lower() != "architect"]

    d_sales, d_pay = _dated(sales), _dated(payments)
    fy0 = _fy_start(today)
    m0 = date(today.year, today.month, 1)
    pm0 = _months_back(today, 2)[0]
    # Same days of last month, so the 16th compares with the 16th (Salesforce's "month to date vs last").
    try:
        pm_cut = pm0.replace(day=today.day)
    except ValueError:
        pm_cut = date.fromordinal(m0.toordinal() - 1)

    def booked(a: date, b: date) -> tuple[float, int]:
        rows = [s for d, s in d_sales if a <= d <= b]
        return sum(lc.money(s.get("value")) for s in rows), len(rows)

    def received(a: date, b: date) -> float:
        return sum(ap.receipt_amount(p) for d, p in d_pay if a <= d <= b)

    mtd_val, mtd_n = booked(m0, today)
    lm_val, lm_n = booked(pm0, pm_cut)
    mtd_got, lm_got = received(m0, today), received(pm0, pm_cut)
    fy_val, fy_n = booked(fy0, today)
    fy_got = received(fy0, today)

    owing = [s for s in sales if lc.money(s.get("balance")) > 0]
    owed = sum(lc.money(s.get("balance")) for s in owing)

    def age(s) -> int:
        return (today - (lc.parse_date(s.get("date")) or today)).days

    overdue = sum(lc.money(s.get("balance")) for s in owing if age(s) > 30)

    open_q = [q for q in quotes if lc.quote_status(q, quote_stages) in lc._OPEN_STATUSES
              and not lc.quote_expired(q, today, quote_stages)]
    pipeline = sum(_quote_value(q) for q in open_q)

    kpis = [
        {"key": "booked_mtd", "label": "Booked this month", "value": round(mtd_val), "prev": round(lm_val),
         "change": _change(mtd_val, lm_val), "fmt": "money", "note": f"{mtd_n} orders", "link": "/sales"},
        {"key": "collected_mtd", "label": "Collected this month", "value": round(mtd_got), "prev": round(lm_got),
         "change": _change(mtd_got, lm_got), "fmt": "money", "link": "/payments"},
        {"key": "receivables", "label": "To collect", "value": round(owed), "fmt": "money",
         "note": f"{round(overdue / owed * 100) if owed else 0}% older than 30 days", "link": "/outstanding"},
        {"key": "pipeline", "label": "Open quotations", "value": round(pipeline), "fmt": "money",
         "note": f"{len(open_q)} quotations", "link": "/quotes"},
        {"key": "booked_fy", "label": "Booked this financial year", "value": round(fy_val), "fmt": "money",
         "note": f"{fy_n} orders", "avg": round(fy_val / fy_n) if fy_n else 0, "link": "/sales"},
        {"key": "collection_rate", "label": "Collected against booked (FY)",
         "value": round(fy_got / fy_val * 100) if fy_val else 0, "fmt": "percent", "link": "/payments"},
    ]

    # Monthly trend: booked by division (stacked) and collected (line), last `months` months.
    keys = [_month_key(m) for m in _months_back(today, months)]
    trend = {k: {"month": k, "label": date(int(k[:4]), int(k[5:]), 1).strftime("%b %y"), "booked": 0.0,
                 "collected": 0.0, "orders": 0, **{dv: 0.0 for dv in DIVISIONS + ["Other"]}} for k in keys}
    for d, s in d_sales:
        row = trend.get(_month_key(d))
        if row:
            v = lc.money(s.get("value"))
            row["booked"] += v
            row["orders"] += 1
            row[_div(s)] += v
    for d, p in d_pay:
        row = trend.get(_month_key(d))
        if row:
            row["collected"] += ap.receipt_amount(p)
    series = []
    for k in keys:
        r = trend[k]
        series.append({kk: (round(vv) if isinstance(vv, float) else vv) for kk, vv in r.items()})

    # Division split this financial year.
    divs = []
    for dv in DIVISIONS + ["Other"]:
        b = sum(lc.money(s.get("value")) for d, s in d_sales if d >= fy0 and _div(s) == dv)
        n = sum(1 for d, s in d_sales if d >= fy0 and _div(s) == dv)
        c = sum(ap.receipt_amount(p) for d, p in d_pay if d >= fy0 and _div(p) == dv)
        o = sum(lc.money(s.get("balance")) for s in owing if _div(s) == dv)
        if b or c or o or dv != "Other":
            divs.append({"name": dv, "booked": round(b), "orders": n, "collected": round(c), "owing": round(o),
                         "rate": round(c / b * 100) if b else None})

    ageing = []
    for label, lo, hi in AGE_BUCKETS:
        rows = [s for s in owing if lo <= age(s) <= hi]
        entry = {"name": label, "value": round(sum(lc.money(s.get("balance")) for s in rows)), "orders": len(rows)}
        for dv in DIVISIONS + ["Other"]:
            entry[dv] = round(sum(lc.money(s.get("balance")) for s in rows if _div(s) == dv))
        ageing.append(entry)

    top = sorted(owing, key=lambda s: -lc.money(s.get("balance")))[:8]
    top_owing = [{"id": s.get("id"), "order_no": s.get("order_no") or s.get("sale_no") or "",
                  "customer": an._name(s.get("customer"), "Unknown"), "division": _div(s),
                  "value": round(lc.money(s.get("value"))), "balance": round(lc.money(s.get("balance"))),
                  "days": age(s)} for s in top]

    # Visitor → lead → quotation → order → paid, this financial year (Dynamics' "sales funnel" over one period).
    def since_fy(docs):
        return sum(1 for d, _ in _dated(docs) if fy0 <= d <= today)

    fy_sales = [s for d, s in d_sales if d >= fy0]
    paid_up = sum(1 for s in fy_sales if lc.money(s.get("value")) > 0 and lc.money(s.get("balance")) <= 0)
    funnel = [{"name": "Walk-ins", "value": since_fy(visitors)}, {"name": "Leads", "value": since_fy(leads)},
              {"name": "Quotations", "value": since_fy(quotes)}, {"name": "Orders", "value": len(fy_sales)},
              {"name": "Fully paid", "value": paid_up}]
    for a, b in zip(funnel, funnel[1:]):
        b["rate"] = an.pct(b["value"], a["value"])

    modes = defaultdict(float)
    for d, p in d_pay:
        if d >= fy0 and ap.receipt_amount(p) > 0:
            modes[an._name(p.get("mode"), "Not recorded")] += ap.receipt_amount(p)
    by_mode = [{"name": k, "value": round(v)} for k, v in sorted(modes.items(), key=lambda kv: -kv[1])]

    recent = sorted(((d, p) for d, p in d_pay if ap.receipt_amount(p) > 0), key=lambda x: x[0], reverse=True)[:6]
    recent_receipts = [{"id": p.get("id"), "date": d.isoformat(), "customer": an._name(p.get("customer"), "—"),
                        "division": _div(p), "mode": p.get("mode") or "", "amount": round(ap.receipt_amount(p)),
                        "sale_id": p.get("sale_id") or ""} for d, p in recent]

    return {"today": today.isoformat(), "fy_start": fy0.isoformat(), "division": division,
            "cash_hidden": cash_hidden, "kpis": kpis, "trend": series, "divisions": divs, "ageing": ageing,
            "top_owing": top_owing, "funnel": funnel, "by_mode": by_mode, "recent_receipts": recent_receipts}


# ── Division metrics: the promoters' quick table (owner's ask, Dec 16 2026 meeting) ──────────────────────────────
# Walk-ins, leads, quotations and sales, with quotations and sales also as value before GST, by division, for this
# week, last week, this month, last month and this financial year, plus a month-by-month list for the year.
# Salesforce does this as a matrix report (division rows × period columns) on a dashboard; Dynamics 365 as a chart
# with "This week / This month / This fiscal year" view filters. One table here keeps all five periods side by side.

def _week_start(d: date) -> date:
    return date.fromordinal(d.toordinal() - d.weekday())          # Monday


def metric_periods(today: date) -> list[dict]:
    wk = _week_start(today)
    last_wk = date.fromordinal(wk.toordinal() - 7)
    m0 = date(today.year, today.month, 1)
    lm_end = date.fromordinal(m0.toordinal() - 1)
    lm0 = date(lm_end.year, lm_end.month, 1)
    fy0 = _fy_start(today)
    return [
        {"key": "week", "label": "This week", "start": wk, "end": today},
        {"key": "last_week", "label": "Last week", "start": last_wk, "end": date.fromordinal(wk.toordinal() - 1)},
        {"key": "month", "label": "This month", "start": m0, "end": today},
        {"key": "last_month", "label": "Last month", "start": lm0, "end": lm_end},
        {"key": "fy", "label": f"FY {fy0.year}-{str(fy0.year + 1)[2:]} to date", "start": fy0, "end": today},
    ]


def quote_value_before_gst(q: dict) -> float:
    if q.get("before_tax") not in (None, "") and lc.money(q.get("before_tax")) > 0:
        return lc.money(q.get("before_tax"))
    if lc.money(q.get("grand_total")) > 0:
        return lc.net_of_gst(q, "grand_total", "tax_total")
    return lc.money(q.get("value"))


def sale_value_before_gst(s: dict) -> float:
    return lc.net_of_gst(s, "value", "tax_total")


def _divs_of(doc: dict) -> set:
    """A walk-in or lead wanting several divisions counts for each; the total counts it once."""
    out = {lc.norm_division(d) for d in [doc.get("division"), *(doc.get("divisions") or [])] if d}
    return out or {"Other"}


def division_metrics(sales: list, quotes: list, leads: list, visitors: list, *, today: date) -> dict:
    periods = metric_periods(today)
    rows_keys = DIVISIONS + ["Other"]
    blank = lambda: {"walkins": 0, "leads": 0, "quotes": 0, "quote_value": 0.0, "sales": 0, "sale_value": 0.0}  # noqa: E731
    table = {p["key"]: {d: blank() for d in rows_keys + ["Total"]} for p in periods}
    fy0 = periods[-1]["start"]
    months = []
    m = fy0
    while m <= today:
        months.append(m)
        m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    monthly = {_month_key(m): {d: blank() for d in rows_keys + ["Total"]} for m in months}

    def add(when: date, divs: set, field: str, value: float = 0.0, value_field: str = ""):
        buckets = [table[p["key"]] for p in periods if p["start"] <= when <= p["end"]]
        if fy0 <= when <= today:
            buckets.append(monthly[_month_key(when)])
        for b in buckets:
            for d in divs:
                b[d][field] += 1
                if value_field:
                    b[d][value_field] += value
            b["Total"][field] += 1
            if value_field:
                b["Total"][value_field] += value

    for when, v in _dated(visitors):
        add(when, _divs_of(v), "walkins")
    for when, lead in _dated(leads):
        add(when, _divs_of(lead), "leads")
    for when, q in _dated(quotes):
        add(when, {_div(q)}, "quotes", quote_value_before_gst(q), "quote_value")
    for when, s in _dated(ap._live(sales)):
        add(when, {_div(s)}, "sales", sale_value_before_gst(s), "sale_value")

    def tidy(b):
        return {d: {k: (round(v) if isinstance(v, float) else v) for k, v in vals.items()} for d, vals in b.items()}

    show = [d for d in rows_keys if d != "Other" or any(table[p["key"]]["Other"] != blank() for p in periods)]
    return {
        "periods": [{"key": p["key"], "label": p["label"], "start": p["start"].isoformat(),
                     "end": p["end"].isoformat()} for p in periods],
        "divisions": show,
        "table": {k: tidy(v) for k, v in table.items()},
        "monthly": [{"month": k, **tidy(v)} for k, v in monthly.items()],
        "values": "before GST",
    }
