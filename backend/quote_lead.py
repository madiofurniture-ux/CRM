"""Every quotation belongs to a lead (docs/QUOTE_LEADS.md).

Salesforce: a Quote always sits on an Opportunity. Here the lead is the enquiry (the opportunity) and the chain below
it (quotation → order → project → payments → P&L) is keyed by `lead_id`. A quotation started straight from New
Quotation, Store Walk, Quote Builder, Architect Studio or a survey used to have no lead, so it was missing from the
lead pipeline, the lead's related lists and the walk-in → lead → sale funnel.

Now a quotation saved without a lead joins the customer's open lead in its division, else a lead is made for it from
the quotation's own details (server.py `_quote_parent_lead`). Quotations already saved without one are tied up by an
admin run, preview first and undoable (`plan` here, routes `/admin/quote-leads` in server.py).

Pure helpers only: no database, so the matching rules are tested on their own.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

ORIGIN = "quotation"            # leads.origin for a lead made from a quotation


def _s(v) -> str:
    return str(v or "").strip()


def _digits(phone) -> str:
    d = re.sub(r"\D", "", _s(phone))
    return d[-10:] if len(d) >= 10 else d


def lead_divisions(lead: dict) -> list:
    return [d for d in (lead.get("divisions") or ([lead["division"]] if lead.get("division") else [])) if d]


def shares_division(lead: dict, division: str) -> bool:
    """A lead with no division, or a quotation with none, goes with every division."""
    divs = lead_divisions(lead)
    return not division or not divs or division in divs


def source_for(quote: dict, sources: list) -> str:
    """The lead's Source, in the company's own list (Master Data → Lists): who brought the quotation, else Other.
    Blank when the company's list has none of these (a blank source is never re-checked on an unchanged edit)."""
    kind = _s(quote.get("reference_type"))
    want = {"architect": ["Architect"], "customer": ["Referral", "Existing Customer"],
            "contact": ["Referral"], "staff": ["Referral"], "partner": ["Referral"]}.get(kind, [])
    if quote.get("architect_id") and "Architect" not in want:
        want = ["Architect", *want]
    have = {s.lower(): s for s in (sources or []) if _s(s)}
    for name in [*want, "Other"]:
        if name.lower() in have:
            return have[name.lower()]
    return ""


def lead_from_quote(quote: dict, *, stage: str, source: str, note: str = "") -> dict:
    """The fields of a lead made for a quotation that has none: the quotation's customer, number, division, owner and
    referral. `origin` / `origin_quote_id` say where it came from (shown on the lead, used by undo)."""
    division = _s(quote.get("division"))
    ref = {k: _s(quote.get(k)) for k in ("reference", "reference_type", "reference_id", "architect_id", "architect_name")}
    no = _s(quote.get("quote_no"))
    return {
        "date": _s(quote.get("date"))[:10],
        "name": _s(quote.get("customer")) or (f"Quotation {no}" if no else "Quotation"),
        "phone": _s(quote.get("phone")),
        "phone_country_code": _s(quote.get("phone_country_code")) or "+91",
        "email": _s(quote.get("email")),
        "customer_id": _s(quote.get("customer_id")),
        "project_id": _s(quote.get("project_id")),
        "division": division,
        "divisions": [division] if division else [],
        "assigned_to": _s(quote.get("by_user")),
        "source": source,
        **{k: v for k, v in ref.items() if v},
        "reference": ref["reference"] or (f"Quotation {no}" if no else "Quotation"),
        "stage": stage,
        "remarks": note or (f"Made from quotation {no}, which was started without a lead." if no
                            else "Made from a quotation started without a lead."),
        "origin": ORIGIN,
        "origin_quote_id": _s(quote.get("id")),
    }


def stage_labels(stages: list) -> dict:
    """The lead workflow's Quoted (else first open), won and lost stage labels."""
    def find(pred):
        return next((s["label"] for s in stages if pred(s)), "")
    quoted = find(lambda s: s.get("label", "").lower() == "quoted" and not s.get("terminal")) \
        or find(lambda s: not s.get("terminal")) or "Quoted"
    return {"quoted": quoted, "won": find(lambda s: s.get("terminal") and s.get("won")),
            "lost": find(lambda s: s.get("terminal") and not s.get("won"))}


