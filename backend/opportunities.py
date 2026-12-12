"""Opportunities: one deal per lead and division (docs/DATA_MODEL_FIXES.md "Opportunities", Salesforce Opportunity).

A lead is one enquiry; a walk-in who wants Furniture and D&W is one lead with two deals. Each deal is an
`opportunities` row keyed by (tenant_id, lead_id, division_key) and holds the deal's stage, value, owner and close date.
Its quotations (versions, options A / B) carry `opportunity_id`.

The opportunity owns those fields and the quotations mirror into it: every quotation save, line change, revision,
conversion and lead save re-plans the lead's deals here (`plan_lead`) and server.py writes the result
(`_sync_lead_opportunities`). Nothing here reads or writes the database.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

import lifecycle as lc

OPEN, WON, LOST = "Open", "Won", "Lost"
STATUSES = (OPEN, WON, LOST)

# A lead stage that ends the whole enquiry, when the company's lead workflow doesn't say (same words the sales
# dashboard reads as won / lost).
LEAD_WON_WORDS = {"won", "converted", "booked", "delivered", "completed"}
LEAD_LOST_WORDS = {"lost", "rejected", "cancelled", "dropped", "closed lost"}

# The quotation fields a plan reads (server.py projects these).
QUOTE_FIELDS = ("id", "quote_no", "lead_id", "division", "is_primary", "stage", "status", "date", "created_at", "stage_entered_at",
                "revised_at", "value", "by_user", "by_user_id", "customer", "customer_id", "project_id", "valid_until",
                "lost_at", "lost_reason", "confidence_level", "opportunity_id")
LEAD_FIELDS = ("id", "name", "stage", "assigned_to", "assigned_to_id", "customer_id", "lost_at", "lost_reason",
               "stage_entered_at")


def lead_outcome(lead: Optional[dict], stages: Optional[list] = None) -> str:
    """"Won" / "Lost" when the lead's stage closes the whole enquiry, else "". The company's lead workflow decides first
    (a terminal stage is won or lost as configured); a stage it doesn't list falls back to the usual words."""
    stage = str((lead or {}).get("stage") or "").strip()
    if not stage:
        return ""
    for s in stages or ():
        if s.get("key") == re.sub(r"[^a-z0-9]+", "_", stage.lower()).strip("_") \
                or str(s.get("label") or "").strip().lower() == stage.lower():
            return (WON if s.get("won") else LOST) if s.get("terminal") else ""
    low = stage.lower()
    return WON if low in LEAD_WON_WORDS else LOST if low in LEAD_LOST_WORDS else ""


def _day(v) -> str:
    return str(v or "")[:10]


def _newest(rows: list) -> dict:
    """The marked primary among `rows`, else the newest (the same choice lc.primary_quote_ids makes)."""
    return max([q for q in rows if q.get("is_primary")] or rows, key=lc._quote_newest_key)


def deal_key(lead_id: str, division_key: str) -> str:
    return f"{lead_id}|{division_key}" if lead_id else ""


def plan_lead(lead: Optional[dict], quotes: Iterable[dict], quote_stages: Optional[list] = None,
              lead_stages: Optional[list] = None) -> list:
    """The opportunities a lead should have: one per division its quotations sell for, each with the fields the
    opportunity owns. `quotes` are the lead's quotations (any state); quotations of other leads are ignored.

    Status:
    - Won: a quotation of the deal is won (the deal's own win, so a lead won in Furniture leaves D&W open);
    - Lost: the lead is lost; or no quotation is open and one was lost;
    - Won also when the lead itself is won and none of its quotations says in which division (as lc.closed_deals);
    - otherwise Open.
    The primary quotation (whose stage, value and owner the deal shows) is the won one, else the deal's primary open
    one (`is_primary`, else the newest), else the newest."""
    lead = lead or {}
    lid = str(lead.get("id") or "")
    rows = [q for q in quotes or () if lid and str(q.get("lead_id") or "") == lid and q.get("id")]
    status_of = {q["id"]: lc.quote_status(q, quote_stages) for q in rows}
    outcome = lead_outcome(lead, lead_stages)
    won_anywhere = any(s == WON for s in status_of.values())
    by_div: dict = {}
    for q in rows:
        by_div.setdefault(lc.deal_division(q), []).append(q)
    out = []
    for dkey in sorted(by_div):
        group = by_div[dkey]
        won = [q for q in group if status_of[q["id"]] == WON]
        open_ = [q for q in group if status_of[q["id"]] in lc._OPEN_STATUSES]
        lost = [q for q in group if status_of[q["id"]] == LOST]
        if won:
            status, primary = WON, max(won, key=lc._quote_newest_key)
        elif outcome == LOST:
            status, primary = LOST, _newest(open_ or group)
        elif outcome == WON and not won_anywhere:
            status, primary = WON, _newest(open_ or group)
        elif open_:
            status, primary = OPEN, _newest(open_)
        elif lost:
            status, primary = LOST, max(lost, key=lc._quote_newest_key)
        else:                                   # only lapsed offers: the deal isn't lost, nothing is on offer
            status, primary = OPEN, _newest(group)
        won_quote = primary["id"] if status == WON and primary.get("id") in {q["id"] for q in won} else ""
        if status == WON:
            closed = _day(primary.get("stage_entered_at")) or _day(primary.get("date"))
            if not won_quote:                                       # won at lead level
                closed = _day(lead.get("stage_entered_at")) or closed
        elif status == LOST:
            closed = (_day(primary.get("lost_at")) or _day(lead.get("lost_at")) or _day(lead.get("stage_entered_at"))
                      or _day(primary.get("date")))
        else:
            closed = ""
        division = str(primary.get("division") or "").strip()
        who = str(lead.get("name") or primary.get("customer") or "").strip()
        out.append({
            "lead_id": lid, "division": division, "division_key": dkey, "deal_key": deal_key(lid, dkey),
            "name": f"{who or 'Deal'} · {division or 'No division'}",
            "customer_id": str(primary.get("customer_id") or lead.get("customer_id") or ""),
            "project_id": str(primary.get("project_id") or ""),
            "status": status, "stage": str(primary.get("stage") or ""), "value": lc.money(primary.get("value")),
            "probability": primary.get("confidence_level"),
            "owner": str(primary.get("by_user") or lead.get("assigned_to") or ""),
            "owner_id": str((primary.get("by_user_id") if primary.get("by_user") else lead.get("assigned_to_id"))
                            or ""),
            "expected_close": _day(primary.get("valid_until")),     # IST date: the offer's validity
            "closed_at": closed, "primary_quote_id": primary["id"], "primary_quote_no": str(primary.get("quote_no") or ""),
            "won_quote_id": won_quote,
            "quote_ids": sorted(q["id"] for q in group), "quote_count": len(group), "open_quotes": len(open_),
            "lost_reason": str(primary.get("lost_reason") or lead.get("lost_reason") or "") if status == LOST else "",
        })
    return out


def changed(old: Optional[dict], new: dict) -> bool:
    """Whether a stored opportunity differs from its plan (so a re-sync writes only what moved)."""
    return not old or any(old.get(k) != v for k, v in new.items())
