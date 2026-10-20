"""Rule-based lead scoring and next-best action. No AI and no outside service.

A score is 0-100, built from three families of points:
  fit        - is this a good lead for us (deal size, source, architect, details given)
  intent     - is the customer moving (showroom visit, shortlist, quotation, calls, stage)
  freshness  - is anyone working it (last touch, overdue follow-up, age without a quote)
Every point that counted is returned as a reason, so a salesperson sees *why* a
lead is Hot, not just that it is.

The weights are per company (settings key `lead_scoring`, edited in Master Data);
`rules()` merges what a company saved over DEFAULT_RULES, so a key it never
touched keeps the default. Scores are computed on read, never stored: changing a
weight re-scores every lead at once and there is nothing to migrate.

Pure functions: the server gathers the signals (quotes, calls) and passes them in.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable, Optional

import lifecycle as lc

CLOSED = {"Won", "Lost"}

DEFAULT_RULES: dict = {
    # fit
    "high_value": 500000, "high_value_points": 15,
    "mid_value": 100000, "mid_value_points": 8,
    "warm_sources": ["Referral", "Architect", "Existing customer", "Walk-in", "Repeat customer"],
    "warm_source_points": 10,
    "architect_points": 5,
    "requirement_points": 5,
    "contact_details_points": 3,         # email or address / map pin given
    # intent
    "showroom_visit_points": 10,
    "shortlist_points": 8,
    "quote_points": 12,
    "interested_call_points": 8,
    "callback_call_points": 4,
    "not_interested_points": -15,
    "confidence_factor": 0.15,           # x the rep's 0-100 confidence
    "priority_points": {"Hot": 10, "High": 6, "Medium": 0, "Low": -5},
    "stage_points": {"New": 0, "Contacted": 3, "Qualified": 8, "Quoted": 12},
    # freshness
    "touched_3d_points": 10,
    "touched_7d_points": 5,
    "silent_21d_points": -10,
    "silent_45d_points": -20,
    "overdue_followup_points": -8,
    "stale_no_quote_days": 90,
    "stale_no_quote_points": -10,
    # grades
    "hot_at": 70, "warm_at": 45, "cool_at": 25,
    # next-best action timing
    "quote_followup_days": 5,
    "reengage_days": 14,
}

GRADES = ("Hot", "Warm", "Cool", "Cold")
_NUMBER_KEYS = [k for k, v in DEFAULT_RULES.items() if isinstance(v, (int, float))]


def rules(saved: Optional[dict]) -> dict:
    """DEFAULT_RULES with a company's saved values laid over them."""
    out = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
           for k, v in DEFAULT_RULES.items()}
    for k, v in (saved or {}).items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k].update(v)
        elif k in out:
            out[k] = v
    return out


def clean_rules(payload: dict) -> dict:
    """Validate a company's edit. Only known keys; numbers stay in sane bounds.
    Raises ValueError with a message for the form."""
    out: dict = {}
    for k, v in (payload or {}).items():
        if k not in DEFAULT_RULES:
            continue
        if k in _NUMBER_KEYS:
            try:
                n = float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k} must be a number")
            if k in ("high_value", "mid_value"):
                if n < 0:
                    raise ValueError(f"{k} cannot be negative")
            elif k in ("hot_at", "warm_at", "cool_at"):
                if not 0 <= n <= 100:
                    raise ValueError(f"{k} must be between 0 and 100")
            elif k in ("stale_no_quote_days", "quote_followup_days", "reengage_days"):
                if not 1 <= n <= 365:
                    raise ValueError(f"{k} must be between 1 and 365 days")
            elif k == "confidence_factor":
                if not 0 <= n <= 1:
                    raise ValueError("confidence_factor must be between 0 and 1")
            elif not -50 <= n <= 50:
                raise ValueError(f"{k} must be between -50 and 50 points")
            out[k] = int(n) if float(n).is_integer() else n
        elif k == "warm_sources":
            if not isinstance(v, list):
                raise ValueError("warm_sources must be a list")
            out[k] = [str(s).strip()[:60] for s in v if str(s).strip()][:50]
        elif k in ("priority_points", "stage_points"):
            if not isinstance(v, dict):
                raise ValueError(f"{k} must map a name to points")
            pts = {}
            for name, n in v.items():
                try:
                    n = float(n)
                except (TypeError, ValueError):
                    raise ValueError(f"{k}: points for {name} must be a number")
                if not -50 <= n <= 50:
                    raise ValueError(f"{k}: points for {name} must be between -50 and 50")
                pts[str(name).strip()[:60]] = int(n) if n.is_integer() else n
            out[k] = pts
    merged = rules(out)
    if not merged["hot_at"] > merged["warm_at"] > merged["cool_at"]:
        raise ValueError("Grades must step down: Hot above Warm above Cool")
    return out


