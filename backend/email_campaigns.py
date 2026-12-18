"""Email campaigns to architects, designers and builders (docs/EMAIL_CAMPAIGNS.md).

Pure helpers: who gets a campaign, the email's HTML, the words that must never go out, and how a Brevo
event changes a recipient. No database and no network here, so every rule is tested on its own
(tests/test_email_campaigns.py). server.py does the reading and writing; brevo_client.py does the sending.

What may leave the CRM in a campaign: the subject and blocks a promoter typed, plus each recipient's own
first name (and firm, as a Brevo contact attribute). Prices, landing prices, costs, margins, discounts and
cash never come from a record: there is no merge field for them, and `blocked_phrases` stops a campaign
whose typed words mention them.

Kit cards: a "kit" block shows one Published furniture kit (picture, name, flat type, range, pieces, a short
description and, only when ticked, its selling price before GST) with a button to the reader's own architect
portal link, so Brevo's click report shows which architect opened which kit. What a card may show is chosen
here from a whitelist (`email_kit`), never landing cost, margin, discount or supplier.
"""
from __future__ import annotations

import html
import re
from typing import Iterable, Optional

# Architect types that are business partners. Vendors are suppliers we buy from, not people we sell through.
PARTNER_TYPES = ("Architect", "Designer", "Builder")
SOURCES = ("architects", "customers", "leads")
BLOCK_TYPES = ("heading", "text", "image", "button", "divider", "kit")
KIT_BUTTON = "Open this kit"
KIT_NOTE_MAX = 300
KIT_DESC_MAX = 240
# The Brevo contact attribute that holds each architect's own portal link; the kit button is built from it.
PORTAL_ATTR = "MADIO_PORTAL"
MAX_BLOCKS = 30
MAX_TEXT = 4000
DEFAULT_DAILY_CAP = 300          # Brevo's free plan: 300 emails a day across the whole account

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}$")

# Typed words that must not go out to architects (his Dec 16 rule on landing prices and cash). A match
# stops the send until the words are changed; it is a guard, not proof that nothing private is in the text.
_BLOCKED = (
    ("landing price", r"landing\s*(price|cost|rate)"),
    ("cost price", r"\bcost\s*price\b|\bpurchase\s*(price|rate)\b|\bbuying\s*price\b"),
    ("margin", r"\bmargins?\b"),
    ("cash", r"\bcash\b"),
    ("dealer / net rate", r"\bnet\s*rate\b|\bdealer\s*price\b"),
)

# Brevo marketing webhook events -> what they mean for one recipient.
EVENT_STATUS = {
    "delivered": "delivered", "opened": "opened", "unique_opened": "opened", "click": "clicked",
    "hard_bounce": "bounced", "hardBounce": "bounced", "soft_bounce": "soft_bounced", "softBounce": "soft_bounced",
    "spam": "complained", "unsubscribe": "unsubscribed", "unsubscribed": "unsubscribed",
}
# How far along a recipient is; a later event never moves one backwards (a late "delivered" after a click).
_RANK = {"queued": 0, "sending": 1, "sent": 2, "soft_bounced": 3, "delivered": 4, "opened": 5, "clicked": 6,
         "bounced": 7, "unsubscribed": 8, "complained": 9, "failed": 7, "skipped": 0, "cancelled": 0}
# Events after which the address is never mailed again from the CRM.
OPT_OUT_EVENTS = {"unsubscribed", "complained", "bounced"}


def normalize_email(value) -> str:
    """Lower-case, trimmed address, or "" when it isn't one an email can go to."""
    e = str(value or "").strip().strip("<>").lower()
    return e if EMAIL_RE.match(e) and ".." not in e and len(e) <= 254 else ""


def first_name(name) -> str:
    """The first word of a person's name, for "Dear Priya". Titles are skipped ("Ar. Ravi Kumar" -> Ravi)."""
    words = [w for w in re.split(r"\s+", str(name or "").strip()) if w]
    titles = {"mr", "mrs", "ms", "dr", "ar", "er", "sri", "smt", "shri", "prof", "m/s"}
    for w in words:
        if w.lower().rstrip(".") not in titles:
            return w[:40].title() if w.isupper() or w.islower() else w[:40]
    return ""


