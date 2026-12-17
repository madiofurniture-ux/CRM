"""Stock & incoming catalogue: furniture that is ready in the store plus furniture on its way from vendors, in one
MADIO-branded catalogue (docs/STOCK_CATALOGUE.md).

Pure functions (no database, no FastAPI); server.py's "Stock & incoming catalogue" block reads the stock, the open
purchase orders and the reservations, and prints through catalogue_pdf.render.

What counts:
* **In stock** = a stock item's pieces free to sell: on hand − reserved by confirmed orders (the same figure as the
  quotation stock check, `lc.stock_split`). Items marked Sold or Missing have none, but still match a PO line.
* **Incoming** = what is still to arrive on an Issued purchase order: each product line's qty − what has been received
  (a charge line — transport, packing — is never a product). Draft POs are not ordered yet; Received and Cancelled
  ones have nothing more to come. A line whose code is a stock item adds to that item ("2 in stock · 4 arriving");
  any other line is a product of its own, with the name, size and finish read off the line and the price the Receive
  goods dialog would give it (landing × the division's catalogue markup, rounded up to ₹100).

Never printed: the vendor's name or code, a PO line's own code (often the vendor's), the landing price, the PO.
"""
from __future__ import annotations

import math
import re
from datetime import date
from typing import Iterable, Optional

import lifecycle as lc
import po_reader
import stock_categories

INCOMING_PO_STATUSES = ("Issued",)
NOT_FOR_SALE = ("Sold", "Missing")
KINDS = ("stock", "incoming")
MAX_ENTRIES = 200


def _key_item(item_id: str) -> str:
    return f"item:{item_id}"


def _key_line(po_id: str, index: int) -> str:
    return f"po:{po_id}:{index}"


def _earliest(a: str, b: str) -> str:
    dates = [d for d in (a, b) if d]
    return min(dates) if dates else ""


def _size_line(item: dict) -> str:
    text = str(item.get("dimensions") or "").strip()
    if text:
        return text
    mm = [item.get(k) for k in ("width_mm", "depth_mm", "height_mm")]
    nums = [f"{float(v):g}" for v in mm if v not in (None, "", 0)]
    if not nums:
        return ""
    if str(item.get("dimension_unit") or "mm") == "in":
        return " × ".join(f"{float(v) / 25.4:.0f}" for v in mm if v not in (None, "", 0)) + " in"
    return " × ".join(nums) + " mm"


def features(item: dict) -> list:
    """Specification lines for a catalogue page: size and material, as the price tag prints them."""
    out = []
    size = _size_line(item)
    if size:
        out.append(f"Size: {size}")
    if str(item.get("material_finish") or "").strip():
        out.append(f"Material: {str(item['material_finish']).strip()}")
    return out


def incoming_lines(pos: Iterable[dict], received: dict, landing: dict) -> list:
    """Every product still to arrive on an Issued purchase order: [{po_id, index, sku, description, qty, unit,
    expected_date, division, picture_id, thumb, landing}]. `received` is {po_id: [qty per line]} (charge lines count as
    received), `landing` {po_id: [unit landing cost per line]}."""
    out = []
    for po in pos:
        if str(po.get("status") or "") not in INCOMING_PO_STATUSES:
            continue
        got = list(received.get(po.get("id")) or [])
        units = list(landing.get(po.get("id")) or [])
        for idx, line in enumerate(po.get("line_items") or []):
            if not isinstance(line, dict) or line.get("is_charge"):
                continue
            remaining = round(lc.money(line.get("qty")) - lc.money(got[idx] if idx < len(got) else 0), 3)
            if remaining <= 0:
                continue
            out.append({"po_id": po.get("id"), "index": idx, "sku": str(line.get("sku") or "").strip(),
                        "description": str(line.get("description") or "").strip(), "qty": remaining,
                        "unit": line.get("unit") or "", "expected_date": str(po.get("expected_date") or "")[:10],
                        "division": po.get("division") or "", "picture_id": line.get("picture_id") or "",
                        "thumb": line.get("thumb") or "", "landing": lc.money(units[idx] if idx < len(units) else 0)})
    return out


def incoming_price(landing: float, markup: float) -> float:
    """The MADIO price a product on its way will get when it is received (as purchase_order_receive_plan suggests)."""
    if not landing or not markup:
        return 0.0
    return float(math.ceil(landing * markup / 100) * 100)


