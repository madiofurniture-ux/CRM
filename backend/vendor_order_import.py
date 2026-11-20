"""Load a vendor-order tracking workbook (MADIO Doors & Windows' "MDW Tracking" sheet) into Vendor Orders.

docs/VENDOR_ORDERS.md "Loading the tracking sheet". Pure: `read_book(raw)` reads the workbook's Orders sheet, `plan(...)`
decides what would be added against the company's own vendor orders, vendors, quotations and purchase orders. server.py
previews it and, on Apply, makes each order through the normal create route, so every rule of a vendor order applies.

Nothing is replaced: an order whose sheet Order ID (`import_ref`) the company already has is skipped, so loading the
same sheet again adds nothing. Vendor payments are not loaded: the sheet pools them per mode and spreads them oldest
first, which the screen's "Pay vendor" does the same way.
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime
from typing import Any, Iterable, Optional

from models import MO_STATUSES

SHEET = "Orders"
DIVISION = "D&W"
SOURCE = "tracking-sheet"
# Sheet heading → field. Compared without case, spaces and punctuation, so "Final Total (₹)" reads as "final total".
HEADINGS = {
    "order id": "ref", "order date": "date", "group": "group", "site": "site", "client party": "client",
    "project description": "description", "actual": "actual", "gst 18 ref": "gst_ref", "add 9": "added_tax",
    "final total": "final", "status": "status", "quote no": "quote_no", "po no": "po_no", "notes": "notes",
}


class BookError(ValueError):
    """The file can't be read as a tracking workbook; the message is fit to show."""


