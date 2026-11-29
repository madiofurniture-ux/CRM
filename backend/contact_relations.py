"""Related contacts: the other people on a customer or architect, each on their own Contact card (docs/CONTACTS.md
"Related contacts").

Salesforce keeps one Contact per person and relates it to an Account through Account Contact Relationships (with a
role, e.g. "Wife", "Site engineer"). The CRM had three places of its own for "another person on this record":

* a customer's ``alt_contact_name`` / ``alt_phone``,
* an architect's ``alternate_contacts`` [{name, phone}],
* ``record_contacts`` rows ("People" in the Customer 360 drawer) on a lead / quotation / order / project.

Each becomes a relation on a contact card: ``contacts.relations`` [{type: customer | architect, id, role, source}].
The card is found by phone (one card per number), else made (no role yet; the person is not a customer themselves).
The old fields are never cleared, so nothing is lost and search keeps matching them.

Pure planning only: server.py reads the records, applies the plan inside the company's contacts turn, and records the
run in ``contact_merges`` (kind "related") so it can be undone.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

from contacts import norm_phone

TYPES = ("customer", "architect")
SOURCES = {"alt_contact": "Customer's alternate contact", "alternate_contacts": "Architect's other contacts",
           "record_contacts": "People on a record"}
MAX_ROLE = 80


def indian(phone) -> bool:
    """True for a number written as an Indian one: 10 digits, or with 0 / 91 / +91 in front."""
    raw = str(phone or "").strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+") or raw.startswith("00"):
        return digits.lstrip("0").startswith("91") and len(digits.lstrip("0")) == 12
    return len(digits) == 10 or (len(digits) == 11 and digits.startswith("0")) or \
        (len(digits) == 12 and digits.startswith("91"))


def relation(type_: str, rec_id: str, role: str = "", source: str = "") -> dict:
    return {"type": type_, "id": rec_id, "role": str(role or "").strip()[:MAX_ROLE], "source": source}


def has_relation(contact: dict, type_: str, rec_id: str) -> bool:
    return any(r.get("type") == type_ and r.get("id") == rec_id for r in (contact.get("relations") or []))


def people(customers: Iterable[dict], architects: Iterable[dict], record_contacts: Iterable[dict],
           subject_customer: dict) -> list:
    """Every "other person" found, as {name, phone, type, id, role, source, owner_phone}. `subject_customer` maps
    (subject_type, subject_id) of a record_contacts row to the customer id its record belongs to."""
    out = []
    for c in customers:
        name, phone = str(c.get("alt_contact_name") or "").strip(), str(c.get("alt_phone") or "").strip()
        if (name or phone) and c.get("id"):
            out.append({"name": name, "phone": phone, "type": "customer", "id": c["id"], "role": "Alternate contact",
                        "source": "alt_contact", "owner_phone": c.get("phone"), "owner_name": c.get("name", "")})
    for a in architects:
        for p in a.get("alternate_contacts") or []:
            if not isinstance(p, dict):
                continue
            name, phone = str(p.get("name") or "").strip(), str(p.get("phone") or "").strip()
            if (name or phone) and a.get("id"):
                out.append({"name": name, "phone": phone, "type": "architect", "id": a["id"], "role": "Other contact",
                            "source": "alternate_contacts", "owner_phone": a.get("phone"), "owner_name": a.get("name", "")})
    for r in record_contacts:
        cid = subject_customer.get((r.get("subject_type"), r.get("subject_id")))
        name, phone = str(r.get("contact_name") or "").strip(), str(r.get("contact_phone") or "").strip()
        if not (name or phone):
            continue
        out.append({"name": name, "phone": phone, "type": "customer", "id": cid or "", "role": r.get("role") or "",
                    "source": "record_contacts", "owner_phone": "", "owner_name": "", "row_id": r.get("id")})
    return out


def plan(found: Iterable[dict], contacts: Iterable[dict], owner_cards: dict) -> dict:
    """What a run does: {"links": [{contact_id | new, name, phone, relation}], "new": [{key, name, phone}],
    "check": [{name, why}]}. `owner_cards` maps (type, id) to the card id of that customer / architect, so a person is
    never related to themselves. Running it again finds every relation already there and plans nothing."""
    by_key: dict = {}
    for c in contacts:
        k = c.get("phone_key") or norm_phone(c.get("phone"))
        if k and k not in by_key:
            by_key[k] = c
    have = {(c.get("id"), r.get("type"), r.get("id")) for c in contacts for r in (c.get("relations") or [])}
    # Someone with no number is known by name on the record they were on, so a second run doesn't make them again.
    named = {(str(c.get("name") or "").strip().lower(), r.get("type"), r.get("id"))
             for c in contacts for r in (c.get("relations") or [])}
    new: dict = {}
    links, check = [], []
    for p in found:
        label = p["name"] or p["phone"]
        if not p.get("id"):
            check.append({"name": label, "why": "the record it was on has no customer"})
            continue
        key = norm_phone(p["phone"])
        if p["phone"] and not key:
            check.append({"name": label, "why": f"'{p['phone']}' is not one phone number"})
            continue
        if key and not indian(p["phone"]):
            # Cards made here are +91; a number from another country is left to add by hand, never re-labelled.
            check.append({"name": label, "why": f"'{p['phone']}' looks like a number outside India: add it by hand"})
            continue
        if key and key == norm_phone(p.get("owner_phone")):
            continue                                       # the customer's / architect's own number again
        if not p["name"] and not key:
            continue
        card: Optional[dict] = by_key.get(key) if key else None
        if card is not None:
            if card.get("id") == owner_cards.get((p["type"], p["id"])):
                continue                                   # that is the person themselves
            if (card["id"], p["type"], p["id"]) in have:
                continue
            have.add((card["id"], p["type"], p["id"]))
            links.append({"contact_id": card["id"], "name": card.get("name") or p["name"], "phone": card.get("phone", ""),
                          "relation": relation(p["type"], p["id"], p["role"], p["source"])})
            continue
        if not key and (p["name"].lower(), p["type"], p["id"]) in named:
            continue
        nk = key or f"name:{p['name'].lower()}|{p['type']}|{p['id']}"
        if nk not in new:
            new[nk] = {"key": nk, "name": p["name"] or p["phone"], "phone": p["phone"] if key else "",
                       "related": set()}
        if (p["type"], p["id"]) in new[nk]["related"]:
            continue
        new[nk]["related"].add((p["type"], p["id"]))
        links.append({"new": nk, "name": new[nk]["name"], "phone": new[nk]["phone"],
                      "relation": relation(p["type"], p["id"], p["role"], p["source"])})
    cards = [{k: v for k, v in n.items() if k != "related"} for n in new.values()]
    return {"links": links, "new": cards, "check": check}
