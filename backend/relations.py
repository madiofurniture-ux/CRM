"""One connected record graph: customer and project links on every record.

Every business record answers "who is this for?" with `customer_id` and,
where it applies, "which project?" with `project_id`. This module is the
single place that keeps those links right:

* ``link(db, collection, doc, user, existing)`` runs on every create/update
  (make_crud and the conversion routes call it). It walks the chain the
  record already points at — payment → order → quotation → project →
  customer — fills the links that are missing, refuses a contradiction
  (a quotation for one customer pointing at another customer's project),
  and fills the record's display copies of the customer's name and phone
  from the customer record.
* ``propagate_customer(db, customer, user)`` runs after a customer is
  edited: LIVE copies (lead, visitor, project, meeting, call, task, survey)
  follow the customer; SNAPSHOTS on issued documents (quotation, order,
  invoice, payment) keep what was issued.
* ``backfill(db, user)`` links existing data once: by conversion chain and
  by phone (only when exactly one customer has that number), creating
  Prospect customers for enquiries whose phone has none. It only fills empty
  links, so running it twice changes nothing.

The display copies (`customer` / `name` / `phone` on a record) stay because
PDFs, WhatsApp buttons, Tally and every list read them; the server writes
them from the customer record, so they are a cache of the master, never a
second place to type it.
"""
from __future__ import annotations

import re
from typing import Any, Optional

import tenancy
from models import new_id, new_public_id, now_iso


class RelationError(ValueError):
    """A record points at two things that don't belong together."""


# collection -> (name field, phone field, live?)
# live = a copy that follows the customer record; otherwise a snapshot of
# what the document said when it was issued (filled only when empty).
DISPLAY = {
    "leads": ("name", "phone", True),
    "visitors": ("name", "phone", True),
    "projects": ("customer", "phone", True),
    "meets": ("with_person", None, True),
    "calls": ("name", "phone", True),
    "tasks": ("linked_entity_name", None, True),
    "dw_surveys": ("customer", "phone", True),
    "site_surveys": (None, None, True),
    "service_tickets": (None, None, True),
    "quotes": ("customer", "phone", False),
    "sales": ("customer", "phone", False),
    "invoices": ("customer", "phone", False),
    "payments": (None, "phone", False),
    "manufacturer_orders": (None, None, True),
    "purchase_orders": (None, None, True),
    # No phone field here (unlike every other entry): `phone` on a conversation
    # is the WhatsApp thread's own identity (what inbound messages are matched
    # and deduped on), not a display copy — a live phone_f would get silently
    # overwritten by the linked customer's own number on every edit, breaking
    # the thread. Only the display name follows the customer.
    "whatsapp_conversations": ("contact_name", None, True),
}
LINKED = set(DISPLAY)
# A new record of these kinds for someone not yet in the CRM creates them as
# a Prospect customer (name + phone are enough).
CREATES_CUSTOMER = {"leads", "quotes", "projects"}
# Collections whose records also carry project_id.
VENDOR_DOCS = {"purchase_orders", "manufacturer_orders"}
# Records whose form always sends the whole link, so a blank customer on edit means "not about a customer".
CUSTOMER_CLEARABLE = {"tasks", "whatsapp_conversations"}
HAS_PROJECT = {"meets", "tasks", "quotes", "sales", "invoices", "payments", "dw_surveys",
               "site_surveys", "service_tickets", "manufacturer_orders", "purchase_orders", "leads", "calls",
               "whatsapp_conversations"}


def norm_phone(value: Any) -> str:
    """Last ten digits — the part that identifies an Indian mobile whatever
    prefix (+91, 0, spaces) was typed."""
    digits = re.sub(r"\D", "", str(value or ""))
    return digits[-10:] if len(digits) >= 10 else ""


def phone_regex(value: Any) -> str:
    """lifecycle.phone_regex (whole number): the stored field ends in this number, however it was typed."""
    import lifecycle
    return lifecycle.phone_regex(value)


