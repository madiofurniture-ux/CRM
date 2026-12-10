"""Finish selections for Madio Architectural Plasters (docs/DATA_MODEL_FIXES.md "Finish selections").
Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import finishes as fin  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
OTHER_T = "zz-other-co"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
CLERK = {"Authorization": "Bearer " + auth.create_token("u1", "clerk", "user")}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["finish_selections"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "o1", "tenant_id": OTHER_T, "username": "other", "name": "Other Boss", "role": "admin"},
        {"id": "u1", "tenant_id": T, "username": "clerk", "name": "Clerk", "role": "user"},
    ]))
    for pid, div in (("P1", "MAP"), ("P2", "D&W")):
        run(db.projects.insert_one({"id": pid, "tenant_id": T, "project_no": f"PRJ-{pid}", "division": div,
                                    "customer": "ZZ Owner", "customer_id": "C1", "lead_id": "", "status": "Active"}))
    run(db.customers.insert_one({"id": "C1", "tenant_id": T, "name": "ZZ Owner", "phone": "9000000091"}))
    run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _sel(c, **body):
    r = c.post("/api/finish-selections", headers=ADMIN, json={"project_id": "P1", "shade": "ZZ Ivory", "code": "MSL-12",
                                                              "texture": "Venetian", "area_name": "Living", **body})
    assert r.status_code == 200, r.text
    return r.json()


def _approve(c, sid):
    r = c.post(f"/api/finish-selections/{sid}/approve", headers=ADMIN, json={"approved_by_customer": "ZZ Client"})
    assert r.status_code == 200, r.text
    return r.json()


def test_rules():
    with pytest.raises(ValueError):
        fin.clean({"area_name": "x"})
    approved = {"status": fin.APPROVED, "shade": "A", "approved_by_customer": "X"}
    assert fin.clean({"shade": "B"}, approved)["status"] == fin.PROPOSED          # a new shade needs a new yes
    assert "status" not in fin.clean({"notes": "n"}, approved)
    sels = {"s1": {"status": fin.APPROVED}, "s2": {"status": fin.PROPOSED, "shade": "Sand"}}
    probs = fin.line_problems([{"description": "Wall A", "finish_selection_id": "s1"},
                               {"description": "Wall B", "finish_selection_id": "s2"},
                               {"description": "Wall C"}, {"description": "Wall D", "finish_selection_id": "zz"}], sels)
    assert probs == ["Wall B: finish Sand is Proposed", "Wall C: no finish chosen", "Wall D: its finish isn't on this project"]


def test_propose_approve_reject_and_reopen(ctx):
    c, db = ctx
    s = _sel(c)
    assert s["status"] == "Proposed" and s["division"] == "MAP" and s["tenant_id"] == T
    a = _approve(c, s["id"])
    assert a["status"] == "Approved" and a["approved_at"] and a["approved_by_id"] == "a1"
    assert c.post(f"/api/finish-selections/{s['id']}/approve", headers=ADMIN, json={}).status_code == 400
    r = c.put(f"/api/finish-selections/{s['id']}", headers=ADMIN, json={"shade": "ZZ Pearl"})
    assert r.json()["status"] == "Proposed" and r.json()["approved_by_customer"] == ""
    r = c.post(f"/api/finish-selections/{s['id']}/reject", headers=ADMIN, json={"reason": "ZZ too dark"})
    assert r.json()["status"] == "Rejected" and r.json()["rejected_reason"] == "ZZ too dark"
    assert c.post("/api/finish-selections", headers=ADMIN, json={"project_id": "P2", "shade": "x"}).status_code == 400
    assert [x["id"] for x in c.get("/api/finish-selections?project_id=P1", headers=ADMIN).json()] == [s["id"]]


def test_sample_approval_milestone_needs_an_approved_finish(ctx):
    c, _db = ctx
    r = c.post("/api/projects/P1/milestones", headers=ADMIN, json={"name": "Sample Approval", "done": True})
    assert r.status_code == 400 and "finish" in r.json()["detail"]
    _approve(c, _sel(c)["id"])
    assert c.post("/api/projects/P1/milestones", headers=ADMIN,
                  json={"name": "Sample Approval", "done": True}).status_code == 200


def test_order_needs_every_line_finished_and_approved(ctx):
    c, db = ctx
    rq = c.post("/api/quotes", headers=ADMIN, json={"date": "2026-12-07", "customer": "ZZ Owner", "phone": "9000000091",
                                                   "division": "MAP", "stage": "Quoted", "project_id": "P1"})
    assert rq.status_code == 200, rq.text
    q = rq.json()
    s = _sel(c, quote_id=q["id"])
    line = c.post("/api/quote-lines", headers=ADMIN, json={"quote_id": q["id"], "description": "ZZ Living wall",
                                                           "qty": 400, "unit": "sqft", "rate": 90}).json()
    r = c.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ADMIN)
    assert r.status_code == 409 and "no finish chosen" in r.json()["detail"]
    assert c.put(f"/api/quote-lines/{line['id']}", headers=ADMIN,
                 json={**{k: line[k] for k in ("quote_id", "description", "qty", "unit", "rate")},
                       "finish_selection_id": s["id"]}).status_code == 200
    r = c.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ADMIN)
    assert r.status_code == 409 and "Proposed" in r.json()["detail"]
    _approve(c, s["id"])
    r = c.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ADMIN)
    assert r.status_code == 200, r.text
    sale = run(db.sales.find_one({"quote_id": q["id"]}))
    assert sale["line_items"][0]["finish_selection_id"] == s["id"]
    item = run(db.sales_order_items.find_one({"sale_id": sale["id"]}))
    assert item is None or item["finish_selection_id"] == s["id"]
    # Now on a quotation line: the selection can't be deleted.
    r = c.delete(f"/api/finish-selections/{s['id']}", headers=ADMIN)
    assert r.status_code == 409 and "quotation lines" in r.json()["detail"]


def test_company_can_switch_the_order_rule_off(ctx):
    c, _db = ctx
    assert c.get("/api/settings/finish-selections", headers=ADMIN).json() == {"required": True}
    assert c.put("/api/settings/finish-selections", headers=CLERK, json={"required": False}).status_code == 403
    assert c.put("/api/settings/finish-selections", headers=ADMIN, json={"required": False}).json() == {"required": False}
    q = c.post("/api/quotes", headers=ADMIN, json={"date": "2026-12-07", "customer": "ZZ Owner", "phone": "9000000092",
                                                   "division": "MAP", "stage": "Quoted", "project_id": "P1"}).json()
    c.post("/api/quote-lines", headers=ADMIN, json={"quote_id": q["id"], "description": "ZZ wall", "qty": 1, "rate": 9})
    assert c.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ADMIN).status_code == 200


def test_delete_guard_recycle_and_other_company(ctx):
    c, db = ctx
    s = _sel(c)
    assert c.get(f"/api/finish-selections?project_id=P1", headers=OTHER).json() == []
    assert c.post(f"/api/finish-selections/{s['id']}/approve", headers=OTHER,
                  json={"approved_by_customer": "x"}).status_code == 404
    r = c.delete("/api/projects/P1", headers=ADMIN)
    assert r.status_code == 409 and "finish selections" in r.json()["detail"]
    assert c.delete(f"/api/finish-selections/{s['id']}", headers=ADMIN).status_code == 200
    assert run(db.recycle_bin.count_documents({"collection": "finish_selections"})) == 1


def test_backfill_from_finish_samples(ctx):
    c, db = ctx
    run(db.samples.insert_many([
        {"id": "sm1", "tenant_id": T, "record_type": "finish", "project_id": "P1", "colour_name": "ZZ Sand",
         "colour_code": "MSL-4", "finish": "Marmorino", "approval": "Approved", "made_for_name": "ZZ Client",
         "sample_no": "SMP-1", "updated_at": "2026-11-30T10:00:00"},
        {"id": "sm2", "tenant_id": T, "record_type": "finish", "project_id": "P1", "colour_name": "ZZ Grey",
         "approval": "Pending"},
        {"id": "sm3", "tenant_id": T, "record_type": "fabric", "project_id": "P1"},
        {"id": "sm9", "tenant_id": OTHER_T, "record_type": "finish", "project_id": "PX", "approval": "Approved"}]))
    p = c.get("/api/admin/finish-selections/backfill", headers=ADMIN).json()
    assert (p["selections"], p["approved"]) == (2, 1) and run(db.finish_selections.count_documents({})) == 0
    assert c.post("/api/admin/finish-selections/backfill", headers=ADMIN).json() == {"selections": 2}
    got = {r["sample_id"]: r for r in run(db.finish_selections.find({}, {"_id": 0}).to_list(10))}
    assert got["sm1"]["status"] == "Approved" and got["sm1"]["approved_by_customer"] == "ZZ Client"
    assert got["sm2"]["status"] == "Proposed" and got["sm1"]["tenant_id"] == T
    assert c.post("/api/admin/finish-selections/backfill", headers=ADMIN).json() == {"selections": 0}
    assert c.get("/api/admin/finish-selections/backfill", headers=CLERK).status_code == 403
