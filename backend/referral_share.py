"""Referral share: the part of a sale paid to the architect or interior designer who referred the customer
(docs/REFERRAL_SHARE.md). Pure helpers; the routes are in server.py's "Referral share" block.

A deal's share is kept in its own record (`referral_shares`: quote_id, then sale_id once converted; pct 0 to MAX_PCT),
never on the quotation or order themselves, so the many screens that read those never show it. The share is
worked out on the order's value before GST (what MADIO actually earns; the GST is the government's), and the referrer
earns it as the customer's money comes in: `due_so_far` is the share of what has been collected. The payout itself is
the architect's `commission_payouts` row for the deal's project (payee_type "architect"), Earned → Approved → Paid
through the existing Incentives screens.

Salesforce: a "Referral fee %" field on the Opportunity, carried to the Order, with the partner as an Opportunity
Partner; Dynamics 365: the referring account as a Connection (role "Referral") and the fee on the Opportunity. In both
the fee is field-secured, which here is the Incentives (commissions) grant."""
from __future__ import annotations

MAX_PCT = 30.0          # a typo guard: no referral share is more than this
BASE_BEFORE_GST = "before_gst"


def money(v) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def clean_pct(value) -> float | None:
    """The share as a percentage, or None to clear it. Raises ValueError with a sentence the screen can show."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        pct = round(float(value), 2)
    except (TypeError, ValueError):
        raise ValueError("The referral share has to be a number, like 10 for 10%.")
    if pct < 0 or pct > MAX_PCT:
        raise ValueError(f"The referral share has to be between 0% and {MAX_PCT:g}%.")
    return pct


def base_of(value, tax_total) -> float:
    """The order's value before GST: what the share is worked out on."""
    return max(round(money(value) - money(tax_total), 2), 0.0)


def amount(pct, value, tax_total) -> float:
    return round(base_of(value, tax_total) * money(pct) / 100, 2)


def due_so_far(share: float, value, paid) -> float:
    """The share of what the customer has paid so far (the referrer is paid as money comes in), never above the share."""
    value, paid = money(value), money(paid)
    if share <= 0 or value <= 0 or paid <= 0:
        return 0.0
    return round(min(share, share * paid / value), 2)


def summary(sale: dict, pct, payout: dict | None, architect: dict | None = None) -> dict:
    """What the order's Referral share card shows."""
    share = amount(pct, sale.get("value"), sale.get("tax_total")) if pct is not None else 0.0
    base, base_kind = base_of(sale.get("value"), sale.get("tax_total")), BASE_BEFORE_GST
    if payout:
        # The payout is what will be paid. One made when the deal was won (before any share was set) is on the full
        # value with GST at the rule / default rate: show it as it is, not re-worked as a before-GST share.
        share = money(payout.get("commission_amount"))
        if payout.get("base_kind") != BASE_BEFORE_GST:
            base, base_kind = money(payout.get("base_amount") or sale.get("value")), "with_gst"
    paid_out = money(payout.get("commission_amount")) if payout and payout.get("status") == "Paid" else 0.0
    due = due_so_far(share, sale.get("value"), sale.get("paid"))
    return {
        "architect_id": sale.get("architect_id") or "",
        "architect_name": sale.get("architect_name") or (architect or {}).get("name", ""),
        "architect_type": (architect or {}).get("type", ""),
        "pct": pct,
        "base": base,
        "base_kind": base_kind,
        "share": share,
        "collected": money(sale.get("paid")),
        "value": money(sale.get("value")),
        "due_so_far": due,
        "payable_now": round(max(due - paid_out, 0.0), 2),
        "paid_out": paid_out,
        "payout": ({k: payout.get(k) for k in ("id", "status", "commission_amount", "rate_pct", "approved_by",
                                                 "paid_at", "payee", "base_amount")} if payout else None),
    }


def locked(payout: dict | None) -> bool:
    """An approved or paid payout is a decision already made: its amount isn't moved by a change on the order."""
    return bool(payout) and payout.get("status") in ("Approved", "Paid")
