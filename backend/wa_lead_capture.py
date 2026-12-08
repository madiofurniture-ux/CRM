"""WhatsApp → lead capture (docs/WHATSAPP.md "Leads from WhatsApp"), Salesforce web-to-lead style.

Three ways a WhatsApp chat becomes a lead, all through the same conversion as the Inbox's Make lead:

* every new chat: the first message from a number the CRM doesn't know (no customer, no lead) makes a lead;
* the lead tag: putting the company's lead tag (default ``lead``) on a chat, by hand or by an auto-reply rule;
* a contact card: a staff member on the company's list shares a customer's contact (WhatsApp → Share contact) with
  the business number; each number on the card becomes a lead handled by that staff member.

A forwarded *message* can't do this: WhatsApp doesn't tell the business who first wrote a forwarded message, only who
forwarded it. A contact card carries the number itself. This module holds the pure rules; server.py does the writing.
"""
from __future__ import annotations

from typing import Any

import wa_business as wab

DEFAULT_TAG = "lead"
MAX_FORWARDERS = 30
MAX_CARDS = 10            # contacts read from one message


class CaptureError(ValueError):
    """Settings that can't be saved; the text is shown to the person."""


def _s(v: Any) -> str:
    return str(v if v is not None else "").strip()


def clean_settings(raw: Any) -> dict:
    """The company's lead-capture settings, checked. Raises CaptureError."""
    p = raw if isinstance(raw, dict) else {}
    forwarders, seen = [], set()
    rows = p.get("forwarders") or []
    if not isinstance(rows, list):
        raise CaptureError("Send the staff numbers as a list.")
    if len(rows) > MAX_FORWARDERS:
        raise CaptureError(f"Keep it to {MAX_FORWARDERS} staff numbers or fewer.")
    for i, r in enumerate(rows, 1):
        r = r if isinstance(r, dict) else {}
        name, phone = _s(r.get("name"))[:80], _s(r.get("phone"))
        if not name and not phone:
            continue
        key = wab.phone_key(phone, _s(r.get("phone_country_code")) or "+91")
        if not key:
            raise CaptureError(f"Staff number {i}: that isn't a WhatsApp number we can use.")
        if not name:
            raise CaptureError(f"Staff number {i}: pick who it belongs to.")
        if key in seen:
            raise CaptureError(f"Staff number {i}: +{key} is on the list twice.")
        seen.add(key)
        forwarders.append({"name": name, "phone": key})
    tag = wab.clean_tag(p.get("tag")) if "tag" in p else DEFAULT_TAG
    return {"new_chats": bool(p.get("new_chats")), "tag": tag, "forwarders": forwarders,
            "division": _s(p.get("division"))[:60], "assign_to": _s(p.get("assign_to"))[:80],
            "confirm_to_staff": p.get("confirm_to_staff", True) is not False}


def settings_or_default(row: Any) -> dict:
    """Stored settings as the screens read them; nothing stored = everything off except the lead tag."""
    try:
        return clean_settings(row if isinstance(row, dict) and row else {"tag": DEFAULT_TAG})
    except CaptureError:
        return clean_settings({"tag": DEFAULT_TAG})


def forwarder_for(settings: dict, phone: Any) -> dict | None:
    """The staff member a message came from, when their number is on the list."""
    key = wab.phone_key(phone, "")
    return next((f for f in settings.get("forwarders") or [] if f["phone"] == key), None) if key else None


def contact_cards(msg: dict) -> list:
    """The people on a shared contact card (Cloud API message type "contacts"): [{name, phones: [wa number]}]."""
    out = []
    for c in (msg.get("contacts") or [])[:MAX_CARDS] if isinstance(msg, dict) else []:
        if not isinstance(c, dict):
            continue
        n = c.get("name") or {}
        name = _s(n.get("formatted_name")) or " ".join(x for x in (_s(n.get("first_name")), _s(n.get("last_name"))) if x)
        phones = []
        for ph in c.get("phones") or []:
            if not isinstance(ph, dict):
                continue
            # wa_id is the number as WhatsApp knows it (country code included); "phone" is how it was saved.
            saved = _s(ph.get("phone"))
            key = wab.phone_key(_s(ph.get("wa_id")), "") or wab.phone_key(saved, "" if saved.startswith("+") else "+91")
            if key and key not in phones:
                phones.append(key)
        if phones:
            out.append({"name": name[:120], "phones": phones})
    return out


def cards_text(cards: list) -> str:
    """What the Inbox shows for a contact card."""
    return "\n".join(f"📇 {c['name'] or 'Contact'}: " + ", ".join("+" + p for p in c["phones"]) for c in cards)


def wants_lead(settings: dict, conv: dict, first_message: bool) -> str:
    """Why this chat should become a lead now ("" = it shouldn't). A chat already on a lead never makes another;
    "every new chat" only takes numbers the CRM didn't know (a walk-in made by the first message)."""
    if conv.get("lead_id"):
        return ""
    tag = settings.get("tag") or ""
    if tag and tag.lower() in {str(t).lower() for t in conv.get("tags") or []}:
        return f"tagged #{tag}"
    if settings.get("new_chats") and first_message and conv.get("visitor_id") and not conv.get("customer_id"):
        return "new WhatsApp chat"
    return ""


def reply_text(results: list) -> str:
    """The message back to the staff member who shared contacts: what happened to each number."""
    words = {"new": "added as a new lead", "open": "already has an open lead (noted on it)",
             "invalid": "isn't a number we can use"}
    lines = [f"• {r.get('name') or 'Contact'} (+{r['phone']}): {words.get(r['result'], r['result'])}" for r in results]
    return "CRM:\n" + "\n".join(lines) if lines else ""

