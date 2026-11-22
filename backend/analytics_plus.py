"""Analytics hub, second set: Overview, Follow-ups, Collections, Expenses, Projects (pure functions, no DB).

Same shape as analytics.py (kpis / series / tables, every KPI against the period just before) and the same helpers.
Money in is `payments` (direction In, less Refund); money out is the approved Cashbook cash-outs and petty cash that the
company P&L counts (finance_lineage.costed_elsewhere keeps a PO-covered vendor payment from being counted twice).
docs/ANALYTICS_AND_CALLS.md
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

import analytics as an
import finance_lineage as fl
import lifecycle as lc

kpi, pct, within, _name, _division_ok = an.kpi, an.pct, an.within, an._name, an._division_ok

DEAD_SALE = {"cancelled", "canceled", "lost", "void"}
FOLLOWUP_REFS = {"lead", "quote"}
AGE_BUCKETS = [("0–30 days", 0, 30), ("31–60 days", 31, 60), ("61–90 days", 61, 90), ("Over 90 days", 91, 10 ** 6)]
LATE_BUCKETS = [("1–3 days", 1, 3), ("4–7 days", 4, 7), ("8–14 days", 8, 14), ("Over 14 days", 15, 10 ** 6)]


def _live(sales: list) -> list:
    return [s for s in sales if str(s.get("status") or s.get("stage") or "").strip().lower() not in DEAD_SALE]


def receipt_amount(p: dict) -> float:
    """What a payment record does to money received: In adds, Refund takes away, Out (to a vendor) is not a receipt."""
    amount = lc.money(p.get("amount"))
    direction = str(p.get("direction") or "In").strip().lower()
    return amount if direction == "in" else -amount if direction == "refund" else 0.0


def spend_rows(entries: list, petty: list, book_project: dict, projects: dict, book_names: dict = None) -> list:
    """Money that left, one row each, the way the company P&L counts it: approved Cashbook cash-outs (not the vendor
    payments a PO already carries) and approved petty-cash spends. `kind`: project / overhead / vendor."""
    book_names = book_names or {}
    rows = []

    def row(when, amount, category, pid, wallet, remark, doc_division=""):
        d = lc.parse_date(when)
        proj = projects.get(pid) if pid else None
        if not d or amount <= 0:
            return
        kind = "vendor" if category == "Vendor payment" else "project" if pid else "overhead"
        rows.append({"date": d, "amount": amount, "category": _name(category, "Other"), "kind": kind,
                     "project_id": pid or "", "project": (proj or {}).get("project_no") or (proj or {}).get("customer") or "",
                     "division": (proj or {}).get("division") or doc_division or "", "wallet": wallet, "remark": remark or ""})

    for e in entries:
        if e.get("type") != "CASH_OUT" or e.get("status") != "Approved" or fl.costed_elsewhere(e):
            continue
        row(e.get("approved_at") or e.get("created_at"), lc.money(e.get("amount")), e.get("category"),
            e.get("project_id") or book_project.get(e.get("cashbook_id"), ""),
            book_names.get(e.get("cashbook_id"), "Cashbook"), e.get("remark"))
    for v in petty:
        if v.get("kind", "Out") != "Out" or v.get("status", "Approved") != "Approved":
            continue
        row(v.get("date"), lc.money(v.get("amount")), v.get("category"), v.get("project_id") or "",
            "Petty cash", v.get("description"))
    return rows


def _spend_in(rows: list, start: date, end: date, division: str) -> list:
    return [r for r in rows if start <= r["date"] <= end and (not division or lc.norm_division(r["division"]) == division)]


# ── Overview ───────────────────────────────────────────────────────────────
def overview(visitors: list, leads: list, quotes: list, sales: list, payments: list, spend: Optional[list],
             start: date, end: date, *, division: str = "") -> dict:
    """The business in one screen: how many came in, how far they got, what was sold, collected and spent.
    `spend` is None when the caller may not see company spending (the tiles and line are then left out)."""
    gran = an.granularity(start, end)
    pstart, pend = an.previous_range(start, end)
    sales = [s for s in _live(sales) if _division_ok(s, division)]
    # An architect who came in on their own is not a customer walk-in (docs/VISITOR_TO_LEAD.md).
    visitors = [v for v in visitors if _division_ok(v, division) and str(v.get("visit_kind") or "").lower() != "architect"]
    leads = [x for x in leads if _division_ok(x, division)]
    quotes = [q for q in quotes if _division_ok(q, division)]
    payments = [p for p in payments if not division or lc.norm_division(p.get("division")) == division]

    def count(docs, a, b):
        return len(within(docs, "date", a, b))

    def sold(a, b):
        rows = within(sales, "date", a, b)
        return round(sum(lc.money(s.get("value")) for _, s in rows)), len(rows)

    def received(a, b):
        return round(sum(receipt_amount(p) for _, p in within(payments, "date", a, b)))

    def spent(a, b):
        return round(sum(r["amount"] for r in _spend_in(spend, a, b, division)))

    value, orders = sold(start, end)
    pvalue, porders = sold(pstart, pend)
    got, pgot = received(start, end), received(pstart, pend)
    kpis = [kpi("walkins", "Walk-ins", count(visitors, start, end), count(visitors, pstart, pend)),
            kpi("leads", "New leads", count(leads, start, end), count(leads, pstart, pend)),
            kpi("quotes", "Quotations", count(quotes, start, end), count(quotes, pstart, pend)),
            kpi("orders", "Orders", orders, porders),
            kpi("revenue", "Sales value", value, pvalue, "money"),
            kpi("collected", "Collected", got, pgot, "money")]
    if spend is not None:
        out, pout = spent(start, end), spent(pstart, pend)
        kpis += [kpi("spent", "Spent", out, pout, "money"), kpi("net_cash", "Collected less spent", got - out, pgot - pout, "money")]

    cur_sales = within(sales, "date", start, end)
    paid_up = sum(1 for _, s in cur_sales if lc.money(s.get("value")) > 0 and lc.money(s.get("balance")) <= 0)
    funnel = [{"name": "Walk-ins", "value": count(visitors, start, end)}, {"name": "Leads", "value": count(leads, start, end)},
              {"name": "Quotations", "value": count(quotes, start, end)}, {"name": "Orders", "value": orders},
              {"name": "Fully paid", "value": paid_up}]
    rows = [(d, {"sales": lc.money(s.get("value"))}) for d, s in cur_sales]
    rows += [(d, {"collected": receipt_amount(p)}) for d, p in within(payments, "date", start, end)]
    fields = ["sales", "collected"]
    if spend is not None:
        rows += [(r["date"], {"spent": r["amount"]}) for r in _spend_in(spend, start, end, division)]
        fields.append("spent")
    trend = an._series(start, end, gran, rows, fields)
    for r in trend:
        for f in fields:
            r[f] = round(r[f])
    steps = [{"from": a["name"], "to": b["name"], "rate": pct(b["value"], a["value"])} for a, b in zip(funnel, funnel[1:])]
    return {"granularity": gran, "kpis": kpis, "series": {"trend": trend},
            "tables": {"funnel": funnel, "steps": steps}, "has_spend": spend is not None}


# ── Follow-ups ─────────────────────────────────────────────────────────────
def _is_followup(t: dict) -> bool:
    return str(t.get("category") or "").strip().lower() == "follow-up" or str(t.get("ref_type") or "").strip().lower() in FOLLOWUP_REFS


def followups_summary(tasks: list, leads: list, stages: list, start: date, end: date, *, today: date, division: str = "") -> dict:
    """Follow-up tasks (category Follow-up, or a task about a lead or quotation): were they done, and on time; what is
    overdue now and for how long; and the open leads with no follow-up planned."""
    tasks = [t for t in tasks if _is_followup(t) and (not division or not t.get("division") or lc.norm_division(t.get("division")) == division)]
    gran = an.granularity(start, end)
    pstart, pend = an.previous_range(start, end)

    def done_on(t):
        return lc.parse_date(t.get("completed_at")) if t.get("done") else None

    def state(t) -> str:
        due = lc.parse_date(t.get("due_date"))
        if t.get("done"):
            return "late" if due and (done_on(t) or due) > due else "on_time"
        return "overdue" if due and due < today else "open"

    def block(a, b):
        rows = within(tasks, "due_date", a, b)
        by = defaultdict(int)
        for _, t in rows:
            by[state(t)] += 1
        closed = by["on_time"] + by["late"]
        return len(rows), by, pct(by["on_time"], closed + by["overdue"])

    n, by, rate = block(start, end)
    pn, _pby, prate = block(pstart, pend)
    open_all = [t for t in tasks if not t.get("done")]
    overdue_now = [t for t in open_all if (lc.parse_date(t.get("due_date")) or date.max) < today]
    due_today = [t for t in open_all if lc.parse_date(t.get("due_date")) == today]
    week = [t for t in open_all if today < (lc.parse_date(t.get("due_date")) or date.min) <= today + timedelta(days=7)]
    kpis = [kpi("due", "Follow-ups due", n, pn), kpi("on_time_rate", "Done on time", rate, prate, "percent"),
            kpi("overdue", "Overdue now", len(overdue_now), None), kpi("due_today", "Due today", len(due_today), None),
            kpi("next_7", "Due in the next 7 days", len(week), None)]
    trend_rows = []
    for d, t in within(tasks, "due_date", start, end):
        s = state(t)
        trend_rows.append((d, {"on_time": s == "on_time", "late": s == "late", "missed": s in ("overdue", "open") and 1 or 0}))
    trend_rows = [(d, {k: int(v) for k, v in vals.items()}) for d, vals in trend_rows]
    trend = an._series(start, end, gran, trend_rows, ["on_time", "late", "missed"])

    owners = defaultdict(lambda: defaultdict(int))
    for _, t in within(tasks, "due_date", start, end):
        o = owners[_name(t.get("assigned_to"), "Unassigned")]
        o["due"] += 1
        o[state(t)] += 1
    by_owner = [{"name": k, "due": v["due"], "on_time": v["on_time"], "late": v["late"], "overdue": v["overdue"] + v["open"],
                 "rate": pct(v["on_time"], v["due"])} for k, v in sorted(owners.items(), key=lambda kv: -kv[1]["due"])]
    for o in by_owner:      # an owner with an open one that is not yet due has not missed it
        o["overdue"] = sum(1 for t in overdue_now if _name(t.get("assigned_to"), "Unassigned") == o["name"]
                           and start <= (lc.parse_date(t.get("due_date")) or date.min) <= end)
    aging = []
    for label, lo, hi in LATE_BUCKETS:
        aging.append({"name": label, "value": sum(1 for t in overdue_now if lo <= (today - lc.parse_date(t.get("due_date"))).days <= hi)})
    late_rows = sorted(({"title": t.get("title", ""), "owner": _name(t.get("assigned_to"), "Unassigned"), "due": t.get("due_date", ""),
                         "days_late": (today - lc.parse_date(t.get("due_date"))).days, "about": t.get("linked_entity_name", ""),
                         "priority": t.get("priority", "")} for t in overdue_now), key=lambda r: -r["days_late"])[:15]

    closed_keys = {s["key"] for s in stages if s.get("terminal")}
    open_leads = [x for x in leads if _division_ok(x, division)
                  and an._stage_index(stages, x.get("stage")) is not None and stages[an._stage_index(stages, x.get("stage"))]["key"] not in closed_keys]
    nothing = []
    for x in open_leads:
        nxt = lc.parse_date(x.get("follow_up_date"))
        if nxt is None or nxt < today:
            nothing.append({"name": _name(x.get("name"), "Unknown"), "owner": _name(x.get("assigned_to"), "Unassigned"),
                            "stage": x.get("stage", ""), "next": x.get("follow_up_date", ""),
                            "since": (today - (lc.parse_date(x.get("date")) or today)).days,
                            "state": "No follow-up planned" if nxt is None else "Follow-up date has passed"})
    nothing.sort(key=lambda r: -r["since"])
    return {"granularity": gran, "kpis": kpis, "series": {"trend": trend},
            "tables": {"by_owner": by_owner, "overdue_aging": aging, "overdue": late_rows, "leads_without_next": nothing[:15],
                       "leads_without_next_count": len(nothing), "open_leads": len(open_leads)}}


# ── Collections ────────────────────────────────────────────────────────────
def collections_summary(payments: list, sales: list, start: date, end: date, *, today: date, division: str = "") -> dict:
    gran = an.granularity(start, end)
    pstart, pend = an.previous_range(start, end)
    payments = [p for p in payments if not division or lc.norm_division(p.get("division")) == division]
    sales = [s for s in _live(sales) if _division_ok(s, division)]
    cur, prev = within(payments, "date", start, end), within(payments, "date", pstart, pend)

    def total(rows):
        return round(sum(receipt_amount(p) for _, p in rows))

    cur_in = [(d, p) for d, p in cur if receipt_amount(p) > 0]
    owing = [s for s in sales if lc.money(s.get("balance")) > 0]
    owed = round(sum(lc.money(s.get("balance")) for s in owing))
    period = [s for _, s in within(sales, "date", start, end)]
    value, paid = sum(lc.money(s.get("value")) for s in period), sum(lc.money(s.get("paid")) for s in period)
    kpis = [kpi("collected", "Collected", total(cur), total(prev), "money"),
            kpi("receipts", "Receipts", len(cur_in), len([1 for _, p in prev if receipt_amount(p) > 0])),
            kpi("avg_receipt", "Average receipt", round(total(cur_in) / len(cur_in)) if cur_in else 0, None, "money"),
            kpi("paid_share", "Paid on this period's orders", pct(paid, value), None, "percent"),
            kpi("outstanding", "Outstanding now", owed, None, "money"),
            kpi("customers_owing", "Customers owing", len({_name(s.get("customer_id") or s.get("customer"), "?") for s in owing}), None)]
    trend = an._series(start, end, gran, ((d, {"collected": receipt_amount(p)}) for d, p in cur), ["collected"])
    for r in trend:
        r["collected"] = round(r["collected"])

    def group(key, label):
        acc = defaultdict(lambda: [0.0, 0])
        for _, p in cur_in:
            g = acc[_name(key(p), label)]
            g[0] += receipt_amount(p)
            g[1] += 1
        return [{"name": k, "value": round(v[0]), "receipts": v[1], "share": pct(v[0], sum(x[0] for x in acc.values()))}
                for k, v in sorted(acc.items(), key=lambda kv: -kv[1][0])]

    aging = []
    for label, lo, hi in AGE_BUCKETS:
        rows = [s for s in owing if lo <= (today - (lc.parse_date(s.get("date")) or today)).days <= hi]
        aging.append({"name": label, "value": round(sum(lc.money(s.get("balance")) for s in rows)), "orders": len(rows)})
    cust = defaultdict(lambda: [0.0, 0, 0])
    for s in owing:
        c = cust[_name(s.get("customer"), "Unknown")]
        c[0] += lc.money(s.get("balance"))
        c[1] += 1
        c[2] = max(c[2], (today - (lc.parse_date(s.get("date")) or today)).days)
    top = [{"name": k, "value": round(v[0]), "orders": v[1], "oldest_days": v[2]}
           for k, v in sorted(cust.items(), key=lambda kv: -kv[1][0])[:10]]
    return {"granularity": gran, "kpis": kpis, "series": {"trend": trend},
            "tables": {"by_mode": group(lambda p: p.get("mode"), "Other"), "by_kind": group(lambda p: p.get("kind"), "Other"),
                       "by_division": group(lambda p: lc.norm_division(p.get("division")), "Other"),
                       "by_receiver": group(lambda p: p.get("received_by"), "Not recorded"),
                       "outstanding_aging": aging, "top_outstanding": top}}


# ── Expenses ───────────────────────────────────────────────────────────────
def expenses_summary(rows: list, start: date, end: date, *, division: str = "") -> dict:
    """Money spent, by category, project and wallet. `rows` come from spend_rows()."""
    gran = an.granularity(start, end)
    pstart, pend = an.previous_range(start, end)
    cur, prev = _spend_in(rows, start, end, division), _spend_in(rows, pstart, pend, division)
    total, ptotal = sum(r["amount"] for r in cur), sum(r["amount"] for r in prev)
    kinds = defaultdict(float)
    cats, pcats = defaultdict(float), defaultdict(float)
    for r in cur:
        kinds[r["kind"]] += r["amount"]
        cats[r["category"]] += r["amount"]
    for r in prev:
        pcats[r["category"]] += r["amount"]
    top_cat = max(cats.items(), key=lambda kv: kv[1]) if cats else ("—", 0)
    kpis = [kpi("spent", "Spent", round(total), round(ptotal), "money"), kpi("entries", "Entries", len(cur), len(prev)),
            kpi("project_spend", "On projects", round(kinds["project"]), None, "money"),
            kpi("overhead_spend", "Overheads", round(kinds["overhead"]), None, "money"),
            kpi("vendor_spend", "Vendor payments (no PO)", round(kinds["vendor"]), None, "money"),
            kpi("top_category_share", f"Largest category: {top_cat[0]}", pct(top_cat[1], total), None, "percent")]
    trend = an._series(start, end, gran, ((r["date"], {"project": r["amount"] if r["kind"] != "overhead" else 0,
                                                       "overhead": r["amount"] if r["kind"] == "overhead" else 0}) for r in cur),
                       ["project", "overhead"])
    for t in trend:
        t["project"], t["overhead"] = round(t["project"]), round(t["overhead"])
    by_cat = []
    for k, v in sorted(cats.items(), key=lambda kv: -kv[1]):
        before = pcats.get(k, 0.0)
        by_cat.append({"name": k, "value": round(v), "share": pct(v, total), "previous": round(before),
                       "change": pct(v - before, before) if before else None,
                       "entries": sum(1 for r in cur if r["category"] == k)})
    projects = defaultdict(float)
    wallets = defaultdict(float)
    for r in cur:
        if r["project_id"]:
            projects[r["project"] or r["project_id"]] += r["amount"]
        wallets[r["wallet"] or "Cashbook"] += r["amount"]
    by_kind = [{"name": {"project": "On projects", "overhead": "Overheads", "vendor": "Vendor payments"}[k], "value": round(v),
                "share": pct(v, total)} for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])]
    largest = sorted(cur, key=lambda r: -r["amount"])[:10]
    return {"granularity": gran, "kpis": kpis, "series": {"trend": trend},
            "tables": {"by_category": by_cat, "by_kind": by_kind,
                       "by_project": [{"name": k, "value": round(v)} for k, v in sorted(projects.items(), key=lambda kv: -kv[1])[:10]],
                       "by_wallet": [{"name": k, "value": round(v)} for k, v in sorted(wallets.items(), key=lambda kv: -kv[1])],
                       "largest": [{"date": r["date"].isoformat(), "category": r["category"], "amount": round(r["amount"]),
                                    "wallet": r["wallet"], "project": r["project"], "remark": r["remark"]} for r in largest]}}


# ── Projects ───────────────────────────────────────────────────────────────
def projects_summary(projects: list, sales: list, *, today: date, division: str = "") -> dict:
    """Where every project stands now (a snapshot, not a period), what each is worth and still owed."""
    projects = [p for p in projects if _division_ok(p, division)]
    sale_by = {s.get("id"): s for s in sales if s.get("id")}
    active = [p for p in projects if p.get("stage") not in an.PROJECT_DONE]

    def worth(p):
        s = sale_by.get(p.get("sale_id") or "") or {}
        return lc.money(s.get("value")), lc.money(s.get("balance"))

    def target(p):
        return lc.parse_date(p.get("target_date"))

    overdue = [p for p in active if (target(p) or date.max) < today]
    soon = [p for p in active if today <= (target(p) or date.max) <= today + timedelta(days=14)]
    kpis = [kpi("active", "Active projects", len(active), None), kpi("overdue", "Past target date", len(overdue), None),
            kpi("due_soon", "Due in 14 days", len(soon), None),
            kpi("value", "Value of active projects", round(sum(worth(p)[0] for p in active)), None, "money"),
            kpi("balance", "Still to collect on them", round(sum(worth(p)[1] for p in active)), None, "money")]
    stage_rows = []
    for st in an.PROJECT_STAGES:
        ps = [p for p in projects if p.get("stage") == st]
        stage_rows.append({"name": st, "value": len(ps), "worth": round(sum(worth(p)[0] for p in ps)),
                           "balance": round(sum(worth(p)[1] for p in ps))})
    by_div = defaultdict(lambda: [0, 0.0, 0.0])
    for p in active:
        d = by_div[lc.norm_division(p.get("division"))]
        d[0] += 1
        d[1] += worth(p)[0]
        d[2] += worth(p)[1]
    attention = []
    for p in active:
        t, (v, b) = target(p), worth(p)
        late = (today - t).days if t and t < today else 0
        if late or (t and t <= today + timedelta(days=14)) or b > 0 and p.get("stage") in ("Review", "Closure"):
            attention.append({"name": _name(p.get("customer"), "Unknown"), "project_no": p.get("project_no", ""), "stage": p.get("stage", ""),
                              "target_date": p.get("target_date", ""), "days_late": late, "value": round(v), "balance": round(b)})
    attention.sort(key=lambda r: (-r["days_late"], -r["balance"]))
    return {"granularity": "snapshot", "kpis": kpis, "series": {},
            "tables": {"by_stage": stage_rows,
                       "by_division": [{"name": k, "projects": v[0], "value": round(v[1]), "balance": round(v[2])}
                                       for k, v in sorted(by_div.items(), key=lambda kv: -kv[1][1])],
                       "attention": attention[:20]}}