def phone_numbers(value: Any) -> tuple:
    """What a phone field holds: ("empty", []), ("short", [digits]) when there are digits but fewer than ten,
    ("one", [number]) or ("several", [numbers]) ("98490 12345 / 98480 54321"). Numbers are the last ten digits,
    as norm_phone reads them."""
    text = str(value or "").strip()
    digits = re.sub(r"\D", "", text)
    if not digits:
        return "empty", []
    found: list = []
    for part in re.split(r"[/,;|&]|\bor\b|\band\b", text, flags=re.I):
        d = re.sub(r"\D", "", part)
        chunks = [d[i:i + 10] for i in range(0, len(d), 10)] if len(d) >= 20 and len(d) % 10 == 0 else [d]
        for c in chunks:
            p = norm_phone(c)
            if p and p not in found:
                found.append(p)
    if not found:
        return "short", [digits]
    return ("one" if len(found) == 1 else "several"), found


def single_phone(value: Any) -> str:
    """The number when the field holds exactly one, else "". A field with several numbers is not matched or made
    into a customer by one of them: whose is it? A person decides (Admin → Data check lists it)."""
    kind, nums = phone_numbers(value)
    return nums[0] if kind == "one" else ""


async def _one(db, coll: str, rid: str, user: dict, fields: dict) -> Optional[dict]:
    if not rid:
        return None
    return await db[coll].find_one(tenancy.scope({"id": rid}, coll, user), {"_id": 0, **fields})


async def customer_by_phone(db, phone: Any, user: dict) -> Optional[dict]:
    """The one customer with this number, or None (none, or more than one, or a field of several numbers)."""
    p = single_phone(phone)
    if not p:
        return None
    rows = await db.customers.find(
        tenancy.scope({"phone": {"$regex": phone_regex(p)}}, "customers", user),
        {"_id": 0, "id": 1, "name": 1, "phone": 1}).to_list(3)
    return rows[0] if len(rows) == 1 else None


async def customer_with_alt_phone(db, phone: Any, user: dict) -> Optional[dict]:
    """A customer who has this number as their other number (`alt_phone`), if any. Such a person is not made into a
    second (Prospect) card: it is their number, so a person links it (Admin → Data check lists it)."""
    p = single_phone(phone)
    if not p:
        return None
    async for c in db.customers.find(tenancy.scope({"alt_phone": {"$nin": [None, ""]}}, "customers", user),
                                     {"_id": 0, "id": 1, "name": 1, "alt_phone": 1}):
        if p in phone_numbers(c.get("alt_phone"))[1]:
            return {"id": c["id"], "name": c.get("name", "")}
    return None


def _set(doc: dict, key: str, value: Any, existing: Optional[dict], label: str):
    """Fill a link, or refuse when the record already points elsewhere."""
    if not value:
        return
    have = doc.get(key) if doc.get(key) not in (None, "") else (existing or {}).get(key)
    if have and have != value:
        raise RelationError(label)
    if not doc.get(key):
        doc[key] = value


