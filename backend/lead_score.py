"""Lead score: how warm an open lead is, why, and the one thing to do next (docs/LEAD_SCORE.md).

Rules, not a trained model: every point has a reason a salesperson can read and argue with. Salesforce Einstein Lead
Scoring and Dynamics 365 predictive lead scoring both train on a company's past wins; MADIO's history is too short and
too uneven for that yet, so this starts with the rules a good sales manager uses and can be tuned later.

Pure functions only: the server passes the lead, the workflow's closed stages and stage probabilities, and today.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable, Optional

HOT, WARM, COLD = "Hot", "Warm", "Cold"
HOT_FROM, WARM_FROM = 65, 40

# Used when the company's lead workflow gives a stage no probability.
DEFAULT_STAGE_POINTS = {"new": 10, "contacted": 20, "qualified": 30, "quoted": 50, "negotiation": 70}
STRONG_SOURCES = {"architect", "referral", "existing customer", "repeat customer", "builder", "designer"}
GOOD_SOURCES = {"walk-in", "walk in", "walkin", "showroom", "site visit", "exhibition"}


def _day(value: Any) -> Optional[date]:
    """A date from the mixed formats in the live data (ISO, "15-12-2026", a timestamp); None if unreadable."""
    if value in (None, ""):
        return None
    s = str(value).strip()
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        pass
    try:
        import lifecycle
        d = lifecycle.parse_date(value)
        return d.date() if isinstance(d, datetime) else d
    except Exception:
        return None


def last_touch(lead: dict) -> Optional[date]:
    """The newest dated note, call, visit or remark on the lead; else its first contact; else when it was made."""
    days = []
    for key in ("log", "remarks_history"):
        for entry in lead.get(key) or []:
            if isinstance(entry, dict):
                d = _day(entry.get("at") or entry.get("date"))
                if d:
                    days.append(d)
    for key in ("first_contacted_at", "created_at", "date"):
        d = _day(lead.get(key))
        if d:
            days.append(d)
            if key != "first_contacted_at":
                break
    return max(days) if days else None


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def score(lead: dict, *, closed: Iterable[str] = (), stage_points: Optional[dict] = None,
          today: Optional[date] = None, has_quote: Optional[bool] = None) -> Optional[dict]:
    """{value 0-100, band Hot/Warm/Cold, reasons [..], next_step} for an open lead; None for a won or lost one."""
    today = today or date.today()
    stage = str(lead.get("stage") or "New").strip()
    if stage.lower() in {str(c).strip().lower() for c in closed if c}:
        return None
    points = {**DEFAULT_STAGE_POINTS, **{str(k).strip().lower(): v for k, v in (stage_points or {}).items()}}
    factors: list[tuple[int, str]] = []          # (points, reason); positive and negative

    base = int(points.get(stage.lower(), 10) or 0)
    total = 10 + base // 2                        # New 15 … Negotiation 45

    source = str(lead.get("source") or "").strip().lower()
    if source in STRONG_SOURCES or lead.get("architect_id"):
        pts = 15 + (5 if lead.get("architect_came") else 0)
        factors.append((pts, "Came through an architect" if (source == "architect" or lead.get("architect_id"))
                        else f"Came by {lead.get('source')}"))
    elif source in GOOD_SOURCES:
        factors.append((10, "Visited the showroom"))
    elif source:
        factors.append((3, f"Came from {lead.get('source')}"))

    value = _num(lead.get("value"))
    if value >= 500000:
        factors.append((15, "Big order, ₹5 lakh or more"))
    elif value >= 100000:
        factors.append((10, "Order of ₹1 lakh or more"))
    elif value > 0:
        factors.append((4, "Order value known"))

    touched = last_touch(lead)
    gap = (today - touched).days if touched else None
    if gap is not None:
        if gap <= 3:
            factors.append((15, "In touch in the last 3 days"))
        elif gap <= 7:
            factors.append((8, "In touch this week"))
        elif gap > 30:
            factors.append((-20, f"No contact for {gap} days"))
        elif gap > 14:
            factors.append((-10, f"No contact for {gap} days"))

    follow = _day(lead.get("follow_up_date"))
    if follow and follow < today:
        factors.append((-10, f"Follow-up was due {follow.strftime('%d %b')}"))
    elif follow:
        factors.append((5, "Next follow-up is set"))
    else:
        factors.append((-5, "No follow-up date"))

    conf = lead.get("confidence_level")
    if conf not in (None, ""):
        pts = int(round((_num(conf) - 50) / 5))
        if pts:
            factors.append((pts, f"Salesperson rates it {int(_num(conf))}%"))

    if str(lead.get("priority") or "").lower() == "hot":
        factors.append((5, "Marked Hot by the team"))
    if len(lead.get("divisions") or []) > 1:
        factors.append((5, "Wants more than one division"))
    if not str(lead.get("phone") or "").strip():
        factors.append((-5, "No phone number"))

    total += sum(p for p, _ in factors)
    total = max(0, min(100, total))
    band = HOT if total >= HOT_FROM else WARM if total >= WARM_FROM else COLD
    reasons = [r for p, r in sorted(factors, key=lambda f: -abs(f[0])) if p][:3]
    return {"value": total, "band": band, "reasons": reasons,
            "next_step": next_step(lead, stage=stage, gap=gap, follow=follow, today=today, band=band,
                                   has_quote=has_quote)}


def next_step(lead: dict, *, stage: str, gap: Optional[int], follow: Optional[date], today: date, band: str,
              has_quote: Optional[bool] = None) -> str:
    """One plain sentence: the most useful thing to do for this lead now. `has_quote` (None = not looked up): the lead
    already has a quotation, so the advice is about that quotation whatever stage the lead shows. "Send the quotation"
    is advised only when it is known that there is none (False), never when it wasn't looked up."""
    s = stage.lower()
    if has_quote and s in ("new", "contacted", "qualified"):
        s = "quoted"
    if s == "new" and not lead.get("first_contacted_at") and not (lead.get("log") or []):
        return "Call today: nobody has spoken to this customer yet"
    if follow and follow < today:
        return f"Call now: the follow-up was due {follow.strftime('%d %b')}"
    if s in ("quoted", "negotiation") and gap is not None and gap > 7:
        return "Chase the quotation: no word for over a week"
    if s in ("new", "contacted", "qualified") and _num(lead.get("value")) > 0 and has_quote is False:
        return "Send the quotation: the requirement and budget are known"
    if s in ("new", "contacted"):
        return "Book a showroom or site visit"
    if not follow:
        return "Set the next follow-up date"
    if s == "negotiation":
        return "Agree the final price and ask for the advance"
    if band == COLD:
        return "Check in once; if there is no interest, close it as lost"
    return f"Follow up on {follow.strftime('%d %b')} as planned"