def clean_audience(audience: Optional[dict]) -> dict:
    """The saved audience filter, with only known keys and values."""
    a = audience or {}
    sources = [s for s in (a.get("sources") or ["architects"]) if s in SOURCES] or ["architects"]
    types = [t for t in (a.get("types") or list(PARTNER_TYPES)) if t in PARTNER_TYPES] or list(PARTNER_TYPES)
    locations = [str(x).strip()[:60] for x in (a.get("locations") or []) if str(x).strip()][:20]
    divisions = [str(x).strip()[:30] for x in (a.get("divisions") or []) if str(x).strip()][:5]
    lead_stages = [str(x).strip()[:30] for x in (a.get("lead_stages") or []) if str(x).strip()][:10]
    return {"sources": sources, "types": types, "locations": locations, "divisions": divisions,
            "lead_stages": lead_stages}


def _match_location(row_location: str, wanted: list) -> bool:
    if not wanted:
        return True
    loc = (row_location or "").lower()
    return any(w.lower() in loc for w in wanted)


def shape_recipients(rows_by_source: dict, audience: dict, opted_out: Iterable[str],
                     allow_customers: bool) -> tuple[list, dict]:
    """Turn architect / customer / lead rows into one list of recipients, one per address.

    rows_by_source: {"architects": [...], "customers": [...], "leads": [...]} as read from the database.
    Returns (recipients, skipped) where skipped counts why rows were left out, so the screen can say so.
    Customers and leads are left out unless `allow_customers` is on: an architect is a business partner,
    a customer or lead gets marketing email only once MADIO decides it has their OK.
    """
    a = clean_audience(audience)
    out_set = {normalize_email(e) for e in opted_out}
    seen: set = set()
    recipients: list = []
    skipped = {"no_email": 0, "bad_email": 0, "opted_out": 0, "duplicate": 0, "not_partner": 0,
               "needs_permission": 0, "other_location": 0}
    for source in a["sources"]:
        rows = rows_by_source.get(source) or []
        if source in ("customers", "leads") and not allow_customers:
            skipped["needs_permission"] += len(rows)
            continue
        for r in rows:
            if source == "architects" and (r.get("type") or "Architect") not in a["types"]:
                skipped["not_partner"] += 1
                continue
            if not _match_location(r.get("location") or r.get("city") or "", a["locations"]):
                skipped["other_location"] += 1
                continue
            raw = (r.get("email") or "").strip()
            if not raw:
                skipped["no_email"] += 1
                continue
            email = normalize_email(raw)
            if not email:
                skipped["bad_email"] += 1
                continue
            if email in out_set:
                skipped["opted_out"] += 1
                continue
            if email in seen:
                skipped["duplicate"] += 1
                continue
            seen.add(email)
            recipients.append({
                "email": email, "name": (r.get("name") or "")[:120], "first_name": first_name(r.get("name")),
                "firm": (r.get("firm") or "")[:120] if source == "architects" else "",
                "source": source, "ref_id": r.get("id", ""),
                "type": (r.get("type") or "Architect") if source == "architects" else source[:-1],
            })
    return recipients, skipped


def clean_blocks(blocks) -> list:
    """Keep only known block types with bounded text and https links."""
    out = []
    for b in (blocks or [])[:MAX_BLOCKS]:
        if not isinstance(b, dict) or b.get("type") not in BLOCK_TYPES:
            continue
        t = b["type"]
        item = {"type": t}
        if t in ("heading", "text"):
            item["text"] = str(b.get("text") or "")[:MAX_TEXT]
        if t == "image":
            item["url"] = safe_url(b.get("url"))
            item["alt"] = str(b.get("alt") or "")[:200]
            item["link"] = safe_url(b.get("link"))
        if t == "button":
            item["label"] = str(b.get("label") or "")[:60]
            item["url"] = safe_url(b.get("url"))
        if t == "kit":
            kid = str(b.get("kit_id") or "").strip()
            item["kit_id"] = kid[:64] if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", kid) else ""
            item["label"] = str(b.get("label") or "").strip()[:60] or KIT_BUTTON
            item["note"] = str(b.get("note") or "")[:KIT_NOTE_MAX]
            item["show_price"] = bool(b.get("show_price"))
        out.append(item)
    return out


