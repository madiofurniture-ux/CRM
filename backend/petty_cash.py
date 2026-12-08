"""Petty cash statement: per wallet, for a period, opening → money in → money out → closing, what waits for approval,
spend by category and what has not reached Tally yet. Pure: server.py reads the wallets and entries.

Balances are worked back from the wallet's own `current_balance` (kept by every top-up, approval and delete with $inc),
not added up from zero, so a wallet's opening figure from before the CRM, or an older entry without a date, can never
make the statement disagree with the wallet screen. Dates are each entry's own day (`tally.petty_voucher_date`: the spend
date, else the day it was approved, India time).
"""
from __future__ import annotations

from collections import defaultdict

import lifecycle as lc
import tally


def _signed(e: dict) -> float:
    """What an entry did to the wallet's balance: approved money in +, approved money out −, anything else 0."""
    if e.get("status", "Approved") != "Approved":
        return 0.0
    amt = lc.money(e.get("amount"))
    return amt if e.get("type") == "CASH_IN" else -amt


def statement(books: list, entries: list, start: str, end: str, tally_wallets: set | None = None) -> dict:
    """`start` / `end` are YYYY-MM-DD (either may be blank = open). `tally_wallets`: wallet ids mapped for
    petty cash → Tally; their approved spends / top-ups not yet sent are counted in `not_in_tally`."""
    tally_wallets = tally_wallets or set()
    by_book = defaultdict(list)
    for e in entries:
        by_book[e.get("cashbook_id")].append(e)
    rows, totals = [], defaultdict(float)
    cats_all = defaultdict(float)
    for b in books:
        es = by_book.get(b["id"], [])
        after_start = after_end = 0.0
        money_in = money_out = pending = 0.0
        pending_n = not_sent = 0
        cats = defaultdict(float)
        for e in es:
            day = tally.petty_voucher_date(e)
            s = _signed(e)
            if start and day >= start:
                after_start += s
            if end and day > end:
                after_end += s
            in_period = (not start or day >= start) and (not end or day <= end)
            if not in_period:
                continue
            if e.get("status") == "Pending" and e.get("type") == "CASH_OUT":
                pending += lc.money(e.get("amount"))
                pending_n += 1
            if not s:
                continue
            if s > 0:
                money_in += s
            else:
                money_out += -s
                cat = e.get("category") or "Other"
                cats[cat] += -s
                cats_all[cat] += -s
            if b["id"] in tally_wallets and not b.get("tally_ledger") and tally.petty_kind(e)[0] \
                    and (e.get("tally_push") or {}).get("status") != "sent":
                not_sent += 1
        current = lc.money(b.get("current_balance"))
        closing = round(current - after_end, 2)
        opening = round(current - after_start, 2) if start else round(lc.money(b.get("initial_balance")), 2)
        limit = lc.money(b.get("imprest_limit"))
        row = {"id": b["id"], "book_name": b.get("book_name", ""), "status": b.get("status", ""),
               "project_id": b.get("project_id", ""), "follows_tally": b.get("tally_ledger", ""),
               "opening": opening, "money_in": round(money_in, 2), "money_out": round(money_out, 2), "closing": closing,
               "pending": round(pending, 2), "pending_count": pending_n, "imprest_limit": limit,
               "top_up_needed": round(max(0.0, limit - current), 2) if limit else 0.0,
               "by_category": [{"category": k, "amount": round(v, 2)} for k, v in sorted(cats.items(), key=lambda kv: -kv[1])],
               "in_tally": b["id"] in tally_wallets and not b.get("tally_ledger"), "not_in_tally": not_sent}
        rows.append(row)
        for k in ("opening", "money_in", "money_out", "closing", "pending", "pending_count", "not_in_tally"):
            totals[k] += row[k]
    return {"from": start, "to": end, "wallets": rows,
            "totals": {k: round(v, 2) for k, v in totals.items()},
            "by_category": [{"category": k, "amount": round(v, 2)} for k, v in sorted(cats_all.items(), key=lambda kv: -kv[1])]}