async def link(db, collection: str, doc: dict, user: dict, existing: Optional[dict] = None) -> dict:
    """Resolve and fill `customer_id` / `project_id` (and the chain links) on
    a record about to be saved. `doc` is the payload (whole doc on create,
    the changed fields on update); `existing` the stored record on update."""
    if collection not in LINKED:
        return doc
    if existing is not None and doc.get("customer_id") in (None, "") and existing.get("customer_id"):
        if collection in CUSTOMER_CLEARABLE and "customer_id" in doc:
            # A task can be re-pointed (customer → project → architect): a blank customer sent by its form unlinks it.
            existing = {k: v for k, v in existing.items() if k != "customer_id"}
        else:
            # Edit forms resend every field; a blank one never unlinks the customer.
            doc.pop("customer_id", None)
    cur = {**(existing or {}), **{k: v for k, v in doc.items() if v not in (None, "")}}
    if "project_id" in doc and doc["project_id"] in (None, ""):
        cur.pop("project_id", None)          # "no particular project" unlinks it
    if collection == "visitors" and str(cur.get("visit_kind") or "").lower() == "architect":
        # An architect who came in on their own is not a customer: never linked to one, even when their number is
        # also on a customer card (docs/VISITOR_TO_LEAD.md "Architects at the store").
        doc["customer_id"] = ""
        return doc

    # A payment against an invoice sits on that invoice's order, project and
    # customer too (so the order's paid and the invoice's balance move together).
    if collection == "payments" and cur.get("against_invoice_id"):
        inv = await _one(db, "invoices", cur["against_invoice_id"], user,
                         {"sale_id": 1, "project_id": 1, "customer_id": 1})
        if inv is None:
            raise RelationError("The selected invoice doesn't exist")
        _set(doc, "against_sale_id", inv.get("sale_id"), existing, "This invoice belongs to a different order")
        _set(doc, "project_id", inv.get("project_id"), existing, "This invoice belongs to a different project")
        _set(doc, "customer_id", inv.get("customer_id"), existing, "This invoice belongs to a different customer")
        cur = {**cur, **{k: v for k, v in doc.items() if v not in (None, "")}}

    # Vendor side: a vendor order sits on the PO raised for the same work; a PO or
    # vendor order sits on a sales order (one order, many POs). With no order named,
    # a project that has exactly one order gives it.
    if collection in VENDOR_DOCS:
        if collection == "manufacturer_orders" and cur.get("po_id"):
            po = await _one(db, "purchase_orders", cur["po_id"], user,
                            {"sale_id": 1, "quote_id": 1, "project_id": 1, "customer_id": 1})
            if po is None:
                raise RelationError("The linked purchase order doesn't exist")
            for key, label in (("sale_id", "sales order"), ("project_id", "project"), ("quote_id", "quotation")):
                _set(doc, key, po.get(key), existing, f"This vendor order's purchase order belongs to a different {label}")
            cur = {**cur, **{k: v for k, v in doc.items() if v not in (None, "")}}
        if cur.get("sale_id"):
            if await _one(db, "sales", cur["sale_id"], user, {"id": 1}) is None:
                raise RelationError("The selected sales order doesn't exist")
        elif cur.get("project_id"):
            rows = await db.sales.find(tenancy.scope({"project_id": cur["project_id"]}, "sales", user),
                                       {"_id": 0, "id": 1}).to_list(2)
            if len(rows) == 1:
                doc["sale_id"] = cur["sale_id"] = rows[0]["id"]

    # Walk up the chain: payment → order → quotation → project → customer.
    sale_id = cur.get("sale_id") or cur.get("against_sale_id")
    if sale_id:
        sale = await _one(db, "sales", sale_id, user, {"customer_id": 1, "project_id": 1, "quote_id": 1})
        if sale:
            if collection in VENDOR_DOCS and not cur.get("quote_id"):
                doc["quote_id"] = sale.get("quote_id") or ""
            if collection == "invoices" and not cur.get("quote_id"):
                doc["quote_id"] = sale.get("quote_id") or ""
            if collection in HAS_PROJECT:
                _set(doc, "project_id", sale.get("project_id"), existing, "This order belongs to a different project")
            _set(doc, "customer_id", sale.get("customer_id"), existing, "This order belongs to a different customer")
            cur = {**cur, **{k: v for k, v in doc.items() if v not in (None, "")}}
    if cur.get("quote_id") and collection != "quotes":
        quote = await _one(db, "quotes", cur["quote_id"], user, {"customer_id": 1, "project_id": 1})
        if quote:
            if collection in HAS_PROJECT and collection != "projects":
                _set(doc, "project_id", quote.get("project_id"), existing,
                     "This quotation belongs to a different project")
            _set(doc, "customer_id", quote.get("customer_id"), existing,
                 "This quotation belongs to a different customer")
            cur = {**cur, **{k: v for k, v in doc.items() if v not in (None, "")}}
    if cur.get("project_id") and collection != "projects":
        project = await _one(db, "projects", cur["project_id"], user, {"customer_id": 1})
        if project is None:
            raise RelationError("The selected project doesn't exist")
        _set(doc, "customer_id", project.get("customer_id"), existing,
             "The selected project belongs to a different customer")
        cur = {**cur, **{k: v for k, v in doc.items() if v not in (None, "")}}
    if cur.get("lead_id") and collection not in ("leads",):
        lead = await _one(db, "leads", cur["lead_id"], user, {"customer_id": 1})
        if lead and lead.get("customer_id") and not cur.get("customer_id"):
            doc["customer_id"] = lead["customer_id"]
            cur["customer_id"] = lead["customer_id"]

    name_f, phone_f, live = DISPLAY[collection]
    # No link yet: a typed phone that belongs to exactly one customer links it.
    if not cur.get("customer_id") and phone_f and doc.get(phone_f):
        match = await customer_by_phone(db, doc.get(phone_f), user)
        if match:
            doc["customer_id"] = match["id"]
            cur["customer_id"] = match["id"]

    cid = cur.get("customer_id")
    if not cid and existing is None and collection in CREATES_CUSTOMER:
        # A new enquiry, quotation or project for someone not yet in the CRM:
        # they become a (Prospect) customer here, once, instead of living only
        # as typed text on this record.
        name = str(doc.get(name_f) or "").strip()
        phone = single_phone(doc.get(phone_f)) if phone_f else ""
        if phone and await customer_with_alt_phone(db, phone, user):
            phone = ""
        if name and phone:
            new = {"id": new_id(), "created_at": now_iso(), "name": name, "phone": phone,
                   "email": doc.get("email") or "", "address": doc.get("location") or doc.get("site_address") or "",
                   "division": doc.get("division") or "Furniture", "stage": "Prospect",
                   "source": f"created from a new {collection[:-1]}"}
            await assign_code(db, new, user)
            tenancy.stamp(new, "customers", user)
            try:
                await db.customers.insert_one(dict(new))
                cid = doc["customer_id"] = new["id"]
                await link_earlier_walkins(db, new, user)
            except Exception:                 # raced with another save of the same phone
                match = await customer_by_phone(db, phone, user)
                cid = doc["customer_id"] = (match or {}).get("id", "")
    if not cid:
        return doc
    customer = await _one(db, "customers", cid, user, {"name": 1, "phone": 1, "address": 1})
    if customer is None:
        raise RelationError("The selected customer doesn't exist")
    linked_now = bool(doc.get("customer_id")) and doc.get("customer_id") != (existing or {}).get("customer_id")
    for field, value in ((name_f, customer.get("name")), (phone_f, customer.get("phone"))):
        if not field or not value:
            continue
        if live or linked_now or not cur.get(field):
            # Live copies follow the customer; a document gets the customer's
            # details when it is first linked, and keeps them after that.
            if collection in ("meets", "tasks") and cur.get(field):
                continue                     # a meeting's "with" may name someone else at the customer
            doc[field] = value
    return doc