def safe_url(value) -> str:
    u = str(value or "").strip()
    return u[:1000] if re.match(r"^https://[A-Za-z0-9.-]+(?:[:/?#][^\s\"'<>]*)?$", u) else ""


def blocked_phrases(subject: str, preview_text: str, blocks: list) -> list:
    """Which of the private topics the typed words mention (empty when none)."""
    text = " ".join([subject or "", preview_text or ""] + [
        " ".join(str(b.get(k) or "") for k in ("text", "label", "alt", "note")) for b in blocks or []]).lower()
    return [label for label, pattern in _BLOCKED if re.search(pattern, text)]


def kit_ids(campaign: dict) -> list:
    """The kits a campaign's kit cards show, in order, once each."""
    return list(dict.fromkeys(b["kit_id"] for b in campaign.get("blocks") or []
                              if b.get("type") == "kit" and b.get("kit_id")))


def has_kits(campaign: dict) -> bool:
    return any(b.get("type") == "kit" for b in campaign.get("blocks") or [])


def problems(campaign: dict, kits: Optional[dict] = None, portal_base: Optional[str] = None) -> list:
    """What stops a campaign from being sent, in plain words (empty when it can go). `kits` is what
    `email_kit` made for each Published kit (None when not looked up); `portal_base` is the CRM's web
    address that portal links start with (None when not checked)."""
    issues = []
    if not (campaign.get("subject") or "").strip():
        issues.append("Add a subject.")
    blocks = campaign.get("blocks") or []
    if not any((b.get("text") or "").strip() for b in blocks if b.get("type") in ("heading", "text")):
        issues.append("Add some text to the email.")
    if has_kits(campaign):
        if any(b.get("type") == "kit" and not b.get("kit_id") for b in blocks):
            issues.append("Pick the kit for each kit card.")
        elif kits is not None and any(k not in kits for k in kit_ids(campaign)):
            issues.append("A kit card's kit isn't published any more; pick another.")
        if clean_audience(campaign.get("audience")).get("sources") != ["architects"]:
            issues.append("Kit cards open each architect's own portal link, so send them to architects and "
                          "partners only (untick customers and leads).")
        if portal_base is not None and not portal_base:
            issues.append("The CRM's web address (PUBLIC_APP_URL) isn't set on the server, so kit buttons "
                          "have nowhere to go.")
    for b in blocks:
        if b.get("type") == "image" and not b.get("url"):
            issues.append("A picture needs an https link.")
        if b.get("type") == "button" and (not b.get("url") or not (b.get("label") or "").strip()):
            issues.append("A button needs a label and an https link.")
    found = blocked_phrases(campaign.get("subject", ""), campaign.get("preview_text", ""), blocks)
    if found:
        issues.append("Take out words about " + ", ".join(found) + " (these stay inside MADIO).")
    return issues


def _para(text: str) -> str:
    """Typed text -> escaped HTML paragraphs; blank lines split paragraphs, single newlines become <br>."""
    parts = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    return "".join(
        '<p style="margin:0 0 14px;font-size:15px;line-height:1.6;color:#333">'
        + html.escape(p).replace("\n", "<br>") + "</p>" for p in parts)


