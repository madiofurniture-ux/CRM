"""The accounts team's home screen (GET /accounts/desk): who owes money, what is due to come in today, the money
requests waiting, and what is in each wallet. Pure functions over rows the route has already read with the caller's
permissions; the route decides which sections a person may see. docs/ACCOUNTS_HOME.md."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable, Optional

import lifecycle as lc

AGE_BUCKETS = (("d0_30", "0–30 days", 30), ("d31_60", "31–60 days", 60), ("d61_90", "61–90 days", 90),
               ("d90_plus", "Over 90 days", None))
DUE_SOON_DAYS = 7
LOW_WALLET_SHARE = 0.2               # a wallet with an imprest limit is "low" under 20% of it


def _days_since(day: Optional[date], today: date) -> int:
    return (today - day).days if day else 0


def _bucket(age: int) -> str:
    for key, _, upto in AGE_BUCKETS:
        if upto is None or age <= upto:
            return key
    return AGE_BUCKETS[-1][0]


def owed_on_order(sale: dict) -> float:
    """What a customer still owes on an order: its balance, unless the order was cancelled. One rule for Outstanding,
    Accounts Desk and anything else that adds up money owed."""
    if order_cancelled(sale):
        return 0.0
    return max(0.0, lc.money(sale.get("balance")))


def order_cancelled(sale: dict) -> bool:
    """Cancelled in its stage, or (older records) in its status: the same rule as finance_lineage.sale_cancelled."""
    return any(str(sale.get(f) or "").strip().lower() == "cancelled" for f in ("stage", "status"))


def owed_on_invoice(inv: dict) -> float:
    """What is owed on an invoice raised without an order (an order's invoice carries the order's balance, so it is
    counted on the order). A Draft is not issued yet and a Cancelled one is void: neither is owed."""
    if inv.get("sale_id") or inv.get("status") in ("Draft", "Cancelled"):
        return 0.0
    return max(0.0, lc.money(inv.get("balance")))


def receivables(sales: Iterable[dict], invoices: Iterable[dict], today: date, top: int = 6) -> dict:
    """Money owed: order balances, plus invoices not raised against an order (an order's invoice carries the order's
    balance, so it is counted once — the same rule as the Outstanding screen). Aged from the order / invoice date."""
    owed = []
    for s in sales:
        bal = owed_on_order(s)
        if bal > 0:
            owed.append({"kind": "order", "id": s.get("id", ""), "ref": s.get("sale_no", ""), "customer": s.get("customer", ""),
                         "customer_id": s.get("customer_id", ""), "amount": bal, "date": str(s.get("date") or "")[:10]})
    for i in invoices:
        bal = owed_on_invoice(i)
        if bal > 0:
            owed.append({"kind": "invoice", "id": i.get("id", ""), "ref": i.get("invoice_no", ""), "customer": i.get("customer", ""),
                         "customer_id": i.get("customer_id", ""), "amount": bal, "date": str(i.get("date") or "")[:10]})
    buckets = {k: 0.0 for k, _, _ in AGE_BUCKETS}
    by_customer: dict = {}
    for row in owed:
        age = max(0, _days_since(lc.parse_date(row["date"]), today))
        row["age_days"] = age
        buckets[_bucket(age)] += row["amount"]
        key = row["customer_id"] or str(row["customer"]).strip().lower()
        c = by_customer.setdefault(key, {"customer": row["customer"], "customer_id": row["customer_id"],
                                         "amount": 0.0, "records": 0, "oldest_days": 0})
        c["amount"] += row["amount"]
        c["records"] += 1
        c["oldest_days"] = max(c["oldest_days"], age)
    total = round(sum(r["amount"] for r in owed), 2)
    return {"total": total, "records": len(owed),
            "customers": len(by_customer),
            "buckets": [{"id": k, "label": label, "amount": round(buckets[k], 2)} for k, label, _ in AGE_BUCKETS],
            "top": [{**c, "amount": round(c["amount"], 2)} for c in sorted(by_customer.values(), key=lambda c: -c["amount"])[:top]]}


def due(invoices: Iterable[dict], projects: Iterable[dict], today: date) -> dict:
    """Receipts expected: invoices with a due date and a balance, and project payments with a next due date and an
    amount pending (`projects` rows already carry `amount_pending` / `next_payment_due`). Overdue, due today, and due
    in the next week."""
    rows = []
    for i in invoices:
        bal, d = lc.money(i.get("balance")), lc.parse_date(i.get("due_date"))
        if bal > 0 and d and i.get("status") not in ("Draft", "Cancelled"):
            rows.append({"kind": "invoice", "id": i.get("id", ""), "ref": i.get("invoice_no", ""), "customer": i.get("customer", ""),
                         "customer_id": i.get("customer_id", ""), "phone": i.get("phone", ""), "amount": bal,
                         "due_date": d.isoformat(), "days": (d - today).days})
    for p in projects:
        bal, d = lc.money(p.get("amount_pending")), lc.parse_date(p.get("next_payment_due"))
        if bal > 0 and d:
            rows.append({"kind": "project", "id": p.get("id", ""), "ref": p.get("project_no", ""), "customer": p.get("customer", ""),
                         "customer_id": p.get("customer_id", ""), "phone": p.get("phone", ""), "amount": bal,
                         "due_date": d.isoformat(), "days": (d - today).days})
    soon = today + timedelta(days=DUE_SOON_DAYS)
    overdue = sorted([r for r in rows if r["days"] < 0], key=lambda r: r["days"])
    today_rows = [r for r in rows if r["days"] == 0]
    week = sorted([r for r in rows if 0 < r["days"] and lc.parse_date(r["due_date"]) <= soon], key=lambda r: r["days"])
    total = lambda rs: round(sum(r["amount"] for r in rs), 2)    # noqa: E731
    return {"today": {"amount": total(today_rows), "items": today_rows},
            "overdue": {"amount": total(overdue), "items": overdue[:50], "count": len(overdue)},
            "this_week": {"amount": total(week), "items": week[:50], "count": len(week)}}


def received_today(payments: Iterable[dict], today: date) -> dict:
    day = today.isoformat()
    rows = [p for p in payments if str(p.get("date") or "")[:10] == day and p.get("direction", "In") == "In"]
    return {"amount": round(sum(lc.money(p.get("amount")) for p in rows), 2), "count": len(rows)}


def wallets(books: Iterable[dict]) -> dict:
    """Active wallets with their balance (None when privacy mode hides it), lowest first, and the total."""
    out = []
    for b in books:
        if str(b.get("status") or "ACTIVE").upper() != "ACTIVE":
            continue
        bal = b.get("current_balance")
        limit = lc.money(b.get("imprest_limit"))
        low = bal is not None and (lc.money(bal) < 0 or (limit > 0 and lc.money(bal) < limit * LOW_WALLET_SHARE))
        out.append({"id": b.get("id", ""), "name": b.get("book_name", ""), "balance": None if bal is None else round(lc.money(bal), 2),
                    "imprest_limit": limit or None, "low": low, "project_id": b.get("project_id", "")})
    hidden = any(w["balance"] is None for w in out)
    out.sort(key=lambda w: (w["balance"] is None, w["balance"] if w["balance"] is not None else 0))
    return {"total": None if hidden else round(sum(w["balance"] for w in out), 2), "hidden": hidden,
            "low": sum(1 for w in out if w["low"]), "items": out}