async def link_earlier_walkins(db, customer: dict, user: dict) -> None:
    """A walk-in logged without a customer (typed straight in), or a lead with none, is tied to the customer that now
    has that number: the person's history shows on their customer page and the next search finds them
    (docs/VISITOR_TO_LEAD.md "Returning walk-ins"). Exact number, empty links only, never an architect's own visit;
    a number on two customers links nothing (Admin → Data check decides)."""
    p = single_phone(customer.get("phone"))
    if not p or not customer.get("id"):
        return
    match = await customer_by_phone(db, p, user)
    if not match or match["id"] != customer["id"]:
        return
    same = {"phone": {"$regex": re.escape(p) + "$"}, "customer_id": {"$in": [None, ""]}}
    await db.visitors.update_many(tenancy.scope({**same, "visit_kind": {"$ne": "architect"}}, "visitors", user),
                                  {"$set": {"customer_id": customer["id"]}})
    await db.leads.update_many(tenancy.scope(same, "leads", user), {"$set": {"customer_id": customer["id"]}})


async def propagate_customer(db, customer: dict, user: dict) -> dict:
    """Push a customer's current name and phone to every LIVE copy. Issued
    documents (quotations, orders, invoices, payments) keep their snapshot."""
    counts = {}
    for coll, (name_f, phone_f, live) in DISPLAY.items():
        if not live:
            continue
        patch = {}
        if name_f and customer.get("name") and coll not in ("meets", "tasks"):
            patch[name_f] = customer["name"]
        if phone_f and customer.get("phone"):
            patch[phone_f] = customer["phone"]
        if not patch:
            continue
        res = await db[coll].update_many(tenancy.scope({"customer_id": customer["id"]}, coll, user),
                                         {"$set": patch})
        if res.modified_count:
            counts[coll] = res.modified_count
    return counts


