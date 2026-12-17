"""How an e-way bill reaches the NIC portal (docs/EWAY_BILL.md "Online filing later").

Today there is one way, and it costs nothing: the CRM hands out the portal's bulk-upload JSON, the accounts team
uploads it at ewaybillgst.gov.in, and types the number back ("offline"). A GST Suvidha Provider (GSP) or the NIC API
can be added later as a second provider without touching the screens or the saved bills: it takes the same JSON
(eway_bill.build) and returns the same answer (number, date, valid until), which the routes record exactly as a typed
number is recorded. Nothing here calls the internet.

A provider:
    name          "offline" | "gsp"
    online        True when it files by itself
    generate(payload, credentials) -> {"ewb_no", "ewb_date", "valid_until"}   (online providers only)
"""
from __future__ import annotations

from typing import Any


class NotConfigured(RuntimeError):
    """Online filing isn't set up for this company."""


class OfflineJson:
    name = "offline"
    online = False
    label = "Download the JSON and upload it on ewaybillgst.gov.in"

    def generate(self, payload: dict, credentials: Any = None) -> dict:
        raise NotConfigured("Online filing isn't switched on: download the file and upload it on the portal.")


class Gsp:
    """Placeholder for a GSP / NIC API account. Filling it in needs the provider's API (base URL, client id and secret,
    the company's e-way bill API user) and an owner's go-ahead on its cost; until then it refuses."""
    name = "gsp"
    online = True
    label = "File through a GST Suvidha Provider"

    def generate(self, payload: dict, credentials: Any = None) -> dict:
        raise NotConfigured("No GSP account is set up. Ask the owner before signing up with a provider.")


PROVIDERS = {"offline": OfflineJson(), "gsp": Gsp()}


def for_company(office: dict) -> OfflineJson | Gsp:
    """The provider a company uses (settings `eway_provider`); offline unless an online one is fully set up."""
    chosen = str((office or {}).get("eway_provider") or "offline")
    return PROVIDERS.get(chosen) or PROVIDERS["offline"]


def describe(office: dict) -> dict:
    p = for_company(office)
    return {"name": p.name, "online": p.online, "label": p.label}