def render_html(campaign: dict, *, company: str = "MADIO", footer_address: str = "",
                preview_name: Optional[str] = None, for_test: bool = False, kits: Optional[dict] = None,
                portal_link: str = "") -> str:
    """The email's HTML. With `preview_name` set, the greeting uses that name (the CRM's preview);
    otherwise it is Brevo's own contact field so each architect sees their own first name.
    Kit cards come from `kits` (kit id -> `email_kit`); a card whose kit is missing is left out. Their
    button goes to `portal_link` in a preview or test, else to each contact's own MADIO_PORTAL attribute."""
    if preview_name is not None:
        who = html.escape(preview_name or "there")
    else:
        who = "{{ contact.FIRSTNAME | default : \"there\" }}"
    greeting = (campaign.get("greeting") or "Dear").strip()[:30]
    rows = []
    if campaign.get("show_greeting", True):
        rows.append(f'<p style="margin:0 0 14px;font-size:15px;color:#333">{html.escape(greeting)} {who},</p>')
    for b in campaign.get("blocks") or []:
        t = b.get("type")
        if t == "heading":
            rows.append('<h2 style="margin:8px 0 12px;font-size:20px;line-height:1.3;color:#1f1f1f">'
                        + html.escape(b.get("text", "")) + "</h2>")
        elif t == "text":
            rows.append(_para(b.get("text", "")))
        elif t == "image" and b.get("url"):
            img = (f'<img src="{html.escape(b["url"], quote=True)}" alt="{html.escape(b.get("alt", ""), quote=True)}" '
                   'width="560" style="display:block;width:100%;max-width:560px;height:auto;border:0;margin:0 0 14px">')
            if b.get("link"):
                img = f'<a href="{html.escape(b["link"], quote=True)}">{img}</a>'
            rows.append(img)
        elif t == "button" and b.get("url"):
            rows.append('<p style="margin:6px 0 18px"><a href="' + html.escape(b["url"], quote=True)
                        + '" style="display:inline-block;background:#8a6d3b;color:#ffffff;text-decoration:none;'
                        'padding:11px 22px;border-radius:6px;font-size:15px">'
                        + html.escape(b.get("label", "")) + "</a></p>")
        elif t == "divider":
            rows.append('<hr style="border:0;border-top:1px solid #e5e0d8;margin:18px 0">')
        elif t == "kit" and (kits or {}).get(b.get("kit_id")):
            if preview_name is not None or for_test:
                href = (portal_link + "?kit=" + b["kit_id"]) if portal_link else "#"
            else:
                href = "{{ contact.%s }}?kit=%s" % (PORTAL_ATTR, b["kit_id"])
            rows.append(kit_card_html(kits[b["kit_id"]], href=href, label=b.get("label") or KIT_BUTTON,
                                      note=b.get("note") or "", show_price=bool(b.get("show_price"))))
    unsub = "#" if (for_test or preview_name is not None) else "{{ unsubscribe }}"
    footer = (f'<p style="margin:0;font-size:12px;color:#888;line-height:1.5">{html.escape(company)}'
              + (f"<br>{html.escape(footer_address)}" if footer_address else "")
              + '<br>You get this because you work with us on projects. '
              f'<a href="{unsub}" style="color:#888">Unsubscribe</a></p>')
    preheader = html.escape(campaign.get("preview_text") or "")
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        '<body style="margin:0;padding:0;background:#f6f3ee">'
        f'<div style="display:none;max-height:0;overflow:hidden">{preheader}</div>'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f6f3ee">'
        '<tr><td align="center" style="padding:24px 12px">'
        '<table role="presentation" width="600" cellpadding="0" cellspacing="0" '
        'style="max-width:600px;width:100%;background:#ffffff;border-radius:8px">'
        '<tr><td style="padding:28px 20px;font-family:Arial,Helvetica,sans-serif">'
        + "".join(rows) +
        '</td></tr><tr><td style="padding:16px 20px 24px;font-family:Arial,Helvetica,sans-serif;'
        'border-top:1px solid #eee">' + footer + "</td></tr></table></td></tr></table></body></html>")


def email_kit(kit: dict, card: Optional[dict], picture_url: str) -> dict:
    """What a kit card may show, from a WHITELIST: a field added to kits later never reaches an email by
    accident. `card` must already have been through studio_kits.strip_cost; only its selling price is kept."""
    desc = re.sub(r"\s+", " ", str(kit.get("description") or "")).strip()
    if len(desc) > KIT_DESC_MAX:
        desc = desc[:KIT_DESC_MAX].rsplit(" ", 1)[0] + "…"
    price = (card or {}).get("price")
    return {"id": str(kit.get("id") or ""), "code": str(kit.get("code") or "")[:40],
            "name": str(kit.get("name") or "")[:120], "flat_type": str(kit.get("flat_type") or "")[:20],
            "range": str(kit.get("range") or "")[:20], "description": desc,
            "pieces": int((card or {}).get("pieces") or 0),
            "price": round(float(price), 0) if isinstance(price, (int, float)) and price > 0 else None,
            "picture_url": picture_url if (picture_url or "").startswith(("https://", "data:image/")) else ""}


