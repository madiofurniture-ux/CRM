"""Customer notification dispatcher.

Only WhatsApp has a transport (the Cloud API, when WHATSAPP_TOKEN and
WHATSAPP_PHONE_ID are set). SMS and e-mail have none yet. The audit trail
(notification_logs) says exactly what happened, never more:

  Sent               the provider accepted the message for delivery (an HTTP 2xx
                     from WhatsApp; delivery and read receipts are not tracked yet)
  Failed             the provider refused it, or the request raised: `error` says why
  Not sent           no provider is connected for that channel, so nothing left the CRM
  Opened in WhatsApp staff pressed a click-to-chat button (log_manual_click): the CRM
                     knows the chat was opened with the text filled in, not that it was sent

Swap a `_send_*` body for a real provider call when one is chosen, and every call
site in server.py stays unchanged.
"""
from __future__ import annotations

import asyncio
import os
import re

import requests

import models as m
import tenancy

# {event: message template}. `ref` and any extra kwargs passed to notify()
# fill the template — a template with no matching kwarg leaves the
# placeholder as literal text rather than raising, since a customer
# message is not the place for a KeyError.
EVENTS = {
    "quote_created": "Hi {customer_name}, your quotation {ref} has been created. We'll follow up shortly.",
    "order_confirmed": "Hi {customer_name}, your order {ref} is confirmed. Thank you!",
    "installation_scheduled": "Hi {customer_name}, installation for {ref} is scheduled around {date}.",
    "payment_cleared": "Hi {customer_name}, payment for {ref} is fully received. Balance is now zero.",
    "payment_reminder": "Hi {customer_name}, a friendly reminder that payment for {ref} is pending. Let us know if you have any questions.",
    "follow_up": "Hi {customer_name}, just following up on {ref}. Let us know how we can help.",
    # Worded by the caller (payment_reminders.py, feedback.py), sent and logged like the others.
    "payment_reminder_text": "{text}",
    "feedback_request": "{text}",
}

# Click-to-chat contexts (manual WhatsApp button on Leads/Quotes/JourneyDrawer)
# map to the same EVENTS templates an automated notify() would use, so the
# copy a customer sees never drifts between the two channels.
CLICK_TO_CHAT_EVENTS = {
    "quote-shared": "quote_created",
    "payment-reminder": "payment_reminder",
    "installation-scheduled": "installation_scheduled",
    "follow-up": "follow_up",
}


# Click-to-chat sends whose message staff write themselves (the Virtual
# Catalogue's product details and estimates): logged like the others, but
# never offered as a template.
MANUAL_CLICK_LOG = {
    "product-shared": ("product_details", "Product details sent to {customer_name}: {ref}"),
    "estimate-shared": ("estimate_shared", "Estimate sent to {customer_name}: {ref}"),
}


