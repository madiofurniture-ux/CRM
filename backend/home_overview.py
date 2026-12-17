"""Home overview (docs/HOME_OVERVIEW.md): the top of Home in one read, from MADIO's own records. Pure functions, no DB;
the route is GET /home/overview in server.py.

What it holds, and where each idea comes from (owner's ask Dec 17 2026: "Leverage this and enhance UI", the MADIO CRM
redesign page):
- This month, visitor to payment: walk-ins, leads, quotations, sales orders, delivered and fully paid, dated this
  month, and the biggest drop between two steps. Dynamics 365 Sales shows a sales funnel chart on its Sales Hub home;
  Salesforce shows a funnel as a dashboard report chart. Both count one record type; this counts MADIO's whole chain.
- Four money totals: booked this month, customers owe, we owe vendors, architect commissions. Neither Salesforce nor
  Dynamics puts payables beside receivables on the sales home page; MADIO wants both in one look. Each total comes
  back only when the caller may see it (the route decides), and "we owe vendors" is purchase cost, so it follows the
  landing-price rule (owner, Dec 16 2026): only those who may see landing prices get it.
- Worth your attention: simple rules, no paid AI. Salesforce Einstein and the Dynamics assistant raise similar cards
  from activity, but both are paid add-ons. Rules here: big quotations gone quiet, vendor orders at risk of missing
  their promised date, and quotations the customer keeps opening from the shared link.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Iterable, Optional

import lifecycle as lc

BIG_QUOTE = 1_000_000            # ₹10 lakh, with GST: the "big quote" line on the cold card
COLD_DAYS = 7                    # no call or visit for this many days
RISK_DAYS = 10                   # a vendor order promised within this many days that isn't ready yet
OPENS_WEEK = 3                   # the customer opened the shared quotation this many times in 7 days
VENDOR_NOT_READY = ("Quoted", "Confirmed", "In Production")
VENDOR_DONE = ("Ready", "Dispatched", "Delivered", "Installed", "Cancelled")
QUOTE_CLOSED = ("Won", "Lost", "Cancelled", "Converted", "Expired")


def month_bounds(today: date) -> tuple[date, date, date, date]:
    """(this month's first day, today, last month's first day, last month's same day or its last day)."""
    start = today.replace(day=1)
    prev_end_full = start - timedelta(days=1)
    prev_start = prev_end_full.replace(day=1)
    prev_end = prev_start.replace(day=min(today.day, prev_end_full.day))
    return start, today, prev_start, prev_end


def _in_division(doc: dict, division: str) -> bool:
    if not division:
        return True
    names = [lc.norm_division(d) for d in (doc.get("divisions") or [])]
    return lc.norm_division(doc.get("division")) == division or division in names


def _dated_between(docs: Iterable[dict], start: date, end: date, division: str, field: str = "date") -> list:
    out = []
    for d in docs or []:
        when = lc.parse_date(d.get(field))
        if when and start <= when <= end and _in_division(d, division):
            out.append(d)
    return out


def _cancelled(doc: dict) -> bool:
    return any(str(doc.get(f) or "").strip().lower() == "cancelled" for f in ("stage", "status"))


def delivered(sale: dict) -> bool:
    """Goods with the customer: the order's challans say Delivered, or its lines say installed."""
    return str(sale.get("delivery_status") or "") == "Delivered" \
        or str(sale.get("fulfilment_status") or "") == "installed"


def fully_paid(sale: dict) -> bool:
    return lc.money(sale.get("value")) > 0 and lc.money(sale.get("balance")) <= 0


def _phone10(v) -> str:
    digits = "".join(ch for ch in str(v or "") if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else ""


def lead_for(quote: dict, leads: Iterable[dict]) -> Optional[dict]:
    """The lead behind a quotation: its own lead_id, else a lead with the same customer, else the same phone."""
    pool = [l for l in leads or [] if l.get("id")]
    lid = quote.get("lead_id") or quote.get("primary_lead_id")
    if lid:
        hit = next((l for l in pool if l["id"] == lid), None)
        if hit:
            return hit
    cid = quote.get("customer_id")
    if cid:
        hit = next((l for l in pool if l.get("customer_id") == cid), None)
        if hit:
            return hit
    ph = _phone10(quote.get("phone"))
    if ph:
        return next((l for l in pool if _phone10(l.get("phone")) == ph), None)
    return None


def funnel(*, visitors: Optional[list], leads: Optional[list], quotes: Optional[list], sales: Optional[list],
           start: date, end: date, division: str = "", older_leads: Optional[list] = None,
           older_visitors: Optional[list] = None) -> dict:
    """The six steps for the month. A source the caller may not open comes in as None and its step is left out.

    Each step counts what reached it this month, and a record that reached a later step this month also counts at the
    steps behind it: a quotation made this month brings its lead into "Leads" even if the lead was made in November,
    and that lead brings its walk-in into "Walk-ins". So a step is never smaller than the one after it for linked
    records, and quotations with no lead behind them are counted apart (`no_lead`) rather than hidden.
    `older_leads` / `older_visitors` are the earlier records the caller looked up for those links."""
    steps = []
    month_quotes = _dated_between(quotes, start, end, division) if quotes is not None else []
    lead_ids: dict = {}
    no_lead = 0
    if leads is not None:
        for n, l in enumerate(_dated_between(leads, start, end, division)):
            lead_ids[l.get("id") or f"#{n}"] = l          # a row with no id still counts once
        pool = list(leads) + list(older_leads or [])
        for q in month_quotes:
            hit = lead_for(q, pool)
            if hit:
                lead_ids.setdefault(hit["id"], hit)
            else:
                no_lead += 1
    from_earlier = sum(1 for l in lead_ids.values() if not (start <= (lc.parse_date(l.get("date")) or date.min) <= end))
    if visitors is not None:
        seen = {v.get("id") or f"#{n}": v for n, v in enumerate(_dated_between(visitors, start, end, division))}
        vpool = {v.get("id"): v for v in list(visitors) + list(older_visitors or []) if v.get("id")}
        for l in lead_ids.values():
            v = vpool.get(l.get("visitor_id"))
            if v:
                seen.setdefault(v["id"], v)
        steps.append({"id": "visitors", "name": "Walk-ins", "value": len(seen), "to": "/visitors"})
    if leads is not None:
        steps.append({"id": "leads", "name": "Leads", "value": len(lead_ids), "to": "/leads",
                      "from_earlier": from_earlier})
    if quotes is not None:
        step = {"id": "quotes", "name": "Quotations", "value": len(month_quotes), "to": "/quotes"}
        if leads is not None:
            step["no_lead"] = no_lead
        steps.append(step)
    if sales is not None:
        month = [s for s in _dated_between(sales, start, end, division) if not _cancelled(s)]
        steps += [{"id": "orders", "name": "Sales orders", "value": len(month), "to": "/sales"},
                  {"id": "delivered", "name": "Delivered", "value": sum(delivered(s) for s in month), "to": "/sales"},
                  {"id": "paid", "name": "Fully paid", "value": sum(fully_paid(s) for s in month), "to": "/sales"}]
    drop = None
    for a, b in zip(steps, steps[1:]):
        lost = a["value"] - b["value"]
        if a["value"] > 0 and lost > 0 and (drop is None or lost / a["value"] > drop["share"]):
            drop = {"from": a["name"], "to": b["name"], "from_value": a["value"], "to_value": b["value"],
                    "share": round(lost / a["value"], 3)}
    return {"start": start.isoformat(), "end": end.isoformat(), "steps": steps, "biggest_drop": drop}


def booked(sales: list, *, start: date, end: date, prev_start: date, prev_end: date, division: str = "") -> dict:
    """Orders booked this month (value with GST, as the order shows it) against the same days last month."""
    def total(a: date, b: date) -> tuple[float, int]:
        rows = [s for s in _dated_between(sales, a, b, division) if not _cancelled(s)]
        return round(sum(lc.money(s.get("value")) for s in rows)), len(rows)
    cur, n = total(start, end)
    prev, _ = total(prev_start, prev_end)
    change = round((cur - prev) / prev * 100, 1) if prev else None
    return {"value": cur, "orders": n, "previous": prev, "change_pct": change}


def customers_owe(sales: list, *, today: date, division: str = "", late_days: int = 30) -> dict:
    """What customers still owe on orders, and the part on orders older than `late_days`."""
    owed = late = 0.0
    count = 0
    for s in sales or []:
        if _cancelled(s) or not _in_division(s, division):
            continue
        bal = max(0.0, lc.money(s.get("balance")))
        if bal <= 0:
            continue
        owed += bal
        count += 1
        when = lc.parse_date(s.get("date"))
        if when and (today - when).days > late_days:
            late += bal
    return {"value": round(owed), "orders": count, "late": round(late), "late_days": late_days}


def cold_quotes(rows: list, *, min_value: float = BIG_QUOTE, days: int = COLD_DAYS) -> list:
    """Quotation rows from the going-cold queue at or above `min_value` with no activity for `days` or more."""
    return [r for r in rows or [] if r.get("kind") == "quote" and lc.money(r.get("value")) >= min_value
            and int(r.get("idle_days") or 0) >= days]


def vendor_risks(orders: list, *, today: date, days: int = RISK_DAYS, division: str = "") -> list:
    """Vendor orders not ready yet whose promised date is within `days` (or already past), soonest first. Only the
    order code and the vendor's code come back: never the vendor's name or the amount (purchase cost)."""
    out = []
    for o in orders or []:
        status = str(o.get("status") or "")
        if status in VENDOR_DONE or status not in VENDOR_NOT_READY or not _in_division(o, division):
            continue
        due = lc.parse_date(o.get("promised_date"))
        if not due or (due - today).days > days:
            continue
        out.append({"id": o.get("id", ""), "order_code": o.get("order_code") or "", "vendor_code": o.get("vendor_code") or "",
                    "status": status, "promised_date": due.isoformat(), "days_left": (due - today).days,
                    "sale_id": o.get("sale_id") or "", "division": o.get("division") or ""})
    out.sort(key=lambda r: (r["days_left"], r["order_code"]))
    return out


def opens_in_week(opens: Iterable[str], today: date) -> int:
    since = today - timedelta(days=6)
    n = 0
    for o in opens or []:
        when = lc.parse_date(str(o)[:10])
        if when and since <= when <= today:
            n += 1
    return n


def keen_quotes(quotes: list, shares: list, *, today: date, at_least: int = OPENS_WEEK, division: str = "") -> list:
    """Open quotations whose shared link the customer opened `at_least` times in the last 7 days, most opened first."""
    by_quote: dict = {}
    for s in shares or []:
        qid = s.get("quote_id")
        if qid:
            by_quote[qid] = by_quote.get(qid, 0) + opens_in_week(s.get("opens") or [], today)
    out = []
    for q in quotes or []:
        n = by_quote.get(q.get("id"), 0)
        stage = str(q.get("stage") or q.get("status") or "")
        if n < at_least or stage in QUOTE_CLOSED or not _in_division(q, division):
            continue
        out.append({"id": q.get("id", ""), "quote_no": q.get("quote_no") or "", "customer": q.get("customer") or "",
                    "opens": n, "value": round(lc.money(q.get("grand_total")) or lc.money(q.get("value")))})
    out.sort(key=lambda r: (-r["opens"], -r["value"]))
    return out


def eway_alerts(bills: list, *, division: str = "") -> list:
    """Generated e-way bills whose goods are still on the road and whose validity runs out within the portal's
    extension window or has run out: the nearest first. Delivered goods and cancelled bills never show."""
    out = []
    for b in bills or []:
        e = b.get("expiry") or {}
        if b.get("status") != "Generated" or e.get("state") not in ("Expiring soon", "Expired"):
            continue
        if division and not _in_division(b, division):
            continue
        out.append({"ewb_no": b.get("ewb_no") or "", "doc_no": b.get("doc_no") or "", "customer": b.get("customer") or "",
                    "hours_left": e.get("hours_left"), "can_extend": bool(e.get("can_extend")), "state": e["state"]})
    return sorted(out, key=lambda r: r["hours_left"] if r["hours_left"] is not None else 0)


def _hours(h) -> str:
    h = abs(round(h or 0))
    return f"{h} hour{'s' if h != 1 else ''}"


def attention(*, cold: Optional[list], risks: Optional[list], keen: Optional[list],
              eway: Optional[list] = None) -> list:
    """The cards, in a fixed order; a rule with nothing to show, or that the caller may not see (None), is left out."""
    cards = []
    if eway:
        first = eway[0]
        late = (first["hours_left"] or 0) < 0
        cards.append({"id": "eway", "tone": "negative" if late else "attention", "tag": "E-way bill",
                      "title": (f"E-way bill {first['ewb_no']} ran out {_hours(first['hours_left'])} ago and the goods "
                                f"are not delivered" if late else
                                f"E-way bill {first['ewb_no']} runs out in {_hours(first['hours_left'])}, goods not "
                                f"delivered yet"),
                      "count": len(eway), "action": "Extend on the portal" if first["can_extend"] else "Open e-way bills",
                      "to": f"/eway-bills?q={first['ewb_no']}",
                      "items": [{"label": r["ewb_no"], "sub": " · ".join(x for x in (r["doc_no"], r["customer"]) if x),
                                 "to": f"/eway-bills?q={r['ewb_no']}"} for r in eway[:3]]})
    if cold:
        cards.append({"id": "cold", "tone": "negative", "tag": "Going cold",
                      "title": f"{len(cold)} quotation{'s' if len(cold) != 1 else ''} over ₹10 lakh with no call in "
                               f"{COLD_DAYS} days",
                      "value": sum(round(lc.money(r.get("value"))) for r in cold),
                      "action": "Start a call list", "to": "/follow-ups?bucket=going_cold",
                      "items": [{"label": r.get("ref") or r.get("name") or "", "sub": r.get("name") or "",
                                 "to": f"/quotes/{r.get('id')}"} for r in cold[:3]]})
    if risks:
        first = risks[0]
        late = first["days_left"] < 0
        cards.append({"id": "delivery", "tone": "attention", "tag": "Delivery risk",
                      "title": (f"Vendor order {first['order_code'] or ''} is past its promised date and not ready"
                                if late else
                                f"Vendor order {first['order_code'] or ''} not ready, promised in {first['days_left']} "
                                f"day{'s' if first['days_left'] != 1 else ''}").replace("  ", " "),
                      "count": len(risks), "action": "Open vendor orders", "to": "/manufacturer-orders",
                      "items": [{"label": r["order_code"] or "Vendor order", "sub": f"{r['status']}, due {r['promised_date']}",
                                 "to": f"/manufacturer-orders/{r['id']}"} for r in risks[:3]]})
    if keen:
        first = keen[0]
        cards.append({"id": "keen", "tone": "positive", "tag": "Ready to close",
                      "title": f"{first['quote_no'] or 'A quotation'} was opened {first['opens']} times this week",
                      "count": len(keen), "action": "Offer a site visit", "to": f"/quotes/{first['id']}",
                      "items": [{"label": r["quote_no"], "sub": f"{r['customer']}, opened {r['opens']} times",
                                 "to": f"/quotes/{r['id']}"} for r in keen[:3]]})
    return cards