def inr(amount) -> str:
    """Indian grouping: 525000 -> ₹5,25,000."""
    n = int(round(float(amount or 0)))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = ",".join(re.findall(r"\d{1,2}(?=(?:\d{2})*$)", head))
        s = head + "," + tail
    return ("-" if n < 0 else "") + "₹" + s


def kit_card_html(kit: dict, *, href: str, label: str, note: str = "", show_price: bool = False) -> str:
    """One kit card: picture, name, facts line, description, a note typed for this campaign, the button."""
    e = lambda v: html.escape(str(v or ""), quote=True)  # noqa: E731
    facts = " · ".join(x for x in (kit.get("flat_type"), kit.get("range") and f"{kit['range']} range",
                                   kit.get("pieces") and f"{kit['pieces']} pieces") if x)
    parts = ['<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
             'style="border:1px solid #e5e0d8;border-radius:8px;margin:6px 0 18px;border-collapse:separate">']
    if kit.get("picture_url"):
        parts.append(f'<tr><td style="padding:0"><a href="{e(href)}"><img src="{e(kit["picture_url"])}" '
                     f'alt="{e(kit.get("name"))}" width="558" style="display:block;width:100%;max-width:558px;'
                     'height:auto;border:0;border-radius:8px 8px 0 0"></a></td></tr>')
    body = [f'<h3 style="margin:0 0 4px;font-size:18px;line-height:1.3;color:#1f1f1f">{e(kit.get("name"))}</h3>']
    if facts:
        body.append(f'<p style="margin:0 0 10px;font-size:13px;color:#8a6d3b">{e(facts)}</p>')
    if kit.get("description"):
        body.append(f'<p style="margin:0 0 10px;font-size:14px;line-height:1.5;color:#444">{e(kit["description"])}</p>')
    if note.strip():
        body.append(_para(note))
    if show_price and kit.get("price"):
        body.append(f'<p style="margin:0 0 12px;font-size:15px;color:#1f1f1f"><b>{e(inr(kit["price"]))}</b> + GST</p>')
    body.append(f'<p style="margin:4px 0 0"><a href="{e(href)}" style="display:inline-block;background:#8a6d3b;'
                'color:#ffffff;text-decoration:none;padding:10px 20px;border-radius:6px;font-size:15px">'
                f'{e(label)}</a></p>')
    parts.append('<tr><td style="padding:16px 18px;font-family:Arial,Helvetica,sans-serif">' + "".join(body)
                 + "</td></tr></table>")
    return "".join(parts)


def apply_event(current: str, event: str) -> Optional[str]:
    """The recipient status after a Brevo event, or None when the event changes nothing."""
    new = EVENT_STATUS.get(event or "")
    if not new:
        return None
    return new if _RANK.get(new, 0) > _RANK.get(current or "queued", 0) else None


def summarize(recipients: Iterable[dict]) -> dict:
    """Counts for the campaign card. "opened" includes clicked (a click is an open)."""
    c = {"total": 0, "queued": 0, "sent": 0, "delivered": 0, "opened": 0, "clicked": 0, "bounced": 0,
         "unsubscribed": 0, "complained": 0, "failed": 0, "cancelled": 0}
    for r in recipients:
        s = r.get("status") or "queued"
        c["total"] += 1
        if s in ("queued", "cancelled", "failed"):
            c[s] += 1
            continue
        if s == "sending":
            c["queued"] += 1
            continue
        c["sent"] += 1
        if s in ("delivered", "opened", "clicked", "unsubscribed", "complained"):
            c["delivered"] += 1
        if s in ("opened", "clicked"):
            c["opened"] += 1
        if s == "clicked":
            c["clicked"] += 1
        if s in ("bounced", "soft_bounced"):
            c["bounced"] += 1
        if s in ("unsubscribed", "complained"):
            c[s] += 1
    return c


def remaining_today(cap: int, sent_today: int) -> int:
    return max(0, int(cap or 0) - int(sent_today or 0))
