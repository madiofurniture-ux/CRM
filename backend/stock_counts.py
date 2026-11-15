"""Stock counts: checking the shelves against the CRM's stock, and correcting it once someone approves
(docs/STOCK_FLOW.md "Stock counts").

A count is a workflow entity ("stock_count") with a fixed state machine:
Draft (counting) -> Counted (sent for approval) -> Approved | Rejected, or Cancelled while open; a Counted sheet
can go back to Draft for a recount. Each line remembers the item's stock at the moment it was counted
(`system_qty`), so approving posts only the difference found (`counted_qty - system_qty`) as an Adjustment:
stock sold or received between the count and the approval is never undone.

This module holds the pure parts: statuses and moves, numbering, the sheet lines, quantities and the summary.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

SC_STATUSES = ["Draft", "Counted", "Approved", "Rejected", "Cancelled"]
SC_OPEN = ("Draft", "Counted")
MAX_LINES = 2000

# (from, to) -> the permission it takes: counting is inventory "edit", deciding is inventory "approve".
MOVES = {
    ("Draft", "Counted"): "edit",
    ("Counted", "Draft"): "edit",          # back for a recount
    ("Counted", "Approved"): "approve",
    ("Counted", "Rejected"): "approve",
    ("Draft", "Cancelled"): "edit",
    ("Counted", "Cancelled"): "edit",
}


def move_permission(current: str, to: str) -> Optional[str]:
    """The inventory action a move needs, or None when the move isn't allowed."""
    return MOVES.get((current, to))


def next_count_no(existing: Iterable[dict], fy: str) -> str:
    """SC/26-27/0001: one running series per financial year."""
    fy_short = fy[2:] if len(fy) == 7 else fy
    stem = f"SC/{fy_short}/"
    top = 0
    for c in existing:
        no = str(c.get("count_no") or "")
        if no.startswith(stem):
            m = re.search(r"(\d+)\s*$", no)
            if m:
                top = max(top, int(m.group(1)))
    return f"{stem}{top + 1:04d}"


def same_place(value, wanted: str, normalise=lambda v: v) -> bool:
    """Does an item's location / category match the one asked for ("" = any)? Case and spacing don't matter."""
    if not wanted:
        return True
    key = lambda v: " ".join(str(normalise(str(v or "").strip())).casefold().split())   # noqa: E731
    return key(value) == key(wanted)


def sheet_line(item: dict, place: str = "") -> dict:
    """One row of the count sheet for a stock item, not yet counted. No prices: the sheet is for the counter.
    `place`: the place being counted, for an item kept in several places (docs/STOCK_PLACES.md); "" = the whole
    item, as before."""
    return {"inventory_id": item.get("id", ""), "sku": item.get("sku", ""), "name": item.get("name", ""),
            "place": place or "", "location": place or item.get("location") or "", "category": item.get("category") or "",
            "unit": item.get("unit") or "pcs", "system_qty": None, "counted_qty": None, "note": "",
            "counted_at": "", "counted_by": "", "counted_by_id": ""}


def parse_count(value) -> Optional[int]:
    """What the counter typed: blank = not counted yet (None); otherwise a whole number, 0 or more."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise ValueError("Type how many you counted")
    try:
        n = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError("Type how many you counted, as a number")
    if n != n or n < 0:
        raise ValueError("A count can't be below 0")
    if n != int(n):
        raise ValueError("Count in whole numbers")
    return int(n)


def variance(line: dict) -> Optional[int]:
    """Counted minus the stock the CRM showed when it was counted; None while not counted."""
    if line.get("counted_qty") is None or line.get("system_qty") is None:
        return None
    return int(line["counted_qty"]) - int(line["system_qty"])


def summary(lines: list) -> dict:
    counted = [l for l in lines if variance(l) is not None]
    diffs = [variance(l) for l in counted]
    return {"lines": len(lines), "counted": len(counted), "not_counted": len(lines) - len(counted),
            "with_difference": sum(1 for d in diffs if d), "short": -sum(d for d in diffs if d < 0),
            "over": sum(d for d in diffs if d > 0)}


def counters(count: dict) -> set:
    """Everyone who counted a line or sent the sheet for approval (ids): none of them approves it."""
    ids = {l.get("counted_by_id") for l in count.get("lines") or []}
    ids.add(count.get("submitted_by_id"))
    return {i for i in ids if i}


def adjustment_reason(count: dict, line: dict) -> str:
    where = f" at {line['place']}" if line.get("place") else ""
    return (f"Stock count {count.get('count_no', '')}: counted {line['counted_qty']}{where}, "
            f"the CRM showed {line['system_qty']}")
