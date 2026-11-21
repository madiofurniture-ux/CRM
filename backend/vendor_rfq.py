"""Vendor quotation requests (RFQ): ask one or more vendors to quote, record what each sends back, compare them, and
turn only the chosen quote into a vendor order (docs/VENDOR_RFQ.md).

Pure helpers: numbering, the request's lines, each vendor's response and its money, the derived statuses, the
comparison and the vendor order an award makes. The routes are the "Vendor quotation requests" block of server.py.

One request (`vendor_rfqs`) holds the vendors asked as `responses`, one per vendor, like Salesforce's quote lines on
an opportunity: the request is the deal, each response a quote, and only one can be accepted.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any, Iterable, Optional

import lifecycle as lc

# The request's own status. Draft / Sent / Quotes in follow its responses; Awarded and Closed are set by the award and
# close actions and never by a save.
DRAFT, SENT, QUOTES_IN, AWARDED, CLOSED = "Draft", "Sent", "Quotes in", "Awarded", "Closed"
STATUSES = [DRAFT, SENT, QUOTES_IN, AWARDED, CLOSED]
FINAL = {AWARDED, CLOSED}

# Each vendor's response. "Not sent" until the request goes to them; "Requested" while their quote is awaited.
NOT_SENT, REQUESTED, RECEIVED = "Not sent", "Requested", "Received"
ACCEPTED, DECLINED, LOST, EXPIRED, NO_RESPONSE = "Accepted", "Declined", "Lost", "Expired", "No response"
RESPONSE_STATUSES = [NOT_SENT, REQUESTED, RECEIVED, ACCEPTED, DECLINED, LOST, EXPIRED, NO_RESPONSE]
OPEN_RESPONSES = {NOT_SENT, REQUESTED, RECEIVED}

MAX_LINES = 200
MAX_VENDORS = 20
DEFAULT_TAX = 18.0


def next_rfq_no(rfqs: Iterable[dict]) -> str:
    """RFQ-YYMM-NNN, like every other dated series."""
    return lc._next_dated_id(rfqs, "rfq_no", "RFQ")


def _text(value: Any, limit: int = 500) -> str:
    return str(value or "").strip()[:limit]


def _num(value: Any) -> float:
    return round(max(0.0, lc.money(value)), 3)


def specs_text(specs: Any) -> str:
    """A quotation line's specification (a dict on Doors & Windows lines) as one line of text."""
    if isinstance(specs, dict):
        return "; ".join(f"{k}: {v}" for k, v in specs.items() if str(v or "").strip())[:500]
    return _text(specs)


def clean_lines(lines: Any) -> list:
    """What is being asked for: description, qty, unit, size and specification. Never a price: the request goes to
    vendors, and a customer rate or a landing price on it would tell them what to quote."""
    out = []
    for raw in (lines or [])[:MAX_LINES]:
        if not isinstance(raw, dict):
            continue
        desc = _text(raw.get("description"), 1000)
        if not desc:
            continue
        qty = lc.money(raw.get("qty"))
        out.append({
            "id": _text(raw.get("id"), 64) or uuid.uuid4().hex[:12],
            "description": desc,
            "qty": round(qty, 3) if qty > 0 else 1.0,
            "unit": _text(raw.get("unit"), 20),
            "w": _num(raw.get("w")), "h": _num(raw.get("h")),
            "dim_unit": _text(raw.get("dim_unit"), 8),
            "specs": specs_text(raw.get("specs")),
            "quote_line_id": _text(raw.get("quote_line_id"), 64),
        })
    return out


def lines_from_quote(quote_lines: Iterable[dict]) -> list:
    """The customer quotation's lines as the request's, without their rates (see clean_lines)."""
    rows = []
    for ql in quote_lines:
        desc = ql.get("description") or ql.get("name") or ""
        typ = ql.get("typology")
        if typ and typ not in desc:
            desc = f"{typ} {desc}".strip()
        if ql.get("model_no") and ql["model_no"] not in desc:
            desc = f"{desc} ({ql['model_no']})"
        rows.append({"description": desc or "Item", "qty": ql.get("qty") or 1, "unit": ql.get("unit"),
                     "w": ql.get("w"), "h": ql.get("h"), "dim_unit": ql.get("dim_unit"), "specs": ql.get("specs"),
                     "quote_line_id": ql.get("id")})
    return clean_lines(rows)


def new_response(vendor: dict) -> dict:
    return {"id": uuid.uuid4().hex[:12], "vendor_id": vendor["id"], "vendor_code": vendor.get("code", ""),
            "vendor_name": vendor.get("name", ""), "status": NOT_SENT, "rates": {}, "actual_amount": 0.0,
            "tax_rate": DEFAULT_TAX, "billing_pct": None, "tax_amount": 0.0, "final_total": 0.0}