# ── one-time linking of existing data ─────────────────────────────────────
PHONE_LINKED = ("visitors", "leads", "quotes", "sales", "projects", "calls", "invoices", "dw_surveys",
                "payments")


async def _next_code(db, user: dict) -> int:
    rows = await db.customers.find(tenancy.scope({"code": {"$regex": "^C-"}}, "customers", user),
                                   {"_id": 0, "code": 1}).to_list(100000)
    nums = [int(m.group(1)) for r in rows for m in [re.match(r"C-(\d+)$", r.get("code") or "")] if m]
    return max(nums or [0]) + 1


async def assign_code(db, doc: dict, user: dict) -> None:
    """Short customer number people can quote and search ("C-0042")."""
    if not doc.get("code"):
        doc["code"] = f"C-{await _next_code(db, user):04d}"


async def _unique_public_id(db) -> str:
    """A `public_id` that isn't already taken. Checked across all tenants (not
    `tenancy.scope`'d) because it stands in for the record's real id in a URL —
    nothing about it needs to be tenant-scoped, and keeping the check global is
    simpler than reasoning about per-tenant collisions. Collisions are astronomically
    unlikely (36^11 keyspace) but the retry costs nothing."""
    for _ in range(8):
        candidate = new_public_id()
        if not await db.customers.find_one({"public_id": candidate}, {"_id": 1}):
            return candidate
    # Practically unreachable; widen instead of looping forever.
    return new_public_id(16)


async def assign_public_id(db, doc: dict) -> None:
    """Short, random, unguessable id to show in place of a customer's real database id
    (in the Customer detail page URL, for instance) — unlike `code`, it's not sequential,
    so it can't be walked by incrementing and gives away nothing about record count."""
    if not doc.get("public_id"):
        doc["public_id"] = await _unique_public_id(db)


