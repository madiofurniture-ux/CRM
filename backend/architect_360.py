"""Architect 360: everything an architect (or designer / builder) has brought in, for the architect record page.

Pure functions; `server.architect_context` (GET /architects/{id}/context) fetches what the person may see and passes
it here. See docs/ARCHITECT_360.md.

How a record belongs to an architect:
- a walk-in: `reference_id` is the architect. `visit_kind` "architect" = the architect came in on their own;
  `architect_came` = a customer's walk-in the architect came with; otherwise the architect referred the customer.
- a lead: `architect_id`, or a Reference linked to the architect (`reference_type` "architect" + `reference_id`).
- a quotation: the same two links, or made from one of those leads (`lead_id`).
- an order / project / invoice: made from one of those leads or quotations (`lead_id`, `quote_id`, `sale_id`), or a
  project whose own `architect_id` is the architect.
- OC payments (architect commission): `commission_payouts` with `payee_type` "architect" for this architect (by id
  when the row carries one, else by name) or for one of their projects.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

import lifecycle as lc

# Walk-in kinds, worded as the footfall report words them.
WALKIN_OWN = "Architect themselves"
WALKIN_WITH = "Visitor with Architect"
WALKIN_REFERRED = "Referred by Architect"
WALKIN_TYPES = (WALKIN_REFERRED, WALKIN_WITH, WALKIN_OWN)
_VISIT_TYPES = {"architect": WALKIN_OWN, "with_architect": WALKIN_WITH, "architect_referral": WALKIN_REFERRED}

PAID = "Paid"


def _m(v: Any) -> float:
    return lc.money(v)


def _low(v: Any) -> str:
    return str(v or "").strip().lower()


def lead_match(architect_id: str) -> dict:
    return {"$or": [{"architect_id": architect_id},
                    {"reference_type": "architect", "reference_id": architect_id}]}


def quote_match(architect_id: str, lead_ids: Iterable[str]) -> dict:
    clauses = lead_match(architect_id)["$or"][:]
    ids = [i for i in lead_ids if i]
    if ids:
        clauses.append({"lead_id": {"$in": ids}})
    return {"$or": clauses}


def sale_match(lead_ids: Iterable[str], quote_ids: Iterable[str]) -> Optional[dict]:
    clauses = []
    if ids := [i for i in quote_ids if i]:
        clauses.append({"quote_id": {"$in": ids}})
    if ids := [i for i in lead_ids if i]:
        clauses.append({"lead_id": {"$in": ids}})
    return {"$or": clauses} if clauses else None


def project_match(architect_id: str, lead_ids, quote_ids, sale_ids) -> dict:
    clauses: list = [{"architect_id": architect_id}]
    for field, ids in (("lead_id", lead_ids), ("quote_id", quote_ids), ("sale_id", sale_ids)):
        ids = [i for i in ids if i]
        if ids:
            clauses.append({field: {"$in": ids}})
    return {"$or": clauses}


def payout_match(architect: dict, project_ids: Iterable[str]) -> dict:
    """Commission rows for this architect: carrying their id, filed against one of their projects (how deal-won rows
    are made), or, naming no project, carrying their exact name."""
    clauses: list = [{"payee_id": architect["id"]}]
    name = str(architect.get("name") or "").strip()
    if name:
        # by name only when the row names no project: a project's row belongs to that project's architect
        # (two architects may share a name)
        clauses.append({"payee": {"$regex": "^" + re.escape(name) + "$", "$options": "i"},
                        "project_id": {"$in": [None, ""]}})
    ids = [i for i in project_ids if i]
    if ids:
        clauses.append({"project_id": {"$in": ids}})
    return {"$and": [{"payee_type": "architect"}, {"$or": clauses}]}


def walkin_type(visitor: dict) -> str:
    """Which kind of footfall this walk-in was, for this architect."""
    # The walk-in's own type when it has one (`visit_type`, backend/visit_types.py), else worked out the same way.
    explicit = _VISIT_TYPES.get(_low(visitor.get("visit_type")))
    if explicit:
        return explicit
    if _low(visitor.get("visit_kind")) == "architect":
        return WALKIN_OWN
    if visitor.get("architect_came"):
        return WALKIN_WITH
    return WALKIN_REFERRED


def _cancelled(doc: dict) -> bool:
    return _low(doc.get("stage")) == "cancelled" or _low(doc.get("status")) == "cancelled"


def lead_outcome(lead: dict, stages: list) -> str:
    """"won" / "lost" / "open", by the company's lead workflow."""
    return {"Won": "won", "Lost": "lost"}.get(lc._stage_outcome(lead.get("stage"), stages), "open")


