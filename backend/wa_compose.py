"""WhatsApp composer and quotation links (docs/WHATSAPP.md "Composer and quotation links").

Pure: no DB, no FastAPI. The routes in server.py ("WhatsApp composer" block) fetch the record and the company's
saved messages; this module holds the ready messages, fills in their fields, and decides what a share link may do.

Works without a WhatsApp Business account: staff send from their own WhatsApp (a wa.me link with the text filled
in), and the CRM writes what was sent on the record's timeline.
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

RECORD_TYPES = ("lead", "quote", "customer", "sale")
MAX_TEMPLATES = 40
MAX_TEXT = 1000
SHARE_DAYS = 60                       # how long a quotation link keeps working
VIEW_LOG_GAP_HOURS = 12               # an open is written on the timeline at most this often per link

# The fields a message can use, with what they stand for (shown to the admin editing the messages).
FIELDS = {
    "first_name": "Customer's first name",
    "name": "Customer's full name",
    "staff": "Your name",
    "company": "The record's division as the customer knows it (Madio Doors & Windows, MAP …); the company "
               "name when the record has no division",
    "group": "The company's own name, whatever the division",
    "division": "Division (Furniture, MAP, Doors & Windows)",
    "quote_no": "Quotation number",
    "amount": "Quotation total",
    "valid_until": "Quotation valid until",
    "link": "Link that opens the quotation PDF",
    "order_no": "Sales order number",
    "items": "What the quotation or order is for, by name and quantity (never prices)",
    "delivery": "Where the order's delivery stands (Dispatched, Delivered …)",
}

# The most products named in {items}; the rest are counted ("and 3 more").
ITEMS_SHOWN = 4

DEFAULT_TEMPLATES = [
    {"id": "quote", "name": "Send quotation", "for": ["quote"],
     "text": "Hi {first_name}, thank you for your time with {company}. Your quotation {quote_no} "
             "for ₹{amount} is here:\n{link}\n\nIt covers {items}. It is valid until {valid_until}. Happy to walk you through it "
             "or make changes.\n– {staff}, {company}"},
    {"id": "quote-follow-up", "name": "Quotation follow-up", "for": ["quote"],
     "text": "Hi {first_name}, did you get a chance to look at quotation {quote_no}?\n{link}\n\n"
             "Let me know if you'd like any changes, or a good time to talk.\n– {staff}, {company}"},
    {"id": "follow-up", "name": "Follow-up", "for": ["lead", "customer"],
     "text": "Hi {first_name}, this is {staff} from {company}. Just checking in on your {division} "
             "requirement. When would be a good time to talk?"},
    {"id": "thank-you", "name": "Thank you for visiting", "for": ["lead", "customer"],
     "text": "Hi {first_name}, thank you for visiting {company} today. It was a pleasure meeting you. "
             "I'll share the details we discussed shortly.\n– {staff}"},
    {"id": "order-confirmed", "name": "Order confirmed", "for": ["sale"],
     "text": "Hi {first_name}, thank you for your order with {company}. Your order {order_no} is confirmed. "
             "It covers {items}. Order value: ₹{amount}.\n\nWe'll keep you posted on production and delivery.\n– {staff}, {company}"},
    {"id": "order-update", "name": "Delivery update", "for": ["sale"],
     "text": "Hi {first_name}, this is {staff} from {company} about your order {order_no}. Right now {delivery}. "
             "Please share a convenient time for delivery and installation."},
    {"id": "payment-reminder", "name": "Payment reminder", "for": ["quote", "customer", "sale"],
     "text": "Hi {first_name}, a gentle reminder about the pending payment on your order with {company}. "
             "Please let us know once it's done, or if you have any questions.\n– {staff}"},
    {"id": "site-visit", "name": "Site visit", "for": ["lead", "quote", "customer", "sale"],
     "text": "Hi {first_name}, our team would like to visit your site to take measurements. Could you share "
             "a convenient day and time, and the site location?\n– {staff}, {company}"},
]


# How a division reads inside a sentence ("your Doors & Windows requirement", not "your D&W requirement").
DIVISION_WORDS = {"D&W": "Doors & Windows"}


def division_word(division: Any) -> str:
    d = _s(division)
    return DIVISION_WORDS.get(d, d)


def brand_name(division: Any, profile_divisions: Any = None, preset_names: dict | None = None,
               company: Any = "") -> str:
    """The name a message is signed with: the record's division as the company named it in Business Settings
    (Madio Doors & Windows), else the division's quotation preset name, else the company's own name. A record
    with no division, or one the company hasn't set up, is signed with the company's name: never another
    division's."""
    d = _s(division)
    if d:
        for row in profile_divisions or []:
            if isinstance(row, dict) and _s(row.get("slug")) == d and _s(row.get("name")):
                return _s(row.get("name"))
        if _s((preset_names or {}).get(d)):
            return _s(preset_names[d])
    return _s(company)


