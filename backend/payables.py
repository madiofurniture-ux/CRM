"""Creditors: what MADIO owes its vendors, aged, and one vendor's account as Tally prints a creditor's ledger.

docs/PAYABLES.md. The receivables side (who owes MADIO) is /finance/receivables and customer_statement.py; this is
the other side of the same book.

Dynamics 365 Finance prints this as the "Vendor aging report" (open vendor balances in age buckets) and the vendor
account statement (opening balance, invoices, payments, running balance). Salesforce has no accounts-payable module
of its own; it leaves bills and vendor payments to partner apps and the accounting system. Tally keeps it as the
Sundry Creditors group with bill-wise details ("Bills Payable") and a ledger per supplier. This follows the Dynamics
and Tally shape: one row per purchase, aged from the bill, and a statement with a running balance.

What a purchase is, so nothing is counted twice:
- A committed purchase order (Issued or Received) is one purchase. Its value is what it costs to pay off: the
  vendor's bill with GST plus any cash part (lifecycle.po_payable).
- A vendor order (Confirmed onwards, not Cancelled) is one purchase at its final total, unless it is linked to a
  committed purchase order: then the PO carries it (finance_lineage.counted_mos), and the vendor order's payments
  count against that PO.
- A purchase is billed once its goods are in: a PO that is Received or has a vendor bill, a vendor order that is
  Delivered or Installed. It is aged from its first bill date (a PO with no bill from its date; a vendor order from
  its delivered date, else its date). An unbilled purchase isn't owed yet: what is left to pay on it is "on order",
  and anything already paid on it is an advance to the vendor.

What counts as paid on a purchase:
- Vendor payments against the PO that are not cancelled.
- Approved Cashbook payments naming the PO that are neither the wallet side of a vendor payment (`vendor_payment_id`)
  nor the wallet side of a vendor order payment (`manufacturer_order_id`); both are counted from their own record.
- Payments on the vendor order (its `payments`), for a vendor order and for the PO it is linked to.

All sums are in whole paise, so the buckets add up exactly to the total. Pure rules; the routes are in server.py
("Creditors").
"""
from __future__ import annotations

from datetime import date
from typing import Iterable, Optional

from customer_statement import _day, paise, rupees

PO_COMMITTED = ("Issued", "Received")
MO_COUNTED = ("Confirmed", "In Production", "Ready", "Dispatched", "Delivered", "Installed")
MO_BILLED = ("Delivered", "Installed")
AGEING_BUCKETS = (("d0_30", "0–30 days"), ("d31_60", "31–60 days"), ("d61_90", "61–90 days"),
                  ("d90_plus", "Over 90 days"))
_ORDER = {"purchase": 0, "payment": 1}


def bucket(days: int) -> str:
    if days <= 30:
        return "d0_30"
    if days <= 60:
        return "d31_60"
    if days <= 90:
        return "d61_90"
    return "d90_plus"


def _parse(d: str) -> Optional[date]:
    try:
        return date.fromisoformat(_day(d))
    except ValueError:
        return None


def _mo_payment_lines(mo: dict, show_other: bool) -> list:
    out = []
    for p in mo.get("payments") or []:
        amount = paise(p.get("amount"))
        if amount <= 0:
            continue
        bank = p.get("mode") == "BANK_TRANSFER"
        if not bank and not show_other:
            continue
        out.append({"date": _day(p.get("date") or p.get("created_at")), "amount": amount,
                    "detail": " · ".join(b for b in ["Paid by bank transfer" if bank else "Paid direct (cash)",
                                                     f"Ref {p['reference_no']}" if p.get("reference_no") else "",
                                                     f"on {mo.get('order_code')}" if mo.get("order_code") else ""] if b),
                    "ref": mo.get("order_code") or "", "ref_id": p.get("id") or ""})
    return out


