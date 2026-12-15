"""Bank / cash payment split on a sales order (docs/PAYMENT_SPLIT.md).

How the full order value, GST included, is to be paid: one part by bank (bank transfer, UPI, cheque) and the rest in
cash. The split never changes the order's value, its taxable value or its GST; it only plans how the money arrives, and
the customer receipts recorded against the order (the `payments` ledger) show how much of each part has come in.

Dynamics 365 Finance records one customer payment journal per payment method against the same invoice and settles the
invoice from all of them; Salesforce Revenue Cloud does the same with Payment records of different types applied to
one invoice. This follows that model: the plan is two figures on the order, and each receipt keeps its own mode.

Section 186 of the Income-tax Act, 2025 (section 269ST of the 1961 Act before 1 April 2026) stops anyone receiving
₹2 lakh or more in cash from one person in a day, for one transaction, or for one event. So a cash part (planned or
received) of that size is flagged on the order, and a cash receipt is also checked against the customer's day total.

Pure rules here; the routes are in server.py ("PAYMENT SPLIT").
"""
from __future__ import annotations

from typing import Optional

# Receipt modes (models.PaymentBase.mode). "Other" is what this CRM calls cash (Direct Settlement).
BANK_MODES = ("Bank", "UPI", "Cheque", "NEFT", "RTGS", "IMPS", "Card")
CASH_MODES = ("Other", "Cash")
CASH_LIMIT = 200000.0        # Income-tax Act 2025 s.186 (old s.269ST): ₹2 lakh or more in cash from one person
CASH_LAW = "Section 186 of the Income-tax Act, 2025 (old section 269ST)"


def money(v) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def inr(v: float) -> str:
    """₹ with Indian grouping, whole rupees when there are no paise."""
    v = money(v)
    whole, paise = divmod(round(abs(v) * 100), 100)
    s = str(int(whole))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + groups + [tail])
    return f"{'-' if v < 0 else ''}₹{s}" + (f".{int(paise):02d}" if paise else "")


def leg_of(mode: str) -> str:
    """'bank' or 'cash' for a receipt's mode. Anything that isn't cash went through a bank."""
    return "cash" if str(mode or "").strip() in CASH_MODES else "bank"


def received(payments: list) -> dict:
    """What has come in on each part from the receipts against one order: In adds, Refund / Out takes back."""
    out = {"bank": 0.0, "cash": 0.0}
    for p in payments or []:
        amt = money(p.get("amount"))
        sign = -1 if str(p.get("direction") or "In") in ("Refund", "Out") else 1
        out[leg_of(p.get("mode"))] += sign * amt
    return {k: money(v) for k, v in out.items()}


def clean_plan(bank, cash, value) -> dict:
    """The split as stored, or ValueError saying what's wrong. The two parts must add up to the order value exactly,
    so the split can never take any of the order outside its value (or its GST)."""
    try:
        b, c = float(bank), float(cash)
    except (TypeError, ValueError):
        raise ValueError("Enter the bank and cash amounts as numbers.")
    b, c, v = money(b), money(c), money(value)
    if b < 0 or c < 0:
        raise ValueError("The bank and cash amounts can't be negative.")
    if v <= 0:
        raise ValueError("This order has no value yet, so there is nothing to split.")
    if abs((b + c) - v) > 0.005:
        raise ValueError(f"Bank {inr(b)} and cash {inr(c)} add up to {inr(b + c)}, but the order value with GST is "
                         f"{inr(v)}. The two parts have to add up to the full order value.")
    return {"bank": b, "cash": c}


def cash_warnings(planned_cash: Optional[float], received_cash: float) -> list:
    out = []
    if planned_cash is not None and money(planned_cash) >= CASH_LIMIT:
        out.append(f"The cash part is {inr(planned_cash)}. {CASH_LAW} doesn't allow receiving ₹2 lakh or more in "
                   f"cash from one customer for one order; take it by bank instead.")
    if money(received_cash) >= CASH_LIMIT:
        out.append(f"{inr(received_cash)} has been received in cash on this order. {CASH_LAW} doesn't allow ₹2 lakh "
                   f"or more in cash from one customer for one order, and the receiver can be fined the same amount.")
    return out


def daily_cash_warning(day_cash: float, day: str) -> Optional[str]:
    """The same limit counts all cash taken from one person in a day, across every order."""
    if money(day_cash) < CASH_LIMIT:
        return None
    return (f"{inr(day_cash)} has been received in cash from this customer on {day or 'this day'}, across all their "
            f"orders. {CASH_LAW} doesn't allow ₹2 lakh or more in cash from one person in a day, and the receiver "
            f"can be fined the same amount.")


def summary(sale: dict, payments: list) -> dict:
    """Everything the order's Payment split card shows."""
    value = money(sale.get("value"))
    plan = sale.get("payment_split") or None
    got = received(payments)
    warnings = []
    legs = {}
    if plan:
        pb, pc = money(plan.get("bank")), money(plan.get("cash"))
        if abs((pb + pc) - value) > 0.005:
            warnings.append(f"The split adds up to {inr(pb + pc)} but the order value is now {inr(value)} "
                            f"(it changed after the split was set). Set the split again.")
        for leg, planned in (("bank", pb), ("cash", pc)):
            due = money(planned - got[leg])
            legs[leg] = {"planned": planned, "received": got[leg], "due": max(due, 0.0),
                         "over": max(-due, 0.0)}
        if legs["cash"]["over"] > 0:
            warnings.append(f"Cash received is {inr(legs['cash']['over'])} more than the cash part of the split.")
    else:
        for leg in ("bank", "cash"):
            legs[leg] = {"planned": None, "received": got[leg], "due": None, "over": 0.0}
    warnings += cash_warnings(plan.get("cash") if plan else None, got["cash"])
    total_got = money(got["bank"] + got["cash"])
    return {
        "value": value,
        "tax_total": money(sale.get("tax_total")),
        "plan": {"bank": money(plan.get("bank")), "cash": money(plan.get("cash")),
                 "set_by": plan.get("set_by", ""), "set_at": plan.get("set_at", "")} if plan else None,
        "legs": legs,
        "received_total": total_got,
        # The order's own balance and status (normalize_sale keeps them from its receipts), so the card and the
        # order's highlights always agree.
        "balance": money(sale.get("balance")) if "balance" in sale else money(max(value - total_got, 0.0)),
        "status": sale.get("status") or ("PAID" if value > 0 and total_got >= value - 0.005
                                         else ("PARTIAL" if total_got > 0 else "PENDING")),
        "warnings": warnings,
        "cash_limit": CASH_LIMIT,
    }


def without_cash(view: dict) -> dict:
    """The card for someone without view_cash: no split, no bank / cash legs, no cash warnings and no received total
    (bank received and the total together would give the cash part away). The frontend card shows nothing without
    legs. The order's own value, balance and status stay, as they show on the order anyway."""
    return {"value": view.get("value"), "tax_total": view.get("tax_total"), "balance": view.get("balance"),
            "status": view.get("status"), "plan": None, "legs": None, "warnings": [], "cash_hidden": True,
            "can_edit": False}
