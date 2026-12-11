"""Vendor orders live in purchase_orders (next phase 6, docs/DATA_MODEL_FIXES.md "Vendor orders in purchase_orders").

One store for everything bought from a vendor: `purchase_orders` rows carry `type` "purchase" (a PO) or "vendor_order"
(what used to be a `manufacturer_orders` row; its id is kept and repeated in `manufacturer_order_id`).

`merged(db)` wraps the database so the code keeps its two names:
  * db.manufacturer_orders / db["manufacturer_orders"] -> purchase_orders rows with type "vendor_order"
    (every filter gets type = vendor_order, every insert is stamped with it and with manufacturer_order_id);
  * db.purchase_orders -> purchase_orders rows that are not vendor orders (unless a query names `type` itself);
  * everything else -> the database as it is.
So routes, reports, P&L (finance_lineage.counted_mos still sees POs and vendor orders apart), the Recycle Bin and the
go-live reset keep their behaviour. `merged(db).raw` is the plain database (migration only).

`migrate(raw, tenant_id=None)` copies `manufacturer_orders` rows into purchase_orders (originals untouched, kept as the
backup and for `copy_back`). It runs at start-up and again a while later, so an edit made by the old server during a
deploy is picked up: a copy is refreshed from its original only while nobody has changed the copy since.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

STORE = "purchase_orders"
LEGACY = "manufacturer_orders"
VENDOR = "vendor_order"
PURCHASE = "purchase"
MERGE_FIELDS = ("type", "manufacturer_order_id", "merged_from", "merged_at", "merged_source_hash")


def _with_type(flt, mode):
    q = dict(flt or {})
    if "type" in q:                       # a query that names the type decides for itself
        return q
    q["type"] = VENDOR if mode == VENDOR else {"$ne": VENDOR}
    return q


def _stamp(doc, mode):
    if not isinstance(doc, dict):
        return doc
    if mode == VENDOR:
        doc["type"] = VENDOR
        if doc.get("id"):
            doc.setdefault("manufacturer_order_id", doc["id"])
    else:
        doc.setdefault("type", PURCHASE)
    return doc


class TypedCollection:
    """One of the two kinds of row in purchase_orders, used like a collection."""

    def __init__(self, raw_coll, mode, name):
        self._c = raw_coll
        self._mode = mode
        self.name = name

    def __getattr__(self, item):                    # indexes and anything else: the shared collection
        return getattr(self._c, item)

    # reads
    def find(self, filter=None, *a, **k):
        return self._c.find(_with_type(filter, self._mode), *a, **k)

    def find_one(self, filter=None, *a, **k):
        return self._c.find_one(_with_type(filter, self._mode), *a, **k)

    def count_documents(self, filter=None, *a, **k):
        return self._c.count_documents(_with_type(filter, self._mode), *a, **k)

    def estimated_document_count(self, *a, **k):
        return self._c.count_documents(_with_type({}, self._mode))

    def distinct(self, key, filter=None, *a, **k):
        return self._c.distinct(key, _with_type(filter, self._mode), *a, **k)

    def aggregate(self, pipeline, *a, **k):
        return self._c.aggregate([{"$match": _with_type({}, self._mode)}, *list(pipeline)], *a, **k)

    # writes
    def insert_one(self, doc, *a, **k):
        return self._c.insert_one(_stamp(doc, self._mode), *a, **k)

    def insert_many(self, docs, *a, **k):
        return self._c.insert_many([_stamp(d, self._mode) for d in docs], *a, **k)

    def replace_one(self, filter, doc, *a, **k):
        return self._c.replace_one(_with_type(filter, self._mode), _stamp(doc, self._mode), *a, **k)

    def update_one(self, filter, update, *a, **k):
        return self._c.update_one(_with_type(filter, self._mode), update, *a, **k)

    def update_many(self, filter, update, *a, **k):
        return self._c.update_many(_with_type(filter, self._mode), update, *a, **k)

    def find_one_and_update(self, filter, update, *a, **k):
        return self._c.find_one_and_update(_with_type(filter, self._mode), update, *a, **k)

    def find_one_and_replace(self, filter, doc, *a, **k):
        return self._c.find_one_and_replace(_with_type(filter, self._mode), _stamp(doc, self._mode), *a, **k)

    def find_one_and_delete(self, filter, *a, **k):
        return self._c.find_one_and_delete(_with_type(filter, self._mode), *a, **k)

    def delete_one(self, filter, *a, **k):
        return self._c.delete_one(_with_type(filter, self._mode), *a, **k)

    def delete_many(self, filter, *a, **k):
        return self._c.delete_many(_with_type(filter, self._mode), *a, **k)


class MergedDatabase:
    """The database with vendor orders served from purchase_orders."""

    def __init__(self, raw):
        object.__setattr__(self, "raw", raw)
        object.__setattr__(self, "_typed", {
            LEGACY: TypedCollection(raw[STORE], VENDOR, LEGACY),
            STORE: TypedCollection(raw[STORE], PURCHASE, STORE),
        })

    def __getitem__(self, name):
        return self._typed.get(name) or self.raw[name]

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        typed = self._typed.get(name)
        return typed if typed is not None else getattr(self.raw, name)

    def get_collection(self, name, *a, **k):
        return self._typed.get(name) or self.raw.get_collection(name, *a, **k)


def merged(db):
    return db if isinstance(db, MergedDatabase) else MergedDatabase(db)


def raw_of(db):
    return db.raw if isinstance(db, MergedDatabase) else db


# ── migration ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _content_hash(doc: dict) -> str:
    body = {k: v for k, v in doc.items() if k != "_id" and k not in MERGE_FIELDS}
    return hashlib.sha1(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def _copy_of(original: dict) -> dict:
    doc = {k: v for k, v in original.items() if k != "_id"}
    if doc.get("po_no"):              # the PO number rule (unique per company) is for POs; keep the text under po_ref
        doc["po_ref"] = doc.pop("po_no")
    doc.update({"type": VENDOR, "manufacturer_order_id": original["id"], "merged_from": LEGACY,
                "merged_at": datetime.now(timezone.utc).isoformat(), "merged_source_hash": _content_hash(original)})
    return doc


async def plan(raw, tenant_id: str | None = None) -> dict:
    """What migrate would do; writes nothing. tenant_id None = every company (start-up only)."""
    raw = raw_of(raw)
    q = {"tenant_id": tenant_id} if tenant_id else {}
    originals = await raw[LEGACY].find(q, {"_id": 0}).to_list(None)
    ids = [o["id"] for o in originals if o.get("id")]
    existing = {d["id"]: d for d in await raw[STORE].find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)}
    out = {"copy": [], "refresh": [], "same": [], "edited_since": [], "clash": [], "no_id": 0}
    for o in originals:
        oid = o.get("id")
        if not oid:
            out["no_id"] += 1
            continue
        have = existing.get(oid)
        if have is None:
            out["copy"].append(o)
        elif have.get("type") != VENDOR or have.get("tenant_id") != o.get("tenant_id"):
            out["clash"].append(oid)                      # a PO (or another company's row) already has this id
        elif have.get("merged_source_hash") == _content_hash(o):
            out["same"].append(oid)
        elif _content_hash(have) == have.get("merged_source_hash"):
            out["refresh"].append(o)                      # the original changed, the copy hasn't been touched
        else:
            out["edited_since"].append(oid)               # both changed: the copy (the live one) wins
    return out


def summary(p: dict) -> dict:
    return {"to_copy": len(p["copy"]), "to_refresh": len(p["refresh"]), "already_copied": len(p["same"]),
            "changed_in_both": p["edited_since"][:50], "id_clashes": p["clash"][:50], "without_id": p["no_id"]}


async def migrate(raw, tenant_id: str | None = None) -> dict:
    """Copy (and refresh untouched copies of) vendor orders into purchase_orders. Idempotent."""
    raw = raw_of(raw)
    p = await plan(raw, tenant_id)
    copied = refreshed = 0
    refused = []
    for o in p["copy"]:
        try:
            await raw[STORE].update_one({"id": o["id"]}, {"$setOnInsert": _copy_of(o)}, upsert=True)
            copied += 1
        except Exception as e:                            # a unique rule (order number) already taken: report it
            refused.append({"id": o["id"], "reason": str(e)[:200]})
    for o in p["refresh"]:
        try:
            await raw[STORE].replace_one({"id": o["id"], "type": VENDOR, "tenant_id": o.get("tenant_id")}, _copy_of(o))
            refreshed += 1
        except Exception as e:
            refused.append({"id": o["id"], "reason": str(e)[:200]})
    return {**summary(p), "copied": copied, "refreshed": refreshed, "refused": refused[:50]}


async def copy_back(raw, tenant_id: str) -> int:
    """Rollback aid: write this company's vendor orders back to manufacturer_orders as they are now."""
    raw = raw_of(raw)
    rows = await raw[STORE].find({"tenant_id": tenant_id, "type": VENDOR}, {"_id": 0}).to_list(None)
    for r in rows:
        doc = {k: v for k, v in r.items() if k not in MERGE_FIELDS}
        await raw[LEGACY].replace_one({"id": r["id"], "tenant_id": tenant_id}, doc, upsert=True)
    return len(rows)