async def backfill(db, user: dict, *, create_prospects: bool = True) -> dict:
    """Link existing records. Additive: only empty links are filled; names
    and phones on documents are left as they are."""
    report: dict[str, int] = {}

    def bump(key, n=1):
        if n:
            report[key] = report.get(key, 0) + n

    customers = await db.customers.find(tenancy.scope({}, "customers", user), {"_id": 0}).to_list(100000)
    # Customer numbers for everyone, oldest first.
    nxt = await _next_code(db, user)
    for c in sorted(customers, key=lambda c: str(c.get("created_at") or "")):
        if not c.get("code"):
            c["code"] = f"C-{nxt:04d}"
            nxt += 1
            await db.customers.update_one(tenancy.scope({"id": c["id"]}, "customers", user),
                                          {"$set": {"code": c["code"]}})
            bump("customer numbers assigned")
        if not c.get("public_id"):
            c["public_id"] = await _unique_public_id(db)
            await db.customers.update_one(tenancy.scope({"id": c["id"]}, "customers", user),
                                          {"$set": {"public_id": c["public_id"]}})
            bump("customer public ids assigned")
    by_phone: dict[str, list] = {}
    for c in customers:
        p = norm_phone(c.get("phone"))
        if p:
            by_phone.setdefault(p, []).append(c)
    others = {n for c in customers for n in phone_numbers(c.get("alt_phone"))[1]}   # someone's other number

    # Prospect customers for enquiries (leads, quotations) whose phone has none.
    if create_prospects:
        seen: dict[str, dict] = {}
        for coll, name_f in (("leads", "name"), ("quotes", "customer")):
            async for r in db[coll].find(tenancy.scope({"customer_id": {"$in": [None, ""]}}, coll, user),
                                         {"_id": 0, "phone": 1, name_f: 1, "email": 1, "division": 1,
                                          "location": 1, "date": 1}):
                p = single_phone(r.get("phone"))
                name = str(r.get(name_f) or "").strip()
                if not p or not name or p in by_phone or p in others:
                    continue
                prev = seen.get(p)
                if prev is None or str(r.get("date") or "") > prev["_date"]:
                    seen[p] = {"name": name, "phone": p, "email": r.get("email") or "",
                               "address": r.get("location") or "", "division": r.get("division") or "Furniture",
                               "_date": str(r.get("date") or "")}
        for p, s in sorted(seen.items(), key=lambda kv: kv[1]["_date"]):
            doc = {"id": new_id(), "created_at": now_iso(), "name": s["name"], "phone": p,
                   "email": s["email"], "address": s["address"], "division": s["division"],
                   "stage": "Prospect", "source": "linked from enquiries", "code": f"C-{nxt:04d}"}
            nxt += 1
            tenancy.stamp(doc, "customers", user)
            await db.customers.insert_one(dict(doc))
            by_phone[p] = [doc]
            bump("prospect customers created")

    # Link by conversion chain first (exact), then by phone (unique match only).
    async for p in db.projects.find(tenancy.scope({}, "projects", user), {"_id": 0, "id": 1, "sale_id": 1,
                                                                          "quote_id": 1, "customer_id": 1}):
        if p.get("sale_id"):
            r = await db.sales.update_one(tenancy.scope({"id": p["sale_id"], "project_id": {"$in": [None, ""]}},
                                                        "sales", user), {"$set": {"project_id": p["id"]}})
            bump("orders linked to their project", r.modified_count)
        if p.get("quote_id"):
            r = await db.quotes.update_one(tenancy.scope({"id": p["quote_id"], "project_id": {"$in": [None, ""]}},
                                                         "quotes", user), {"$set": {"project_id": p["id"]}})
            bump("quotations linked to their project", r.modified_count)
    for coll in PHONE_LINKED:
        _, phone_f, _ = DISPLAY[coll]
        async for r in db[coll].find(tenancy.scope({"customer_id": {"$in": [None, ""]}}, coll, user),
                                     {"_id": 0, "id": 1, phone_f: 1, "quote_id": 1, "sale_id": 1,
                                      "against_sale_id": 1, "against_invoice_id": 1}):
            cid = ""
            for key, src in (("quote_id", "quotes"), ("sale_id", "sales"), ("against_sale_id", "sales"),
                             ("against_invoice_id", "invoices")):
                if r.get(key) and not cid:
                    up = await db[src].find_one(tenancy.scope({"id": r[key]}, src, user), {"_id": 0, "customer_id": 1})
                    cid = (up or {}).get("customer_id") or ""
            if not cid:
                hits = by_phone.get(single_phone(r.get(phone_f)), [])
                cid = hits[0]["id"] if len(hits) == 1 else ""
            if cid:
                await db[coll].update_one(tenancy.scope({"id": r["id"]}, coll, user), {"$set": {"customer_id": cid}})
                bump(f"{coll} linked to a customer")
    await _backfill_vendor_and_stock_links(db, user, bump)
    # Records that hang off a project take its customer.
    for coll in ("meets", "tasks", "manufacturer_orders", "purchase_orders", "service_tickets", "site_surveys",
                 "projects"):
        q = {"customer_id": {"$in": [None, ""]}}
        if coll == "tasks":
            q["ref_type"] = "project"
        async for r in db[coll].find(tenancy.scope(q, coll, user), {"_id": 0, "id": 1, "project_id": 1, "ref": 1,
                                                                    "sale_id": 1, "quote_id": 1}):
            pid = r.get("project_id") or (r.get("ref") if coll == "tasks" else "")
            cid = ""
            if coll == "projects":
                for key, src in (("sale_id", "sales"), ("quote_id", "quotes")):
                    if r.get(key) and not cid:
                        up = await db[src].find_one(tenancy.scope({"id": r[key]}, src, user), {"_id": 0, "customer_id": 1})
                        cid = (up or {}).get("customer_id") or ""
            elif pid:
                proj = await db.projects.find_one(tenancy.scope({"id": pid}, "projects", user), {"_id": 0, "customer_id": 1})
                cid = (proj or {}).get("customer_id") or ""
            if cid:
                patch = {"customer_id": cid}
                if coll == "tasks" and not r.get("project_id"):
                    patch["project_id"] = pid
                await db[coll].update_one(tenancy.scope({"id": r["id"]}, coll, user), {"$set": patch})
                bump(f"{coll} linked to a customer")
    # Orders and quotations take their project's / quotation's customer when
    # still missing (the chain is exact where the phone was blank).
    for coll, up_key, up_coll in (("sales", "quote_id", "quotes"), ("quotes", "project_id", "projects")):
        async for r in db[coll].find(tenancy.scope({"customer_id": {"$in": [None, ""]},
                                                    up_key: {"$nin": [None, ""]}}, coll, user),
                                     {"_id": 0, "id": 1, up_key: 1}):
            up = await db[up_coll].find_one(tenancy.scope({"id": r[up_key]}, up_coll, user), {"_id": 0, "customer_id": 1})
            if (up or {}).get("customer_id"):
                await db[coll].update_one(tenancy.scope({"id": r["id"]}, coll, user),
                                          {"$set": {"customer_id": up["customer_id"]}})
                bump(f"{coll} linked to a customer")
    # Activities carry the links too, so a timeline is one query.
    for coll, entity in (("leads", "lead"), ("quotes", "quote"), ("sales", "sale"), ("projects", "project")):
        async for r in db[coll].find(tenancy.scope({"customer_id": {"$nin": [None, ""]}}, coll, user),
                                     {"_id": 0, "id": 1, "customer_id": 1, "project_id": 1}):
            patch = {"customer_id": r["customer_id"]}
            if r.get("project_id") or coll == "projects":
                patch["project_id"] = r.get("project_id") or r["id"]
            await db.activities.update_many(tenancy.scope({"entity": entity, "entity_id": r["id"],
                                                           "customer_id": {"$in": [None, ""]}}, "activities", user),
                                            {"$set": patch})
    return report