def response_money(lines: list, body: dict) -> dict:
    """A vendor's quote in figures: a rate per line (× its qty) adds up to the amount before GST; with no line rates
    the typed amount stands. GST on the billed share only when the vendor half-bills, as on a vendor order."""
    line_ids = {ln["id"]: ln for ln in lines}
    rates = {}
    for lid, rate in (body.get("rates") or {}).items():
        if lid in line_ids and lc.money(rate) > 0:
            rates[lid] = round(lc.money(rate), 2)
    if rates:
        actual = round(sum(rates[lid] * line_ids[lid]["qty"] for lid in rates), 2)
    else:
        actual = round(max(0.0, lc.money(body.get("actual_amount"))), 2)
    tax_rate = lc.money(body.get("tax_rate")) if body.get("tax_rate") not in (None, "") else DEFAULT_TAX
    tax_rate = max(0.0, min(28.0, tax_rate))
    pct = body.get("billing_pct")
    pct = None if pct in (None, "") else max(0.0, min(100.0, round(lc.money(pct), 2)))
    billed = actual * (pct if pct is not None else 100) / 100
    tax = round(billed * tax_rate / 100, 2)
    return {"rates": rates, "actual_amount": actual, "tax_rate": tax_rate, "billing_pct": pct, "tax_amount": tax,
            "final_total": round(actual + tax, 2)}


def is_expired(response: dict, today: Optional[str] = None) -> bool:
    """A received quote whose validity has run out."""
    until = str(response.get("valid_until") or "")
    return response.get("status") == RECEIVED and bool(until) and until < (today or lc.today_iso())


def request_status(rfq: dict) -> str:
    """Draft until it goes to a vendor, Sent while quotes are awaited, Quotes in once one is back; Awarded / Closed
    stay as the action set them."""
    if rfq.get("status") in FINAL:
        return rfq["status"]
    statuses = [r.get("status") for r in rfq.get("responses") or []]
    if RECEIVED in statuses:
        return QUOTES_IN
    if any(s != NOT_SENT for s in statuses):
        return SENT
    return DRAFT


def shape(rfq: dict, today: Optional[str] = None) -> dict:
    """The request as it is read: a received quote past its validity reads Expired while the request is open, and
    the summary figures a list shows."""
    out = dict(rfq)
    today = today or lc.today_iso()
    rows = []
    for r in rfq.get("responses") or []:
        r = dict(r)
        if out.get("status") not in FINAL and is_expired(r, today):
            r["status"] = EXPIRED
            r["expired"] = True
        rows.append(r)
    out["responses"] = rows
    quoted = [r for r in rows if r.get("status") in (RECEIVED, ACCEPTED, LOST, EXPIRED) and r.get("final_total")]
    out["vendors_asked"] = len(rows)
    out["quotes_in"] = len(quoted)
    live = [r for r in quoted if r.get("status") in (RECEIVED, ACCEPTED)]
    out["lowest_total"] = min((r["final_total"] for r in live), default=None)
    won = next((r for r in rows if r.get("status") == ACCEPTED), None)
    out["awarded_total"] = won.get("final_total") if won else None
    out["awarded_vendor_code"] = won.get("vendor_code") if won else ""
    return out


def compare(rfq: dict, today: Optional[str] = None) -> dict:
    """Side by side: each line's rate from every vendor that quoted (the lowest marked), and each vendor's totals,
    lead time and validity, cheapest first."""
    shaped = shape(rfq, today)
    quoted = [r for r in shaped["responses"] if r.get("status") in (RECEIVED, ACCEPTED, LOST, EXPIRED)]
    vendors = sorted(quoted, key=lambda r: (r.get("status") != ACCEPTED, r.get("status") in (EXPIRED, LOST),
                                            lc.money(r.get("final_total")) or float("inf")))
    lines = []
    for ln in shaped.get("lines") or []:
        rates = {r["id"]: (r.get("rates") or {}).get(ln["id"]) for r in vendors}
        priced = [v for v in rates.values() if v]
        lines.append({**ln, "rates": rates, "lowest": min(priced) if priced else None})
    live = sorted((r for r in vendors if r.get("status") in (RECEIVED, ACCEPTED) and r.get("final_total")),
                  key=lambda r: lc.money(r.get("final_total")))
    best = live[0]["id"] if live else None
    fastest = min((r for r in live if r.get("lead_time_days")), key=lambda r: r["lead_time_days"], default=None)
    return {
        "vendors": [{k: r.get(k) for k in ("id", "vendor_id", "vendor_code", "vendor_name", "status", "vendor_ref",
                                             "quote_date", "valid_until", "lead_time_days", "actual_amount",
                                             "tax_rate", "billing_pct", "tax_amount", "final_total", "terms", "notes")}
                    for r in vendors],
        "lines": lines, "lowest_id": best, "fastest_id": fastest["id"] if fastest else None,
    }


