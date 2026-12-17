"""Expected days per stage on the deals board (docs/DEALS_BOARD.md "Time in stage").

Each open deal shows how many days it has sat in its current stage, against the number of days the company expects a
deal to spend there; a deal past that is flagged "over time". Like Salesforce's "Days in stage" with Path guidance and
Dynamics 365's business-process-flow stage timer. The days come from the primary quotation: when it entered its stage
(`stage_entered_at`, written on every stage change), else its last stage-history entry, else when it was revised or
made, so old quotations still count from a sensible day.

Pure functions only; the server reads the company's targets (settings key `deal_stage_days`) and the quotations.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable, Optional

SETTINGS_KEY = "deal_stage_days"
MAX_DAYS = 365
# Used for a stage the company hasn't given a number; any other open stage gets FALLBACK_DAYS.
DEFAULT_DAYS = {"new": 3, "draft": 3, "qualified": 5, "sent": 7, "quoted": 7, "follow up": 7, "follow-up": 7,
                "negotiation": 10, "on hold": 14}
FALLBACK_DAYS = 7
QUOTE_FIELDS = {"_id": 0, "id": 1, "stage": 1, "stage_entered_at": 1, "stage_history": 1, "revised_at": 1,
                "date": 1, "created_at": 1}


def _day(v: Any) -> Optional[date]:
    s = str(v or "").strip()
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        pass
    for fmt in ("%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def _key(stage: Any) -> str:
    return str(stage or "").strip().lower()


def clean_targets(raw: Any) -> dict:
    """{stage label: whole days 1..365} from what the admin saved; anything else is dropped."""
    out = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            label = str(k or "").strip()[:60]
            try:
                n = int(float(v))
            except (TypeError, ValueError):
                continue
            if label and 1 <= n <= MAX_DAYS:
                out[label] = n
    return out


def expected_days(stage: Any, targets: Optional[dict] = None) -> int:
    """The days a deal is expected to stay in `stage`: the company's number, else the default."""
    k = _key(stage)
    for label, n in (targets or {}).items():
        if _key(label) == k:
            return int(n)
    return DEFAULT_DAYS.get(k, FALLBACK_DAYS)


def stage_since(quote: Optional[dict]) -> Optional[date]:
    """The day the quotation entered its current stage."""
    q = quote or {}
    d = _day(q.get("stage_entered_at"))
    if d:
        return d
    hist = [h for h in q.get("stage_history") or [] if isinstance(h, dict)]
    for h in reversed(hist):
        if _key(h.get("to")) == _key(q.get("stage")) or not h.get("to"):
            d = _day(h.get("at"))
            if d:
                return d
    return _day(q.get("revised_at")) or _day(q.get("date")) or _day(q.get("created_at"))


def annotate(deals: Iterable[dict], quotes_by_id: dict, targets: Optional[dict], today: date) -> list:
    """Each open deal with `stage_since`, `days_in_stage`, `expected_days` and `over_by` (days past the expected
    time, 0 when on time). Closed deals are returned as they are."""
    out = []
    for d in deals:
        d = dict(d)
        if d.get("status") == "Open":
            since = stage_since(quotes_by_id.get(d.get("primary_quote_id")))
            if since:
                days = max(0, (today - since).days)
                exp = expected_days(d.get("stage"), targets)
                d.update(stage_since=since.isoformat(), days_in_stage=days, expected_days=exp,
                         over_by=max(0, days - exp))
        out.append(d)
    return out


def summary(deals: Iterable[dict]) -> dict:
    """{stage: number of open deals over their expected time} for the column headers."""
    out: dict = {}
    for d in deals:
        if d.get("over_by"):
            out[d.get("stage") or ""] = out.get(d.get("stage") or "", 0) + 1
    return out
