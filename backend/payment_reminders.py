"""Payment reminders (docs/PAYMENT_REMINDERS.md): who should be reminded about money owed today, and what to say.

Money with a due date is reminded about on a fixed rhythm:

* ``before_days`` before it is due (a friendly heads-up),
* on the due date,
* then every ``every_days`` while it stays overdue, the wording firmer as it ages (1-30 days, then over 30),
* never more than ``max_reminders`` times for one due date, and never twice inside ``every_days``.

What counts: issued invoices (not Draft / Cancelled) with a balance and a due date, and project payments with an amount
pending and a next due date (the same rows the Accounts Desk's "Receipts expected" shows). An invoice without a due date
is due on its invoice date. Sales-order balances are not reminded about: an order's balance usually falls due on
delivery, which the order does not record.

Pure functions over rows the route has already read with the caller's permissions; server.py's "Payment reminders"
block does the reading, the logging and (once WhatsApp is connected and the company has switched it on) the sending.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable, Optional

import lifecycle as lc

DEFAULTS = {"auto": False, "before_days": 3, "every_days": 7, "max_reminders": 6}
LIMITS = {"before_days": (0, 30), "every_days": (1, 60), "max_reminders": (1, 20)}

TEMPLATES = {
    "before": ("Hi {customer}, a gentle reminder from {company}: {amount} for {ref} is due on {due}. "
               "Please ignore this if it's already on its way. Thank you!"),
    "due": ("Hi {customer}, {amount} for {ref} is due today ({due}). Kindly arrange the payment, "
            "or let us know if you have any questions. Thank you! - {company}"),
    "overdue": ("Hi {customer}, our records show {amount} for {ref} was due on {due} and is now {days} days overdue. "
                "Please arrange the payment at the earliest, or reply if anything needs to be sorted out. - {company}"),
    "late": ("Hi {customer}, {amount} for {ref} has been outstanding since {due} ({days} days). Please treat this as "
             "urgent and settle it, or call us so we can resolve whatever is holding it up. - {company}"),
}
STAGE_LABEL = {"before": "Due soon", "due": "Due today", "overdue": "Overdue", "late": "Over 30 days"}


def clean_settings(raw: Optional[dict]) -> dict:
    """The company's rhythm, with defaults filled and numbers kept in range."""
    raw = raw or {}
    out = dict(DEFAULTS)
    out["auto"] = bool(raw.get("auto", DEFAULTS["auto"]))
    for k, (lo, hi) in LIMITS.items():
        try:
            out[k] = max(lo, min(hi, int(raw.get(k, DEFAULTS[k]))))
        except (TypeError, ValueError):
            out[k] = DEFAULTS[k]
    return out


def inr(amount) -> str:
    n = int(round(lc.money(amount)))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + groups + [tail])
    return f"Rs. {'-' if n < 0 else ''}{s}"


def owed(invoices: Iterable[dict], projects: Iterable[dict]) -> list:
    """Money owed with the date it is (or was) due: [{kind, id, ref, customer, customer_id, phone, amount, due_date}]."""
    rows = []
    for i in invoices:
        bal = lc.money(i.get("balance"))
        due = lc.parse_date(i.get("due_date")) or lc.parse_date(i.get("date"))
        if bal > 0 and due and i.get("status") not in ("Draft", "Cancelled"):
            rows.append({"kind": "invoice", "id": i.get("id", ""), "ref": i.get("invoice_no", "") or "your invoice",
                         "customer": i.get("customer", ""), "customer_id": i.get("customer_id", ""),
                         "phone": i.get("phone", ""), "amount": bal, "due_date": due.isoformat(),
                         "division": i.get("division", "")})
    for p in projects:
        bal, due = lc.money(p.get("amount_pending")), lc.parse_date(p.get("next_payment_due"))
        if bal > 0 and due:
            rows.append({"kind": "project", "id": p.get("id", ""), "ref": p.get("project_no", "") or "your project",
                         "customer": p.get("customer", ""), "customer_id": p.get("customer_id", ""),
                         "phone": p.get("phone", ""), "amount": bal, "due_date": due.isoformat(),
                         "division": p.get("division", "")})
    return rows


def stage_of(days_overdue: int) -> str:
    if days_overdue < 0:
        return "before"
    if days_overdue == 0:
        return "due"
    return "overdue" if days_overdue <= 30 else "late"


def message(row: dict, company: str = "") -> str:
    days = row.get("days_overdue", 0)
    st = stage_of(days)
    due = lc.parse_date(row.get("due_date"))
    return TEMPLATES[st].format(customer=(row.get("customer") or "there").split(" ")[0] if row.get("customer") else "there",
                                company=company or "us", amount=inr(row.get("amount")), ref=row.get("ref", ""),
                                due=due.strftime("%d %b %Y") if due else row.get("due_date", ""), days=days)


def plan(rows: Iterable[dict], sent: Iterable[dict], today: date, settings: Optional[dict] = None,
         company: str = "", brands: Optional[dict] = None) -> list:
    """Each owed row with where it stands and whether a reminder is due today.

    `sent` is the reminder log [{kind, ref_id, due_date, at}] (`at` an ISO timestamp or date). A row's reminders are
    counted for its current due date only, so a new due date (the next instalment) starts afresh. Adds `days_overdue`
    (negative = days until due), `stage`, `stage_label`, `sent_count`, `last_sent`, `due_now`, `why`, `message`.
    Sorted with those due now first, then the most overdue. `brands` {division: name} signs a row's message with
    its division's name (Madio Doors & Windows) instead of the company's."""
    st = clean_settings(settings)
    log: dict = {}
    for s in sent:
        key = (s.get("kind"), s.get("ref_id"), s.get("due_date"))
        log.setdefault(key, []).append(str(s.get("at") or "")[:10])
    out = []
    for r in rows:
        due = lc.parse_date(r.get("due_date"))
        if not due:
            continue
        days = (today - due).days
        if days < -st["before_days"]:
            continue                                       # not near its due date yet
        times = sorted(log.get((r["kind"], r["id"], r["due_date"]), []))
        last = lc.parse_date(times[-1]) if times else None
        since = (today - last).days if last else None
        due_now, why = False, ""
        if len(times) >= st["max_reminders"]:
            why = f"Reminded {len(times)} times already"
        elif since is not None and since < st["every_days"] and not (days == 0 and last < due):
            why = f"Reminded {since} day{'s' if since != 1 else ''} ago" if since else "Reminded today"
        else:
            due_now = True
            why = (f"Due in {-days} day{'s' if -days != 1 else ''}" if days < 0 else "Due today" if days == 0
                   else f"{days} day{'s' if days != 1 else ''} overdue")
        row = {**r, "days_overdue": days, "stage": stage_of(days), "stage_label": STAGE_LABEL[stage_of(days)],
               "sent_count": len(times), "last_sent": times[-1] if times else "", "due_now": due_now, "why": why}
        row["message"] = message(row, (brands or {}).get(r.get("division") or "") or company)
        out.append(row)
    out.sort(key=lambda x: (not x["due_now"], -x["days_overdue"], str(x.get("customer") or "").lower()))
    return out
