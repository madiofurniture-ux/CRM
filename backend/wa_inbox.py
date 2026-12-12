"""WhatsApp team inbox (docs/WHATSAPP.md "Team inbox"): who gets a new chat, saved replies, and the reply timer.

Pure functions only; server.py does the reads and writes. Modelled on Salesforce Omni-Channel / Dynamics 365
unified routing, cut to what a small sales team needs:
- a new chat goes to the person who already owns the customer's open lead (Salesforce "record owner" routing),
- otherwise to the next person in turn in the chat's division (round robin, Dynamics "capacity-free" routing),
  or in the general list when the division isn't known,
- saved replies (Salesforce Quick Text / Dynamics quick replies) with {first_name} / {company} / {staff},
- "waiting on us": from the customer's message until a person replies, with an answer-within target (an SLA KPI).
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

DEFAULT_REPLY_WITHIN = 30          # minutes
MIN_REPLY_WITHIN, MAX_REPLY_WITHIN = 5, 24 * 60
MAX_POOL = 50
MAX_QUICK_REPLIES = 60
GENERAL = "_general"               # the turns key of the general list


def _s(v: Any) -> str:
    return str(v or "").strip()


def _names(rows: Any) -> list:
    seen, out = set(), []
    for r in rows if isinstance(rows, (list, tuple)) else []:
        n = re.sub(r"\s+", " ", _s(r))[:80]
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out[:MAX_POOL]


def clean_routing(p: Any) -> dict:
    """The saved shape of settings key whatsapp_routing."""
    p = p if isinstance(p, dict) else {}
    pools = {}
    for div, names in (p.get("pools") or {}).items() if isinstance(p.get("pools"), dict) else []:
        div = _s(div)[:40]
        if div and div != GENERAL:
            got = _names(names)
            if got:
                pools[div] = got
    try:
        within = int(p.get("reply_within_minutes") or DEFAULT_REPLY_WITHIN)
    except (TypeError, ValueError):
        within = DEFAULT_REPLY_WITHIN
    return {
        "enabled": bool(p.get("enabled")),
        "by_owner": p.get("by_owner", True) is not False,
        "pools": pools,
        "general": _names(p.get("general")),
        "reply_within_minutes": max(MIN_REPLY_WITHIN, min(MAX_REPLY_WITHIN, within)),
    }


def next_in_turn(pool: Iterable[str], last: str, available: Optional[set] = None) -> str:
    """The person after `last` in `pool` (wrapping round), skipping anyone not in `available`. "" if nobody."""
    names = [n for n in pool if available is None or n in available]
    if not names:
        return ""
    order = list(pool)
    if last in order:
        start = order.index(last) + 1
        for n in order[start:] + order[:start]:
            if n in names:
                return n
    return names[0]


def pick_assignee(routing: dict, *, owner: str = "", division: str = "", available: Optional[set] = None,
                  turns: Optional[dict] = None) -> tuple:
    """(name, turns key or "") for a new chat. turns key "" means the name came from the record owner, so no
    one's turn moved. ("", "") when routing is off or nobody fits."""
    if not routing.get("enabled"):
        return "", ""
    turns = turns or {}
    if routing.get("by_owner") and owner and (available is None or owner in available):
        return owner, ""
    pool_key = division if division and routing.get("pools", {}).get(division) else GENERAL
    pool = routing.get("pools", {}).get(division) if pool_key != GENERAL else routing.get("general")
    name = next_in_turn(pool or [], turns.get(pool_key, ""), available)
    return (name, pool_key) if name else ("", "")


def clean_quick_replies(rows: Any) -> list:
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        title = re.sub(r"\s+", " ", _s(r.get("title")))[:40]
        text = _s(r.get("text"))[:1000]
        if not title or not text:
            continue
        rid = re.sub(r"[^A-Za-z0-9_-]", "", _s(r.get("id")))[:40]
        if not rid or rid.startswith("new"):
            rid = uuid.uuid4().hex[:12]
        out.append({"id": rid, "title": title, "text": text, "division": _s(r.get("division"))[:40]})
    return out[:MAX_QUICK_REPLIES]


def _parse(ts: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(_s(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def waiting_minutes(awaiting_since: Any, now: Optional[datetime] = None) -> Optional[int]:
    """Whole minutes the customer has waited for a person's reply; None when nothing waits."""
    since = _parse(awaiting_since) if awaiting_since else None
    if not since:
        return None
    now = now or datetime.now(timezone.utc)
    return max(0, int((now - since).total_seconds() // 60))


def reply_view(awaiting_since: Any, reply_within: int, now: Optional[datetime] = None) -> dict:
    """What the Inbox shows on a chat: how long it has waited and whether that is past the target."""
    mins = waiting_minutes(awaiting_since, now)
    return {"waiting_minutes": mins, "overdue": mins is not None and mins >= reply_within}


# Who wrote an outbound message that is not a person's reply (it neither stops the timer nor counts as the
# first reply). Broadcast messages carry broadcast_id and are left out the same way.
NOT_A_REPLY = frozenset({"Auto-reply", "CRM"})


def is_person_reply(by: str, extra: Optional[dict] = None) -> bool:
    """A message a person typed, not one the CRM sent on its own (auto-reply, broadcast, a flow's template)."""
    extra = extra or {}
    return by not in NOT_A_REPLY and not extra.get("broadcast_id") and not extra.get("via_flow")


# ---------- consent (docs/WHATSAPP.md "Consent") ----------
# Meta asks that a business has someone's agreement before sending them offers. Dynamics' Consent center / Salesforce's
# Contact Point Consent: one row per number with how and when they agreed, so it can be shown if asked.

CONSENT_SOURCES = ("In showroom", "Website form", "Phone call", "Messaged us", "Other")
REPLIED_START = "Replied START"


def clean_consent(p: Any) -> dict:
    """A staff-recorded agreement: how they agreed (one of CONSENT_SOURCES) and an optional note."""
    p = p if isinstance(p, dict) else {}
    source = str(p.get("source") or "").strip()
    if source not in CONSENT_SOURCES:
        raise ValueError("Pick how they agreed: " + ", ".join(CONSENT_SOURCES))
    return {"source": source, "note": str(p.get("note") or "").strip()[:300]}


def clean_consent_settings(p: Any) -> dict:
    p = p if isinstance(p, dict) else {}
    return {"marketing_needs_optin": p.get("marketing_needs_optin") is True}


def marketing_block(category: Any, *, opted_out: bool, needs_optin: bool, has_consent: bool) -> str:
    """Why a template may not go to this person, "" when it may. Only Marketing templates are held back: a Utility
    one (an order update, a payment reminder) still goes to someone who replied STOP."""
    if str(category or "").upper() != "MARKETING":
        return ""
    if opted_out:
        return "they asked not to get offers (STOP)"
    if needs_optin and not has_consent:
        return "no agreement to offers on record"
    return ""
