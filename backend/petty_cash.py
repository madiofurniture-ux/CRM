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
        pending_n = not_sent = no_receipt = 0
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
            if e.get("type") == "CASH_OUT" and e.get("status") in ("Pending", "Approved") and e.get("receipt_missing"):
                no_receipt += 1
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
               "in_tally": b["id"] in tally_wallets and not b.get("tally_ledger"), "not_in_tally": not_sent,
               "missing_receipts": no_receipt}
        rows.append(row)
        for k in ("opening", "money_in", "money_out", "closing", "pending", "pending_count", "not_in_tally", "missing_receipts"):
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
