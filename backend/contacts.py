"""Contacts: one card per person, carrying the roles they play for the company (docs/CONTACTS.md).

A contact is the master record of a person: name, phone, email, company, address. What they are to us is a role on
the card, each pointing at the record that role needs:

* ``customer``  -> ``customer_id``  (a row of `customers`: buys from us; quotations, orders and payments hang off it)
* ``architect`` -> ``architect_id`` (a row of `architects`: architects, interior designers, builders who refer work)
* ``vendor``    -> ``vendor_id``    (a person at a supplier / applicator; the vendor's name stays admin / accounts only)
* ``referrer``  -> ``referrer_note`` (anyone who sends walk-ins: a friend, an existing client)

Step 1 of 2. Customers and architects keep their own records and every existing link; each now carries
`contact_id`. A contact made from a customer takes that customer's id (and one made from an architect, the
architect's), so step 2 can retire the separate lists by pointing every `customer_id` / `architect_id` at the contact
without rewriting most links. One contact per phone number in a company; people with no number each get their own.

Pure helpers only: the routes and hooks are the "Contacts" block of server.py.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

ROLES = ("customer", "architect", "vendor", "referrer")
ROLE_LABELS = {"customer": "Customer", "architect": "Architect / Interior designer", "vendor": "Vendor contact",
               "referrer": "Referrer"}
ROLE_LINK = {"customer": "customer_id", "architect": "architect_id", "vendor": "vendor_id"}
# What a contact copies from (and to) each record it is linked with: contact field -> record field.
SHARED = {"customers": {"name": "name", "phone": "phone", "phone_country_code": "phone_country_code", "email": "email",
                        "company": "company", "address": "address"},
          "architects": {"name": "name", "phone": "phone", "phone_country_code": "phone_country_code", "email": "email",
                         "company": "firm", "location": "location"}}
FIELDS = ("name", "phone", "phone_country_code", "email", "company", "address", "location", "gstin", "notes", "referrer_note",
          "vendor_title")
MAX_NOTE = 2000


class ContactError(ValueError):
    pass


def norm_phone(value) -> str:
    """The last ten digits (an Indian mobile however it was typed), or "" when there are fewer or several numbers."""
    text = str(value or "")
    if re.search(r"[/,;]|\bor\b", text):
        return ""
    digits = re.sub(r"\D", "", text)
    return digits[-10:] if len(digits) >= 10 else ""


def clean(payload: dict) -> dict:
    """The editable fields of a contact, trimmed. Roles and links are never taken from a payload: they change only
    through adding a role (server.py), so a form save can't point a contact at someone else's record."""
    out = {}
    for k in FIELDS:
        if k in payload:
            v = payload.get(k)
            v = "" if v is None else str(v).strip()
            out[k] = v[:MAX_NOTE] if k in ("notes", "referrer_note") else v[:200]
    if "name" in out and not out["name"]:
        raise ContactError("A contact needs a name")
    if out.get("email") and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", out["email"]):
        raise ContactError("That email address doesn't look right")
    return out


def from_record(kind: str, rec: dict) -> dict:
    """The contact fields a customer / architect record carries."""
    m = SHARED[kind]
    return {cf: str(rec.get(rf) or "").strip() for cf, rf in m.items()}


def to_record(kind: str, contact_fields: dict) -> dict:
    """The record fields a contact edit should write to a linked customer / architect (only those it sent)."""
    m = SHARED[kind]
    return {rf: contact_fields[cf] for cf, rf in m.items() if cf in contact_fields}


def roles_of(contact: dict) -> list:
    return [r for r in ROLES if r in (contact.get("roles") or [])]


def with_role(contact: dict, role: str, link: Optional[str] = None) -> dict:
    """The $set for adding `role` (and its link) to a contact."""
    if role not in ROLES:
        raise ContactError("Unknown role")
    roles = roles_of(contact)
    if role not in roles:
        roles.append(role)
    upd = {"roles": [r for r in ROLES if r in roles]}
    if role in ROLE_LINK and link:
        upd[ROLE_LINK[role]] = link
    return upd


def plan_backfill(customers: Iterable[dict], architects: Iterable[dict], contacts: Iterable[dict]) -> dict:
    """Which contacts to make and which records to link, without writing anything.

    Records that already have a contact are left alone. The rest are grouped by phone (exact ten-digit match only;
    a field holding several numbers or none matches nothing): a number already on a contact links to it; otherwise
    one new contact per number, taking the customer's id when a customer has that number (else the architect's).
    Two customers sharing a number are not merged: the first gets the contact, the others are listed to check.
    Returns {"create": [contact docs without tenant], "link": [(collection, record id, contact id, role)],
    "check": [records left for a person to look at]}"""
    by_phone = {}
    for c in contacts:
        p = norm_phone(c.get("phone"))
        if p:
            by_phone.setdefault(p, c["id"])
    create, link, check = [], [], []
    new_by_phone: dict = {}

    def place(kind: str, rec: dict) -> None:
        if rec.get("contact_id"):
            return
        coll = "customers" if kind == "customer" else "architects"
        p = norm_phone(rec.get("phone"))
        target = by_phone.get(p) if p else None
        if target is None and p in new_by_phone:
            made = new_by_phone[p]
            if made.get(ROLE_LINK[kind]):
                check.append({"collection": coll, "id": rec["id"], "name": rec.get("name", ""), "phone": p,
                              "why": f"another {ROLE_LABELS[kind].split(' /')[0].lower()} has the same number"})
                return
            target = made["id"]
            made.update(with_role(made, kind, rec["id"]))
        if target is None:
            doc = {"id": rec["id"], **from_record(coll, rec), "roles": [kind], ROLE_LINK[kind]: rec["id"]}
            create.append(doc)
            if p:
                new_by_phone[p] = doc
            target = doc["id"]
        link.append((coll, rec["id"], target, kind))

    for rec in customers:
        place("customer", rec)
    for rec in architects:
        place("architect", rec)
    return {"create": create, "link": link, "check": check}


# ── Step 2: one id per person ────────────────────────────────────────────────────────────────────────────────────
# Every record that points at an architect by id: (collection, field). Documents, people links and photos are keyed
# by (kind, id) pairs and are handled beside these in server.py.
ARCHITECT_REFS = (("leads", "architect_id"), ("tasks", "architect_id"), ("meets", "architect_id"),
                  ("projects", "architect_id"), ("dw_surveys", "architect_id"), ("visitors", "reference_id"),
                  ("catalogue_shares", "architect_id"))


def plan_alignment(contacts: Iterable[dict], customer_ids: set, architects: dict) -> dict:
    """Give each person one id: the contact card, the customer and the architect record all share it.

    The id kept is the customer's (it is on quotations, orders, invoices, payments and the Tally link, so it never
    changes); a person who is not a customer keeps the architect's. A card whose id differs is re-keyed (only
    customers.contact_id / architects.contact_id point at it); an architect whose id differs is re-keyed and every
    link to it rewritten (ARCHITECT_REFS and the people tables). `architects` is {id: record}.
    Returns {"moves": [{"contact": old card id, "to": kept id, "architect": old architect id or ""}], "check": [...]}"""
    contacts = list(contacts)
    taken = {c["id"] for c in contacts}
    moves, check = [], []
    for c in contacts:
        cust, arch = c.get("customer_id") or "", c.get("architect_id") or ""
        if cust and cust not in customer_ids:
            check.append({"contact": c["id"], "name": c.get("name", ""), "why": "its customer record is missing"})
            continue
        if arch and arch not in architects:
            check.append({"contact": c["id"], "name": c.get("name", ""), "why": "its architect record is missing"})
            continue
        to = cust or arch or c["id"]
        if c["id"] == to and (not arch or arch == to):
            continue
        if c["id"] != to and to in taken:
            check.append({"contact": c["id"], "name": c.get("name", ""), "why": "another card already has that id"})
            continue
        if arch and arch != to and to in architects:
            check.append({"contact": c["id"], "name": c.get("name", ""),
                          "why": "another architect record already has the customer's id"})
            continue
        moves.append({"contact": c["id"], "to": to, "architect": arch if arch and arch != to else "",
                      "name": c.get("name", "")})
        taken.discard(c["id"])
        taken.add(to)
    return {"moves": moves, "check": check}
