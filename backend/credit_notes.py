"""Credit notes: goods a customer returns, or an amount taken back, against an issued tax invoice.

docs/CREDIT_NOTES.md. Pure rules only (no database): what can still be credited on each invoice line, the
credit note's lines and GST worked out exactly as the invoice worked them out, and the CN/FY/NNNN number.
The routes in server.py ("Credit notes" block) apply the effects: stock back on the shelf, the invoice's
balance and the sales order's value lowered.
"""
from __future__ import annotations

from typing import Any, Iterable

import lifecycle as lc

ISSUED = ("Sent", "Paid")


def credited_qty(notes: Iterable[dict]) -> dict:
    """{invoice line index: qty already credited} over the invoice's credit notes that are not cancelled."""
    out: dict = {}
    for n in notes or []:
        if n.get("status") == "Cancelled":
            continue
        for line in n.get("line_items") or []:
            try:
                idx = int(line.get("line_index"))
            except (TypeError, ValueError):
                continue
            out[idx] = round(out.get(idx, 0.0) + lc.money(line.get("qty")), 3)
    return out


def plan(invoice: dict, notes: Iterable[dict]) -> list:
    """Each invoice line with what was invoiced, already credited and still returnable."""
    done = credited_qty(notes)
    rows = []
    for i, line in enumerate(invoice.get("line_items") or []):
        qty = lc.money(line.get("qty"))
        back = done.get(i, 0.0)
        rows.append({
            "line_index": i, "sku": line.get("sku") or "", "description": line.get("description") or "",
            "hsn": line.get("hsn") or "", "unit": line.get("unit") or "", "rate": lc.money(line.get("rate")),
            "discount_pct": lc.money(line.get("discount_pct")), "tax_pct": lc.money(line.get("tax_pct")),
            "invoiced": qty, "credited": back, "returnable": round(max(0.0, qty - back), 3),
        })
    return rows


def build(invoice: dict, notes: Iterable[dict], wanted: Iterable[dict]) -> dict:
    """The credit note's lines and totals for `wanted` [{line_index, qty, restock}].

    A line is the invoice line at the returned quantity: same rate, discount and GST rate, so the credit
    reverses exactly what the invoice charged (lc.invoice_totals, rounded to the rupee like the invoice).
    Raises ValueError with a message for the screen when a quantity is more than is left to credit."""
    rows = {r["line_index"]: r for r in plan(invoice, notes)}
    lines, seen = [], set()
    for w in wanted or []:
        try:
            idx = int(w.get("line_index"))
        except (TypeError, ValueError):
            raise ValueError("A line on the credit note doesn't match the invoice.")
        if idx in seen:
            raise ValueError("A line is on the credit note twice.")
        seen.add(idx)
        qty = round(lc.money(w.get("qty")), 3)
        if qty <= 0:
            continue
        row = rows.get(idx)
        if row is None:
            raise ValueError("A line on the credit note doesn't match the invoice.")
        if qty > row["returnable"] + 1e-9:
            raise ValueError(f"\"{row['description'] or row['sku'] or f'Line {idx + 1}'}\": only "
                             f"{_qty(row['returnable'])} can still be credited ({_qty(row['invoiced'])} invoiced, "
                             f"{_qty(row['credited'])} credited already).")
        src = (invoice.get("line_items") or [])[idx]
        lines.append({**{k: src.get(k) for k in ("sku", "description", "hsn", "unit", "rate", "discount_pct", "tax_pct")},
                      "line_index": idx, "qty": qty,
                      # Back on the shelf only when it is a stock item and staff say it came back sellable.
                      "restock": bool(w.get("restock", True)) and bool(src.get("sku"))})
    if not lines:
        raise ValueError("Enter a quantity to credit on at least one line.")
    totals = lc.invoice_totals(lines, bool(invoice.get("is_igst")))
    return {"line_items": lines, **totals,
            "tax_total": round(lc.money(totals["cgst"]) + lc.money(totals["sgst"]) + lc.money(totals["igst"]), 2)}


def restock(note: dict) -> dict:
    """{sku: qty} a credit note puts back on the shelf."""
    out: dict = {}
    for line in note.get("line_items") or []:
        sku, qty = str(line.get("sku") or ""), lc.money(line.get("qty"))
        if line.get("restock") and sku and qty > 0:
            out[sku] = round(out.get(sku, 0.0) + qty, 3)
    return out


def credited_total(notes: Iterable[dict]) -> float:
    """What the invoice's live credit notes take off it (GST included)."""
    return round(sum(lc.money(n.get("total")) for n in notes or [] if n.get("status") != "Cancelled"), 2)


def next_no(existing: Iterable[dict], fy: str, prefix: str = "CN") -> str:
    """CN/26-27/0001: one running series per financial year, like invoices."""
    return lc.next_invoice_no(({"invoice_no": n.get("credit_note_no")} for n in existing), prefix, fy)


def refund_due(total: Any, credited: Any, paid: Any) -> float:
    """Money received beyond what the customer now owes (to be paid back with a Refund payment)."""
    return round(max(0.0, lc.money(paid) - max(0.0, lc.money(total) - lc.money(credited))), 2)


def _qty(n: float) -> str:
    return f"{n:g}"