def close_responses(responses: list, winner_id: Optional[str], today: Optional[str] = None) -> list:
    """Every response once the request is decided: the winner Accepted; other quotes Lost, or Expired when their
    validity had run out; vendors who never quoted No response; a vendor who declined stays Declined."""
    today = today or lc.today_iso()
    out = []
    for r in responses:
        before = r.get("status")
        r = dict(r)
        if r["id"] == winner_id:
            r["status"] = ACCEPTED
        elif r.get("status") == RECEIVED:
            r["status"] = EXPIRED if is_expired(r, today) else LOST
        elif r.get("status") in (NOT_SENT, REQUESTED):
            r["status"] = NO_RESPONSE
        if r.get("status") != before:
            r["decided_at"] = today
        out.append(r)
    return out


def order_payload(rfq: dict, response: dict, today: Optional[str] = None, extra: Optional[dict] = None) -> dict:
    """The vendor order the chosen quote becomes: the vendor, the agreed amount and billing, the vendor's own quote
    number, the links the request carries, and a promised date from the vendor's lead time (else the date the
    request needed it by)."""
    today_d = date.fromisoformat(today or lc.today_iso())
    promised = rfq.get("required_by") or ""
    if response.get("lead_time_days"):
        promised = (today_d + timedelta(days=int(response["lead_time_days"]))).isoformat()
    items = "; ".join(f"{_fmt_qty(ln['qty'])} × {ln['description']}" for ln in (rfq.get("lines") or [])[:12])
    desc = " — ".join(x for x in (rfq.get("title"), items) if x)[:1000]
    out = {
        "vendor_id": response["vendor_id"], "division": rfq.get("division") or "", "date": today_d.isoformat(),
        "project_id": rfq.get("project_id") or "", "quote_id": rfq.get("quote_id") or "",
        "sale_id": rfq.get("sale_id") or "", "customer_id": rfq.get("customer_id") or "",
        "site_location": rfq.get("site_location") or "", "client_name": rfq.get("client_name") or "",
        "description": desc, "quote_no": response.get("vendor_ref") or "",
        "actual_amount": response.get("actual_amount") or 0, "tax_rate": response.get("tax_rate", DEFAULT_TAX),
        "billing_pct": response.get("billing_pct"), "promised_date": promised, "status": "Confirmed",
        "notes": f"From vendor quotation request {rfq.get('rfq_no', '')}".strip(), "rfq_id": rfq["id"],
    }
    for k, v in (extra or {}).items():
        if k in ("status", "promised_date", "notes") and v not in (None, ""):
            out[k] = v
    return out


def _fmt_qty(q: Any) -> str:
    q = lc.money(q)
    return str(int(q)) if q == int(q) else f"{q:g}"


def message_text(rfq: dict, company: str = "") -> str:
    """The request as a WhatsApp message to a vendor: what is wanted, the sizes and specification, when the quote
    is needed. Never the customer's name or phone, and no price."""
    head = f"Request for quotation {rfq.get('rfq_no', '')}" + (f" from {company}" if company else "")
    parts = [head.strip()]
    if rfq.get("title"):
        parts.append(rfq["title"])
    if rfq.get("site_location"):
        parts.append(f"Site: {rfq['site_location']}")
    for i, ln in enumerate(rfq.get("lines") or [], 1):
        size = ""
        if ln.get("w") or ln.get("h"):
            size = f" — {_fmt_qty(ln.get('w'))} × {_fmt_qty(ln.get('h'))} {ln.get('dim_unit') or ''}".rstrip()
        unit = f" {ln['unit']}" if ln.get("unit") else ""
        row = f"{i}. {ln['description']}{size}, qty {_fmt_qty(ln['qty'])}{unit}"
        if ln.get("specs"):
            row += f" ({ln['specs']})"
        parts.append(row)
    if rfq.get("description"):
        parts.append(rfq["description"])
    if rfq.get("required_by"):
        parts.append(f"Needed by: {rfq['required_by']}")
    if rfq.get("respond_by"):
        parts.append(f"Please send your quotation by {rfq['respond_by']}, with rates, GST, lead time and validity.")
    else:
        parts.append("Please send your quotation with rates, GST, lead time and validity.")
    return "\n".join(parts)
