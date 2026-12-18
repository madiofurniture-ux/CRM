"""Sales forecast (docs/FORECAST.md): the deals board's opportunities summed by the month they should close, in the
forecast categories Salesforce and Dynamics 365 both use, against the company's monthly sales targets.

- Won: deals won in the month (by their closed date).
- Commit: open deals expected to close in the month whose chance is 70% or more (Negotiation, by default).
- Best case: open deals at 50-69% (Quoted, by default).
- Pipeline: the other open deals (New, Qualified).
- Weighted forecast: Won plus every open deal's value times its chance, the number to plan around.
- Gap: target minus the weighted forecast (nothing when no target is set).

An open deal's month is its expected close date (the primary quotation's "valid until"). Open deals whose date has
passed, or that have none, are not spread into a month: they are listed apart, so a rep updates or closes them
(Salesforce shows the same deals as "past due" in a past period; Dynamics flags them on the forecast grid).

Nothing here reads or writes the database.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Callable, Iterable, Optional

COMMIT_AT = 70          # chance from which an open deal is Commit
BEST_CASE_AT = 50       # chance from which an open deal is Best case
MAX_MONTHS = 12
SETTINGS_KEY = "sales_targets"
ALL = "_all"            # a company-wide target, when a month's target isn't split by division
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
TARGET_MAX = 10 ** 11   # ₹10,000 crore: anything above is a typing slip


def month_of(day) -> str:
    """'2027-01' for '2027-01-15' (or an ISO time), '' when it isn't a date."""
    s = str(day or "")[:7]
    return s if MONTH_RE.match(s) else ""


def months_from(today: date, n: int) -> list:
    """`n` month keys starting with today's month."""
    n = max(1, min(int(n or 1), MAX_MONTHS))
    y, m = today.year, today.month
    out = []
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def category(chance: float) -> str:
    if chance >= COMMIT_AT:
        return "commit"
    if chance >= BEST_CASE_AT:
        return "best_case"
    return "pipeline"


def clean_targets(raw) -> dict:
    """{"2027-01": {"_all": 1500000, "furniture": 900000}} with only real months, division keys and whole rupees above 0."""
    out: dict = {}
    if not isinstance(raw, dict):
        return out
    for month, row in raw.items():
        month = str(month or "").strip()
        if not MONTH_RE.match(month) or not isinstance(row, dict):
            continue
        clean = {}
        for div, amount in row.items():
            key = ALL if div == ALL else str(div or "").strip().lower()
            if not key or len(key) > 40:
                continue
            try:
                value = round(float(amount))
            except (TypeError, ValueError):
                continue
            if 0 < value <= TARGET_MAX:
                clean[key] = value
        if clean:
            out[month] = clean
    return out


def target_for(targets: dict, month: str, division: str = "") -> Optional[int]:
    """The month's target for one division, or for the company (its company-wide figure, else the sum of its
    division targets). None when nothing is set."""
    row = (targets or {}).get(month) or {}
    if division:
        v = row.get(division)
        return int(v) if v else None
    if row.get(ALL):
        return int(row[ALL])
    parts = [v for k, v in row.items() if k != ALL]
    return int(sum(parts)) if parts else None


def build(deals: Iterable[dict], chance_of: Callable[[dict], float], today: date, months: int = 6,
          targets: Optional[dict] = None, division: str = "", show_targets: bool = True) -> dict:
    """The forecast: one row per month from today's month, plus the open deals with a passed or missing close date.

    `deals` are opportunities (status, value, expected_close, closed_at, division_key, ...); `chance_of(deal)` is its
    chance of closing, 0-100 (the deal's own confidence, else its stage's probability)."""
    keys = months_from(today, months)
    rows = {k: {"month": k, "won": 0.0, "won_count": 0, "commit": 0.0, "best_case": 0.0, "pipeline": 0.0,
                "open_count": 0, "weighted_open": 0.0} for k in keys}
    first = keys[0]
    today_s = today.isoformat()
    attention = []
    for d in deals or ():
        status = d.get("status")
        value = float(d.get("value") or 0)
        if status == "Won":
            m = month_of(d.get("closed_at"))
            if m in rows:
                rows[m]["won"] += value
                rows[m]["won_count"] += 1
            continue
        if status != "Open":
            continue
        close = str(d.get("expected_close") or "")[:10]
        m = month_of(close)
        if not m or close < today_s:
            attention.append({k: d.get(k) for k in ("id", "name", "stage", "value", "owner", "expected_close",
                                                   "lead_id", "primary_quote_id", "primary_quote_no", "division")}
                             | {"reason": "No close date" if not m else "Close date passed"})
            continue
        if m not in rows:
            continue
        chance = max(0.0, min(100.0, float(chance_of(d) or 0)))
        r = rows[m]
        r[category(chance)] += value
        r["open_count"] += 1
        r["weighted_open"] += value * chance / 100
    out_rows = []
    totals = {"won": 0, "commit": 0, "best_case": 0, "pipeline": 0, "weighted": 0, "target": 0}
    any_target = False
    for k in keys:
        r = rows[k]
        weighted = r["won"] + r["weighted_open"]
        target = target_for(targets or {}, k, division) if show_targets else None
        row = {"month": k, "won": round(r["won"]), "won_count": r["won_count"], "commit": round(r["commit"]),
               "best_case": round(r["best_case"]), "pipeline": round(r["pipeline"]), "open_count": r["open_count"],
               "weighted": round(weighted), "target": target,
               "gap": (round(target - weighted) if target is not None else None),
               "attained_pct": (round(r["won"] * 100 / target) if target else None)}
        out_rows.append(row)
        for f in ("won", "commit", "best_case", "pipeline", "weighted"):
            totals[f] += row[f]
        if target is not None:
            any_target = True
            totals["target"] += target
    totals["target"] = totals["target"] if any_target else None
    attention.sort(key=lambda a: (-(float(a.get("value") or 0))))
    return {"months": out_rows, "totals": totals, "current_month": first, "attention": attention,
            "attention_value": round(sum(float(a.get("value") or 0) for a in attention)),
            "commit_at": COMMIT_AT, "best_case_at": BEST_CASE_AT}