def _day(v) -> Optional[date]:
    s = str(v or "")[:10]
    return lc.parse_date(s) if s else None


def grade_for(score: float, r: dict) -> str:
    if score >= r["hot_at"]:
        return "Hot"
    if score >= r["warm_at"]:
        return "Warm"
    if score >= r["cool_at"]:
        return "Cool"
    return "Cold"


def last_touch(lead: dict, quotes: Iterable[dict] = (), calls: Iterable[dict] = ()) -> Optional[date]:
    """Latest day anyone did something with the lead."""
    days = [_day(lead.get("updated_at")), _day(lead.get("created_at")), _day(lead.get("date"))]
    days += [_day(e.get("at")) for e in lead.get("log") or [] if isinstance(e, dict)]
    days += [_day(e.get("at")) for e in lead.get("remarks_history") or [] if isinstance(e, dict)]
    days += [_day(q.get("date") or q.get("created_at")) for q in quotes]
    days += [_day(c.get("date")) for c in calls]
    days = [d for d in days if d]
    return max(days) if days else None


def score_lead(lead: dict, *, quotes: Iterable[dict] = (), calls: Iterable[dict] = (),
               rule_set: Optional[dict] = None, today: Optional[date] = None) -> dict:
    """{score, grade, reasons:[{label, points, kind}], next_action:{...}, last_touch}."""
    r = rule_set or rules(None)
    today = today or date.today()
    quotes = [q for q in quotes if str(q.get("status") or "") not in ("Cancelled",)]
    calls = sorted(calls, key=lambda c: str(c.get("date") or c.get("created_at") or ""))
    stage = str(lead.get("stage") or "New")
    touched = last_touch(lead, quotes, calls)
    base = {"last_touch": touched.isoformat() if touched else ""}

    if stage in CLOSED:
        return {**base, "score": 100 if stage == "Won" else 0, "grade": stage, "reasons": [],
                "next_action": next_action(lead, quotes=quotes, calls=calls, rule_set=r, today=today)}

    reasons: list = []

    def add(kind: str, label: str, pts):
        if pts:
            reasons.append({"kind": kind, "label": label, "points": round(float(pts), 1)})

    # fit
    value = max([lc.money(lead.get("value"))] + [lc.money(q.get("grand_total") or q.get("value")) for q in quotes])
    if r["high_value"] and value >= r["high_value"]:
        add("fit", f"Large deal ({lc.money(value):,.0f})", r["high_value_points"])
    elif r["mid_value"] and value >= r["mid_value"]:
        add("fit", f"Good deal size ({lc.money(value):,.0f})", r["mid_value_points"])
    source = str(lead.get("source") or "").strip()
    if source and source.lower() in {s.lower() for s in r["warm_sources"]}:
        add("fit", f"Warm source: {source}", r["warm_source_points"])
    if lead.get("architect_id"):
        add("fit", "Architect involved", r["architect_points"])
    if str(lead.get("requirement") or "").strip():
        add("fit", "Requirement captured", r["requirement_points"])
    if lead.get("email") or lead.get("address") or lead.get("map_link"):
        add("fit", "Contact details given", r["contact_details_points"])

    # intent
    if lead.get("visitor_id") or source.lower() == "walk-in":
        add("intent", "Visited the showroom", r["showroom_visit_points"])
    if lead.get("shortlist"):
        add("intent", f"Shortlisted {len(lead['shortlist'])} product(s)", r["shortlist_points"])
    if quotes:
        add("intent", f"Quotation sent ({len(quotes)})", r["quote_points"])
    if calls:
        last = str(calls[-1].get("outcome") or "")
        if last == "Interested":
            add("intent", "Last call: interested", r["interested_call_points"])
        elif last == "Callback":
            add("intent", "Last call: asked for a call back", r["callback_call_points"])
        elif last == "Not interested":
            add("intent", "Last call: not interested", r["not_interested_points"])
    conf = lead.get("confidence_level")
    if conf not in (None, ""):
        try:
            add("intent", f"Rep confidence {float(conf):.0f}%", float(conf) * r["confidence_factor"])
        except (TypeError, ValueError):
            pass
    pri = str(lead.get("priority") or "")
    add("intent", f"Priority {pri}", r["priority_points"].get(pri, 0))
    add("intent", f"Stage {stage}", r["stage_points"].get(stage, 0))

    # freshness
    if touched:
        silent = (today - touched).days
        if silent <= 3:
            add("freshness", "Worked in the last 3 days", r["touched_3d_points"])
        elif silent <= 7:
            add("freshness", "Worked this week", r["touched_7d_points"])
        elif silent > 45:
            add("freshness", f"Silent for {silent} days", r["silent_45d_points"])
        elif silent > 21:
            add("freshness", f"Silent for {silent} days", r["silent_21d_points"])
    fu = _day(lead.get("follow_up_date"))
    if fu and fu < today:
        add("freshness", f"Follow-up overdue by {(today - fu).days} day(s)", r["overdue_followup_points"])
    created = _day(lead.get("date")) or _day(lead.get("created_at"))
    if created and not quotes and (today - created).days > r["stale_no_quote_days"]:
        add("freshness", f"{(today - created).days} days old with no quotation", r["stale_no_quote_points"])

    score = max(0, min(100, round(sum(x["points"] for x in reasons))))
    reasons.sort(key=lambda x: -abs(x["points"]))
    return {**base, "score": score, "grade": grade_for(score, r), "reasons": reasons,
            "next_action": next_action(lead, quotes=quotes, calls=calls, rule_set=r, today=today)}


