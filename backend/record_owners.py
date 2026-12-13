"""Record owners kept by account, not by name (docs/DATA_MODEL_FIXES.md "Owners are accounts").

Salesforce keeps a record's owner as OwnerId (a lookup to the User) and shows the user's name. This CRM has always kept
the owner as the person's display name (`by_user`, `assigned_to` …), and "own" / "team" scope compares those names.
Two things went wrong with names alone: renaming someone left their records under the old name (they disappeared from
"my" lists), and two staff with the same name shared each other's records.

So, beside each owner name, the record carries the owner's user id (`<field>_id`, server-owned), and:

- every save through the shared record routes fills it from the name (`owner_id_for`): the signed-in person's own id
  when the name is theirs, else the one account in the company with that name, else blank;
- two accounts in one company can't have the same name (`same_name`), so a name points at one person;
- renaming a person moves every record they own (by id, and by the old name on records saved before ids existed) to
  the new name (`rename`), so scope, lists and incentives follow them;
- a one-time fill gives existing records their owner id (`fill_ids`).

Scope still matches the name, which is now kept in step with the account.
"""
from __future__ import annotations

from typing import Optional

# collection -> (owner name field, owner id field)
OWNER_FIELDS: dict[str, tuple[str, str]] = {
    "visitors": ("attend_person", "attend_person_id"),
    "leads": ("assigned_to", "assigned_to_id"),
    "quotes": ("by_user", "by_user_id"),
    "sales": ("by_user", "by_user_id"),
    "invoices": ("by_user", "by_user_id"),
    "calls": ("by_user", "by_user_id"),
    "tasks": ("assigned_to", "assigned_to_id"),
    "meets": ("created_by", "created_by_id"),
    "purchase_orders": ("by_user", "by_user_id"),
    "manufacturer_orders": ("by_user", "by_user_id"),
    "vendor_rfqs": ("by_user", "by_user_id"),
    "order_sheets": ("by_user", "by_user_id"),
    "petty_cash": ("by_user", "by_user_id"),
}

# Names that point at a person but have no id beside them: renamed with the person (exact old name, only when nobody
# else in the company had that name). collection -> [(field, extra filter)]
NAME_ONLY_FIELDS: dict[str, list[tuple[str, dict]]] = {
    "projects": [("sales_rep_id", {})],
    "commission_payouts": [("payee", {"payee_type": "user"})],
}

_BLANK_ID = {"$in": [None, ""]}


def name_key(name) -> str:
    """How two names are compared: spacing and letter case ignored."""
    return " ".join(str(name or "").split()).casefold()


def same_name(name, users, except_id: str = "") -> Optional[dict]:
    """Another account in `users` (the company's) already called `name`, or None."""
    key = name_key(name)
    if not key:
        return None
    for u in users or ():
        if u.get("id") != except_id and name_key(u.get("name")) == key:
            return u
    return None


def owner_id_for(name, users, me: Optional[dict] = None) -> str:
    """The account a stored owner name stands for: the signed-in person when it is their name, else the only account
    in the company with that name, else ""."""
    key = name_key(name)
    if not key:
        return ""
    if me and me.get("id") and name_key(me.get("name")) == key:
        return me["id"]
    hits = [u for u in users or () if name_key(u.get("name")) == key and u.get("id")]
    return hits[0]["id"] if len(hits) == 1 else ""


def stamp(collection: str, doc: dict, users, me: Optional[dict] = None, existing: Optional[dict] = None) -> None:
    """Fill the owner id from the owner name being saved. A client never sets it: with no name in the save, an edit
    keeps the stored id, a create gets none."""
    pair = OWNER_FIELDS.get(collection)
    if not pair:
        return
    name_f, id_f = pair
    if name_f in doc:
        # A picker that sent the person's id beside their name is believed when that account has that name (two
        # people can't share a name now, but older accounts might).
        sent = str(doc.get(id_f) or "")
        if sent and any(u.get("id") == sent and name_key(u.get("name")) == name_key(doc.get(name_f)) for u in users or ()):
            return
        doc[id_f] = owner_id_for(doc.get(name_f), users, me)
    elif existing is None:
        doc[id_f] = ""
    else:
        doc.pop(id_f, None)


async def rename(db, tenant_id: str, user_id: str, old_name: str, new_name: str, *, sole: bool) -> dict:
    """Move what `user_id` owns from `old_name` to `new_name`. Records with their id follow always; records saved
    before ids existed follow by the exact old name only when `sole` (nobody else in the company had that name).
    {collection: records changed}."""
    out: dict[str, int] = {}
    if not tenant_id or not user_id or not new_name or old_name == new_name:
        return out
    for coll, (name_f, id_f) in OWNER_FIELDS.items():
        n = (await db[coll].update_many({"tenant_id": tenant_id, id_f: user_id},
                                        {"$set": {name_f: new_name}})).modified_count
        if sole and old_name:
            n += (await db[coll].update_many({"tenant_id": tenant_id, name_f: old_name, id_f: _BLANK_ID},
                                             {"$set": {name_f: new_name, id_f: user_id}})).modified_count
            n += (await db[coll].update_many({"tenant_id": tenant_id, name_f: old_name, id_f: {"$exists": False}},
                                             {"$set": {name_f: new_name, id_f: user_id}})).modified_count
        if n:
            out[coll] = n
    if sole and old_name:
        for coll, fields in NAME_ONLY_FIELDS.items():
            for field, extra in fields:
                n = (await db[coll].update_many({"tenant_id": tenant_id, field: old_name, **extra},
                                                {"$set": {field: new_name}})).modified_count
                if n:
                    out[f"{coll}.{field}"] = out.get(f"{coll}.{field}", 0) + n
    return out


async def fill_ids(db, tenant_id: str, users) -> dict:
    """Give existing records their owner id where the owner name belongs to exactly one account. Only empty ids are
    filled, so it can run again safely. {collection: records filled}."""
    by_key: dict[str, list[str]] = {}
    for u in users or ():
        if u.get("id") and name_key(u.get("name")):
            by_key.setdefault(name_key(u.get("name")), []).append(u["id"])
    out: dict[str, int] = {}
    for coll, (name_f, id_f) in OWNER_FIELDS.items():
        names = {}
        async for r in db[coll].find({"tenant_id": tenant_id, name_f: {"$nin": [None, ""]},
                                      "$or": [{id_f: {"$exists": False}}, {id_f: _BLANK_ID}]},
                                     {"_id": 0, name_f: 1}):
            names.setdefault(r.get(name_f), None)
        n = 0
        for name in names:
            ids = by_key.get(name_key(name)) or []
            if len(ids) != 1:
                continue
            n += (await db[coll].update_many({"tenant_id": tenant_id, name_f: name, id_f: _BLANK_ID},
                                             {"$set": {id_f: ids[0]}})).modified_count
            n += (await db[coll].update_many({"tenant_id": tenant_id, name_f: name, id_f: {"$exists": False}},
                                             {"$set": {id_f: ids[0]}})).modified_count
        if n:
            out[coll] = n
    return out