def quote_value(q: dict) -> float:
    return _m(q.get("grand_total") or q.get("value"))


def _pct(a: float, b: float) -> Optional[float]:
    return round(100.0 * a / b, 1) if b else None


def _first_last(dates: Iterable[Any]) -> tuple[str, str]:
    ds = sorted(str(d)[:10] for d in dates if d)
    return (ds[0], ds[-1]) if ds else ("", "")


def referred_customers(records: dict, customers: dict[str, dict]) -> list[dict]:
    """One row per customer this architect brought (their walk-ins — not the architect's own visits — leads,
    quotations and orders), newest first, with what each has come to. `customers` is {id: customer record} for the
    ones the person may open; others still show by the name on the records."""
    rows: dict[str, dict] = {}

    def add(doc: dict, kind: str, date_f: str = "date") -> None:
        if kind == "visitors" and walkin_type(doc) == WALKIN_OWN:
            return
        cid = str(doc.get("customer_id") or "").strip()
        key = cid or ("phone:" + re.sub(r"\D", "", str(doc.get("phone") or ""))[-10:]
                      if re.sub(r"\D", "", str(doc.get("phone") or "")) else "name:" + _low(doc.get("name") or doc.get("customer")))
        if key in ("name:", "phone:"):
            return
        r = rows.setdefault(key, {"id": cid, "name": "", "phone": "", "code": "", "first_date": "", "last_date": "",
                                  "walkins": 0, "leads": 0, "quotes": 0, "quoted_value": 0.0, "orders": 0,
                                  "sales_value": 0.0, "received": 0.0})
        r["name"] = r["name"] or str(doc.get("name") or doc.get("customer") or "").strip()
        r["phone"] = r["phone"] or str(doc.get("phone") or "").strip()
        d = str(doc.get(date_f) or doc.get("created_at") or "")[:10]
        if d:
            r["first_date"] = min(filter(None, [r["first_date"], d]))
            r["last_date"] = max(r["last_date"], d)
        if kind == "visitors":
            r["walkins"] += 1
        elif kind == "leads":
            r["leads"] += 1
        elif kind == "quotes":
            r["quotes"] += 1
            r["quoted_value"] += quote_value(doc)
        elif kind == "sales" and not _cancelled(doc):
            r["orders"] += 1
            r["sales_value"] += _m(doc.get("value"))
            r["received"] += _m(doc.get("paid"))

    for kind in ("visitors", "leads", "quotes", "sales"):
        for doc in records.get(kind) or []:
            add(doc, kind)
    out = []
    for r in rows.values():
        c = customers.get(r["id"]) if r["id"] else None
        if c:
            r.update({"name": c.get("name") or r["name"], "phone": c.get("phone") or r["phone"],
                      "code": c.get("code") or "", "public_id": c.get("public_id") or "", "stage": c.get("stage") or ""})
        else:
            r["id"] = ""                 # not a customer the person may open: shown, never linked
        for k in ("quoted_value", "sales_value", "received"):
            r[k] = round(r[k], 2)
        out.append(r)
    return sorted(out, key=lambda r: (r["last_date"], r["name"]), reverse=True)


