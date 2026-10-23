"""Stock counts (step 2 of inventory audits, docs/STOCK_FLOW.md "Stock counts"): a count sheet remembers each item's
stock at the moment it was counted, goes Draft -> Counted -> Approved / Rejected, is approved by someone other than
the counter (inventory "approve"), and on approval only the difference found is posted as an Adjustment through the
stock ledger. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import stock_counts as scx  # noqa: E402
import tenancy  # noqa: E402

T = server.DEFAULT_TENANT
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def _h(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


ADMIN, SANA, MEERA, VIJAY, OUT = (_h("a1", "boss", "admin"), _h("s1", "sana"), _h("m1", "meera"),
                                  _h("v1", "vijay"), _h("o1", "oc", "admin"))
U_SANA = {"id": "s1", "tenant_id": T, "username": "sana", "name": "Sana", "role": "user", "role_id": "r-store"}
U_MEERA = {"id": "m1", "tenant_id": T, "username": "meera", "name": "Meera", "role": "user", "role_id": "r-mgr"}


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _item(iid, sku, qty, location="Ground", cost=1000, tenant=T):
    return {"id": iid, "tenant_id": tenant, "sku": sku, "name": f"ZZ {sku}", "qty": qty, "cost": cost, "mrp": 2 * cost,
            "location": location, "category": "Chairs", "division": "Furniture", "unit": "pcs"}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_counts"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            dict(U_SANA), dict(U_MEERA),
            {"id": "v1", "tenant_id": T, "username": "vijay", "name": "Vijay", "role": "user", "role_id": "r-view"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.roles.insert_many([
            {"id": "r-store", "tenant_id": T, "name": "Store", "permissions": [
                grant("inventory", "view", "create", "edit"), grant("tasks", "view", "create", "edit", scope="own")]},
            {"id": "r-mgr", "tenant_id": T, "name": "Stock manager", "permissions": [
                grant("inventory", "view", "create", "edit", "approve")]},
            {"id": "r-view", "tenant_id": T, "name": "Viewer", "permissions": [grant("inventory", "view")]}])
        await db.inventory.insert_many([
            _item("i1", "ZZ-CHAIR", 10), _item("i2", "ZZ-TABLE", 5), _item("i3", "ZZ-LAMP", 3),
            _item("i4", "ZZ-SOFA", 2, location="First"), _item("x1", "ZZ-CHAIR", 40, tenant="othercorp")])
    asyncio.run(seed())
    return TestClient(server.app), db


def _qty(db, iid):
    return asyncio.run(db.inventory.find_one({"id": iid}))["qty"]


def _moves(db, **q):
    return asyncio.run(db.stock_movements.find(q, {"_id": 0}).to_list(100))


def _new(c, who=SANA, **body):
    r = c.post("/api/stock-counts", json={"location": "Ground", **body}, headers=who)
    assert r.status_code == 200, r.text
    return r.json()


def _count(c, sc, rows, who=SANA):
    return c.put(f"/api/stock-counts/{sc['id']}/lines", json={"lines": rows}, headers=who)


def _stage(c, sc, stage, who=SANA, **body):
    return c.post(f"/api/stock-counts/{sc['id']}/stage", json={"stage": stage, **body}, headers=who)


def test_the_states_are_a_locked_workflow():
    assert tenancy.LOCKED_STAGES["stock_count"] == scx.SC_STATUSES
    assert tenancy.ENTITY_COLLECTION["stock_count"] == "stock_counts" and "stock_counts" in tenancy.TENANT_COLLECTIONS


def test_an_approved_count_corrects_stock_by_the_difference_found_when_it_was_counted(api):
    c, db = api
    sc = _new(c)
    assert sc["count_no"].startswith("SC/") and sc["status"] == "Draft" and sc["assigned_to"] == "Sana"
    assert [l["sku"] for l in sc["lines"]] == ["ZZ-CHAIR", "ZZ-LAMP", "ZZ-TABLE"]       # Ground floor only
    assert all(l["counted_qty"] is None and l["system_qty"] is None for l in sc["lines"])
    assert "cost" not in sc["lines"][0]                                                  # no landing price for Sana

    r = _count(c, sc, [{"inventory_id": "i1", "counted_qty": 8, "note": "2 missing"},
                       {"inventory_id": "i2", "counted_qty": "5"}])
    assert r.status_code == 200, r.text
    chair = next(l for l in r.json()["lines"] if l["sku"] == "ZZ-CHAIR")
    assert (chair["system_qty"], chair["counted_qty"], chair["difference"], chair["counted_by"]) == (10, 8, -2, "Sana")
    assert r.json()["summary"] == {"lines": 3, "counted": 2, "not_counted": 1, "with_difference": 1,
                                   "short": 2, "over": 0}

    # Three chairs are sold after the count and before the approval.
    assert c.post("/api/stock-movements", json={"type": "Issue", "product_id": "ZZ-CHAIR", "qty": 3},
                  headers=ADMIN).status_code == 200
    assert _qty(db, "i1") == 7

    assert _stage(c, sc, "Counted").status_code == 200
    assert _stage(c, sc, "Approved").status_code == 403                                 # Sana can't approve
    r = _stage(c, sc, "Approved", who=MEERA)
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["status"] == "Approved" and done["approved_by"] == "Meera" and done["self_approved"] is False
    assert [(a["sku"], a["qty"]) for a in done["adjustments"]] == [("ZZ-CHAIR", -2)]

    assert _qty(db, "i1") == 5            # 7 after the sale, less the 2 missing: the sale is not undone
    assert (_qty(db, "i2"), _qty(db, "i3")) == (5, 3)                                    # same / not counted
    (adj,) = _moves(db, type="Adjustment")
    assert (adj["qty"], adj["stock_count_id"], adj["source_doc"], adj["inventory_id"]) == (
        -2, sc["id"], sc["count_no"], "i1")
    assert "counted 8" in adj["reason"] and "showed 10" in adj["reason"] and adj["movement_no"]
    assert _stage(c, sc, "Approved", who=MEERA).status_code == 400                      # once only
    assert len(_moves(db, type="Adjustment")) == 1
    acts = asyncio.run(db.activities.find({"entity": "stock_count", "entity_id": sc["id"]}).to_list(20))
    assert [a["action"] for a in acts if a["action"] != "automation"] == ["create", "counted", "approved"]
    hist = asyncio.run(db.stock_counts.find_one({"id": sc["id"]}))["stage_history"]
    assert [h["to"] for h in hist] == ["Draft", "Counted", "Approved"]


def test_the_snapshot_is_taken_when_counted_and_kept_on_a_resave(api):
    c, db = api
    sc = _new(c)
    first = _count(c, sc, [{"inventory_id": "i2", "counted_qty": 4}]).json()
    at = next(l for l in first["lines"] if l["sku"] == "ZZ-TABLE")["counted_at"]
    asyncio.run(db.inventory.update_one({"id": "i2"}, {"$set": {"qty": 9}}))             # stock moves meanwhile
    again = _count(c, sc, [{"inventory_id": "i2", "counted_qty": 4, "note": "checked"}]).json()
    line = next(l for l in again["lines"] if l["sku"] == "ZZ-TABLE")
    assert (line["system_qty"], line["counted_at"], line["note"]) == (5, at, "checked")   # same count: same snapshot
    line = next(l for l in _count(c, sc, [{"inventory_id": "i2", "counted_qty": 6}]).json()["lines"]
                if l["sku"] == "ZZ-TABLE")
    assert (line["system_qty"], line["difference"]) == (9, -3)                          # recounted: new snapshot
    line = next(l for l in _count(c, sc, [{"inventory_id": "i2", "counted_qty": ""}]).json()["lines"]
                if l["sku"] == "ZZ-TABLE")
    assert (line["counted_qty"], line["system_qty"], line["difference"]) == (None, None, None)
    for bad in (-1, 2.5, "lots"):
        assert _count(c, sc, [{"inventory_id": "i2", "counted_qty": bad}]).status_code == 400
    assert _stage(c, sc, "Counted").status_code == 400                                  # nothing counted yet


def test_items_found_or_removed_and_one_open_count_per_item(api):
    c, db = api
    sc = _new(c)
    r = _count(c, sc, [{"inventory_id": "i4", "counted_qty": 1}, {"inventory_id": "i3", "remove": True}])
    assert r.status_code == 200, r.text
    assert sorted(l["sku"] for l in r.json()["lines"]) == ["ZZ-CHAIR", "ZZ-SOFA", "ZZ-TABLE"]
    assert _count(c, sc, [{"inventory_id": "x1", "counted_qty": 1}]).status_code == 400   # another company's item

    other = _new(c, location="", title="Whole store")          # only what isn't on the open count
    assert [l["sku"] for l in other["lines"]] == ["ZZ-LAMP"]
    assert sorted(s["sku"] for s in other["skipped"]) == ["ZZ-CHAIR", "ZZ-SOFA", "ZZ-TABLE"]
    r = _count(c, other, [{"inventory_id": "i1", "counted_qty": 1}])
    assert r.status_code == 400 and sc["count_no"] in r.json()["detail"]
    r = c.post("/api/stock-counts", json={"location": "First"}, headers=SANA)
    assert r.status_code == 400 and "already on an open stock count" in r.json()["detail"]
    assert _stage(c, sc, "Cancelled").status_code == 200                                # frees its items
    assert [l["sku"] for l in _new(c, location="First")["lines"]] == ["ZZ-SOFA"]


def test_only_a_draft_is_counted_and_a_sent_count_can_come_back(api):
    c, db = api
    sc = _new(c)
    _count(c, sc, [{"inventory_id": "i1", "counted_qty": 9}])
    assert _stage(c, sc, "Counted").status_code == 200
    r = _count(c, sc, [{"inventory_id": "i1", "counted_qty": 10}])
    assert r.status_code == 409 and "Draft" in r.json()["detail"]
    assert _stage(c, sc, "Draft").status_code == 200
    assert _count(c, sc, [{"inventory_id": "i1", "counted_qty": 10}]).status_code == 200
    assert _stage(c, sc, "Rejected", who=MEERA).status_code == 400                      # only from Counted
    assert _stage(c, sc, "Counted").status_code == 200
    r = _stage(c, sc, "Rejected", who=MEERA)
    assert r.status_code == 400 and "why" in r.json()["detail"]
    r = _stage(c, sc, "Rejected", who=MEERA, reason="ZZ count the back shelf too")
    assert r.status_code == 200 and r.json()["reject_reason"] == "ZZ count the back shelf too"
    assert _moves(db) == [] and _qty(db, "i1") == 10                                    # nothing posted
    for to in ("Approved", "Draft", "Cancelled"):
        assert _stage(c, sc, to, who=ADMIN).status_code == 400


def test_who_may_count_approve_and_see_the_values(api):
    c, db = api
    assert c.post("/api/stock-counts", json={"location": "Ground"}, headers=VIJAY).status_code == 403
    sc = _new(c)
    assert c.get(f"/api/stock-counts/{sc['id']}", headers=VIJAY).status_code == 200
    assert _count(c, sc, [{"inventory_id": "i1", "counted_qty": 12}], who=VIJAY).status_code == 403
    _count(c, sc, [{"inventory_id": "i1", "counted_qty": 12}])
    assert _stage(c, sc, "Counted", who=VIJAY).status_code == 403
    assert _stage(c, sc, "Counted").status_code == 200

    # Meera counts one line too: then she is a counter and may not approve either.
    view = c.get(f"/api/stock-counts/{sc['id']}", headers=ADMIN).json()
    assert view["lines"][0]["cost"] == 1000 and view["summary"]["difference_value"] == 2000   # admin sees values
    assert "difference_value" not in c.get(f"/api/stock-counts/{sc['id']}", headers=SANA).json()["summary"]
    assert _stage(c, sc, "Approved", who=VIJAY).status_code == 403                      # no approve right
    asyncio.run(db.stock_counts.update_one({"id": sc["id"]}, {"$set": {"lines.0.counted_by_id": "m1"}}))
    r = _stage(c, sc, "Approved", who=MEERA)
    assert r.status_code == 403 and "other than" in r.json()["detail"]
    r = _stage(c, sc, "Approved", who=ADMIN)                                            # an admin may; it's marked
    assert r.status_code == 200 and r.json()["self_approved"] is False
    assert _qty(db, "i1") == 12

    own = _new(c, who=ADMIN, location="First")
    _count(c, own, [{"inventory_id": "i4", "counted_qty": 1}], who=ADMIN)
    _stage(c, own, "Counted", who=ADMIN)
    r = _stage(c, own, "Approved", who=ADMIN)
    assert r.status_code == 200 and r.json()["self_approved"] is True and _qty(db, "i4") == 1


def test_another_company_sees_and_changes_nothing(api):
    c, db = api
    sc = _new(c)
    _count(c, sc, [{"inventory_id": "i1", "counted_qty": 1}])
    assert c.get("/api/stock-counts?status=all", headers=OUT).json() == []
    assert c.get(f"/api/stock-counts/{sc['id']}", headers=OUT).status_code == 404
    assert _count(c, sc, [{"inventory_id": "x1", "counted_qty": 1}], who=OUT).status_code == 404
    assert c.put(f"/api/stock-counts/{sc['id']}", json={"title": "x"}, headers=OUT).status_code == 404
    assert _stage(c, sc, "Counted", who=OUT).status_code == 404
    theirs = c.post("/api/stock-counts", json={}, headers=OUT).json()                    # their own items only
    assert [(l["inventory_id"], l["sku"]) for l in theirs["lines"]] == [("x1", "ZZ-CHAIR")]
    assert theirs["count_no"] == sc["count_no"]                                         # numbered per company
    assert [r["id"] for r in c.get("/api/stock-counts", headers=SANA).json()] == [sc["id"]]


def test_sent_twice_or_approved_twice_at_once_counts_once(api):
    c, db = api
    a = c.post("/api/stock-counts", json={"location": "Ground", "request_id": "req-1"}, headers=SANA).json()
    b = c.post("/api/stock-counts", json={"location": "Ground", "request_id": "req-1"}, headers=SANA).json()
    assert a["id"] == b["id"] and len(asyncio.run(db.stock_counts.find({}).to_list(10))) == 1
    _count(c, a, [{"inventory_id": "i1", "counted_qty": 6}, {"inventory_id": "i2", "counted_qty": 7}])
    _stage(c, a, "Counted")

    approve = server.stock_count_stage

    async def both():
        return await asyncio.gather(approve(a["id"], {"stage": "Approved"}, user=U_MEERA),
                                    approve(a["id"], {"stage": "Approved"}, user=U_MEERA),
                                    return_exceptions=True)
    results = asyncio.run(both())
    ok = [r for r in results if isinstance(r, dict)]
    refused = [r for r in results if isinstance(r, HTTPException)]
    assert len(ok) == 1 and len(refused) == 1 and refused[0].status_code in (400, 409)
    assert sorted(m["qty"] for m in _moves(db, type="Adjustment")) == [-4, 2]
    assert (_qty(db, "i1"), _qty(db, "i2")) == (6, 7)

    # Posting again (a retry after a failure part-way) never posts a line twice.
    again = asyncio.run(server._apply_stock_count(a["id"], U_MEERA))
    assert len(_moves(db, type="Adjustment")) == 2 and len(again["adjustments"]) == 2


def test_lines_saved_at_once_by_two_counters_both_stay(api):
    c, db = api
    sc = _new(c)
    put = server.stock_count_lines

    async def both():
        await asyncio.gather(put(sc["id"], {"lines": [{"inventory_id": "i1", "counted_qty": 1}]}, user=U_SANA),
                             put(sc["id"], {"lines": [{"inventory_id": "i2", "counted_qty": 2}]}, user=U_MEERA))
    asyncio.run(both())
    got = {l["sku"]: (l["counted_qty"], l["counted_by"]) for l in
           c.get(f"/api/stock-counts/{sc['id']}", headers=SANA).json()["lines"]}
    assert got["ZZ-CHAIR"] == (1, "Sana") and got["ZZ-TABLE"] == (2, "Meera")


def test_a_floor_typed_any_way_is_one_floor(api):
    c, db = api
    asyncio.run(db.inventory.insert_many([_item("g1", "ZZ-POUF", 4, location="GROUND FLOOR"),
                                          _item("g2", "ZZ-RUG", 1, location=" ground  floor"),
                                          _item("g3", "ZZ-VASE", 6, location="1 st floor")]))
    assert sorted(l["sku"] for l in _new(c, location="Ground Floor")["lines"]) == ["ZZ-POUF", "ZZ-RUG"]
    assert [l["sku"] for l in _new(c, location="1st Floor")["lines"]] == ["ZZ-VASE"]
    assert [l["sku"] for l in _new(c, location="", category="chairs", title="Chairs")["lines"]] == [
        "ZZ-CHAIR", "ZZ-LAMP", "ZZ-SOFA", "ZZ-TABLE"]


def _tasks(db, **q):
    return asyncio.run(db.tasks.find({"ref_type": "stock_count", **q}, {"_id": 0}).to_list(50))


def test_the_counter_and_then_the_approver_get_a_task(api):
    c, db = api
    r = c.put("/api/stock-flow/settings", json={"receiver": "Sana", "count_approver": "Meera"}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["count_approver"] == "Meera"
    r = c.put("/api/stock-flow/settings", json={"delivery_person": "Boss"}, headers=ADMIN)   # others stay
    assert r.json() == {"receiver": "Sana", "delivery_person": "Boss", "count_approver": "Meera"}

    sc = _new(c)
    assert sc["approver"] == "Meera"
    (count_task,) = _tasks(db)
    assert count_task["assigned_to"] == "Sana" and count_task["title"].startswith(f"Count the stock: {sc['count_no']}")
    _count(c, sc, [{"inventory_id": "i1", "counted_qty": 9}])
    _stage(c, sc, "Counted")
    open_tasks = _tasks(db, done=False)
    assert [(t["assigned_to"], t["priority"]) for t in open_tasks] == [("Meera", "High")]
    assert open_tasks[0]["title"] == f"Approve stock count {sc['count_no']} ({sc['title']})"
    r = c.put(f"/api/stock-counts/{sc['id']}", json={"approver": "Boss"}, headers=ADMIN)    # handed to someone else
    assert r.status_code == 200 and [t["assigned_to"] for t in _tasks(db, done=False)] == ["Boss"]
    assert _stage(c, sc, "Approved", who=ADMIN).status_code == 200
    assert _tasks(db, done=False) == []                                                  # closed by the approval
    assert c.post("/api/stock-counts", json={"location": "First", "approver": "Nobody"},
                  headers=SANA).status_code == 400                                       # a staff member only


def test_an_item_found_can_be_added_by_its_code(api):
    c, db = api
    sc = _new(c)
    r = _count(c, sc, [{"sku": "ZZ-SOFA", "counted_qty": 3}])
    assert r.status_code == 200, r.text
    sofa = next(l for l in r.json()["lines"] if l["sku"] == "ZZ-SOFA")
    assert (sofa["inventory_id"], sofa["system_qty"], sofa["difference"]) == ("i4", 2, 1)
    assert _count(c, sc, [{"sku": "ZZ-NOPE", "counted_qty": 1}]).status_code == 400