async def _backfill_vendor_and_stock_links(db, user: dict, bump) -> None:
    """Vendor / stock / cash lineage on existing rows. Additive: only empty
    links are filled, and money (a sale's paid, a wallet's balance) is never
    touched."""
    # PO / vendor order → the sales order: the PO a vendor order was raised for,
    # else the project's only order. A project with several orders is left for
    # a person (guessing would put a PO on the wrong order's margin).
    sales_by_project: dict[str, list] = {}
    async for sl in db.sales.find(tenancy.scope({"project_id": {"$nin": [None, ""]}}, "sales", user),
                                  {"_id": 0, "id": 1, "project_id": 1, "quote_id": 1}):
        sales_by_project.setdefault(sl["project_id"], []).append(sl)
    pos = {p["id"]: p async for p in db.purchase_orders.find(tenancy.scope({}, "purchase_orders", user), {"_id": 0})}
    mos = [m async for m in db.manufacturer_orders.find(tenancy.scope({}, "manufacturer_orders", user), {"_id": 0})]
    for coll, rows in (("purchase_orders", list(pos.values())), ("manufacturer_orders", mos)):
        for r in rows:
            if r.get("sale_id"):
                continue
            sale = None
            if coll == "manufacturer_orders" and r.get("po_id") and (pos.get(r["po_id"]) or {}).get("sale_id"):
                sale = {"id": pos[r["po_id"]]["sale_id"], "quote_id": pos[r["po_id"]].get("quote_id", "")}
            elif r.get("project_id") and len(sales_by_project.get(r["project_id"], [])) == 1:
                sale = sales_by_project[r["project_id"]][0]
            if sale:
                patch = {"sale_id": sale["id"]}
                if sale.get("quote_id") and not r.get("quote_id"):
                    patch["quote_id"] = sale["quote_id"]
                await db[coll].update_one(tenancy.scope({"id": r["id"]}, coll, user), {"$set": patch})
                r.update(patch)              # later vendor orders read it from their PO
                bump(f"{coll} linked to their sales order")
    # PO ↔ vendor order, both ways. A PO claimed by two vendor orders is left
    # alone (the first keeps it) and counted for a person to untangle.
    claimed: dict[str, str] = {}
    for m in sorted(mos, key=lambda m: str(m.get("created_at") or "")):
        po_id = m.get("po_id")
        if not po_id or po_id not in pos:
            continue
        if po_id in claimed:
            bump("vendor orders sharing a purchase order (review)")
            continue
        claimed[po_id] = m["id"]
        if pos[po_id].get("manufacturer_order_id") != m["id"]:
            await db.purchase_orders.update_one(tenancy.scope({"id": po_id}, "purchase_orders", user),
                                                {"$set": {"manufacturer_order_id": m["id"]}})
            bump("purchase orders linked to their vendor order")
    # Cashbook entries that paid a vendor order carry its PO, vendor and order.
    by_mo = {m["id"]: m for m in mos}
    async for e in db.cashbook_entries.find(tenancy.scope({"manufacturer_order_id": {"$nin": [None, ""]}},
                                                          "cashbook_entries", user), {"_id": 0}):
        m = by_mo.get(e["manufacturer_order_id"])
        if not m:
            continue
        patch = {k: v for k, v in (("vendor_id", m.get("vendor_id")), ("purchase_order_id", m.get("po_id")),
                                   ("sale_id", m.get("sale_id")), ("project_id", m.get("project_id")))
                 if v and not e.get(k)}
        if patch:
            await db.cashbook_entries.update_one(tenancy.scope({"id": e["id"]}, "cashbook_entries", user),
                                                 {"$set": patch})
            bump("vendor payments linked to their order")
    # Stock movements: the typed ids behind source_doc / ref_* / sku.
    items = {i["sku"]: i["id"] async for i in db.inventory.find(tenancy.scope({}, "inventory", user),
                                                                 {"_id": 0, "id": 1, "sku": 1}) if i.get("sku")}
    po_by_no = {p.get("po_no"): p["id"] for p in pos.values() if p.get("po_no")}
    sale_cache: dict[str, dict] = {}
    async for mv in db.stock_movements.find(tenancy.scope({}, "stock_movements", user), {"_id": 0}):
        patch: dict[str, Any] = {}
        if not mv.get("inventory_id") and items.get(mv.get("product_id")):
            patch["inventory_id"] = items[mv["product_id"]]
        if not mv.get("sale_id") and mv.get("ref_sale_id"):
            patch["sale_id"] = mv["ref_sale_id"]
        if not mv.get("invoice_id") and mv.get("ref_invoice_id"):
            patch["invoice_id"] = mv["ref_invoice_id"]
        if not mv.get("purchase_order_id") and mv.get("type") == "Receipt" and po_by_no.get(mv.get("source_doc")):
            patch["purchase_order_id"] = po_by_no[mv["source_doc"]]
        sid = mv.get("sale_id") or patch.get("sale_id")
        if sid and not (mv.get("project_id") and mv.get("customer_id")):
            if sid not in sale_cache:
                sale_cache[sid] = await _one(db, "sales", sid, user, {"project_id": 1, "customer_id": 1}) or {}
            for k in ("project_id", "customer_id"):
                if not mv.get(k) and sale_cache[sid].get(k):
                    patch[k] = sale_cache[sid][k]
        if patch:
            await db.stock_movements.update_one(tenancy.scope({"id": mv["id"]}, "stock_movements", user),
                                                {"$set": patch})
            bump("stock movements linked to their documents")
    # Receipts against an invoice whose order never counted them: reported, not
    # fixed — the order's paid is money, and loaded data may already include them.
    async for pay in db.payments.find(tenancy.scope({"against_invoice_id": {"$nin": [None, ""]},
                                                     "against_sale_id": {"$in": [None, ""]}}, "payments", user),
                                      {"_id": 0, "against_invoice_id": 1}):
        inv = await _one(db, "invoices", pay["against_invoice_id"], user, {"sale_id": 1})
        if (inv or {}).get("sale_id"):
            bump("receipts on an invoice but not on its order (review)")