def summarize(records: dict, *, lead_stages: list, quote_stages: list, payouts: Optional[list],
              customers: list[dict]) -> dict:
    """The numbers on the architect page. `records` are the lists the person may see (so every count matches the
    related list beside it). `payouts` is None when the person can't see OC payments."""
    visitors = records.get("visitors") or []
    leads = records.get("leads") or []
    quotes = records.get("quotes") or []
    sales = [s for s in records.get("sales") or [] if not _cancelled(s)]
    invoices = [i for i in records.get("invoices") or [] if not _cancelled(i)]

    by_type = {t: 0 for t in WALKIN_TYPES}
    for v in visitors:
        by_type[walkin_type(v)] += 1
    customer_walkins = by_type[WALKIN_REFERRED] + by_type[WALKIN_WITH]
    walkins_to_lead = sum(1 for v in visitors if walkin_type(v) != WALKIN_OWN and v.get("converted_lead_id"))

    outcomes = [lead_outcome(l, lead_stages) for l in leads]
    q_status = [lc.quote_status(q, quote_stages) for q in quotes]
    sales_value = round(sum(_m(s.get("value")) for s in sales), 2)
    received = round(sum(_m(s.get("paid")) for s in sales), 2)
    quote_lead = {q.get("id"): q.get("lead_id") for q in quotes if q.get("lead_id")}
    leads_with_order = {s.get("lead_id") or quote_lead.get(s.get("quote_id")) for s in sales} - {None, ""}
    won_leads = sum(1 for l, o in zip(leads, outcomes) if o == "won" or l.get("id") in leads_with_order)

    totals = {
        "walkins": len(visitors),
        "walkins_by_type": [{"type": t, "count": by_type[t]} for t in WALKIN_TYPES],
        "customer_walkins": customer_walkins,
        "own_visits": by_type[WALKIN_OWN],
        "walkins_to_lead": walkins_to_lead,
        "referred_customers": len(customers),
        "leads": len(leads),
        "leads_open": outcomes.count("open"),
        "leads_won": won_leads,
        "leads_lost": outcomes.count("lost"),
        "lead_value": round(sum(_m(l.get("value")) for l in leads), 2),
        "quotes": len(quotes),
        "quoted_value": round(sum(quote_value(q) for q in quotes), 2),
        "quotes_open": sum(1 for s in q_status if s in ("Draft", "Sent", "Negotiation")),
        "quotes_won": q_status.count("Won"),
        "quotes_open_value": round(sum(quote_value(q) for q, s in zip(quotes, q_status)
                                       if s in ("Draft", "Sent", "Negotiation")), 2),
        "orders": len(sales),
        "sales_value": sales_value,
        "received": received,
        "balance": round(max(sales_value - received, 0), 2),
        "invoiced": round(sum(_m(i.get("grand_total") or i.get("total")) for i in invoices), 2),
        "projects": len(records.get("projects") or []),
        "lead_to_order_pct": _pct(won_leads, len(leads)),
        "walkin_to_lead_pct": _pct(walkins_to_lead, customer_walkins),
        "quote_win_pct": _pct(q_status.count("Won"), q_status.count("Won") + q_status.count("Lost")),
        "avg_order_value": round(sales_value / len(sales), 2) if sales else 0,
    }
    first, last = _first_last([*(v.get("date") for v in visitors), *(l.get("date") for l in leads),
                               *(q.get("date") for q in quotes), *(s.get("date") for s in sales)])
    totals["first_business"], totals["last_business"] = first, last

    if payouts is not None:
        earned = round(sum(_m(p.get("commission_amount")) for p in payouts), 2)
        paid = round(sum(_m(p.get("commission_amount")) for p in payouts if p.get("status") == PAID), 2)
        totals.update({"oc_earned": earned, "oc_paid": paid, "oc_pending": round(earned - paid, 2),
                       "oc_count": len(payouts)})

    # By division: what this architect brings to each part of the business.
    div: dict[str, dict] = {}

    def row(d: Any) -> dict:
        k = str(d or "").strip() or "Other"
        return div.setdefault(k, {"division": k, "walkins": 0, "leads": 0, "quotes": 0, "quoted_value": 0.0,
                                  "orders": 0, "sales_value": 0.0})
    for v in visitors:
        if walkin_type(v) != WALKIN_OWN:
            row(v.get("division"))["walkins"] += 1
    for l in leads:
        row(l.get("division"))["leads"] += 1
    for q in quotes:
        r = row(q.get("division"))
        r["quotes"] += 1
        r["quoted_value"] += quote_value(q)
    for s in sales:
        r = row(s.get("division"))
        r["orders"] += 1
        r["sales_value"] += _m(s.get("value"))
    by_division = sorted(({**r, "quoted_value": round(r["quoted_value"], 2), "sales_value": round(r["sales_value"], 2)}
                          for r in div.values()), key=lambda r: (-r["sales_value"], -r["quoted_value"], r["division"]))
    return {"totals": totals, "by_division": by_division}


def shape_walkins(visitors: list[dict]) -> list[dict]:
    """Walk-in rows for the page, each with its kind."""
    keep = ("id", "date", "name", "phone", "division", "divisions", "requirement", "attend_person", "status",
            "stage", "customer_id", "converted_lead_id", "visit_kind", "visit_type", "architect_came", "location")
    return [{**{k: v.get(k) for k in keep if k in v}, "walkin_type": walkin_type(v)} for v in visitors]
