"""Opening up the sales team's Roles (docs/ROLE_ACCESS.md).

The Roles the staff import makes (and the stock "Salesperson" / "Sales Manager") give a salesperson only their OWN
records: a lead, quotation or visitor shows only when its owner name is exactly theirs, and "team" means nobody until
teams are set up. Records loaded from MADIO's sheets carry names like "Nenmu" or "Raghu MF" that match no login, so they
show to no one, and Stock, Catalogues and the WhatsApp Inbox were never granted. The owner chose: the sales team sees
everyone's records, and gets Stock (view), Catalogues and the WhatsApp Inbox.

Pure: `open_up(role)` returns the widened permission list and a plain list of what changed; server.py reads and writes the
company's Roles. It only widens: a scope goes to "all", a missing module is added with the listed actions, a grant that is
already wider is left as it is. Delete, approve and export are never granted here, and tasks / meet plans stay personal.
"""
from __future__ import annotations

import copy
import re
from typing import Any

# Roles this applies to, by name (compared without case or punctuation): the staff import's three sales designations and
# the stock sales Roles. A company's own Roles with other names are never touched.
SALES_ROLES = ("Sales Executive", "Associate", "Manager", "Salesperson", "Sales Manager")
MANAGER_ROLES = ("Manager", "Sales Manager")

# Their records, seen by everyone in the sales team (scope "all"; the Role's divisions still apply).
OPEN_MODULES = ("leads", "customers", "quotes", "sales", "visitors", "architects", "calls", "record-contacts", "projects")
# Added when missing, with only these actions.
ADD_MODULES = {
    "visitors": ("view", "create", "edit"),           # Walk-ins: every walk-in in the showroom, log new ones and finish them
    "inventory": ("view",),                           # Stock: pick products when quoting (cost stays hidden by can_view_cost)
    "documents": ("view", "create"),                  # Catalogues and price lists: view, and share a link
    "whatsapp": ("view", "create", "edit"),           # WhatsApp Inbox: read and reply
}
LABELS = {
    "leads": "Leads", "customers": "Customers", "quotes": "Quotations", "sales": "Sales Orders", "visitors": "Visitors",
    "architects": "Architects", "calls": "Call Log", "record-contacts": "Contacts", "projects": "Projects",
    "analytics": "Analytics", "inventory": "Stock", "documents": "Catalogues", "whatsapp": "WhatsApp Inbox",
}
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def _plain(name: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()


def is_sales_role(name: Any) -> bool:
    return _plain(name) in {_plain(n) for n in SALES_ROLES}


def is_manager_role(name: Any) -> bool:
    return _plain(name) in {_plain(n) for n in MANAGER_ROLES}


def is_sales_manager_role(name: Any) -> bool:
    """Only the Role called "Sales Manager" (not plain "Manager"): it is the one given "Convert quotations to sales"."""
    return _plain(name) == _plain("Sales Manager")


def open_up(role: dict) -> tuple:
    """(new permissions, ["Leads: own records → everyone's", "Stock: added (view)", ...]). Never mutates `role`."""
    perms = copy.deepcopy(role.get("permissions") or [])
    by_module = {p.get("module"): p for p in perms}
    changes = []
    widen = list(OPEN_MODULES) + (["analytics"] if is_manager_role(role.get("name")) else [])
    for module in widen:
        p = by_module.get(module)
        if p and p.get("view") and (p.get("scope") or "own") != "all":
            was = "team's records" if p.get("scope") == "team" else "own records"
            p["scope"] = "all"
            changes.append(f"{LABELS[module]}: {was} → everyone's")
    for module, actions in ADD_MODULES.items():
        p = by_module.get(module)
        if p is None:
            row = {"module": module, **{a: a in actions for a in ACTIONS}, "scope": "all"}
            perms.append(row)
            changes.append(f"{LABELS[module]}: added ({', '.join(actions)})")
            continue
        added = [a for a in actions if not p.get(a)]
        for a in added:
            p[a] = True
        if (p.get("scope") or "own") != "all":
            p["scope"] = "all"
            added.append("everyone's records")
        if added:
            changes.append(f"{LABELS[module]}: now {', '.join(added)}")
    return perms, changes


def plan(roles: list, user_counts: dict) -> list:
    """One entry per sales Role in the company: {id, name, people, changes}. `changes` empty = already open."""
    out = []
    for r in roles:
        if not is_sales_role(r.get("name")) or r.get("kind") == "permission_set":
            continue
        _, changes = open_up(r)
        out.append({"id": r["id"], "name": r.get("name", ""), "people": int(user_counts.get(r["id"], 0)),
                    "active": r.get("active") is not False, "changes": changes})
    return sorted(out, key=lambda x: x["name"].lower())


# ── Vendor Orders (docs/VENDOR_ORDERS.md "Who sees it") ──────────────────────────────────────────────────────────────
# The tracking sheet is kept by accounts and the Doors & Windows team, and read by the managers. Before it had its own
# module a Role saw vendor orders only through Stock, which Accounts and the D&W sales Roles don't have. Only widens.
VENDOR_ORDER_KEEPERS = ("Accounts", "Accountant", "Finance Executive")      # record orders and payments
VENDOR_ORDER_READERS = ("Manager", "Sales Manager", "Management")           # follow them
VENDOR_ORDERS_DIVISION = "D&W"                                               # a Role limited to D&W keeps them too
KEEP = ("view", "create", "edit")
READ = ("view",)


def vendor_order_actions(role: dict) -> tuple:
    """The vendor-order actions this Role should have, or () when it isn't one of them."""
    name = _plain(role.get("name"))
    divisions = [str(d).strip() for d in role.get("divisions") or [] if str(d or "").strip()]
    if name in {_plain(n) for n in VENDOR_ORDER_KEEPERS} or (divisions and set(divisions) <= {VENDOR_ORDERS_DIVISION}):
        return KEEP
    if name in {_plain(n) for n in VENDOR_ORDER_READERS}:
        return READ
    return ()


def open_vendor_orders(role: dict) -> tuple:
    """(new permissions, changes) giving this Role its vendor-order actions over everyone's orders. A Role that
    already has a "vendor-orders" row only gains what is missing; one without starts from its Stock row (what it saw
    until now) plus the listed actions. Never mutates `role`."""
    want = vendor_order_actions(role)
    perms = copy.deepcopy(role.get("permissions") or [])
    if not want:
        return perms, []
    row = next((p for p in perms if p.get("module") == "vendor-orders"), None)
    changes = []
    if row is None:
        stock = next((p for p in perms if p.get("module") == "inventory"), None) or {}
        row = {"module": "vendor-orders", **{a: bool(stock.get(a)) for a in ACTIONS},
               "scope": stock.get("scope") or "all"}
        perms.append(row)
    added = [a for a in want if not row.get(a)]
    for a in added:
        row[a] = True
    if (row.get("scope") or "own") != "all":
        row["scope"] = "all"
        added.append("everyone's orders")
    if added:
        changes.append(f"Vendor Orders: {', '.join(added)}")
    return perms, changes


def plan_vendor_orders(roles: list, counts: dict) -> list:
    """Each Role this applies to, with how many people hold it and what would change."""
    out = []
    for r in roles:
        if r.get("kind") == "permission_set" or not vendor_order_actions(r):
            continue
        _, changes = open_vendor_orders(r)
        out.append({"id": r.get("id"), "name": r.get("name", ""), "people": counts.get(r.get("id"), 0),
                    "changes": changes, "done": not changes})
    return out
