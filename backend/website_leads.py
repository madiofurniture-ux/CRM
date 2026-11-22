"""Website leads: enquiries from the company's own website forms, posted server-to-server (docs/WEBSITE_LEADS.md).

Pure functions (no database, no FastAPI); server.py's "Website leads" block does the I/O, the key check and the
lead write.

Design rules
* The website never signs in. It sends a per-company key (`mwl_...`, issued by an admin, shown once, stored as a
  SHA-256 hash); the company comes from the key record, never from the request.
* Everything in the payload is untrusted text: every field is trimmed and capped here, unknown keys are dropped,
  and only the known ad-click parameters are kept.
* One enquiry = one lead. A number that already has an open lead in the same division gets a note on that lead
  instead of a duplicate (same rule as walk-in / call / WhatsApp conversions).
* A resend of the same submission (`submission_id`) returns the first answer and writes nothing.
"""
from __future__ import annotations

import re
from typing import Any

KEY_PREFIX = "mwl_"
SOURCE = "Website"

# Ad-click / campaign parameters the website may pass along. Anything else under `tracking` is dropped.
TRACKING_KEYS = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "gclid", "gbraid", "wbraid")

# Field -> max length. Anything not listed here is ignored.
LIMITS = {
    "name": 120, "phone": 20, "phone_country_code": 6, "email": 254, "location": 200, "division": 40,
    "interest": 200, "project_type": 80, "project_stage": 80, "role": 80, "timeline": 80, "openings": 40,
    "message": 4000, "form": 80, "page": 200, "submission_id": 64,
}

# Rate limit per key: at most this many submissions in the window (seconds).
RATE_LIMIT, RATE_WINDOW = 60, 3600

# What the website's division words mean in the CRM.
DIVISION_WORDS = {
    "d&w": "D&W", "doors & windows": "D&W", "doors and windows": "D&W", "doors-windows": "D&W", "mdw": "D&W",
    "furniture": "Furniture", "madio furniture": "Furniture",
    "map": "MAP", "architectural plasters": "MAP", "plasters": "MAP",
}

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _text(value: Any, limit: int) -> str:
    s = _CTRL.sub("", str(value if value is not None else "")).strip()
    return s[:limit]


class WebsiteLeadError(ValueError):
    """The payload can't become a lead (the website should keep its backup copy and tell the visitor)."""


def clean(payload: Any) -> dict:
    """The payload reduced to known, trimmed, capped fields. Raises WebsiteLeadError without a name or phone."""
    if not isinstance(payload, dict):
        raise WebsiteLeadError("Send the enquiry as a JSON object")
    out = {k: _text(payload.get(k), n) for k, n in LIMITS.items() if payload.get(k) not in (None, "")}
    raw_tracking = payload.get("tracking") if isinstance(payload.get("tracking"), dict) else {}
    out["tracking"] = {k: _text(raw_tracking.get(k), 200) for k in TRACKING_KEYS if raw_tracking.get(k)}
    if not out.get("name"):
        raise WebsiteLeadError("Name is required")
    if not re.sub(r"\D", "", out.get("phone", "")):
        raise WebsiteLeadError("Phone is required")
    out["phone_country_code"] = out.get("phone_country_code") or "+91"
    out["division"] = division_of(out.get("division", ""))
    return out


def division_of(word: str) -> str:
    """The CRM division for a website's division word; blank when unknown (the lead is then open to every division)."""
    return DIVISION_WORDS.get(str(word or "").strip().lower(), "")


def reference(lead: dict) -> str:
    """Lead Reference: the ad campaign when there is one, else the form on the website."""
    t = lead.get("tracking") or {}
    if t.get("utm_campaign"):
        src = t.get("utm_source") or ("google" if t.get("gclid") or t.get("gbraid") or t.get("wbraid") else "")
        return _text(f"{src.title() + ': ' if src else ''}{t['utm_campaign']}", 200)
    if t.get("gclid") or t.get("gbraid") or t.get("wbraid"):
        return "Google Ads"
    return _text(f"Website: {lead.get('form') or lead.get('page') or 'enquiry form'}", 200)


def summary(lead: dict) -> str:
    """The enquiry as one readable note: what they asked for, then where it came from."""
    rows = [
        ("Looking for", lead.get("interest")), ("Project type", lead.get("project_type")),
        ("Project stage", lead.get("project_stage")), ("Timeline", lead.get("timeline")),
        ("Openings", lead.get("openings")), ("They are", lead.get("role")), ("Email", lead.get("email")),
        ("Location", lead.get("location")),
    ]
    lines = [f"{k}: {v}" for k, v in rows if v]
    if lead.get("message"):
        lines += ["", lead["message"]]
    origin = [f"Form: {lead['form']}" if lead.get("form") else "", f"Page: {lead['page']}" if lead.get("page") else ""]
    origin += [f"{k}: {v}" for k, v in (lead.get("tracking") or {}).items()]
    origin = [o for o in origin if o]
    if origin:
        lines += ["", "Website enquiry — " + " · ".join(origin)]
    return "\n".join(lines).strip()[:6000]


def requirement(lead: dict) -> str:
    return _text(" · ".join(x for x in (lead.get("interest"), lead.get("project_stage")) if x), 500)


def rate_ok(stamps: list, now: float) -> tuple[bool, list]:
    """Sliding window per key. Returns (allowed, the timestamps to keep, including this one when allowed)."""
    kept = [t for t in stamps if now - t < RATE_WINDOW]
    if len(kept) >= RATE_LIMIT:
        return False, kept
    return True, kept + [now]