MONEY_FIELDS = ("opening", "money_in", "money_out", "closing", "pending", "imprest_limit", "top_up_needed")


def mask(report: dict) -> dict:
    """Privacy mode: every amount hidden (counts kept), the same as the wallet screen."""
    def hide(row):
        return {**row, **{k: None for k in MONEY_FIELDS if k in row},
                "by_category": [{**c, "amount": None} for c in row.get("by_category", [])]}
    return {**report, "wallets": [hide(r) for r in report["wallets"]], "totals": hide(report["totals"]),
            "by_category": [{**c, "amount": None} for c in report["by_category"]]}


# ── One wallet's cash book ────────────────────────────────────────────────────────────────────────────────────────
def day_book(book: dict, entries: list, start: str = "", end: str = "") -> dict:
    """One wallet as a cash book for a period: the opening balance, every entry in date order with the balance after
    it, and the closing balance. Pending and rejected spends are listed (so nothing is hidden) but don't move the
    balance, the same as the wallet itself. Balances are worked back from `current_balance`, as `statement` does."""
    current = lc.money(book.get("current_balance"))
    after_start = after_end = 0.0
    rows = []
    for e in entries:
        day = tally.petty_voucher_date(e)
        s = _signed(e)
        if start and day >= start:
            after_start += s
        if end and day > end:
            after_end += s
        if (not start or day >= start) and (not end or day <= end):
            rows.append((day, str(e.get("created_at") or ""), e, s))
    opening = round(current - after_start, 2) if start else round(
        current - sum(s for _, _, _, s in rows) - after_end, 2)
    rows.sort(key=lambda r: (r[0], r[1]))
    running, out = opening, []
    money_in = money_out = pending = 0.0
    for day, _, e, s in rows:
        running = round(running + s, 2)
        if s > 0:
            money_in += s
        elif s < 0:
            money_out += -s
        elif e.get("status") == "Pending" and e.get("type") == "CASH_OUT":
            pending += lc.money(e.get("amount"))
        out.append({**e, "day": day, "signed": s, "balance": running if s or e.get("status", "Approved") == "Approved" else None})
    out.reverse()                                   # newest first on screen, like every other list
    return {"wallet": {"id": book.get("id"), "book_name": book.get("book_name", ""),
                       "imprest_limit": lc.money(book.get("imprest_limit")), "status": book.get("status", "")},
            "from": start, "to": end, "opening": opening, "money_in": round(money_in, 2),
            "money_out": round(money_out, 2), "pending": round(pending, 2),
            "closing": round(current - after_end, 2), "entries": out}


DAY_BOOK_MONEY = ("opening", "money_in", "money_out", "pending", "closing")


def mask_day_book(report: dict) -> dict:
    """Privacy mode for `day_book`: every figure hidden."""
    return {**report, **{k: None for k in DAY_BOOK_MONEY},
            "wallet": {**report["wallet"], "imprest_limit": None},
            "entries": [{**e, "amount": None, "signed": None, "balance": None} for e in report["entries"]]}


# ── Spends on a record (Project / Quotation / Sales order / Lead) ──────────────────────────────────────────────────
LINK_FIELDS = ("project_id", "sale_id", "quote_id", "lead_id")


def deal_ids(entity: str, rec: dict, *, projects: list, sales: list, quotes: list) -> dict:
    """The ids that make one deal, starting from any of its records, so a spend tagged to the sale shows on the project
    and on the quotation too (the same chain `resolve_money_links` fills). Returns sets per link field."""
    ids = {f: set() for f in LINK_FIELDS}
    key = {"project": "project_id", "sale": "sale_id", "quote": "quote_id", "lead": "lead_id"}[entity]
    ids[key].add(rec["id"])
    for f in LINK_FIELDS:
        if rec.get(f) and f != key:
            ids[f].add(rec[f])
    if entity == "lead":                            # a lead's page shows the spend on everything that came from it
        for coll, f in ((quotes, "quote_id"), (sales, "sale_id"), (projects, "project_id")):
            ids[f].update(x["id"] for x in coll if x.get("id") and x.get("lead_id") == rec["id"])
    # one hop each way along quote → sale → project
    for s in sales:
        if s.get("id") in ids["sale_id"] or s.get("quote_id") in ids["quote_id"] or \
                (entity == "project" and s.get("id") == rec.get("sale_id")):
            ids["sale_id"].add(s["id"])
            if s.get("quote_id"):
                ids["quote_id"].add(s["quote_id"])
    for p in projects:
        if p.get("id") in ids["project_id"] or p.get("sale_id") in ids["sale_id"] or p.get("quote_id") in ids["quote_id"]:
            ids["project_id"].add(p["id"])
            for f in ("sale_id", "quote_id"):
                if p.get(f):
                    ids[f].add(p[f])
    ids["lead_id"] = ids["lead_id"] if entity == "lead" else set()   # a lead's other deals stay on their own pages
    return {f: {i for i in v if i} for f, v in ids.items()}