def pick_lead(quote: dict, leads: list, is_open: Callable[[dict], bool], *, open_only: bool) -> Optional[dict]:
    """The lead this quotation belongs to among the customer's leads: same customer card (else the same number),
    sharing the quotation's division; an open one first, newest first. `open_only` for a new quotation (it never
    joins a closed deal); the admin run also takes the newest closed one for an old quotation."""
    cid, phone, div = _s(quote.get("customer_id")), _digits(quote.get("phone")), _s(quote.get("division"))
    if not cid and len(phone) < 10:
        return None                              # a name-only quotation never matches by name

    def same(l):
        if cid and _s(l.get("customer_id")) == cid:
            return True
        return len(phone) == 10 and _digits(l.get("phone")) == phone and not (cid and _s(l.get("customer_id")))
    rows = [l for l in leads if same(l) and shares_division(l, div)]
    rows.sort(key=lambda l: (_s(l.get("created_at")) or _s(l.get("date"))), reverse=True)
    opened = [l for l in rows if is_open(l)]
    if opened:
        return opened[0]
    return None if open_only else (rows[0] if rows else None)


def _group_key(q: dict) -> tuple:
    cid, phone, div = _s(q.get("customer_id")), _digits(q.get("phone")), _s(q.get("division"))
    if cid:
        return ("customer", cid, div)
    if len(phone) == 10:
        return ("phone", phone, div)
    return ("quote", _s(q.get("id")), div)       # name only: one lead each (names alone never join)


def plan(quotes: list, leads: list, projects: list, sales: list, *, is_open: Callable[[dict], bool],
         quote_won: Callable[[dict], bool], quote_lost: Callable[[dict], bool]) -> dict:
    """The admin run (nothing written): each quotation with no lead joins its project's lead, its order's lead, or the
    customer's lead in that division; the rest are grouped one new lead per customer (or number) and division, a
    name-only quotation one each. A new lead's stage follows its quotations: Won when one became an order or was won,
    Lost when every one was lost, else Quoted."""
    leads_by_id = {l["id"]: l for l in leads if l.get("id")}
    proj_lead = {p["id"]: p.get("lead_id") for p in projects if p.get("id") and p.get("lead_id") in leads_by_id}
    sold = {}
    for s in sales:
        if s.get("quote_id"):
            sold.setdefault(s["quote_id"], []).append(s)
    links, groups = [], {}
    for q in sorted((q for q in quotes if not _s(q.get("lead_id"))),
                    key=lambda q: (_s(q.get("date")), _s(q.get("created_at")))):
        lid, why = "", ""
        if q.get("project_id") and proj_lead.get(q["project_id"]):
            lid, why = proj_lead[q["project_id"]], "its project's lead"
        if not lid:
            lid = next((s.get("lead_id") for s in sold.get(q.get("id"), []) if s.get("lead_id") in leads_by_id), "")
            why = "its order's lead" if lid else ""
        if not lid:
            hit = pick_lead(q, leads, is_open, open_only=False)
            if hit:
                lid, why = hit["id"], "the customer's lead"
        if lid:
            links.append({"quote_id": q["id"], "lead_id": lid, "why": why})
        else:
            groups.setdefault(_group_key(q), []).append(q)
    new = []
    for key, qs in groups.items():
        latest = qs[-1]
        won = any(quote_won(q) or sold.get(q.get("id")) for q in qs)
        lost = not won and all(quote_lost(q) for q in qs)
        lost_q = next((q for q in reversed(qs) if q.get("lost_reason")), {}) if lost else {}
        new.append({"key": "|".join(key), "quote_ids": [q["id"] for q in qs], "from_quote": latest,
                    "date": min((_s(q.get("date")) for q in qs if _s(q.get("date"))), default=""),
                    "outcome": "won" if won else "lost" if lost else "open",
                    "lost_reason": _s(lost_q.get("lost_reason")), "lost_note": _s(lost_q.get("lost_note"))})
    return {"links": links, "new": new,
            "quotes": len(links) + sum(len(n["quote_ids"]) for n in new)}
