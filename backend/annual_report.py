"""Year-end report: one financial year's P&L beside the year before, as Tally's comparative P&L and Dynamics 365's
financial reports (a prior-year column) show it (docs/ANNUAL_REPORT.md).

Pure rules only. The statements themselves come from finance_lineage.company_pnl, so the year-end report and the
Company P&L never disagree; this module picks the two periods, lines them up and works out the change.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

import lifecycle as lc

# The P&L lines in print order. kind: "income" adds, "cost" takes away, "total" is a subtotal.
LINES = (
    ("revenue", "Sales (revenue)", "income"),
    ("vendor_cost", "Vendor orders & POs", "cost"),
    ("project_expenses", "Project expenses", "cost"),
    ("gross_profit", "Gross profit", "total"),
    ("overheads", "Overheads", "cost"),
    ("salaries", "Salaries (paid payroll)", "cost"),
    ("incentives", "Incentives", "cost"),
    ("net_profit", "Net profit", "total"),
)


def fy_start_year(d: date) -> int:
    """The calendar year an Indian financial year (April to March) starts in."""
    return d.year if d.month >= 4 else d.year - 1


def fy_label(start_year: int) -> str:
    return f"FY {start_year}-{str(start_year + 1)[-2:]}"


def _year_back(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:              # 29 February
        return d.replace(year=d.year - 1, day=28)


def periods(start_year: int, today: date) -> dict:
    """The chosen financial year and the period it is compared with.

    A finished year is compared with the whole year before. The year in progress runs to today and is compared with
    the same dates a year earlier, so a part year is never set against a full one. A year that hasn't started is
    refused."""
    start = date(start_year, 4, 1)
    end = date(start_year + 1, 3, 31)
    if start > today:
        raise ValueError(f"{fy_label(start_year)} hasn't started yet")
    to_date = end > today
    if to_date:
        end = today
    prev_start = date(start_year - 1, 4, 1)
    prev_end = _year_back(end) if to_date else date(start_year, 3, 31)
    return {"start": start, "end": end, "prev_start": prev_start, "prev_end": prev_end, "to_date": to_date,
            "label": fy_label(start_year), "prev_label": fy_label(start_year - 1)}


def _num(v) -> Optional[float]:
    return None if v is None else round(float(v), 2)


def _change(cur: Optional[float], prev: Optional[float]) -> tuple[Optional[float], Optional[float]]:
    if cur is None or prev is None:
        return None, None
    diff = round(cur - prev, 2)
    pct = round(diff / abs(prev) * 100, 1) if prev else None
    return diff, pct


def compare_statement(cur: dict, prev: dict) -> list:
    """Each P&L line with this year, last year, the change and the change in per cent. A line hidden in privacy mode
    (None) has no change. Salaries are left out when neither year has any (a single-division view)."""
    rows = []
    for key, label, kind in LINES:
        c, p = _num(cur.get(key)), _num(prev.get(key))
        if key == "salaries" and not c and not p:
            continue
        diff, pct = _change(c, p)
        rows.append({"key": key, "label": label, "kind": kind, "this_year": c, "last_year": p,
                     "change": diff, "change_pct": pct})
    return rows


def compare_named(cur: list, prev: list, fields: tuple) -> list:
    """Line up two lists of {name, ...fields} (divisions, overhead categories) by name, this year's order first."""
    by_cur = {r["name"]: r for r in cur}
    by_prev = {r["name"]: r for r in prev}
    names = list(by_cur) + [n for n in by_prev if n not in by_cur]
    out = []
    for name in names:
        row = {"name": name}
        for f in fields:
            c = _num(by_cur[name].get(f)) if name in by_cur else 0.0
            p = _num(by_prev[name].get(f)) if name in by_prev else 0.0
            if c is None or p is None:          # hidden in privacy mode
                c = p = None
            row[f] = {"this_year": c, "last_year": p, "change": _change(c, p)[0]}
        out.append(row)
    return out


def collected(payments: list, start: date, end: date, division: str = "") -> float:
    """Money received from customers in [start, end], net of refunds, by the payment's own date (the Deal P&L rule:
    In counts, Out and Refund take away). GST included, as the customer paid it."""
    total = 0.0
    for p in payments:
        d = lc.parse_date(p.get("date"))
        if not d or not (start <= d <= end):
            continue
        if division and lc.norm_division(p.get("division")) != division:
            continue
        amt = lc.money(p.get("amount"))
        total += amt if p.get("direction", "In") == "In" else -amt if p.get("direction") in ("Out", "Refund") else 0
    return round(total, 2)


def build(cur: dict, prev: dict, period: dict, collected_cur: float, collected_prev: float) -> dict:
    """The report from two company_pnl outputs (already masked if privacy mode is on)."""
    return {
        "label": period["label"], "prev_label": period["prev_label"], "to_date": period["to_date"],
        "start": period["start"].isoformat(), "end": period["end"].isoformat(),
        "prev_start": period["prev_start"].isoformat(), "prev_end": period["prev_end"].isoformat(),
        "statement": compare_statement(cur["statement"], prev["statement"]),
        "margins": {"gross": {"this_year": cur["statement"].get("gross_margin_pct"),
                              "last_year": prev["statement"].get("gross_margin_pct")},
                    "net": {"this_year": cur["statement"].get("net_margin_pct"),
                            "last_year": prev["statement"].get("net_margin_pct")}},
        "collected": {"this_year": collected_cur, "last_year": collected_prev,
                      "change": _change(collected_cur, collected_prev)[0]},
        "by_division": compare_named(cur["by_division"], prev["by_division"],
                                     ("revenue", "vendor_cost", "expenses", "gross_margin")),
        "overheads_by_category": compare_named(cur["overheads_by_category"], prev["overheads_by_category"],
                                               ("amount",)),
        "months": cur["series"],
        "masked": bool(cur.get("masked")),
    }