def spend_query(ids: dict) -> dict:
    """Mongo clause: any spend tagged to one of the deal's records."""
    ors = [{f: {"$in": sorted(v)}} for f, v in ids.items() if v]
    return {"$or": ors} if ors else {"id": "__none__"}


def record_spends(entries: list, requests: list, wallets: dict) -> dict:
    """The Expenses related list: wallet spends (approved, pending, rejected) and money requests still open, newest
    first, with totals. Payments to a vendor against a PO / vendor order are left out: they're that order's cost."""
    rows = []
    for e in entries:
        if e.get("type") != "CASH_OUT" or e.get("purchase_order_id") or e.get("manufacturer_order_id") \
                or e.get("material_receipt_id") or e.get("pnl_exclude") or e.get("customer_payment_id"):
            continue
        rows.append({"id": e.get("id"), "kind": "wallet", "date": tally.petty_voucher_date(e),
                     "category": e.get("category") or "Other", "note": e.get("remark") or "",
                     "amount": lc.money(e.get("amount")), "status": e.get("status") or "Approved",
                     "wallet_id": e.get("cashbook_id", ""), "wallet": wallets.get(e.get("cashbook_id"), ""),
                     "by": e.get("entry_person") or "", "has_receipt": bool(e.get("receipt_url")),
                     "money_request_id": e.get("money_request_id") or "",
                     "links": {f: e.get(f) or "" for f in LINK_FIELDS}})
    paid_requests = {e.get("money_request_id") for e in entries if e.get("money_request_id")}
    for r in requests:
        if r.get("id") in paid_requests or r.get("status") in ("Transferred", "Rejected", "Cancelled") \
                or r.get("purchase_order_id") or r.get("manufacturer_order_id"):
            continue
        rows.append({"id": r.get("id"), "kind": "request", "date": str(r.get("date") or r.get("created_at") or "")[:10],
                     "category": r.get("category") or "Other", "note": r.get("title") or "",
                     "amount": lc.money(r.get("amount")), "status": r.get("status") or "",
                     "wallet_id": "", "wallet": "", "by": r.get("raised_by") or r.get("raised_by_name") or "",
                     "has_receipt": bool(r.get("receipt_url")), "request_no": r.get("request_no", ""),
                     "links": {f: r.get(f) or "" for f in LINK_FIELDS}})
    rows.sort(key=lambda x: (x["date"], x["id"] or ""), reverse=True)
    approved = sum(x["amount"] for x in rows if x["kind"] == "wallet" and x["status"] == "Approved")
    waiting = sum(x["amount"] for x in rows if x["status"] not in ("Approved", "Rejected"))
    by_cat: dict = defaultdict(float)
    for x in rows:
        if x["kind"] == "wallet" and x["status"] == "Approved":
            by_cat[x["category"]] += x["amount"]
    return {"rows": rows, "count": len(rows), "approved": round(approved, 2), "waiting": round(waiting, 2),
            "by_category": [{"category": k, "amount": round(v, 2)} for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1])]}


def mask_spends(report: dict) -> dict:
    return {**report, "approved": None, "waiting": None,
            "rows": [{**r, "amount": None} for r in report["rows"]],
            "by_category": [{**c, "amount": None} for c in report["by_category"]]}
