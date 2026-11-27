"""Material stock (docs/MATERIAL_STOCK.md): MAP's paints, textures and tools bought from a manufacturing partner
(Heuristic Formulations), loaded from the partner's invoice PDFs, used up on projects, and the cost of what was used
charged to each project's P&L.

Pure functions over already-fetched, tenant-scoped documents; server.py does the reads and writes ("Material stock"
block). The stock ledger (`stock_movements`) stays the one record of every change:

* an invoice loaded by the accounts team is one `material_receipts` row plus one Receipt movement per line
  (`receipt_id`, `unit_cost`, `batch`);
* material used on a project is an Issue movement with `project_use: True`, the `project_id`, and the cost of what
  went (`unit_cost` × qty, the item's average landing cost at the time); material brought back is a Return
  movement with the same flag, taking its cost off again.

Money is before GST throughout (the input GST on the invoice is claimed back), like every stock price.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

import lifecycle as lc

DEFAULT_DIVISION = "MAP"
MAX_USAGE_LINES = 60
USE_TYPES = ("Issue", "Return")          # Issue = used on the project, Return = brought back unused

# "Reference No. & Date." in Tally's header box, with the value on the line below ("AF/26-27/225  dt. 20-Nov-26"),
# or on the same line. MADIO's own PO numbers look like AF/26-27/225 (lifecycle.next_po_no).
_REF_HEAD = re.compile(r"(?:Reference\s+No\.?(?:\s*&\s*Date\.?)?|Buyer.s\s+Order\s+No\.?|P\.?\s?O\.?\s+No\.?)", re.I)
_PO_NO = re.compile(r"\b([A-Z]{1,6}/\d{2}-\d{2}/\d{1,6}|PO-\d{4}-\d{1,5})\b", re.I)


def po_reference(text: str) -> str:
    """The buyer's PO number a vendor invoice quotes ("" when none). Read from the line of a "Reference No." /
    "Buyer's Order No." heading or the line below it, in the heading's own column (Tally prints these boxes side
    by side, so the line below also holds other boxes' values)."""
    rows = str(text or "").splitlines()
    for i, row in enumerate(rows):
        head = _REF_HEAD.search(row)
        if not head:
            continue
        same = _PO_NO.search(row[head.end():])
        if same:
            return same.group(1).upper()
        if i + 1 < len(rows):
            below = rows[i + 1]
            for m in _PO_NO.finditer(below):
                # the value starts under (or close to) the heading
                if abs(m.start() - head.start()) <= 12 or len(rows[i]) < 60:
                    return m.group(1).upper()
    return ""


# Units printed on invoices, by what they mean; the first of a group the company's units list holds is used.
UNIT_GROUPS = (
    ("pcs", "pc", "piece", "pieces", "pce"),
    ("nos", "no", "number", "numbers"),
    ("set", "sets"),
    ("kg", "kgs", "kilo", "kilogram", "kilograms"),
    ("ltr", "ltrs", "litre", "litres", "liter", "liters", "l"),
    ("cont", "conts", "container", "containers", "bkt", "bucket", "buckets", "can", "cans", "tin", "tins",
     "drum", "drums", "pail", "pails"),
    ("box", "boxes"),
    ("roll", "rolls"),
    ("bag", "bags"),
)


def unit_for(printed: str, allowed: list) -> str:
    """The company's own name for an invoice's unit ("CONT" -> "cont", "PCS" -> "pcs"); "" when its list has none
    that means the same. An empty list accepts anything (as the picklist check does): the unit as printed."""
    raw = str(printed or "").strip().rstrip(".")
    if not raw:
        return ""
    if not allowed:
        return raw.lower()
    by_lower = {str(v).lower(): v for v in allowed}
    if raw.lower() in by_lower:
        return by_lower[raw.lower()]
    group = next((g for g in UNIT_GROUPS if raw.lower() in g), None)
    for name in group or ():
        if name in by_lower:
            return by_lower[name]
    return ""


def average_cost(on_hand: float, cost: float, qty_in: float, unit_cost: float) -> float:
    """Moving average landing cost after `qty_in` pieces arrive at `unit_cost`. Stock already there at no known
    cost (0) does not pull the average down: the new cost stands."""
    on_hand, cost, qty_in, unit_cost = (lc.money(on_hand), lc.money(cost), lc.money(qty_in), lc.money(unit_cost))
    if qty_in <= 0:
        return round(cost, 2)
    if on_hand <= 0 or cost <= 0:
        return round(unit_cost, 2)
    return round((on_hand * cost + qty_in * unit_cost) / (on_hand + qty_in), 2)


def remove_from_average(on_hand: float, cost: float, qty_out: float, unit_cost: float) -> float:
    """The average landing cost before `qty_out` pieces bought at `unit_cost` were averaged in (undoing a receipt).
    Nothing left, or a result that makes no sense (the stock moved since): the cost stays as it is."""
    on_hand, cost, qty_out, unit_cost = (lc.money(on_hand), lc.money(cost), lc.money(qty_out), lc.money(unit_cost))
    left = on_hand - qty_out
    if left <= 0 or qty_out <= 0:
        return round(cost, 2)
    before = (on_hand * cost - qty_out * unit_cost) / left
    return round(before, 2) if before > 0 else round(cost, 2)


def margin_pct(mrp, cost) -> float:
    """Stored beside cost on a stock item: ((mrp − cost) / cost) × 100, 0 without both."""
    mrp, cost = lc.money(mrp), lc.money(cost)
    return round((mrp - cost) / cost * 100, 2) if cost > 0 and mrp else 0