class ComposeError(ValueError):
    """A message list or a send that can't be accepted; the text is shown to the person."""


def _s(v: Any) -> str:
    return str(v if v is not None else "").strip()


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "message"


def clean_templates(rows: Any) -> list:
    """The company's saved messages, checked: each needs a name and text; `for` limited to RECORD_TYPES (empty =
    every record); ids unique. Raises ComposeError with a message the admin can act on."""
    if not isinstance(rows, list):
        raise ComposeError("Send the messages as a list.")
    if len(rows) > MAX_TEMPLATES:
        raise ComposeError(f"Keep it to {MAX_TEMPLATES} messages or fewer.")
    out, seen = [], set()
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            raise ComposeError(f"Message {i} isn't valid.")
        name, text = _s(r.get("name"))[:60], _s(r.get("text"))
        if not name:
            raise ComposeError(f"Message {i} needs a name.")
        if not text:
            raise ComposeError(f"“{name}” has no text.")
        if len(text) > MAX_TEXT:
            raise ComposeError(f"“{name}” is too long (keep it under {MAX_TEXT} characters).")
        unknown = sorted(set(re.findall(r"\{(\w+)\}", text)) - set(FIELDS))
        if unknown:
            raise ComposeError(f"“{name}” uses {', '.join('{' + u + '}' for u in unknown)}, which the CRM can't "
                               f"fill in. Use one of: {', '.join('{' + f + '}' for f in FIELDS)}.")
        kinds = r.get("for") or []
        if not isinstance(kinds, list) or any(k not in RECORD_TYPES for k in kinds):
            raise ComposeError(f"“{name}”: pick where it's used from leads, quotations, customers and sales orders.")
        rid = _slug(_s(r.get("id")) or name)
        base, n = rid, 2
        while rid in seen:
            rid, n = f"{base}-{n}", n + 1
        seen.add(rid)
        out.append({"id": rid, "name": name, "for": [k for k in RECORD_TYPES if k in kinds], "text": text})
    return out


def templates_for(saved: Any, record_type: str) -> list:
    """The messages offered on a record: the company's own list when it has saved one, else the defaults."""
    rows = saved if isinstance(saved, list) and saved else DEFAULT_TEMPLATES
    out = [dict(t) for t in rows if not t.get("for") or record_type in t["for"]]
    if not out and rows is not DEFAULT_TEMPLATES:
        # A list saved before this kind of record had messages (sales orders came later): its defaults, not nothing.
        out = [dict(t) for t in DEFAULT_TEMPLATES if not t.get("for") or record_type in t["for"]]
    return out


def money_text(v: Any) -> str:
    """Rupee amount the Indian way, whole rupees: 1,25,000."""
    try:
        n = int(round(float(v or 0)))
    except (TypeError, ValueError):
        return "0"
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + groups + [tail])
    return ("-" if n < 0 else "") + s