def purchases(pos: Iterable[dict], mos: Iterable[dict], bills: Iterable[dict], vendor_payments: Iterable[dict],
              cash_outs: Iterable[dict], *, show_cash_part: bool = True, show_other: bool = True) -> dict:
    """Every purchase MADIO owes on, with what has been paid on it. Returns {"rows": [...], "hidden": n}.

    show_cash_part=False (no landing-price access): a PO with a cash part is left out and counted as hidden, since
    its value and payments would show the cash part. show_other=False (privacy mode on): vendor orders and POs linked
    to one are left out and counted as hidden, since their payments include the direct-settlement leg."""
    pos = [p for p in pos or [] if p.get("id") and p.get("status") in PO_COMMITTED]
    committed = {p["id"] for p in pos}
    mos = [m for m in mos or [] if m.get("id") and m.get("status") in MO_COUNTED]
    mo_by_id = {m["id"]: m for m in mos}
    mo_by_po = {m["po_id"]: m for m in mos if m.get("po_id")}
    bills_by_po: dict = {}
    for b in bills or []:
        if b.get("purchase_order_id"):
            bills_by_po.setdefault(b["purchase_order_id"], []).append(b)
    vp_by_po: dict = {}
    for v in vendor_payments or []:
        if v.get("purchase_order_id") and v.get("status") != "Cancelled":
            vp_by_po.setdefault(v["purchase_order_id"], []).append(v)
    cash_by_po: dict = {}
    for c in cash_outs or []:
        if (c.get("purchase_order_id") and c.get("type", "CASH_OUT") == "CASH_OUT" and c.get("status") == "Approved"
                and not c.get("vendor_payment_id") and not c.get("manufacturer_order_id")):
            cash_by_po.setdefault(c["purchase_order_id"], []).append(c)
    rows, hidden = [], 0
    for po in pos:
        linked = mo_by_po.get(po["id"]) or mo_by_id.get(po.get("manufacturer_order_id") or "")
        if paise(po.get("cash_part")) > 0 and not show_cash_part:
            hidden += 1
            continue
        if linked and not show_other:
            hidden += 1
            continue
        po_bills = sorted(bills_by_po.get(po["id"], []), key=lambda b: _day(b.get("date")))
        billed = po.get("status") == "Received" or bool(po_bills)
        pays = [{"date": _day(v.get("date")), "amount": paise(v.get("amount")), "ref": v.get("reference_no") or po.get("po_no") or "",
                 "ref_id": v.get("id") or "",
                 "detail": " · ".join(b for b in [f"Paid by {v.get('mode') or 'Other'}",
                                                  (v.get("kind") or "").capitalize(),
                                                  f"Ref {v['reference_no']}" if v.get("reference_no") else "",
                                                  f"on {po.get('po_no')}" if po.get("po_no") else ""] if b)}
                for v in vp_by_po.get(po["id"], []) if paise(v.get("amount")) > 0]
        pays += [{"date": _day(c.get("date") or c.get("created_at")), "amount": paise(c.get("amount")),
                  "ref": po.get("po_no") or "", "ref_id": c.get("id") or "",
                  "detail": "Paid from a Cashbook wallet" + (f" on {po.get('po_no')}" if po.get("po_no") else "")}
                 for c in cash_by_po.get(po["id"], []) if paise(c.get("amount")) > 0]
        if linked:
            pays += _mo_payment_lines(linked, show_other)
        bill_nos = [b.get("vendor_invoice_no") for b in po_bills if b.get("vendor_invoice_no")]
        start = _day(po_bills[0].get("date")) if po_bills else _day(po.get("date"))
        rows.append({"kind": "po", "id": po["id"], "ref": po.get("po_no") or "", "vendor_id": po.get("vendor_id") or "",
                     "vendor_name": po.get("vendor_name") or "", "division": po.get("division") or "",
                     "date": start, "ordered": _day(po.get("date")) or start, "billed": billed, "bill_nos": bill_nos,
                     "linked_order": (linked or {}).get("order_code") or "",
                     "value": paise(po.get("grand_total")) + paise(po.get("cash_part")), "payments": pays})
    for mo in mos:
        if mo.get("po_id") and mo["po_id"] in committed:
            continue                       # the committed PO carries it (finance_lineage.counted_mos)
        if not show_other:
            hidden += 1
            continue
        billed = mo.get("status") in MO_BILLED
        ordered = _day(mo.get("date") or mo.get("order_date") or mo.get("created_at"))
        start = _day(mo.get("delivered_date") if billed else "") or ordered
        rows.append({"kind": "vendor_order", "id": mo["id"], "ref": mo.get("order_code") or "",
                     "vendor_id": mo.get("vendor_id") or "", "vendor_name": mo.get("vendor_name") or "",
                     "division": mo.get("division") or "", "date": start, "ordered": ordered or start,
                     "billed": billed, "bill_nos": [],
                     "linked_order": "", "value": paise(mo.get("final_total")),
                     "payments": _mo_payment_lines(mo, show_other)})
    for r in rows:
        r["paid"] = sum(p["amount"] for p in r["payments"])
        r["balance"] = r["value"] - r["paid"]
    return {"rows": rows, "hidden": hidden}