def _key(v: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", re.sub(r"\(.*?\)", "", str(v or "").lower()))).strip()


def _text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _num(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^0-9.\-]", "", str(v))
    try:
        return float(s) if s else None
    except ValueError:
        return None


def _date(v: Any) -> str:
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    s = _text(v)
    m = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", s)          # 19/05/2026 (Indian day first)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return ""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    return m.group(0) if m else ""


def read_book(raw: bytes) -> dict:
    """{"orders": [...], "notes": [...]}: each order with the sheet's own values, its row and its picture's bytes."""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
    except Exception:
        raise BookError("This file can't be read as an Excel workbook (.xlsx).")
    ws = next((w for w in wb.worksheets if _key(w.title) == "orders"), None)
    if ws is None:
        raise BookError('The workbook has no "Orders" sheet.')
    header_row, cols = None, {}
    for r in range(1, min(ws.max_row, 15) + 1):
        found = {}
        for c in range(1, ws.max_column + 1):
            field = HEADINGS.get(_key(ws.cell(r, c).value))
            if field and field not in found:
                found[field] = c
        if "ref" in found and "actual" in found:
            header_row, cols = r, found
            break
    if header_row is None:
        raise BookError('The Orders sheet has no heading row with "Order ID" and "Actual".')

    pictures: dict = {}
    for img in getattr(ws, "_images", []) or []:
        try:
            row = img.anchor._from.row + 1
            pictures.setdefault(row, img._data())
        except Exception:                               # a picture that can't be read is simply left out
            continue

    orders, notes = [], []
    for r in range(header_row + 1, ws.max_row + 1):
        get = {f: ws.cell(r, c).value for f, c in cols.items()}
        ref = _text(get.get("ref"))
        if not ref:
            continue
        actual = _num(get.get("actual"))
        filled = [get.get(k) for k in ("group", "site", "client", "description", "status")]
        if actual is None and not any(_text(v) for v in filled):
            continue                                    # a numbered row nobody has filled in yet (ORD-010, ORD-011)
        orders.append({
            "row": r, "ref": ref, "date": _date(get.get("date")), "group": _text(get.get("group")),
            "site": _text(get.get("site")), "client": _text(get.get("client")),
            "description": _text(get.get("description")), "actual": round(actual, 2) if actual is not None else None,
            "added_tax": _num(get.get("added_tax")), "final": _num(get.get("final")),
            "status": _text(get.get("status")), "quote_no": _text(get.get("quote_no")),
            "po_no": _text(get.get("po_no")), "notes": _text(get.get("notes")), "picture": pictures.get(r),
        })
    if not orders:
        notes.append("No orders were found under the headings.")
    return {"orders": orders, "notes": notes}


def billing_pct_of(order: dict, rate: float = 18.0) -> float:
    """The billed share the sheet used: its added GST over the full rate on the amount (the sheet's "Add 9%" on an 18%
    rate is 50). 50 when the sheet has no figure to tell from, as every D&W row does today."""
    actual, added = order.get("actual") or 0, order.get("added_tax")
    if actual > 0 and added is not None and rate > 0:
        pct = round(added / (actual * rate / 100) * 100)
        if 0 <= pct <= 100:
            return float(pct)
    return 50.0


def _status(raw: str) -> tuple:
    for s in MO_STATUSES:
        if _key(s) == _key(raw):
            return s, ""
    if not raw:
        return "Confirmed", "No status in the sheet: Confirmed"
    return "Confirmed", f'Status "{raw}" is not a vendor-order stage: Confirmed'


def _ref_key(v: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(v or "").lower())


def plan(book: dict, existing_orders: Iterable[dict], tenant_vendors: list, *, quotes: Iterable[dict] = (),
         purchase_orders: Iterable[dict] = (), tax_rate: float = 18.0) -> dict:
    """What loading would add. rows: one per sheet order for the preview; new_vendors: vendors to make ({"id",
    "name"}; the server gives them codes); new_orders: create payloads (vendor_id may name a new vendor's id)."""
    have = {_ref_key(o.get("import_ref")) for o in existing_orders if o.get("import_ref")}
    by_name: dict = {}
    for v in tenant_vendors:
        by_name.setdefault(_key(v.get("name")), v)
        if v.get("code"):
            by_name.setdefault(_key(v.get("code")), v)
    quote_by: dict = {}
    for q in quotes:
        for k in (q.get("quote_no"), q.get("display_no")):
            if k:
                quote_by.setdefault(_ref_key(k), q)
    po_by = {_ref_key(p.get("po_no")): p for p in purchase_orders if p.get("po_no")}
    po_taken = set()

    rows, new_vendors, new_orders, made = [], [], [], {}
    for o in book["orders"]:
        flags = []
        status, note = _status(o["status"])
        if note:
            flags.append(note)
        if _ref_key(o["ref"]) in have:
            rows.append({**_row(o, status), "action": "skip", "flags": ["Already loaded"]})
            continue
        group = o["group"] or "Vendor not recorded"
        vendor = by_name.get(_key(group)) or made.get(_key(group))
        if vendor is None:
            vendor = {"id": f"new-vendor-{len(new_vendors) + 1}", "name": group}
            made[_key(group)] = vendor
            new_vendors.append(vendor)
            flags.append(f"New vendor {group}")
        if not o["date"]:
            flags.append("No order date in the sheet: today's date is used")
        if o["actual"] is None:
            flags.append("No amount yet (Unbilled)")
        quote = quote_by.get(_ref_key(o["quote_no"])) if o["quote_no"] else None
        po = None
        for ref in (o["po_no"], o["quote_no"]):
            cand = po_by.get(_ref_key(ref)) if ref else None
            if cand and not cand.get("manufacturer_order_id") and cand["id"] not in po_taken:
                po = cand
                break
        if po:
            po_taken.add(po["id"])
        pct = billing_pct_of(o, tax_rate)
        payload = {
            "import_ref": o["ref"], "date": o["date"], "division": DIVISION, "vendor_id": vendor["id"],
            "site_location": o["site"], "client_name": o["client"], "description": o["description"],
            "actual_amount": o["actual"] or 0, "tax_rate": tax_rate, "billing_pct": pct, "status": status,
            "quote_no": o["quote_no"], "quote_id": quote["id"] if quote else "", "po_id": po["id"] if po else "",
            "notes": o["notes"] if o["notes"] != "Amount pending – enter Actual" or o["actual"] is None else "",
        }
        # The quotation's customer and project follow it on save (relations.link).
        new_orders.append({"payload": payload, "picture": o.get("picture")})
        row = _row(o, status)
        row.update(action="add", vendor=vendor.get("name") or vendor.get("code") or group, billing_pct=pct,
                   quote_linked=quote.get("display_no") or quote.get("quote_no") if quote else "",
                   po_linked=po.get("po_no") if po else "", flags=flags)
        rows.append(row)
    adding = [r for r in rows if r["action"] == "add"]
    summary = {"in_sheet": len(rows), "new": len(adding), "already_there": len(rows) - len(adding),
               "new_vendors": [v["name"] for v in new_vendors],
               "new_value": round(sum((r.get("actual") or 0) for r in adding), 2)}
    return {"rows": rows, "new_vendors": new_vendors, "new_orders": new_orders, "summary": summary}


def _row(o: dict, status: str) -> dict:
    return {"ref": o["ref"], "row": o["row"], "date": o["date"], "group": o["group"], "site": o["site"],
            "client": o["client"], "description": o["description"], "actual": o["actual"], "status": status,
            "quote_no": o["quote_no"], "has_picture": bool(o.get("picture"))}