def same_division(item_division, project_division) -> bool:
    """Material goes to a project of its own division; either side without one is open to all."""
    a, b = str(item_division or "").strip().lower(), str(project_division or "").strip().lower()
    return not a or not b or a == b


def is_use(move: dict) -> bool:
    return bool(move.get("project_use")) and move.get("type") in USE_TYPES


def move_cost(move: dict) -> float:
    """What one usage movement charges the project: + for material used, − for material brought back."""
    if not is_use(move):
        return 0.0
    value = lc.money(move.get("cost_value"))
    if not value:
        value = round(abs(lc.money(move.get("qty"))) * lc.money(move.get("unit_cost")), 2)
    return -value if move.get("type") == "Return" else value


def used_cost(moves: Iterable[dict]) -> float:
    """The net cost of stock material used on a project (used − brought back)."""
    return round(sum(move_cost(m) for m in moves), 2)


def used_by_project(moves: Iterable[dict]) -> dict:
    """project_id -> net cost of stock material used."""
    out: dict = {}
    for m in moves:
        if is_use(m) and m.get("project_id"):
            out[m["project_id"]] = round(out.get(m["project_id"], 0.0) + move_cost(m), 2)
    return out


def usage_lines(moves: Iterable[dict], items_by_sku: Optional[dict] = None, *, show_cost: bool = True) -> list:
    """One row per usage movement, newest first, with how much of an Issue is still out (not brought back)."""
    items_by_sku = items_by_sku or {}
    moves = [m for m in moves if is_use(m)]
    returned: dict = {}
    for m in moves:
        if m.get("type") == "Return" and m.get("returns_move_id"):
            returned[m["returns_move_id"]] = returned.get(m["returns_move_id"], 0.0) + abs(lc.money(m.get("qty")))
    rows = []
    for m in moves:
        item = items_by_sku.get(m.get("product_id")) or {}
        qty = abs(lc.money(m.get("qty")))
        row = {"id": m.get("id"), "movement_no": m.get("movement_no", ""), "type": m.get("type"),
               "date": m.get("date", ""), "sku": m.get("product_id", ""), "item_id": m.get("inventory_id", ""),
               "name": item.get("name") or m.get("item_name", ""), "unit": m.get("unit") or item.get("unit", ""),
               "qty": qty, "project_id": m.get("project_id", ""), "note": m.get("note", ""),
               "by_user": m.get("by_user", ""), "usage_id": m.get("usage_id", ""),
               "returns_move_id": m.get("returns_move_id", "")}
        if m.get("type") == "Issue":
            row["returned"] = round(returned.get(m.get("id"), 0.0), 3)
            row["still_out"] = round(max(qty - row["returned"], 0), 3)
        if show_cost:
            row["unit_cost"] = lc.money(m.get("unit_cost"))
            row["cost"] = move_cost(m)
        rows.append(row)
    rows.sort(key=lambda r: (str(r["date"] or ""), str(r["movement_no"] or "")), reverse=True)
    return rows


def stock_rows(items: list, moves: list, *, show_cost: bool = True) -> list:
    """The material stock list: each item with on hand, received, used on projects and (cost viewers) value."""
    received: dict = {}
    used: dict = {}
    last_in: dict = {}
    for m in moves:
        sku = m.get("product_id")
        q = abs(lc.money(m.get("qty")))
        if m.get("type") == "Receipt":
            received[sku] = received.get(sku, 0.0) + q
            if str(m.get("date") or "") > str(last_in.get(sku) or ""):
                last_in[sku] = m.get("date")
        elif is_use(m):
            used[sku] = used.get(sku, 0.0) + (q if m["type"] == "Issue" else -q)
    rows = []
    for i in items:
        sku = i.get("sku")
        on_hand = lc.money(i.get("qty"))
        row = {"id": i.get("id"), "sku": sku, "name": i.get("name", ""), "category": i.get("category", ""),
               "unit": i.get("unit", ""), "division": i.get("division", ""), "on_hand": on_hand,
               "received": round(received.get(sku, 0.0), 3), "used": round(used.get(sku, 0.0), 3),
               "last_received": last_in.get(sku, ""), "reorder_level": i.get("reorder_level"),
               "low": i.get("reorder_level") is not None and on_hand <= lc.money(i.get("reorder_level"))}
        if show_cost:
            row["unit_cost"] = lc.money(i.get("cost"))
            row["value"] = round(on_hand * row["unit_cost"], 2) if on_hand > 0 else 0.0
        rows.append(row)
    rows.sort(key=lambda r: (str(r["name"] or "").lower(), str(r["sku"] or "")))
    return rows


def receipt_no(existing: Iterable[str], today_iso: str) -> str:
    """MR-YYMM-NNN, one series per company (like the other document numbers)."""
    prefix = f"MR-{today_iso[2:4]}{today_iso[5:7]}-"
    top = 0
    for no in existing:
        s = str(no or "")
        if s.startswith(prefix) and s[len(prefix):].isdigit():
            top = max(top, int(s[len(prefix):]))
    return f"{prefix}{top + 1:03d}"


def invoice_key(vendor_id: str, vendor_name: str, invoice_no: str) -> str:
    """Two loads of the same vendor invoice share this key (the vendor by id, else by name; spaces and case ignored)."""
    who = (vendor_id or re.sub(r"\W+", "", str(vendor_name or "")).lower()) or "-"
    number = re.sub(r"\s+", "", str(invoice_no or "")).upper()
    return f"{who}|{number}"
