"""Marking stock items sold out (docs/STOCK_SOLD_OUT.md).

Showroom pieces are often sold without the CRM being told, so the Stock list keeps showing them. Staff pick those
items (one, a few, or the ones nobody has touched for a while) and mark them sold out: the quantity goes to 0 through
the stock ledger (one Adjustment each, so on-hand stays the sum of the ledger), the status becomes "Sold", and the
whole batch can be undone while the items are still as it left them. When only some pieces of an item went ("2 of
5 sold"), only those come off and the item stays on sale with the rest.

Pure rules only; the routes are in server.py's "Stock: sold out" block.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable

SOLD = "Sold"
NOT_ON_SALE = {"Sold", "Missing"}          # never "not updated" and never marked again
REASONS = (
    "Sold earlier, not recorded",
    "Sold from display",
    "Given away / sample",
    "Written off",
    "Other",
)
MAX_ITEMS = 500
STALE_CHOICES = (30, 60, 90, 180, 365)


def _day(value) -> str:
    s = str(value or "")[:10]
    return s if len(s) == 10 and s[4] == "-" and s[7] == "-" else ""


def last_touched(item: dict, last_move: str = "") -> str:
    """The last day anyone did anything to this item: created, edited, or stock moved (a sale, a receipt, a count).
    A Tally refresh is not a person looking at the shelf, so `tally_synced_at` does not count."""
    days = [d for d in (_day(item.get("updated_at")), _day(item.get("created_at")), _day(last_move)) if d]
    return max(days) if days else ""


def days_since(day: str, today: date) -> int | None:
    if not day:
        return None
    try:
        return (today - date.fromisoformat(day)).days
    except ValueError:
        return None


def qty_of(item: dict) -> float:
    try:
        return round(float(item.get("qty") or 0), 3)
    except (TypeError, ValueError):
        return 0.0


def not_updated(items: Iterable[dict], last_moves: dict, today: date, days: int) -> list:
    """Items still showing stock (qty > 0, not Sold / Missing) that nobody has touched for `days` or more,
    oldest first. An item with no date at all is listed (it has never been looked at since it was loaded)."""
    out = []
    for it in items:
        if qty_of(it) <= 0 or str(it.get("status") or "") in NOT_ON_SALE:
            continue
        touched = last_touched(it, last_moves.get(it.get("sku") or "", ""))
        age = days_since(touched, today)
        if age is not None and age < days:
            continue
        out.append({"id": it.get("id"), "sku": it.get("sku", ""), "name": it.get("name", ""),
                    "category": it.get("category", ""), "division": it.get("division", ""),
                    "location": it.get("location", ""), "status": it.get("status", ""), "qty": qty_of(it),
                    "last_touched": touched, "days": age})
    out.sort(key=lambda r: (r["last_touched"] or "", r["name"] or ""))
    return out


def _units(value) -> float | None:
    try:
        n = round(float(value), 3)
    except (TypeError, ValueError):
        return None
    return n if n == n else None


def plan(items: Iterable[dict], reserved: dict, quantities: dict | None = None) -> dict:
    """What marking these items sold would do. With no quantity for an item, all of it is sold (qty → 0, status
    Sold). With a quantity below what is on hand (`quantities` {id: units}), only that many come off and the rest
    stay on sale ("3 of 5 sold"). Skipped, with the reason: already sold out, a quantity of nothing, more than is
    free to sell, or — selling all of it — some held by an open sales order (release or deliver that first, or the
    order would be promised stock that is gone). Each row says what it sells (`sell`) and what is left (`left`)."""
    quantities = quantities or {}
    mark, skip = [], []
    for it in items:
        qty = qty_of(it)
        held = round(max(0.0, float(reserved.get(it.get("sku") or "", 0) or 0)), 3)
        free = round(max(0.0, qty - held), 3)
        row = {"id": it.get("id"), "sku": it.get("sku", ""), "name": it.get("name", ""), "qty": qty,
               "status": it.get("status", ""), "reserved": held, "free": free}
        asked = _units(quantities.get(it.get("id"))) if it.get("id") in quantities else None
        sell = qty if asked is None or asked >= qty else asked
        if row["status"] == SOLD and qty <= 0:
            skip.append({**row, "why": "Already sold out"})
        elif asked is not None and asked <= 0:
            skip.append({**row, "why": "Nothing to take off"})
        elif held > 0 and sell > free:
            skip.append({**row, "why": (f"{held:g} held by an open sales order — deliver or release it first"
                                        + (f", or mark up to {free:g} sold" if free > 0 else ""))})
        else:
            left = round(max(0.0, qty - sell), 3)
            mark.append({**row, "sell": round(max(0.0, sell), 3), "left": left, "partial": left > 0})
    return {"mark": mark, "skip": skip, "units": round(sum(r["sell"] for r in mark), 3)}


def clean_reason(reason: str, note: str = "") -> str:
    r = str(reason or "").strip()[:80] or REASONS[0]
    n = str(note or "").strip()[:200]
    return f"{r} — {n}" if n else r


def can_undo(item: dict | None, entry: dict) -> str:
    """'' when this item can be put back as it was before the batch, else why not: it is gone, or someone has
    changed it since (stock came in or went out, the status was set by hand), and putting the old numbers back would
    undo that. A part sale (`left` > 0) left the status alone; a whole one left it Sold at 0."""
    if not item:
        return "Item no longer exists"
    left = qty_of({"qty": entry.get("left") or 0})
    if left > 0:
        if qty_of(item) != left:
            return "Changed since it was marked sold"
        return ""
    if str(item.get("status") or "") != SOLD or qty_of(item) != 0:
        return "Changed since it was marked sold out"
    return ""


def today() -> date:
    """Today in IST (the server runs with TZ=Asia/Kolkata)."""
    return date.today()
