"""Architect portal: links that let an architect or interior designer see MADIO's published kits and combos, download
product pictures for their renders, and share a kit with their client; a client who asks for a quotation becomes a
lead with that architect as the reference (docs/STUDIO_PORTAL.md). Pure rules; the routes are in server.py
"Architect portal".

Outsiders never get a staff login. An architect gets a link (`stp_` + 32 random characters) made by a staff member for
one architect record; it expires and can be switched off. The architect makes client links (`stc_`) for one kit; a
client link lives only as long as the architect's link. What either page shows is built here from a WHITELIST of
fields, so a field added to kits or products later never reaches an outsider by accident: selling prices before GST,
never landing cost, margin, supplier name or code.

How the big CRMs do it: Salesforce Experience Cloud partner portals (a partner user sees shared catalogues and deal
registration ties the partner to the opportunity) and Dynamics 365 Power Pages for partners (Connection role
Referral). Here the partner's identity is the link, and the lead's Reference / architect carries the referral to the
quotation and sale, where the referral share (docs/REFERRAL_SHARE.md) is credited.
"""
from __future__ import annotations

import base64
import binascii
import re
import secrets
from datetime import datetime, timedelta, timezone

ARCH_PREFIX = "stp_"
CLIENT_PREFIX = "stc_"
DAYS_DEFAULT, DAYS_MIN, DAYS_MAX = 90, 1, 365
SHARE_DEFAULT, SHARE_MAX = 10.0, 30.0
CLIENT_LINKS_MAX = 300            # per architect link
NAME_MAX, NOTE_MAX = 80, 500
PICTURE_BYTES_MAX = 8 * 1024 * 1024


class PortalError(ValueError):
    pass


def new_token(prefix: str) -> str:
    return prefix + secrets.token_urlsafe(24)


def token_ok(token: str, prefix: str) -> bool:
    return isinstance(token, str) and token.startswith(prefix) and 20 <= len(token) <= 80 \
        and re.fullmatch(r"[A-Za-z0-9_\-]+", token) is not None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def expires_at(days, now: datetime | None = None) -> str:
    return ((now or _now()) + timedelta(days=days)).isoformat()


def link_state(row: dict | None, now: datetime | None = None) -> str:
    """active | revoked | expired | missing."""
    if not row:
        return "missing"
    if row.get("revoked"):
        return "revoked"
    exp = str(row.get("expires_at") or "")
    try:
        when = datetime.fromisoformat(exp.replace("Z", "+00:00"))
    except ValueError:
        return "expired"
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return "active" if (now or _now()) < when else "expired"


def text(v, limit: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:limit]


def clean_link(payload: dict) -> dict:
    """{architect_id, share_pct, days, note} for a new architect link."""
    payload = payload or {}
    aid = text(payload.get("architect_id"), 64)
    if not aid:
        raise PortalError("Pick the architect or interior designer")
    try:
        pct = float(payload.get("share_pct") if payload.get("share_pct") not in (None, "") else SHARE_DEFAULT)
        days = int(payload.get("days") if payload.get("days") not in (None, "") else DAYS_DEFAULT)
    except (TypeError, ValueError):
        raise PortalError("The share must be a % and the days a whole number")
    if not 0 <= pct <= SHARE_MAX:
        raise PortalError(f"The share must be between 0 and {SHARE_MAX:g}%")
    if not DAYS_MIN <= days <= DAYS_MAX:
        raise PortalError(f"A link lasts between {DAYS_MIN} and {DAYS_MAX} days")
    return {"architect_id": aid, "share_pct": round(pct, 2), "days": days, "note": text(payload.get("note"), NOTE_MAX)}


def clean_client(payload: dict) -> dict:
    payload = payload or {}
    kit_id = text(payload.get("kit_id"), 64)
    name = text(payload.get("client_name"), NAME_MAX)
    if not kit_id:
        raise PortalError("Pick the kit to share")
    if not name:
        raise PortalError("Type your client's name")
    return {"kit_id": kit_id, "client_name": name, "selections": _selections(payload.get("selections")),
            "exclude": [text(x, 64) for x in (payload.get("exclude") or [])][:40]}


def _selections(v) -> dict:
    if not isinstance(v, dict):
        return {}
    return {text(k, 64): text(s, 64) for k, s in list(v.items())[:60] if k and s}


def clean_phone(v) -> str:
    digits = re.sub(r"\D", "", str(v or ""))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not re.fullmatch(r"[6-9]\d{9}", digits):
        raise PortalError("Type a 10-digit mobile number")
    return digits


