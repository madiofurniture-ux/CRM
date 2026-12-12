"""Payment allocations: which invoice each customer receipt pays (docs/DATA_MODEL_FIXES.md "Payment allocations").

A row of `payment_allocations` (payment_id, invoice_id, sale_id, amount, date) puts part of one receipt on one invoice.
A receipt may be split across several invoices; a refund's allocation is negative. An allocation with no `invoice_id`
is money on the order not yet placed on an invoice: it is spread over the order's invoices oldest first, as before.

An invoice's paid = what is allocated to it + its share of the order's unplaced money; outstanding = total − credited −
paid (lc.invoice_payment_state). The order's stored `paid` stays the order's figure (go-live amounts typed in without a
receipt included), so the unplaced money of an order is its stored paid less what is allocated to its invoices.

A receipt with no stored allocation (saved before allocations, or by a path that doesn't write one yet) counts as one
default allocation: against its order when it has one (the invoice it names is only a hint, as before), else against
the invoice it names. So balances don't move until someone splits a receipt. Nothing here reads or writes the database.
"""
from __future__ import annotations

from typing import Iterable, Optional

import lifecycle as lc


def signed(payment: dict, amount=None) -> float:
    """A receipt adds, a refund takes off."""
    a = lc.money(payment.get("amount") if amount is None else amount)
    return -a if payment.get("direction") == "Refund" else a


def default_rows(payment: dict) -> list:
    """The one allocation a receipt gets when nobody split it: on its order (sale-level, the named invoice kept as a
    hint), else on the invoice it names, else none (money on account)."""
    sale_id = str(payment.get("against_sale_id") or "")
    inv_id = str(payment.get("against_invoice_id") or "")
    if not sale_id and not inv_id:
        return []
    return [{"invoice_id": "" if sale_id else inv_id, "sale_id": sale_id, "hint_invoice_id": inv_id if sale_id else "",
             "amount": round(signed(payment), 2)}]


def effective(payments: Iterable[dict], stored: Iterable[dict]) -> list:
    """Every allocation that counts: the stored ones of receipts that still exist, and the default one for each
    receipt with none stored. Each row carries payment_id."""
    pays = {p["id"]: p for p in payments or () if p.get("id")}
    by_pay: dict = {}
    for a in stored or ():
        if a.get("payment_id") in pays:
            by_pay.setdefault(a["payment_id"], []).append(a)
    out = []
    for pid, p in pays.items():
        rows = by_pay.get(pid)
        if rows is None:
            rows = [{**r, "payment_id": pid, "implicit": True} for r in default_rows(p)]
        out.extend(rows)
    return out


def invoice_paid(invoices: Iterable[dict], allocations: Iterable[dict], sale_paid: Optional[float] = None) -> dict:
    """{invoice id: paid} for the invoices given (one order's, or standalone ones).

    Each invoice gets what is allocated to it. With `sale_paid` (the order's stored paid), the order's unplaced money
    (sale_paid − allocated to its invoices) then tops up its invoices oldest first, each to its total less credit
    notes. Cancelled invoices get nothing."""
    invs = [i for i in invoices or () if i.get("id")]
    ids = {i["id"] for i in invs}
    direct: dict = {}
    for a in allocations or ():
        if a.get("invoice_id") in ids:
            direct[a["invoice_id"]] = direct.get(a["invoice_id"], 0.0) + lc.money(a.get("amount"))
    out = {}
    live = sorted((i for i in invs if i.get("status") != "Cancelled"), key=lambda i: (str(i.get("date") or ""),
                                                                                      str(i.get("invoice_no") or "")))
    for i in invs:
        out[i["id"]] = 0.0 if i.get("status") == "Cancelled" else max(0.0, round(direct.get(i["id"], 0.0), 2))
    if sale_paid is not None:
        placed = sum(direct.get(i["id"], 0.0) for i in live)
        remaining = max(0.0, lc.money(sale_paid) - placed)
        for i in live:
            room = max(0.0, lc.money(i.get("total")) - lc.money(i.get("credited")) - out[i["id"]])
            share = min(room, remaining)
            out[i["id"]] = round(out[i["id"]] + share, 2)
            remaining = round(remaining - share, 2)
    return out


def check_split(payment: dict, rows: list, invoices: dict, others: dict) -> list:
    """Problems with splitting `payment` as `rows` ([{invoice_id, amount}]); [] when it may be saved.

    `invoices` {id: invoice} are the invoices the receipt may pay: the order's own when it is against an order, else the
    customer's invoices with no order. `others` {invoice id: allocated to it by other receipts}. Amounts are positive
    (a refund's split is entered as positive too); together they can't exceed the receipt, and none can exceed what
    its invoice still owes after the other receipts."""
    errors = []
    total = lc.money(payment.get("amount"))
    seen = set()
    placed = 0.0
    for r in rows:
        inv_id = str(r.get("invoice_id") or "")
        amt = lc.money(r.get("amount"))
        inv = invoices.get(inv_id)
        if not inv:
            errors.append(f"Invoice {inv_id or '(none)'} can't take this receipt: it must belong to the same order "
                          "(or, for a receipt with no order, the same customer).")
            continue
        label = inv.get("invoice_no") or inv_id
        if inv_id in seen:
            errors.append(f"Invoice {label} is listed twice.")
        seen.add(inv_id)
        if inv.get("status") == "Cancelled":
            errors.append(f"Invoice {label} is cancelled.")
        if amt <= 0:
            errors.append(f"The amount for invoice {label} must be more than 0.")
        owes = lc.money(inv.get("total")) - lc.money(inv.get("credited")) - lc.money(others.get(inv_id))
        if payment.get("direction") != "Refund" and amt - owes > 0.005:
            errors.append(f"Invoice {label} owes {round(max(0.0, owes), 2)}; {amt} is more than that.")
        placed += amt
    if placed - total > 0.005:
        errors.append(f"The split adds up to {round(placed, 2)}, more than the receipt's {total}.")
    return errors


def split_rows(payment: dict, rows: list) -> list:
    """The allocation rows to store for a checked split: one per invoice, the rest of the receipt (if any) left on the
    order (sale-level) so the order still adds up."""
    sale_id = str(payment.get("against_sale_id") or "")
    out = [{"invoice_id": str(r["invoice_id"]), "sale_id": sale_id, "hint_invoice_id": "",
            "amount": round(signed(payment, r.get("amount")), 2)} for r in rows]
    rest = round(lc.money(payment.get("amount")) - sum(lc.money(r.get("amount")) for r in rows), 2)
    if rest > 0.005 and sale_id:
        out.append({"invoice_id": "", "sale_id": sale_id, "hint_invoice_id": "",
                    "amount": round(signed(payment, rest), 2)})
    return out
