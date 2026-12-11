"""Vendor orders stored in purchase_orders (docs/DATA_MODEL_FIXES.md "Vendor orders in purchase_orders"). The rest of
the suite already runs on the merged layout (tests/conftest.py); this file checks the store itself, the migration from
manufacturer_orders, and that the money is the same before and after. Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import po_store  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
OTHER_T = "zz-other-co"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
CLERK = {"Authorization": "Bearer " + auth.create_token("u1", "clerk", "user")}
USERS = [{"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
         {"id": "o1", "tenant_id": OTHER_T, "username": "other", "name": "Other Boss", "role": "admin"},
         {"id": "u1", "tenant_id": T, "username": "clerk", "name": "Clerk", "role": "user"}]


def run(coro):
    return asyncio.run(coro)


def _db(name):
    db = AsyncMongoMockClient()[name]
    assert isinstance(db, po_store.MergedDatabase)          # conftest gives every test the merged layout
    return db


def test_vendor_orders_and_pos_share_one_store_but_read_apart():
    db = _db("po_store_routing")
    run(db.manufacturer_orders.insert_one({"id": "MO1", "tenant_id": T, "order_code": "MO-1", "status": "Quoted"}))
    run(db.purchase_orders.insert_one({"id": "PO1", "tenant_id": T, "po_no": "PO-1", "status": "Draft"}))
    raw = db.raw
    assert run(raw.manufacturer_orders.count_documents({})) == 0           # nothing goes to the old store
    stored = {d["id"]: d for d in run(raw.purchase_orders.find({}, {"_id": 0}).to_list(10))}
    assert stored["MO1"]["type"] == "vendor_order" and stored["MO1"]["manufacturer_order_id"] == "MO1"
    assert stored["PO1"]["type"] == "purchase"
    run(raw.purchase_orders.insert_one({"id": "PO-OLD", "tenant_id": T, "status": "Issued"}))   # an older PO, no type

    assert [d["id"] for d in run(db.manufacturer_orders.find({}).to_list(10))] == ["MO1"]
    assert sorted(d["id"] for d in run(db.purchase_orders.find({}).to_list(10))) == ["PO-OLD", "PO1"]
    assert run(db.purchase_orders.count_documents({"tenant_id": T})) == 2
    assert run(db.manufacturer_orders.find_one({"id": "PO1"})) is None
    assert run(db.purchase_orders.find_one({"id": "MO1"})) is None
    assert run(db.purchase_orders.distinct("id")) == ["PO1", "PO-OLD"] or \
        sorted(run(db.purchase_orders.distinct("id"))) == ["PO-OLD", "PO1"]
    agg = run(db.manufacturer_orders.aggregate([{"$group": {"_id": None, "n": {"$sum": 1}}}]).to_list(1))
    assert agg[0]["n"] == 1
    # A write through one name never touches the other kind.
    run(db.purchase_orders.update_many({}, {"$set": {"seen": True}}))
    assert "seen" not in run(raw.purchase_orders.find_one({"id": "MO1"}))
    run(db.manufacturer_orders.delete_many({}))
    assert run(raw.purchase_orders.count_documents({})) == 2
    # Naming the type reaches both kinds on purpose.
    run(db.manufacturer_orders.insert_one({"id": "MO2", "tenant_id": T}))
    assert run(db.purchase_orders.count_documents({"type": {"$in": ["purchase", "vendor_order"]}})) == 2
    # Upserts through the vendor-order name land as vendor orders.
    run(db.manufacturer_orders.update_one({"id": "MO3", "tenant_id": T}, {"$set": {"status": "Quoted"}}, upsert=True))
    assert run(raw.purchase_orders.find_one({"id": "MO3"}))["type"] == "vendor_order"


def _seed_old_layout(raw):
    """Vendor orders and POs as they are stored before the merge."""
    run(raw.users.insert_many([dict(u) for u in USERS]))
    run(raw.purchase_orders.insert_many([
        {"id": "PO-A", "tenant_id": T, "po_no": "PO-2612-001", "status": "Issued", "date": "2026-12-02",
         "division": "D&W", "subtotal": 50000, "grand_total": 59000, "manufacturer_order_id": "MO-A"},
        {"id": "PO-B", "tenant_id": T, "po_no": "PO-2612-002", "status": "Draft", "date": "2026-12-03",
         "division": "D&W", "subtotal": 9000, "grand_total": 10620},
    ]))
    run(raw.manufacturer_orders.insert_many([
        # costed through its committed PO: must not be counted again
        {"id": "MO-A", "tenant_id": T, "order_code": "MO-2612-001", "status": "Confirmed", "date": "2026-12-02",
         "division": "D&W", "po_id": "PO-A", "final_total": 59000, "tax_amount": 9000},
        # counted itself
        {"id": "MO-B", "tenant_id": T, "order_code": "MO-2612-002", "status": "Delivered", "date": "2026-12-05",
         "division": "Furniture", "final_total": 23600, "tax_amount": 3600},
        {"id": "MO-C", "tenant_id": T, "order_code": "MO-2612-003", "status": "Quoted", "date": "2026-12-06",
         "division": "D&W", "final_total": 11800, "tax_amount": 1800},
        {"id": "MO-Z", "tenant_id": OTHER_T, "order_code": "MO-2612-001", "status": "Delivered",
         "date": "2026-12-05", "final_total": 1180, "tax_amount": 180},
    ]))


def _money_and_lists(client, headers):
    pnl = client.get("/api/finance/pnl?start=2026-12-01&end=2026-12-31&mask_other=false", headers=headers)
    assert pnl.status_code == 200, pnl.text
    mos = client.get("/api/manufacturer-orders", headers=headers).json()
    pos = client.get("/api/purchase-orders", headers=headers).json()
    rows = lambda r: r if isinstance(r, list) else r.get("items", r.get("rows", []))
    p = pnl.json()
    return ({"statement": p["statement"], "by_division": p["by_division"], "series": p["series"]},
            sorted(m["id"] for m in rows(mos)), sorted(x["id"] for x in rows(pos)))


def test_money_and_screens_are_the_same_before_and_after_the_merge(monkeypatch):
    merged = _db("po_store_money")
    raw = merged.raw
    _seed_old_layout(raw)
    client = TestClient(server.app)

    # Before: the code on the old layout (plain database, vendor orders in manufacturer_orders).
    monkeypatch.setattr(server, "db", raw)
    server.app.state.db = raw                                # conftest puts it back after the test
    before = _money_and_lists(client, ADMIN)
    assert before[0]["statement"]["vendor_cost"] == 70000.0                   # PO-A 50000 + MO-B 20000 (MO-A left to its PO)
    assert before[1] == ["MO-A", "MO-B", "MO-C"] and before[2] == ["PO-A", "PO-B"]

    # The merge, then the same code on the merged layout.
    done = run(po_store.migrate(raw))
    assert (done["copied"], done["refreshed"], done["id_clashes"]) == (4, 0, [])
    monkeypatch.setattr(server, "db", merged)
    server.app.state.db = merged                                # conftest puts it back after the test
    assert _money_and_lists(client, ADMIN) == before
    assert _money_and_lists(client, OTHER)[1] == ["MO-Z"]            # each company still sees only its own

    check = client.get("/api/admin/vendor-orders/merge", headers=ADMIN).json()
    assert check["plan"]["to_copy"] == 0 and check["plan"]["already_copied"] == 3
    assert check["check"]["originals"] == check["check"]["merged"] == 3
    assert check["check"]["vendor_order_cost_originals"] == check["check"]["vendor_order_cost_merged"]
    assert check["check"]["missing_from_merged"] == []
    assert client.get("/api/admin/vendor-orders/merge", headers=CLERK).status_code == 403


def test_migration_is_idempotent_refreshes_untouched_copies_and_keeps_edited_ones(monkeypatch):
    merged = _db("po_store_migrate")
    raw = merged.raw
    _seed_old_layout(raw)
    assert po_store.summary(run(po_store.plan(raw)))["to_copy"] == 4        # the dry run writes nothing
    assert run(raw.purchase_orders.count_documents({"type": "vendor_order"})) == 0
    run(po_store.migrate(raw))
    again = run(po_store.migrate(raw))
    assert (again["copied"], again["refreshed"], again["already_copied"]) == (0, 0, 4)

    # The old server edits MO-B during the deploy: the untouched copy follows.
    run(raw.manufacturer_orders.update_one({"id": "MO-B"}, {"$set": {"status": "Installed"}}))
    # MO-C was edited on the new layout and on the old one: the new one (live) is kept.
    run(merged.manufacturer_orders.update_one({"id": "MO-C"}, {"$set": {"notes": "ZZ new"}}))
    run(raw.manufacturer_orders.update_one({"id": "MO-C"}, {"$set": {"notes": "ZZ old"}}))
    third = run(po_store.migrate(raw))
    assert third["refreshed"] == 1 and third["changed_in_both"] == ["MO-C"]
    assert run(merged.manufacturer_orders.find_one({"id": "MO-B"}))["status"] == "Installed"
    assert run(merged.manufacturer_orders.find_one({"id": "MO-C"}))["notes"] == "ZZ new"

    # A PO already holding a vendor order's id is reported, never overwritten.
    run(raw.manufacturer_orders.insert_one({"id": "PO-B", "tenant_id": T, "order_code": "MO-X"}))
    clash = run(po_store.migrate(raw))
    assert clash["id_clashes"] == ["PO-B"]
    assert run(raw.purchase_orders.find_one({"id": "PO-B"}))["po_no"] == "PO-2612-002"

    # A stray PO number on an old vendor order never takes a PO's number; a taken order number is reported.
    run(raw.manufacturer_orders.insert_many([
        {"id": "MO-P", "tenant_id": T, "order_code": "MO-2612-020", "po_no": "PO-2612-001"},
        {"id": "MO-D", "tenant_id": T, "order_code": "MO-2612-002"}]))          # MO-B's number again
    from mongomock_motor import AsyncMongoMockCollection
    from pymongo.errors import DuplicateKeyError
    plain_update = AsyncMongoMockCollection.update_one

    def taken(self, flt, *a, **k):                     # the database's order-number rule refusing MO-D
        if flt.get("id") == "MO-D":
            raise DuplicateKeyError("E11000 duplicate key: order_code MO-2612-002")
        return plain_update(self, flt, *a, **k)
    monkeypatch.setattr(AsyncMongoMockCollection, "update_one", taken)
    last = run(po_store.migrate(raw))
    assert last["copied"] == 1 and [r["id"] for r in last["refused"]] == ["MO-D"]
    moved = run(raw.purchase_orders.find_one({"id": "MO-P"}))
    assert "po_no" not in moved and moved["po_ref"] == "PO-2612-001"


def test_admin_run_is_per_company_and_copy_back_restores_the_old_store(monkeypatch):
    merged = _db("po_store_admin")
    raw = merged.raw
    _seed_old_layout(raw)
    monkeypatch.setattr(server, "db", merged)
    server.app.state.db = merged                                # conftest puts it back after the test
    c = TestClient(server.app)
    out = c.post("/api/admin/vendor-orders/merge", headers=ADMIN).json()
    assert out["result"]["copied"] == 3                                   # this company only
    assert run(raw.purchase_orders.count_documents({"tenant_id": OTHER_T})) == 0
    assert c.post("/api/admin/vendor-orders/merge", headers=CLERK).status_code == 403

    # New work after the merge lives only in the merged store; copy-back writes it to the old one for a rollback.
    run(merged.manufacturer_orders.insert_one({"id": "MO-NEW", "tenant_id": T, "order_code": "MO-2612-009"}))
    run(merged.manufacturer_orders.update_one({"id": "MO-B"}, {"$set": {"status": "Installed"}}))
    back = c.post("/api/admin/vendor-orders/merge/copy-back", headers=ADMIN).json()
    assert back["written_back"] == 4
    old = {d["id"]: d for d in run(raw.manufacturer_orders.find({"tenant_id": T}, {"_id": 0}).to_list(10))}
    assert old["MO-B"]["status"] == "Installed" and "MO-NEW" in old
    assert all("type" not in d and "manufacturer_order_id" not in d for d in old.values())
    assert run(raw.manufacturer_orders.count_documents({"tenant_id": OTHER_T})) == 1     # theirs untouched
    assert run(raw.audit_log.count_documents({"action": {"$in": ["vendor_orders.merged",
                                                                  "vendor_orders.copied_back"]}})) == 2
