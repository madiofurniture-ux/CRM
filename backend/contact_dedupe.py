"""Duplicate people: find and merge them (docs/CONTACTS.md "Duplicates").

Three kinds of duplicate, from how the data was loaded:

* **The same contact card twice.** Opening Contacts ran two link-ups at once (the count and the list), and both made
  the same new cards. Same id, same person: the copies are folded into one.
* **Two contact cards for one phone number.** One person, two cards (say one made with the customer, another with the
  architect record before the cards were linked). Folded into one card carrying both roles, unless they point at two
  different customers or two different architects (then a person looks).
* **Two customers for one phone number.** Mostly Tally's: a debtor ledger whose name differs from the CRM customer's
  and has no GSTIN came in as a new customer. The CRM's customer is kept (it carries the quotations and orders); every
  record that pointed at the other one is pointed at it, it takes over the Tally ledger name (so the next refresh
  matches it), fills its empty details from the other, and the other is removed. Suggested when one of the two came
  from Tally or the names agree; other pairs are listed unticked for a person to decide.

Pure helpers over rows the route has read within the company; server.py's "Duplicates" block reads, writes and keeps
an undo record (`dedupe_runs`).
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

import contacts as contacts_mod

# Customer fields a merge never copies from the removed record onto the kept one.
KEEP_OWN = {"_id", "id", "tenant_id", "code", "public_id", "created_at", "created_by", "contact_id", "source",
            "updated_at", "stage"}
# Contact card fields the same.
CARD_OWN = {"_id", "id", "tenant_id", "created_at", "created_by", "roles", "customer_id", "architect_id", "vendor_id",
            "updated_at", "phone_key"}


def name_key(name) -> str:
    """Names compared loosely: case, spaces, punctuation and titles (Mr / Mrs / M/s) ignored."""
    s = re.sub(r"[^a-z0-9 ]+", " ", str(name or "").lower())
    words = [w for w in s.split() if w not in ("mr", "mrs", "ms", "m", "s", "dr", "sri", "shri", "smt")]
    return " ".join(words)


def names_agree(a, b) -> bool:
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    short, long_ = sorted((ka.split(), kb.split()), key=len)
    return all(w in long_ for w in short)                       # "Ravi" / "Ravi Kumar K", "Kumar Ravi" / "Ravi Kumar"


def _is_tally(c: dict) -> bool:
    return str(c.get("source") or "") == "tally"


def _keep_order(c: dict, linked: dict) -> tuple:
    """Which customer of a group is kept: a CRM one before a Tally one, then the one with more records, then the
    oldest."""
    return (_is_tally(c), -int(linked.get(c.get("id"), 0)), str(c.get("created_at") or "9999"), str(c.get("id")))


def plan_customers(customers: Iterable[dict], linked: Optional[dict] = None) -> list:
    """Customers sharing one phone number: [{key, keep, drop: [..], suggest, why}]. `linked` = {customer id: how many
    records point at it}. A number that is several numbers, or none, groups nothing."""
    linked = linked or {}
    groups: dict = {}
    for c in customers:
        p = contacts_mod.norm_phone(c.get("phone"))
        if p:
            groups.setdefault(p, []).append(c)
    out = []
    for p, rows in sorted(groups.items()):
        if len(rows) < 2:
            continue
        rows = sorted(rows, key=lambda c: _keep_order(c, linked))
        keep, drop = rows[0], rows[1:]
        tally = any(_is_tally(d) for d in drop)
        agree = all(names_agree(keep.get("name"), d.get("name")) for d in drop)
        ledgers = {name_key(c.get("tally_ledger_name")) for c in rows if c.get("tally_ledger_name")}
        why = ("Two Tally ledgers: check before merging (each refresh keeps both)" if len(ledgers) > 1 else
               "Came in from Tally under another name" if tally else
               "Same number, same name" if agree else "Same number, different names: check before merging")
        if len(ledgers) > 1:
            tally = agree = False
        brief = lambda c: {"id": c.get("id", ""), "name": c.get("name", ""), "code": c.get("code", ""),  # noqa: E731
                           "source": c.get("source", ""), "records": int(linked.get(c.get("id"), 0)),
                           "tally_ledger_name": c.get("tally_ledger_name", "")}
        out.append({"key": p, "keep": brief(keep), "drop": [brief(d) for d in drop], "suggest": tally or agree,
                    "why": why})
    return out


def fill_from(kept: dict, other: dict, own: set) -> dict:
    """The $set that fills the kept record's empty fields from the other one (nothing it has is overwritten)."""
    upd = {}
    for k, v in other.items():
        if k in own or v in (None, "", [], {}):
            continue
        if kept.get(k) in (None, "", [], {}):
            upd[k] = v
    return upd


