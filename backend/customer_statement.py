"""Customer statement: one customer's account with MADIO over a period, the way Tally prints a party ledger.

docs/CUSTOMER_STATEMENT.md. Opening balance, then every sales order, tax invoice, credit note, receipt and refund in
date order with a running balance, then the closing balance. Debit is what the customer owes (an order or invoice, a
refund paid back to them); credit is what settles it (a receipt, a credit note).

Dynamics 365 Finance prints this as the "Customer account statement" (opening balance, transactions, running balance,
closing balance, ageing of what's open) and Salesforce leaves it to Revenue Cloud's statement of account; Tally's
"Ledger Vouchers" for a debtor is the same list. This follows that shape so an accountant who reads a Tally ledger
reads this one without a key.

What counts, so nothing is counted twice:
- A sales order is the debit for everything on it. Its invoice (linked by `sale_id`) is not debited again; it only
  names the order's invoice number. The order's value is lowered when a credit note is issued, so the debit uses the
  value before credit notes (value + credited) and the credit note shows as its own credit line.
- An invoice with no sales order (raised on its own, or brought in from Tally) is its own debit, at its total.
- Credit notes that are not cancelled are credits on their date.
- Receipts (direction In) are credits; refunds and money paid out to the customer (Refund / Out) are debits.
- A cancelled sales order owes nothing, so it isn't debited; its receipts and refunds still show.
- Paid amounts with no receipt entries behind them (orders brought in at go-live, older invoices whose paid amount was
  typed in) get one credit line for the part not covered by receipts, on the order's or invoice's date, labelled as
  such, so the balance matches the record.

All sums are in whole paise, so the running balance and the closing balance add up exactly. Pure rules; the route is
in server.py ("Customer statement").
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

ISSUED_INVOICE = ("Sent", "Paid")
OUT_DIRECTIONS = ("Refund", "Out")
# Same-day order: what's owed is listed before what settles it, the way a ledger reads.
_ORDER = {"sale": 0, "invoice": 0, "refund": 1, "credit_note": 2, "receipt": 3}


def paise(value) -> int:
    try:
        d = Decimal(str(value if value not in (None, "") else 0))
    except Exception:
        return 0
    if not d.is_finite():
        return 0
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rupees(p: int) -> str:
    sign = "-" if p < 0 else ""
    return f"{sign}{abs(p) // 100}.{abs(p) % 100:02d}"


def _day(v) -> str:
    return str(v or "")[:10]


def entries(sales: Iterable[dict], invoices: Iterable[dict], credit_notes: Iterable[dict],
            payments: Iterable[dict]) -> list:
    """Every ledger entry for the customer, oldest first: {date, kind, ref, ref_id, detail, debit, credit} in paise."""
    sales = [s for s in sales or [] if s.get("id")]
    invoices = list(invoices or [])
    by_sale_invoice: dict = {}
    for inv in invoices:
        if inv.get("sale_id") and inv.get("status") != "Cancelled" and inv.get("invoice_no"):
            by_sale_invoice.setdefault(inv["sale_id"], []).append(inv["invoice_no"])
    ledgered: dict = {}                    # sale id -> receipts against it (In less Refund / Out), in paise
    for p in payments or []:
        if p.get("against_sale_id"):
            sign = -1 if str(p.get("direction") or "In") in OUT_DIRECTIONS else 1
            ledgered[p["against_sale_id"]] = ledgered.get(p["against_sale_id"], 0) + sign * paise(p.get("amount"))
    out = []
    for s in sales:
        if str(s.get("stage") or "").strip().lower() == "cancelled":
            continue                       # nothing is owed on a cancelled order; its receipts and refunds still show
        amount = paise(s.get("value")) + paise(s.get("credited"))
        if amount <= 0:
            continue
        inv_nos = by_sale_invoice.get(s["id"]) or []
        out.append({"date": _day(s.get("date")), "kind": "sale", "ref": s.get("sale_no") or "", "ref_id": s["id"],
                    "detail": ("Sales order" + (f" · invoice {', '.join(sorted(inv_nos))}" if inv_nos else "")),
                    "debit": amount, "credit": 0})
        typed = paise(s.get("paid")) - ledgered.get(s["id"], 0)
        if typed > 0:                      # paid brought in at go-live (or typed in) with no receipt entry behind it
            out.append({"date": _day(s.get("date")), "kind": "receipt", "ref": s.get("sale_no") or "", "ref_id": s["id"],
                        "detail": "Paid as recorded on the order (no receipt entry)", "debit": 0, "credit": typed})
    receipts_on = {p.get("against_invoice_id") for p in payments or [] if p.get("against_invoice_id")}
    for inv in invoices:
        if inv.get("sale_id") or inv.get("status") not in ISSUED_INVOICE:
            continue
        total = paise(inv.get("total"))
        if total <= 0:
            continue
        tally = inv.get("source") == "tally"
        out.append({"date": _day(inv.get("date")), "kind": "invoice", "ref": inv.get("invoice_no") or "",
                    "ref_id": inv.get("id") or "", "detail": "Tax invoice" + (" (from Tally)" if tally else ""),
                    "debit": total, "credit": 0})
        typed = paise(inv.get("paid"))
        if typed > 0 and inv.get("id") not in receipts_on:
            out.append({"date": _day(inv.get("date")), "kind": "receipt", "ref": inv.get("invoice_no") or "",
                        "ref_id": inv.get("id") or "", "detail": "Paid as recorded on the invoice (no receipt entry)",
                        "debit": 0, "credit": typed})
    for n in credit_notes or []:
        if n.get("status") == "Cancelled":
            continue
        total = paise(n.get("total"))
        if total <= 0:
            continue
        out.append({"date": _day(n.get("date")), "kind": "credit_note", "ref": n.get("credit_note_no") or "",
                    "ref_id": n.get("id") or "",
                    "detail": "Credit note" + (f" on invoice {n['invoice_no']}" if n.get("invoice_no") else ""),
                    "debit": 0, "credit": total})
    for p in payments or []:
        amount = paise(p.get("amount"))
        if amount <= 0:
            continue
        mode = "Cash" if p.get("mode") in ("Other", "Cash") else (p.get("mode") or "")
        bits = [mode, f"Ref {p['utr']}" if p.get("utr") else ""]
        if str(p.get("direction") or "In") in OUT_DIRECTIONS:
            out.append({"date": _day(p.get("date")), "kind": "refund", "ref": p.get("payment_id") or p.get("id") or "",
                        "ref_id": p.get("id") or "", "detail": " · ".join(["Refund"] + [b for b in bits if b]),
                        "debit": amount, "credit": 0})
        else:
            out.append({"date": _day(p.get("date")), "kind": "receipt", "ref": p.get("payment_id") or p.get("id") or "",
                        "ref_id": p.get("id") or "", "detail": " · ".join(["Receipt"] + [b for b in bits if b]),
                        "debit": 0, "credit": amount})
    out.sort(key=lambda e: (e["date"], _ORDER.get(e["kind"], 9), e["ref"]))
    return out


def build(all_entries: Iterable[dict], start: str = "", end: str = "") -> dict:
    """The statement for [start, end] (either may be blank): opening, lines with a running balance, closing.
    Entries before `start` make the opening balance; entries after `end` are left out. Money is returned as exact
    rupee text ('1234.50'); a positive balance is owed by the customer, a negative one is an advance they've paid."""
    start, end = _day(start), _day(end)
    opening = 0
    lines = []
    debit = credit = 0
    running: Optional[int] = None
    for e in all_entries or []:
        d = e.get("date") or ""
        if start and d < start:
            opening += e["debit"] - e["credit"]
            continue
        if end and d > end:
            continue
        running = (opening if running is None else running) + e["debit"] - e["credit"]
        debit += e["debit"]
        credit += e["credit"]
        lines.append({**{k: e[k] for k in ("date", "kind", "ref", "ref_id", "detail")},
                      "debit": rupees(e["debit"]) if e["debit"] else "", "credit": rupees(e["credit"]) if e["credit"] else "",
                      "balance": rupees(running)})
    closing = opening + debit - credit
    return {"start": start, "end": end, "currency": "INR", "opening": rupees(opening), "debit": rupees(debit),
            "credit": rupees(credit), "closing": rupees(closing), "lines": lines,
            "closing_side": "owed" if closing > 0 else "advance" if closing < 0 else "settled"}