def as_at(row: dict, as_of: date) -> Optional[dict]:
    """The purchase as it stood at the end of `as_of`: None if it was ordered later; payments after that day left
    out; billed only if its bill date is on or before that day."""
    day = as_of.isoformat()
    if (row.get("ordered") or row.get("date") or "") > day:
        return None
    pays = [p for p in row["payments"] if (p.get("date") or "") <= day]
    paid = sum(p["amount"] for p in pays)
    return {**row, "payments": pays, "paid": paid, "balance": row["value"] - paid,
            "billed": bool(row["billed"] and (row.get("date") or "") <= day)}


def ageing(rows: Iterable[dict], as_of: date) -> dict:
    """Creditors by vendor at the end of `as_of`, in paise. A billed purchase's balance goes into its age bucket (an
    overpaid one is an advance); an unbilled purchase's unpaid part is on order, and what is paid on it is an advance.
    Purchases ordered and payments made after `as_of` are left out, and a bill dated after it isn't a bill yet."""
    keys = [k for k, _ in AGEING_BUCKETS]
    blank = lambda: {**{k: 0 for k in keys}, "owed": 0, "on_order": 0, "advance": 0, "net": 0, "purchases": 0}  # noqa: E731
    totals = blank()
    vendors: dict = {}
    items = []
    for r in (as_at(x, as_of) for x in rows):
        if r is None:
            continue
        v = vendors.setdefault(r["vendor_id"] or r["vendor_name"], {"vendor_id": r["vendor_id"],
                                                                    "vendor_name": r["vendor_name"], **blank()})
        if not r["value"] and not r["paid"]:
            continue
        days = None
        if r["billed"]:
            start = _parse(r["date"])
            days = max(0, (as_of - start).days) if start else 0
            if r["balance"] > 0:
                b = bucket(days)
                for t in (v, totals):
                    t[b] += r["balance"]
                    t["owed"] += r["balance"]
            elif r["balance"] < 0:
                for t in (v, totals):
                    t["advance"] -= r["balance"]
        else:
            for t in (v, totals):
                t["on_order"] += max(r["balance"], 0)
                t["advance"] += r["paid"]
        for t in (v, totals):
            t["purchases"] += 1
        if r["balance"] != 0:
            items.append({**{k: r[k] for k in ("kind", "id", "ref", "vendor_id", "vendor_name", "division", "date",
                                                "ordered", "billed", "bill_nos", "linked_order")},
                          "value": r["value"], "paid": r["paid"], "balance": r["balance"], "days": days,
                          "bucket": bucket(days) if days is not None and r["balance"] > 0 else ""})
    for t in list(vendors.values()) + [totals]:
        t["net"] = t["owed"] - t["advance"]
    vendor_list = sorted((v for v in vendors.values() if v["purchases"]), key=lambda v: (-v["owed"], -v["on_order"]))
    return {"totals": totals, "vendors": vendor_list,
            "purchases": sorted(items, key=lambda i: (-(i["days"] if i["days"] is not None else -1), i["ref"]))}


def statement_entries(rows: Iterable[dict]) -> list:
    """One vendor's ledger, oldest first, in paise: each billed purchase is a debit (MADIO owes it) on its bill date,
    each payment a credit on its date. An unbilled purchase adds no debit, so what was paid on it shows as an advance,
    the way Tally shows an advance against a creditor."""
    out = []
    for r in rows:
        if r["billed"] and r["value"] > 0:
            label = "Purchase order" if r["kind"] == "po" else "Vendor order"
            extra = [f"bill {', '.join(r['bill_nos'])}" if r["bill_nos"] else "",
                     f"vendor order {r['linked_order']}" if r["linked_order"] else ""]
            out.append({"date": r["date"], "kind": "purchase", "ref": r["ref"], "ref_id": r["id"],
                        "detail": " · ".join([label] + [e for e in extra if e]), "debit": r["value"], "credit": 0})
        for p in r["payments"]:
            out.append({"date": p["date"], "kind": "payment", "ref": p["ref"], "ref_id": p["ref_id"],
                        "detail": p["detail"] + ("" if r["billed"] else " (advance, not billed yet)"),
                        "debit": 0, "credit": p["amount"]})
    out.sort(key=lambda e: (e["date"], _ORDER.get(e["kind"], 9), e["ref"]))
    return out


def as_rupees(d: dict, skip: tuple = ("purchases", "days")) -> dict:
    return {k: (rupees(v) if isinstance(v, int) and not isinstance(v, bool) and k not in skip else v) for k, v in d.items()}