class _SafeDict(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def _render(event: str, **fmt) -> str:
    template = EVENTS.get(event, event)
    return template.format_map(_SafeDict(fmt))


def _whatsapp_number(to: str) -> str:
    """The recipient the Cloud API wants: digits only, with the country code. The CRM stores an
    Indian mobile as the bare 10 digits (lifecycle.normalize_indian_phone), which WhatsApp
    would reject; a number that already carries a country code is passed through."""
    digits = "".join(c for c in str(to or "") if c.isdigit())
    return "91" + digits if len(digits) == 10 else digits


GRAPH = "https://graph.facebook.com/v20.0"
# WhatsApp's own "more than 24 hours since the customer last wrote" refusal: only an approved template
# message may be sent then (the Inbox's Template button).
_OUTSIDE_WINDOW = 131047
OUTSIDE_WINDOW_TEXT = ("WhatsApp didn't send this: it has been more than 24 hours since this customer last "
                       "wrote, and WhatsApp then allows only an approved template message. Send one with "
                       "\"Template\" beside the reply box, or call them.")
NOT_CONNECTED_TEXT = ("WhatsApp isn't connected (WHATSAPP_TOKEN and WHATSAPP_PHONE_ID are not set), "
                      "so no message left the CRM.")
IMAGE_MAX_BYTES = 5 * 1024 * 1024          # WhatsApp's limit for a picture sent as a picture
IMAGE_TYPES = ("image/jpeg", "image/png")


class WhatsAppMediaError(RuntimeError):
    """A file could not be fetched from WhatsApp; the message is fit to show staff."""


def _credentials() -> tuple[str, str]:
    return os.environ.get("WHATSAPP_TOKEN") or "", os.environ.get("WHATSAPP_PHONE_ID") or ""


def _refusal(resp) -> str:
    """Why the Cloud API refused, in words staff can act on where WhatsApp gives a known reason."""
    try:
        if int((resp.json().get("error") or {}).get("code") or 0) == _OUTSIDE_WINDOW:
            return OUTSIDE_WINDOW_TEXT
    except Exception:
        pass
    return str(getattr(resp, "text", "") or "")[:300]


def _post_message(to: str, body: dict, meta: dict | None = None) -> tuple[str, str]:
    """One Cloud API message to `to`. `meta`, when passed, is filled with the Graph API's own message
    id on success (`meta["wa_message_id"]`) — the raw thread (whatsapp_messages) and later status
    webhooks (sent/delivered/read) match an outbound send back to this id."""
    token, phone_id = _credentials()
    if not token or not phone_id:
        return ("Not sent", NOT_CONNECTED_TEXT)
    try:
        resp = requests.post(
            f"{GRAPH}/{phone_id}/messages",
            headers={"Authorization": f"Bearer {token}"},
            json={"messaging_product": "whatsapp", "to": _whatsapp_number(to), **body},
            timeout=10,
        )
        if resp.status_code >= 400:
            return ("Failed", _refusal(resp))
        if meta is not None:
            try:
                meta["wa_message_id"] = (resp.json().get("messages") or [{}])[0].get("id", "")
            except Exception:
                pass
        return ("Sent", "")
    except Exception as e:
        return ("Failed", str(e))


def _send_whatsapp(to: str, message: str, meta: dict | None = None) -> tuple[str, str]:
    return _post_message(to, {"type": "text", "text": {"body": message}}, meta)


def media_kind(mime: str, size: int) -> str:
    """How WhatsApp is asked to show a file: a JPEG / PNG within its picture limit as a picture,
    everything else as a document (which keeps its file name)."""
    return "image" if mime in IMAGE_TYPES and size <= IMAGE_MAX_BYTES else "document"


def send_whatsapp_file(to: str, data: bytes, mime: str, filename: str, caption: str = "",
                       meta: dict | None = None) -> tuple[str, str]:
    """Send a file: upload it to WhatsApp (POST /{phone id}/media), then send a message that points at
    the uploaded media id. Same answers as _send_whatsapp. `meta["media_type"]` says how it was sent."""
    token, phone_id = _credentials()
    if not token or not phone_id:
        return ("Not sent", NOT_CONNECTED_TEXT)
    try:
        resp = requests.post(
            f"{GRAPH}/{phone_id}/media",
            headers={"Authorization": f"Bearer {token}"},
            data={"messaging_product": "whatsapp", "type": mime},
            files={"file": (filename, data, mime)},
            timeout=60,
        )
        if resp.status_code >= 400:
            return ("Failed", _refusal(resp))
        media_id = str(resp.json().get("id") or "")
    except Exception as e:
        return ("Failed", str(e))
    if not media_id:
        return ("Failed", "WhatsApp did not accept the file.")
    kind = media_kind(mime, len(data))
    part: dict = {"id": media_id}
    if caption:
        part["caption"] = caption
    if kind == "document":
        part["filename"] = filename
    if meta is not None:
        meta["media_type"] = kind
    return _post_message(to, {"type": kind, kind: part}, meta)


def fetch_whatsapp_media(media_id: str, max_bytes: int) -> tuple[bytes, str]:
    """(bytes, mime type) of a file a customer sent. WhatsApp gives a short-lived download address for
    a media id (GET /{media id}); that address is read with the same token. Raises WhatsAppMediaError."""
    token, _ = _credentials()
    if not token:
        raise WhatsAppMediaError("WhatsApp isn't connected, so the file can't be fetched.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,200}", str(media_id or "")):
        raise WhatsAppMediaError("This message has no file to fetch.")
    auth = {"Authorization": f"Bearer {token}"}
    try:
        info = requests.get(f"{GRAPH}/{media_id}", headers=auth, timeout=15)
        if info.status_code >= 400:
            raise WhatsAppMediaError("WhatsApp no longer has this file (it keeps files for a limited time).")
        body = info.json()
        url = str(body.get("url") or "")
        if not url.startswith("https://"):
            raise WhatsAppMediaError("WhatsApp did not give a download address for this file.")
        if int(body.get("file_size") or 0) > max_bytes:
            raise WhatsAppMediaError("This file is too large to open in the CRM.")
        resp = requests.get(url, headers=auth, timeout=60, stream=True)
        if resp.status_code >= 400:
            raise WhatsAppMediaError("The file could not be downloaded from WhatsApp.")
        chunks, size = [], 0
        for chunk in resp.iter_content(chunk_size=65536):
            size += len(chunk)
            if size > max_bytes:
                raise WhatsAppMediaError("This file is too large to open in the CRM.")
            chunks.append(chunk)
        return b"".join(chunks), str(body.get("mime_type") or "").split(";")[0].strip().lower()
    except WhatsAppMediaError:
        raise
    except Exception:
        raise WhatsAppMediaError("The file could not be fetched from WhatsApp. Try again in a moment.")


def _send_sms(to: str, message: str, meta: dict | None = None) -> tuple[str, str]:
    return ("Not sent", "SMS isn't connected: no SMS provider is set up, so no message left the CRM.")


def _send_email(to: str, message: str, meta: dict | None = None) -> tuple[str, str]:
    return ("Not sent", "E-mail isn't connected: no mail provider is set up, so no message left the CRM.")


_CHANNELS = {"whatsapp": _send_whatsapp, "sms": _send_sms, "email": _send_email}


async def notify(db, user: dict, event: str, *, to: str, customer_name: str = "",
                  ref_type: str = "", ref_id: str = "", channel: str = "whatsapp", **fmt) -> str:
    """Fire-and-log a customer notification; returns the status logged ("Sent", "Not sent", "Failed", or "" when
    there is no number). Never raises — same guarantee
    server.py's _audit() makes for the audit log: a notification failure
    must not roll back or block the business write that triggered it."""
    if not to:
        return ""
    message = _render(event, customer_name=customer_name, ref=ref_id, **fmt)
    send = _CHANNELS.get(channel)
    meta: dict = {}
    try:
        # An unknown channel is a failure to send, not a reason to send it down WhatsApp under another name.
        # send() makes a real blocking HTTP call (requests, not httpx) — off the event
        # loop so notify() never makes the business write that triggered it (a quote
        # created, a payment cleared) wait on a provider's round trip.
        status, error = await asyncio.to_thread(send, to, message, meta) if send else ("Failed", f"Unknown channel '{channel}'")
    except Exception as e:
        status, error = "Failed", str(e)
    doc = {
        "id": m.new_id(), "created_at": m.now_iso(), "event": event, "channel": channel,
        "to": to, "customer_name": customer_name, "ref_type": ref_type, "ref_id": ref_id,
        "message": message, "status": status, "error": error,
    }
    tenancy.stamp(doc, "notification_logs", user)
    try:
        await db.notification_logs.insert_one(doc)
    except Exception:
        pass
    # The raw bidirectional thread (GET /journey/{phone}, and the WhatsApp Inbox)
    # reads whatsapp_messages, not notification_logs — an outbound send belongs
    # there too, the same way an inbound webhook delivery is stored, so the
    # thread is never inbound-only.
    if channel == "whatsapp" and status == "Sent":
        wa_doc = {
            "id": m.new_id(), "phone": to, "direction": "outbound", "text": message,
            "wa_message_id": meta.get("wa_message_id", ""), "status": "sent",
            "created_at": m.now_iso(), "by_user": user.get("name", ""),
        }
        tenancy.stamp(wa_doc, "whatsapp_messages", user)
        # If this number already has an Inbox conversation, attach the message to it
        # (same fields the reply endpoint sets) so a quote/payment notification shows
        # up in that thread instead of only in GET /journey/{phone}. Never create a
        # conversation here — an outbound-only CRM notification to a number nobody
        # has ever messaged in from is not a WhatsApp conversation.
        try:
            conv = await db.whatsapp_conversations.find_one(tenancy.scope({"phone": to}, "whatsapp_conversations", user), {"_id": 0, "id": 1})
            if conv:
                wa_doc["conversation_id"] = conv["id"]
            await db.whatsapp_messages.insert_one(wa_doc)
            if conv:
                await db.whatsapp_conversations.update_one(
                    tenancy.scope({"id": conv["id"]}, "whatsapp_conversations", user),
                    {"$set": {"last_message_at": wa_doc["created_at"], "last_message_text": message}})
        except Exception:
            pass
    return status


async def log_manual_click(db, user: dict, context: str, *, to: str, customer_name: str = "",
                            ref_type: str = "", ref_id: str = "") -> None:
    """Logs a click-to-chat WhatsApp button press — no transport call (the
    browser already opened wa.me directly). The status is "Opened in WhatsApp",
    not "Sent": the CRM cannot know whether staff then pressed send."""
    if not to:
        return
    if context in MANUAL_CLICK_LOG:
        event, template = MANUAL_CLICK_LOG[context]
        message = template.format_map(_SafeDict(customer_name=customer_name, ref=ref_id))
    else:
        event = CLICK_TO_CHAT_EVENTS.get(context, context)
        message = _render(event, customer_name=customer_name, ref=ref_id)
    doc = {
        "id": m.new_id(), "created_at": m.now_iso(), "event": event, "channel": "whatsapp",
        "to": to, "customer_name": customer_name, "ref_type": ref_type, "ref_id": ref_id,
        "message": message, "status": "Opened in WhatsApp", "error": "",
    }
    tenancy.stamp(doc, "notification_logs", user)
    try:
        await db.notification_logs.insert_one(doc)
    except Exception:
        pass


def whatsapp_connected() -> bool:
    """True when the Cloud API credentials are set (a send can be attempted)."""
    token, phone_id = _credentials()
    return bool(token and phone_id)


# ---------- Template messages (Meta-approved; the only kind allowed outside the 24-hour window) ----------
# The WhatsApp Business Account id (WABA) lists and creates templates; sends still go from WHATSAPP_PHONE_ID.

def waba_id() -> str:
    return os.environ.get("WHATSAPP_WABA_ID") or ""


def send_template(to: str, message: dict, meta: dict | None = None) -> tuple[str, str]:
    """One template message (`wa_business.template_message`) to `to`."""
    return _post_message(to, message, meta)


def list_templates() -> tuple[list, str]:
    """Every template on the business account, as Meta lists it: (rows, error)."""
    token, waba = (os.environ.get("WHATSAPP_TOKEN") or ""), waba_id()
    if not token or not waba:
        return [], ("WhatsApp templates need WHATSAPP_TOKEN and WHATSAPP_WABA_ID (the WhatsApp Business Account id "
                    "in WhatsApp Manager) set on the server.")
    rows, url = [], f"{GRAPH}/{waba}/message_templates?limit=100"
    try:
        for _ in range(20):                      # at most 2,000 templates
            resp = requests.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=15)
            if resp.status_code >= 400:
                return rows, _refusal(resp)
            data = resp.json() or {}
            rows += data.get("data") or []
            url = ((data.get("paging") or {}).get("next")) or ""
            if not url:
                break
        return rows, ""
    except Exception as e:
        return rows, str(e)


def create_template(payload: dict) -> tuple[dict, str]:
    """Submit a template to Meta for approval: ({id, status}, error)."""
    token, waba = (os.environ.get("WHATSAPP_TOKEN") or ""), waba_id()
    if not token or not waba:
        return {}, ("WhatsApp templates need WHATSAPP_TOKEN and WHATSAPP_WABA_ID (the WhatsApp Business Account id "
                    "in WhatsApp Manager) set on the server.")
    try:
        resp = requests.post(f"{GRAPH}/{waba}/message_templates", headers={"Authorization": f"Bearer {token}"},
                             json=payload, timeout=15)
        if resp.status_code >= 400:
            try:
                err = (resp.json().get("error") or {})
                return {}, str(err.get("error_user_msg") or err.get("message") or resp.text)[:300]
            except Exception:
                return {}, _refusal(resp)
        return resp.json() or {}, ""
    except Exception as e:
        return {}, str(e)
