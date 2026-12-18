"""Screen ticks on Roles and permission sets (docs/ROLE_ACCESS.md "Screens on a Role").

A menu screen that has no module row of its own can be ticked on a Role or a permission set, so that every screen can
be given to a group rather than one person at a time. Two kinds:

* RIDING screens open today through another module's row (Deals rides Quotations, Goods Receipts rides Stock). A tick
  can only switch the screen off for a Role, or say "as today"; the module row still decides the data.
* PERSON screens open today through each person's "Other pages" ticks (Dashboard, Items to Approve, P&L ...). A tick
  on a Role or a set opens it for its people once their own ticks have moved into a permission set.

A tick is a menu and route matter only: the server still checks the module behind each request, so no tick here can
open data the Role's module rows do not. Pure functions; frontend/src/lib/screens.js holds the same two lists
(tests/test_screens.py keeps them equal to the menu in frontend/src/lib/nav.js).
"""
from __future__ import annotations

RIDING = (
    "sales-dashboard", "sales-charts", "pulse", "sales-tracker", "followups", "whatsapp-campaigns", "deals", "store-walk",
    "catalogues", "architect-studio", "virtual-catalogue", "vendor-brochures", "delivery-challans", "service",
    "feedback", "goods-receipts", "stock-counts", "stock-transfers", "map-materials", "product-sets", "samples", "procurement",
    "accounts-home", "tally", "bill-matching", "doc-inbox", "eway-bills", "contacts", "work-schedule", "forecast",
)
PERSON = (
    "dashboard", "alerts", "approvals", "pipeline", "quote-builder", "quote-followups", "dwsurvey", "outstanding",
    "stock-ledger", "purchase-orders", "manufacturer-orders", "inv-analytics", "expenses", "pnl", "project-pnl",
    "incentives", "finance-payments", "executive", "reports", "daily-planner", "attendance", "data-centre",
    "record-chain",
)
TICKABLE = RIDING + PERSON
SET_KIND = "permission_set"


def clean_screens(value, kind: str = "role") -> dict:
    """Known screen ids only, each a plain True / False. A permission set only adds, so it keeps the Trues."""
    if not isinstance(value, dict):
        return {}
    out = {}
    for key in TICKABLE:
        if key in value and isinstance(value[key], bool):
            if kind == SET_KIND and not value[key]:
                continue
            out[key] = value[key]
    return out


def person_screens(user: dict) -> list:
    """The person screens a person opens today through their own "Other pages" ticks (none ticked list = all)."""
    pages = user.get("pages")
    if pages is None:
        return list(PERSON)
    if not isinstance(pages, list):
        return []
    return [p for p in PERSON if p in pages]


def set_name_for(user: dict) -> str:
    return f"Screens: {(user.get('name') or user.get('username') or 'person').strip()}"[:80]


def move_plan(users: list, roles: list) -> list:
    """Who would have their "Other pages" ticks moved into a permission set of their own, and what it would hold.

    Only people with a Role who are not administrators and have not been moved yet. Nobody's access narrows: the set
    holds the person screens their own ticks open today, less any their Role switches off (a set's tick would win over
    the Role's Off and reopen it, so those stay out)."""
    role_map = {r.get("id"): r for r in roles if r.get("kind") != SET_KIND}
    plan = []
    for u in users:
        if u.get("role") == "admin" or not u.get("role_id") or u.get("screens_in_sets"):
            continue
        role = role_map.get(u.get("role_id"))
        if role is None:
            continue
        off = {k for k, v in (role.get("screens") or {}).items() if v is False}
        plan.append({"id": u.get("id"), "name": u.get("name") or u.get("username") or "",
                     "username": u.get("username") or "", "active": u.get("active", True) is not False,
                     "set_name": set_name_for(u), "screens": [p for p in person_screens(u) if p not in off]})
    return plan