def first_name(name: Any) -> str:
    words = [w for w in re.split(r"\s+", _s(name)) if w]
    titles = {"mr", "mr.", "mrs", "mrs.", "ms", "ms.", "dr", "dr.", "sri", "smt", "smt.", "shri"}
    while len(words) > 1 and words[0].lower() in titles:
        words = words[1:]
    return words[0] if words else "there"


def fill(text: str, values: dict) -> str:
    """Put the record's values into a message. A sentence whose field has no value (a quotation with no validity,
    a lead with no division) is left out rather than sent half-empty; {field} is never shown to a customer."""
    def empty(part: str) -> bool:
        return any(f in FIELDS and not _s(values.get(f)) for f in re.findall(r"\{(\w+)\}", part))

    lines = []
    for line in (text or "").split("\n"):
        if not empty(line):
            lines.append(line)
            continue
        kept = [p for p in re.split(r"(?<=[.!?])\s+", line) if not empty(p)]
        if kept:
            lines.append(" ".join(kept))
    out = re.sub(r"\{(\w+)\}", lambda m: _s(values.get(m.group(1))) if m.group(1) in FIELDS else m.group(0),
                 "\n".join(lines))
    out = re.sub(r"[ \t]+\n", "\n", out)
    return re.sub(r"\n{3,}", "\n\n", out).strip()


def items_text(lines: Any, shown: int = ITEMS_SHOWN) -> str:
    """'ZZ Sofa, 2 × Dining chair and 3 more' from quotation or order lines: names and quantities only. Prices,
    rates, landing costs and any cash split are never read here, so a message can't carry them."""
    names = []
    for ln in lines or []:
        if not isinstance(ln, dict) or ln.get("is_heading") or ln.get("type") == "heading":
            continue
        name = _s(ln.get("product_name") or ln.get("item_name") or ln.get("name") or ln.get("description"))
        name = re.sub(r"\s+", " ", name.split("\n")[0])[:60].strip()
        if not name:
            continue
        try:
            qty = float(ln.get("qty") or ln.get("quantity") or 1)
        except (TypeError, ValueError):
            qty = 1
        q = int(qty) if qty == int(qty) else round(qty, 2)
        names.append(f"{q} × {name}" if qty and qty != 1 else name)
    if not names:
        return ""
    head, rest = names[:shown], len(names) - shown
    if rest > 0:
        return f"{', '.join(head)} and {rest} more"
    return head[0] if len(head) == 1 else f"{', '.join(head[:-1])} and {head[-1]}"


def delivery_text(sale: dict) -> str:
    """Where an order stands, as part of a sentence for the customer ("it has been dispatched"): its delivery status
    from the challans, else the fulfilment roll-up of its lines. "" when neither says."""
    d = _s(sale.get("delivery_status")).lower()
    words = {"partly dispatched": "part of it has been dispatched", "dispatched": "it has been dispatched",
             "partly delivered": "part of it has been delivered", "delivered": "it has been delivered"}
    if d in words:
        return words[d]
    f = _s(sale.get("fulfilment_status"))
    return {"awaiting_procurement": "it is being prepared", "partially_ready": "part of it is ready",
            "ready_for_dispatch": "it is ready for dispatch", "dispatched": "it has been dispatched",
            "installed": "it has been installed"}.get(f, "")


def valid_until(quote: dict) -> str:
    """'15 Dec 2026' from the quotation's date + validity_days, "" when it has neither."""
    try:
        start = datetime.strptime(_s(quote.get("date"))[:10], "%Y-%m-%d")
        days = int(quote.get("validity_days") or 0)
    except (TypeError, ValueError):
        return ""
    return (start + timedelta(days=days)).strftime("%d %b %Y") if days > 0 else ""