def entries(items: Iterable[dict], positions: dict, lines: Iterable[dict], markups: Optional[dict] = None,
            categories: Optional[list] = None) -> list:
    """The catalogue's candidates, stock first: [{key, kind, item_id, sku, name, category, division, in_stock,
    incoming, expected_date, price, unit, thumb, picture_id, features}]. kind "stock" (something free to sell now,
    maybe more arriving) or "incoming" (only on its way). `positions` is {sku: {on_hand, reserved, available}},
    `markups` {division: catalogue markup}, `categories` the company's stock category names."""
    markups = markups or {}
    by_sku: dict = {}
    rows: dict = {}
    for it in items:
        if not it.get("id"):
            continue
        sku = str(it.get("sku") or "").strip()
        pos = positions.get(sku) or lc.stock_position(it.get("qty"), 0)
        if str(it.get("status") or "") in NOT_FOR_SALE:
            pos = {"available": 0}                    # nothing to sell now, but more of it may be on order
        row = {"key": _key_item(it["id"]), "kind": "stock", "item_id": it["id"], "sku": sku,
               "name": it.get("name") or sku, "category": it.get("category") or "", "division": it.get("division") or "",
               "in_stock": max(0.0, lc.money(pos.get("available"))), "incoming": 0.0, "expected_date": "",
               "price": lc.money(it.get("mrp")), "unit": it.get("unit") or "pcs", "thumb": it.get("thumb") or "",
               "picture_id": "", "features": features(it), "location": it.get("location") or ""}
        rows[row["key"]] = row
        if sku:
            by_sku[sku.lower()] = row
    cats = list(categories or [])
    for ln in lines:
        row = by_sku.get(ln["sku"].lower()) if ln.get("sku") else None
        if row is not None:
            row["incoming"] = round(row["incoming"] + ln["qty"], 3)
            row["expected_date"] = _earliest(row["expected_date"], ln.get("expected_date", ""))
            continue
        read = po_reader.item_from_line(ln.get("description", ""))
        named = stock_categories.suggest(ln.get("description", ""), ln.get("division", ""))
        category = next((c for c in cats if named and c.lower() == named.lower()), "") or named
        key = _key_line(ln["po_id"], ln["index"])
        rows[key] = {"key": key, "kind": "incoming", "item_id": "", "sku": "", "name": read.get("name") or "Product",
                     "category": category, "division": ln.get("division") or "", "in_stock": 0.0,
                     "incoming": ln["qty"], "expected_date": ln.get("expected_date", ""),
                     "price": incoming_price(ln.get("landing", 0), markups.get(ln.get("division") or "", 0)),
                     "unit": ln.get("unit") or "pcs", "thumb": ln.get("thumb") or "",
                     "picture_id": ln.get("picture_id") or "", "features": features(read), "location": ""}
    out = [r for r in rows.values() if r["in_stock"] > 0 or r["incoming"] > 0]
    for r in out:
        if r["kind"] == "stock" and r["in_stock"] <= 0:
            r["kind"] = "incoming"                    # all its pieces are spoken for; more are on the way
    out.sort(key=lambda r: (r["kind"] != "stock", r["expected_date"] or "9999", r["category"].lower(), r["name"].lower()))
    return out


def matches(row: dict, *, division: str = "", category: str = "", kinds: Iterable[str] = KINDS, q: str = "") -> bool:
    if division and division != "All" and row.get("division") and row["division"] != division:
        return False
    if category and (row.get("category") or "").lower() != category.lower():
        return False
    if row.get("kind") not in set(kinds or KINDS):
        return False
    term = str(q or "").strip().lower()
    return not term or term in " ".join(str(row.get(k) or "") for k in ("name", "sku", "category")).lower()


def _when(iso: str, today: date) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})$", str(iso or ""))
    if not m:
        return ""
    d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    if d <= today:
        return "soon"
    return f"by {d.day} {d.strftime('%b')}" + (f" {d.year}" if d.year != today.year else "")


def _pieces(n: float) -> str:
    n = float(n or 0)
    return f"{n:g}"


def badge(row: dict, today: date, show_quantities: bool = False) -> dict:
    """What the catalogue page prints over the picture: {text, detail, tone} — tone "stock" (green) or "incoming"
    (amber)."""
    when = _when(row.get("expected_date", ""), today)
    arriving = f"Arriving {when}".strip() if when else "On order"
    if row.get("in_stock", 0) > 0:
        text = f"{_pieces(row['in_stock'])} in stock" if show_quantities else "In stock"
        detail = ""
        if row.get("incoming", 0) > 0:
            detail = (f"{_pieces(row['incoming'])} more arriving{(' ' + when) if when else ''}" if show_quantities
                      else f"More arriving{(' ' + when) if when else ''}")
        return {"text": text, "detail": detail, "tone": "stock"}
    text = arriving
    detail = f"{_pieces(row['incoming'])} on the way" if show_quantities and row.get("incoming") else ""
    return {"text": text, "detail": detail, "tone": "incoming"}


ORDER_STEPS = [
    "Quote the product code (or the name, for pieces still on their way) when you call or visit us.",
    "In-stock pieces can be seen at the showroom and delivered soon after you confirm. Arriving pieces can be "
    "booked now: arrival dates are the vendor's and may move by a few days.",
    "Stock changes every day: we confirm availability and price on your quotation.",
]


def summary(rows: Iterable[dict], today: date, show_prices: bool = True) -> list:
    """The first page's "In this catalogue" lines: how many products are ready now, how many are on their way (and
    the earliest arrival), the kinds of products, and the price basis. Counts of products, never of pieces, and
    never a vendor, a PO or a cost."""
    rows = list(rows)
    n = counts(rows)
    out = []
    if n["stock"]:
        out.append(f"{n['stock']} product{'s' if n['stock'] != 1 else ''} ready now at our store")
    if n["incoming"]:
        dates = sorted(r["expected_date"] for r in rows if r.get("kind") == "incoming" and r.get("expected_date"))
        when = _when(dates[0], today) if dates else ""
        first = f", the first {when}" if when and when != "soon" else (", the first soon" if when else "")
        out.append(f"{n['incoming']} product{'s' if n['incoming'] != 1 else ''} on the way to us{first}: "
                   "book them now")
    cats: dict = {}
    for r in rows:
        name = str(r.get("category") or "").strip()
        if name:
            cats[name] = cats.get(name, 0) + 1
    if cats:
        top = [c for c, _ in sorted(cats.items(), key=lambda kv: (-kv[1], kv[0].lower()))]
        more = len(top) - 6
        out.append("Includes " + ", ".join(top[:6]) + (f" and {more} more" if more > 0 else ""))
    if show_prices and rows:
        out.append("Prices shown are before GST")
    return out


def counts(rows: Iterable[dict]) -> dict:
    rows = list(rows)
    return {"total": len(rows), "stock": sum(1 for r in rows if r.get("kind") == "stock"),
            "incoming": sum(1 for r in rows if r.get("kind") == "incoming")}