def plan_cards(cards: Iterable[dict], customer_map: Optional[dict] = None) -> dict:
    """Contact cards to fold together. `cards` are the stored documents (with `_id`); `customer_map` {removed customer
    id: kept customer id} is applied first (cards of merged customers then share a customer).

    Returns {"copies": [{"keep": _id, "drop": [_id..], "id"}], "merge": [{"keep": card id, "drop": [card ids], "name"}],
    "check": [{"name", "phone", "why"}]}. Copies are the same id stored more than once; merges are different cards
    for one person (same phone number, or the same customer)."""
    customer_map = customer_map or {}
    by_id: dict = {}
    for c in cards:
        by_id.setdefault(c.get("id"), []).append(c)
    copies = []
    single = []
    for cid, rows in by_id.items():
        rows = sorted(rows, key=lambda r: (str(r.get("created_at") or "9999"), str(r.get("_id"))))
        if len(rows) > 1:
            copies.append({"id": cid, "keep": rows[0]["_id"], "drop": [r["_id"] for r in rows[1:]]})
        single.append(rows[0])

    def cust(c):
        x = c.get("customer_id") or ""
        return customer_map.get(x, x)

    # One person = cards sharing a phone number or a customer (union of both).
    parent = {c["id"]: c["id"] for c in single}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    first_by: dict = {}
    for c in single:
        for key in (("p", contacts_mod.norm_phone(c.get("phone_key") or c.get("phone"))), ("c", cust(c))):
            if key[1]:
                if key in first_by:
                    join(first_by[key], c["id"])
                else:
                    first_by[key] = c["id"]
    people: dict = {}
    for c in single:
        people.setdefault(find(c["id"]), []).append(c)

    merge, check = [], []
    for rows in people.values():
        if len(rows) < 2:
            continue
        custs = {cust(r) for r in rows if cust(r)}
        archs = {r.get("architect_id") for r in rows if r.get("architect_id")}
        vends = {r.get("vendor_id") for r in rows if r.get("vendor_id")}
        name = rows[0].get("name", "")
        phone = contacts_mod.norm_phone(rows[0].get("phone"))
        if len(custs) > 1:
            check.append({"name": name, "phone": phone, "why": "two different customers have this number"})
            continue
        if len(archs) > 1:
            check.append({"name": name, "phone": phone, "why": "two different architects have this number"})
            continue
        if len(vends) > 1:
            check.append({"name": name, "phone": phone, "why": "two different vendor contacts have this number"})
            continue
        # Keep the card that already has the customer's id, else one with a customer, else an architect, else oldest.
        c_id = next(iter(custs), "")
        rows = sorted(rows, key=lambda r: (r["id"] != c_id, not cust(r), not r.get("architect_id"),
                                           str(r.get("created_at") or "9999"), r["id"]))
        merge.append({"keep": rows[0]["id"], "drop": [r["id"] for r in rows[1:]], "name": rows[0].get("name", ""),
                      "customer_id": c_id, "architect_id": next(iter(archs), ""), "vendor_id": next(iter(vends), "")})
    return {"copies": copies, "merge": merge, "check": check}


def merged_card(kept: dict, others: list, customer_id: str = "", architect_id: str = "", vendor_id: str = "") -> dict:
    """The $set for the kept card: its empty fields filled from the others, every role and link they had."""
    upd: dict = {}
    for o in others:
        upd.update({k: v for k, v in fill_from({**kept, **upd}, o, CARD_OWN).items()})
    roles = set(contacts_mod.roles_of(kept))
    for o in others:
        roles |= set(contacts_mod.roles_of(o))
    links = {"customer_id": customer_id, "architect_id": architect_id, "vendor_id": vendor_id}
    for f, v in links.items():
        if v:
            upd[f] = v
    for role, f in contacts_mod.ROLE_LINK.items():
        if links.get(f):
            roles.add(role)
    upd["roles"] = [r for r in contacts_mod.ROLES if r in roles]
    # Related contacts (docs/CONTACTS.md "Related contacts"): every relation the cards had, once each.
    rels, seen = [], set()
    for c in [kept, *others]:
        for r in c.get("relations") or []:
            k = (r.get("type"), r.get("id"))
            if k not in seen:
                seen.add(k)
                rels.append(r)
    if rels:
        upd["relations"] = rels
    if "phone" in upd:
        upd["phone_key"] = contacts_mod.norm_phone(upd["phone"])
    return upd
