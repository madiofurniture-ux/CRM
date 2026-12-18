"""Brevo (brevo.com) for email campaigns: the few calls the CRM makes (docs/EMAIL_CAMPAIGNS.md).

Off until the deployment sets BREVO_API_KEY and BREVO_SENDER_EMAIL (an address on a domain verified in
Brevo, e.g. sales@madio.in). The key lives only in the server's settings, never in the browser.

Every call returns (ok, data_or_reason) and never raises, so a Brevo outage marks a send as failed
instead of breaking the page. Blocking HTTP (requests); server.py runs these in a worker thread.
"""
from __future__ import annotations

import os
from typing import Optional

import requests

BASE = "https://api.brevo.com/v3"
TIMEOUT = 20


def connected() -> bool:
    return bool(os.environ.get("BREVO_API_KEY", "").strip() and sender()["email"])


def sender() -> dict:
    return {"name": os.environ.get("BREVO_SENDER_NAME", "").strip() or "MADIO",
            "email": os.environ.get("BREVO_SENDER_EMAIL", "").strip().lower()}


def reply_to() -> str:
    return os.environ.get("BREVO_REPLY_TO", "").strip().lower()


def _headers() -> dict:
    return {"api-key": os.environ.get("BREVO_API_KEY", "").strip(), "accept": "application/json",
            "content-type": "application/json"}


def _reason(resp) -> str:
    try:
        body = resp.json()
        msg = body.get("message") or body.get("code") or ""
    except Exception:
        msg = (resp.text or "")[:200]
    if resp.status_code == 401:
        return "Brevo did not accept the API key"
    if resp.status_code == 402:
        return "Brevo says the account has no email credits left for this"
    return f"Brevo answered {resp.status_code}: {msg}"[:300]


def _call(method: str, path: str, body: Optional[dict] = None, params: Optional[dict] = None):
    if not connected():
        return False, "Brevo is not connected"
    try:
        fn = requests.get if method == "GET" else requests.post
        kwargs = {"headers": _headers(), "timeout": TIMEOUT}
        if params:
            kwargs["params"] = params
        if method != "GET":
            kwargs["json"] = body or {}
        resp = fn(BASE + path, **kwargs)
    except Exception as e:  # network, DNS, timeout
        return False, f"Could not reach Brevo: {e}"[:300]
    if resp.status_code in (200, 201, 202):
        try:
            return True, resp.json()
        except Exception:
            return True, {}
    if resp.status_code == 204:
        return True, {}
    return False, _reason(resp)


def create_folder(name: str):
    ok, data = _call("POST", "/contacts/folders", {"name": name[:50]})
    return (ok, data.get("id")) if ok else (ok, data)


def create_list(name: str, folder_id: int):
    ok, data = _call("POST", "/contacts/lists", {"name": name[:50], "folderId": folder_id})
    return (ok, data.get("id")) if ok else (ok, data)


def upsert_contact(email: str, first_name: str, firm: str, list_id: int, extra: Optional[dict] = None):
    """Add or update one contact and put it on the list. Never touches the contact's unsubscribe state.
    `extra` adds text attributes (the architect's own portal link for kit cards)."""
    attrs = {}
    if first_name:
        attrs["FIRSTNAME"] = first_name[:40]
    for k, v in (extra or {}).items():
        if v:
            attrs[str(k)[:40]] = str(v)[:500]
    body = {"email": email, "listIds": [list_id], "updateEnabled": True}
    if attrs:
        body["attributes"] = attrs
    ok, data = _call("POST", "/contacts", body)
    return ok, data


def ensure_text_attribute(name: str):
    """Make a text contact attribute if Brevo doesn't have it yet; one that already exists counts as done."""
    ok, data = _call("POST", f"/contacts/attributes/normal/{name}", {"type": "text"})
    if ok or "exist" in str(data).lower():
        return True, ""
    return False, data


def create_campaign(*, name: str, subject: str, html: str, list_id: int, preview_text: str = "",
                    tag: str = ""):
    body = {"name": name[:200], "subject": subject[:200], "sender": sender(), "htmlContent": html,
            "recipients": {"listIds": [list_id]}, "inlineImageActivation": False}
    if preview_text:
        body["previewText"] = preview_text[:200]
    if reply_to():
        body["replyTo"] = reply_to()
    if tag:
        body["tag"] = tag[:50]
    ok, data = _call("POST", "/emailCampaigns", body)
    return (ok, data.get("id")) if ok else (ok, data)


def send_now(campaign_id: int):
    return _call("POST", f"/emailCampaigns/{campaign_id}/sendNow")


def send_single(*, to: str, subject: str, html: str):
    """One email to one address (the test send to the person preparing the campaign)."""
    body = {"sender": sender(), "to": [{"email": to}], "subject": subject[:200], "htmlContent": html}
    if reply_to():
        body["replyTo"] = {"email": reply_to()}
    return _call("POST", "/smtp/email", body)


def campaign_stats(campaign_id: int):
    ok, data = _call("GET", f"/emailCampaigns/{campaign_id}", params={"statistics": "globalStats"})
    if not ok:
        return ok, data
    g = ((data.get("statistics") or {}).get("globalStats") or {})
    return True, {"status": data.get("status", ""), "sent": g.get("sent", 0), "delivered": g.get("delivered", 0),
                  "opened": g.get("uniqueViews", 0), "clicked": g.get("uniqueClicks", 0),
                  "unsubscribed": g.get("unsubscriptions", 0),
                  "bounced": (g.get("hardBounces", 0) or 0) + (g.get("softBounces", 0) or 0),
                  "complaints": g.get("complaints", 0)}


def account():
    """Plan and credits left, for the settings card."""
    ok, data = _call("GET", "/account")
    if not ok:
        return ok, data
    plans = data.get("plan") or []
    return True, {"company": data.get("companyName", ""),
                  "plans": [{"type": p.get("type", ""), "credits": p.get("credits"),
                             "credits_type": p.get("creditsType", "")} for p in plans]}