def phone_parts(record: dict) -> dict:
    """{phone, phone_country_code} to message: a lead's own WhatsApp number first, then its phone."""
    phone = re.sub(r"\D", "", _s(record.get("whatsapp")) or _s(record.get("phone")))
    code = _s(record.get("phone_country_code")) or "+91"
    if _s(record.get("whatsapp")):
        code = "+91" if len(phone) == 10 else code
    return {"phone": phone, "phone_country_code": code}


def wa_number(phone: Any, code: Any = "+91") -> str:
    """Digits for wa.me: an Indian 10-digit mobile gets 91; other codes are put in front of the number as typed.
    "" when there's no usable number."""
    digits = re.sub(r"\D", "", _s(phone))
    cc = re.sub(r"\D", "", _s(code)) or "91"
    if cc == "91":
        if len(digits) == 12 and digits.startswith("91"):
            digits = digits[2:]
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        return "91" + digits if re.fullmatch(r"[6-9]\d{9}", digits) else ""
    if digits.startswith(cc) and len(digits) > len(cc) + 5:
        digits = digits[len(cc):]
    return cc + digits if 6 <= len(digits) <= 14 else ""


# ---------- Quotation links ----------

def new_token() -> str:
    # URL-safe and unguessable: it is the whole credential for the link.
    return "qt_" + secrets.token_urlsafe(24)


def share_expiry(now: datetime | None = None, days: int = SHARE_DAYS) -> str:
    now = now or datetime.now(timezone.utc)
    return (now + timedelta(days=days)).isoformat()


def share_state(share: dict, now: datetime | None = None) -> str:
    """"active" | "stopped" | "expired"."""
    if share.get("revoked"):
        return "stopped"
    until = _s(share.get("expires_at"))
    if until:
        try:
            if datetime.fromisoformat(until) <= (now or datetime.now(timezone.utc)):
                return "expired"
        except ValueError:
            return "expired"
    return "active"


def reusable_share(shares: Iterable[dict], version: int, now: datetime | None = None) -> dict | None:
    """The newest link to this version of the quotation that still works, so composing again doesn't make another."""
    for s in sorted(shares or [], key=lambda s: _s(s.get("created_at")), reverse=True):
        if int(s.get("version") or 1) == int(version) and share_state(s, now) == "active":
            return s
    return None


def should_log_view(share: dict, now: datetime | None = None) -> bool:
    """True when this open goes on the quotation's timeline: the first one, then at most every VIEW_LOG_GAP_HOURS."""
    last = _s(share.get("last_logged_view_at"))
    if not last:
        return True
    try:
        return (now or datetime.now(timezone.utc)) - datetime.fromisoformat(last) >= timedelta(hours=VIEW_LOG_GAP_HOURS)
    except ValueError:
        return True


def share_out(share: dict, now: datetime | None = None) -> dict:
    """A link as the screens see it (never the tenant)."""
    return {"id": share.get("id"), "token": share.get("token"), "path": f"/q/{share.get('token')}",
            "quote_id": share.get("quote_id"), "version": int(share.get("version") or 1),
            "state": share_state(share, now), "expires_at": share.get("expires_at", ""),
            "views": int(share.get("views") or 0), "last_viewed_at": share.get("last_viewed_at", ""),
            "created_by": share.get("created_by", ""), "created_at": share.get("created_at", "")}


def link_base(origin: Any) -> str:
    """The app's address the link starts with, from the browser (`https://crm.madio.in`): only http(s) host[:port],
    nothing after it. "" when it isn't one."""
    m = re.fullmatch(r"(https?://[A-Za-z0-9.-]+(?::\d{2,5})?)/?", _s(origin))
    return m.group(1) if m else ""


def log_text(phone_display: str, text: str, template_name: str = "") -> str:
    """What goes on the record's timeline for a message sent from the composer."""
    head = f"WhatsApp to {phone_display}" + (f" ({template_name})" if template_name else "")
    body = _s(text)
    if len(body) > 400:
        body = body[:400].rstrip() + "…"
    return f"{head}: {body}" if body else head