def _act(code: str, label: str, why: str, due: Optional[date], urgent: bool = False) -> dict:
    return {"code": code, "label": label, "why": why, "due": due.isoformat() if due else "", "urgent": urgent}


def next_action(lead: dict, *, quotes: Iterable[dict] = (), calls: Iterable[dict] = (),
                rule_set: Optional[dict] = None, today: Optional[date] = None) -> dict:
    """The one thing to do next, first matching rule wins."""
    r = rule_set or rules(None)
    today = today or date.today()
    quotes = sorted(quotes, key=lambda q: str(q.get("date") or q.get("created_at") or ""))
    calls = sorted(calls, key=lambda c: str(c.get("date") or c.get("created_at") or ""))
    stage = str(lead.get("stage") or "New")
    if stage == "Won":
        return _act("handover", "Hand over to delivery", "Deal won: make sure a project and order exist.", None)
    if stage == "Lost":
        return _act("none", "No action", "Lead is closed as lost.", None)
    if not str(lead.get("assigned_to") or lead.get("assigned_to_id") or "").strip():
        return _act("assign", "Assign an owner", "Nobody owns this lead, so nobody will call.", today, True)
    if not str(lead.get("phone") or "").strip():
        return _act("get_phone", "Get the phone number", "There is no number to call or WhatsApp.", today, True)
    fu = _day(lead.get("follow_up_date"))
    if fu and fu < today:
        return _act("follow_up", "Follow up now", f"The follow-up was due {(today - fu).days} day(s) ago.", today, True)
    if calls and calls[-1].get("outcome") == "Callback":
        cb = _day(calls[-1].get("callback_date")) or today
        if cb <= today:
            return _act("call_back", "Call back", "They asked for a call back.", cb, True)
    if stage == "New" and not calls and not quotes and not lead.get("log"):
        return _act("first_call", "Make the first call",
                    "New leads go cold fast: call within a day.", today, True)
    if lead.get("shortlist") and not quotes:
        return _act("quote_shortlist", "Send a quotation from the shortlist",
                    "They picked products but have no price yet.", today)
    if quotes:
        last = quotes[-1]
        qd = _day(last.get("date") or last.get("created_at"))
        if qd and (today - qd).days >= r["quote_followup_days"] and not (fu and fu >= today):
            return _act("quote_follow_up", f"Follow up on quotation {last.get('quote_no') or ''}".strip(),
                        f"Sent {(today - qd).days} days ago with no follow-up booked.", today)
    elif not (lead.get("visitor_id") or str(lead.get("source") or "").lower() == "walk-in") \
            and stage in ("Contacted", "Qualified"):
        return _act("invite_visit", "Invite to the showroom or book a site visit",
                    "They are engaged but have not seen the product.", fu or today)
    touched = last_touch(lead, quotes, calls)
    if touched and (today - touched).days >= r["reengage_days"]:
        return _act("reengage", "Re-engage on WhatsApp with a catalogue",
                    f"No contact for {(today - touched).days} days.", today)
    if not quotes and stage in ("Qualified",):
        return _act("send_quote", "Send a quotation", "Qualified with no price on the table.", fu or today)
    if not fu:
        return _act("set_follow_up", "Set a follow-up date", "Every open lead needs a next date.", today)
    return _act("keep_in_touch", str(lead.get("next_action") or "Follow up as planned"),
                "On track.", fu)


def summary(scored: Iterable[dict]) -> dict:
    """Counts per grade for open leads."""
    out = {g: 0 for g in GRADES}
    for s in scored:
        if s.get("grade") in out:
            out[s["grade"]] += 1
    return out
