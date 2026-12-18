"""Website enquiries into leads (docs/WEB_ENQUIRIES.md). Pure rules; server.py does the database work.

The company website posts its enquiry form to POST /api/public/web-enquiry/{key}, as JSON or as an ordinary
form post (application/x-www-form-urlencoded, which a browser can send to another site without a CORS check).
A field the site's visitors can't see ("website" / "company_url") catches bots: a filled one is dropped quietly.
"""
import re
import secrets
import time
from collections import deque
from typing import Optional
from urllib.parse import parse_qs

SETTINGS_KEY = "web_enquiries"
HONEYPOTS = ("website", "company_url", "hp")
TRACKING = ("utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "gclid", "fbclid")
SKIP_IN_NOTE = {"name", "phone", "email", "subject", "interestedIn", "interested_in", "message", "source", "page",
                "landingPage", *HONEYPOTS, *TRACKING}
MAX_FIELD = 2000
MAX_FIELDS = 40


class WebEnquiryError(ValueError):
    pass


def new_key() -> str:
    return secrets.token_urlsafe(24)


def parse_body(raw: bytes, content_type: str) -> dict:
    """The posted fields as {name: value}, from JSON or a form post. Anything else is an empty dict."""
    text = (raw or b"")[:64_000].decode("utf-8", "replace")
    if "json" in (content_type or "").lower():
        import json
        try:
            data = json.loads(text or "{}")
        except ValueError:
            return {}
        return {str(k): v for k, v in data.items()} if isinstance(data, dict) else {}
    return {k: v[0] for k, v in parse_qs(text, keep_blank_values=True).items() if v}


def _s(v, n: int = MAX_FIELD) -> str:
    if isinstance(v, (list, tuple)):
        v = ", ".join(str(x) for x in v)
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v if v is not None else "")).strip()[:n]


def clean_phone(value) -> str:
    """A 10-digit Indian mobile, from +91 / 0 / spaces / dashes. "" when it isn't one."""
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if re.fullmatch(r"[6-9]\d{9}", digits) else ""


def is_bot(fields: dict) -> bool:
    return any(_s(fields.get(k)) for k in HONEYPOTS)


def division_for(text: str, divisions: list, default: str = "") -> str:
    """The company division an "interested in" / subject text points to, by name or slug, else `default`."""
    t = (text or "").lower()
    if t:
        for d in divisions or ():
            for name in (d.get("slug"), d.get("name")):
                n = str(name or "").strip().lower()
                if n and (n in t or t in n):
                    return str(d.get("slug") or d.get("name"))
        hints = (("door", "window"), ("plaster", "paint", "map", "texture"), ("furniture", "sofa", "bed", "dining"))
        for words in hints:
            if any(w in t for w in words):
                for d in divisions or ():
                    n = f"{d.get('slug', '')} {d.get('name', '')}".lower()
                    if any(w in n for w in words):
                        return str(d.get("slug") or d.get("name"))
    return default


def clean(fields: dict) -> dict:
    """The enquiry, or WebEnquiryError with a reason a person can read."""
    if not isinstance(fields, dict):
        raise WebEnquiryError("Send the form's fields")
    name = _s(fields.get("name"), 120)
    phone = clean_phone(fields.get("phone"))
    email = _s(fields.get("email"), 200)
    if not name:
        raise WebEnquiryError("A name is needed")
    if not phone:
        raise WebEnquiryError("A 10-digit mobile number is needed")
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        email = ""
    extra = []
    for k, v in list(fields.items())[:MAX_FIELDS]:
        if k in SKIP_IN_NOTE:
            continue
        val = _s(v, 300)
        if val:
            extra.append((_s(k, 60), val))
    return {
        "name": name, "phone": phone, "email": email,
        "subject": _s(fields.get("subject"), 200),
        "interested_in": _s(fields.get("interestedIn") or fields.get("interested_in"), 200),
        "message": _s(fields.get("message")),
        "source_page": _s(fields.get("page") or fields.get("landingPage"), 300),
        "form": _s(fields.get("source"), 80),
        "tracking": {k: _s(fields[k], 200) for k in TRACKING if _s(fields.get(k))},
        "extra": extra,
    }


def note_text(f: dict) -> str:
    """What the lead's log and remarks say about the enquiry."""
    lines = [f"Website enquiry{': ' + f['subject'] if f.get('subject') else ''}"]
    if f.get("interested_in"):
        lines.append(f"Interested in: {f['interested_in']}")
    if f.get("email"):
        lines.append(f"Email: {f['email']}")
    lines += [f"{k}: {v}" for k, v in f.get("extra") or ()]
    if f.get("message"):
        lines += ["", f["message"]]
    if f.get("source_page"):
        lines.append(f"Page: {f['source_page']}")
    if f.get("tracking"):
        lines.append("Ad: " + ", ".join(f"{k}={v}" for k, v in f["tracking"].items()))
    return "\n".join(lines)[:4000]


def clean_settings(payload: dict, current: Optional[dict] = None) -> dict:
    cur = dict(current or {})
    out = {"enabled": bool((payload or {}).get("enabled", cur.get("enabled", False))),
           "assign_to": _s((payload or {}).get("assign_to", cur.get("assign_to", "")), 120),
           "default_division": _s((payload or {}).get("default_division", cur.get("default_division", "")), 80),
           "token": cur.get("token") or ""}
    if (payload or {}).get("new_key") or not out["token"]:
        out["token"] = new_key()
    return out


class RateLimit:
    """At most `limit` enquiries per address in `window` seconds (in memory; enough for a form's abuse)."""

    def __init__(self, limit: int = 5, window: float = 600):
        self.limit, self.window, self.seen = limit, window, {}

    def allow(self, who: str, now: Optional[float] = None) -> bool:
        now = time.monotonic() if now is None else now
        q = self.seen.setdefault(who or "?", deque())
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        if len(self.seen) > 5000:                       # forget idle addresses
            for k in [k for k, v in self.seen.items() if not v or now - v[-1] > self.window]:
                self.seen.pop(k, None)
        return True