def clean_enquiry(payload: dict) -> dict:
    payload = payload or {}
    name = text(payload.get("name"), NAME_MAX)
    if not name:
        raise PortalError("Type your name")
    return {"name": name, "phone": clean_phone(payload.get("phone")), "note": text(payload.get("note"), NOTE_MAX)}


def picture_bytes(data_url: str) -> tuple[bytes, str]:
    """(bytes, media type) of a stored data-URL picture, or PortalError."""
    m = re.match(r"data:(image/(?:jpeg|png|webp));base64,(.+)$", str(data_url or ""), re.S)
    if not m:
        raise PortalError("No picture")
    try:
        raw = base64.b64decode(m.group(2), validate=False)
    except (binascii.Error, ValueError):
        raise PortalError("No picture")
    if not raw or len(raw) > PICTURE_BYTES_MAX:
        raise PortalError("No picture")
    kind = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg" if raw[:3] == b"\xff\xd8\xff" \
        else "image/webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" else ""
    if not kind:                                    # what the bytes really are, not what the data URL says
        raise PortalError("No picture")
    return raw, kind


def pictures_of(p: dict) -> list:
    """A product's stored pictures (data URLs), catalogue items' set first, else a stock item's one picture."""
    imgs = [x for x in (p.get("images") or []) if str(x).startswith("data:image/")]
    if not imgs and str(p.get("image_url") or "").startswith("data:image/"):
        imgs = [p["image_url"]]
    return imgs


_PRODUCT_FIELDS = ("sku", "name", "category", "dimensions", "unit")
_ROW_FIELDS = ("slot_id", "label", "room", "qty", "optional", "sku", "swapped", "name", "unit_price", "amount")
_KIT_FIELDS = ("id", "code", "version", "name", "flat_type", "range", "description")


def public_card(card: dict | None) -> dict | None:
    """Price card for outsiders: selling prices before GST only (whitelist)."""
    if not card:
        return None
    out = {"rows": [{k: r.get(k) for k in _ROW_FIELDS} for r in card.get("rows") or []],
           "list_total": card.get("list_total"), "discount": card.get("discount"), "price": card.get("price"),
           "pieces": card.get("pieces"), "gst_note": card.get("gst_note") or "Before GST; GST is added on the quotation."}
    band = card.get("band") or {}
    out["band"] = {"min": band.get("min"), "max": band.get("max"), "status": band.get("status")}
    swaps = card.get("swaps") or {}
    out["swaps"] = {sid: [{k: o.get(k) for k in ("sku", "name", "delta", "price", "band")} for o in opts]
                    for sid, opts in swaps.items()}
    return out


def public_kit(kit: dict, card: dict | None, prods: dict, thumbs: dict, rooms: list) -> dict:
    """One kit for an outsider's page (whitelist): pieces with swap choices, product cards with a small picture and
    how many pictures can be downloaded, and the price card."""
    slots = []
    for s in kit.get("slots") or []:
        slots.append({"id": s.get("id"), "room": s.get("room"), "label": s.get("label"), "qty": s.get("qty"),
                      "optional": bool(s.get("optional")), "default_sku": s.get("default_sku"),
                      "options": list(s.get("options") or [])})
    products = {}
    for sku, p in prods.items():
        row = {k: p.get(k, "") for k in _PRODUCT_FIELDS}
        row["mrp"] = p.get("mrp")
        row["thumb"] = thumbs.get(sku, "")
        row["pictures"] = len(pictures_of(p))
        products[sku] = row
    out = {k: kit.get(k) for k in _KIT_FIELDS}
    out.update(slots=slots, rooms=rooms, products=products, card=public_card(card))
    return out


def kit_summary(kit: dict, card: dict | None, cover: str) -> dict:
    out = {k: kit.get(k) for k in _KIT_FIELDS}
    out["cover"] = cover
    out["pieces"] = (card or {}).get("pieces")
    out["price"] = (card or {}).get("price")
    out["band"] = (public_card(card) or {}).get("band")
    return out


def lead_note(architect: str, kit: dict, client_name: str, note: str) -> str:
    parts = [f"Asked for a quotation for kit {kit.get('code') or ''} {kit.get('name') or ''}".strip()
             + f" from {architect}'s link (client: {client_name})."]
    if note:
        parts.append(f"Their note: {note}")
    return " ".join(parts)
