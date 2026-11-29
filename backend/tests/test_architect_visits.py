"""Architects at the store (docs/VISITOR_TO_LEAD.md "Architects at the store"): an architect who walks in on their own
is logged against the Architect record (no customer, never a lead); an architect who comes with a customer is marked
on the customer's walk-in and carried to the lead. Synthetic data, real app, in-memory database."""
import asyncio
import sys
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analytics  # noqa: E402
import auth  # noqa: E402
import server  # noqa: E402
import visitor_lead  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


def _client():
    db = AsyncMongoMockClient()["architect_visits"]
    server.db = db
    server.app.state.db = db
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    asyncio.run(db.architects.insert_one({"id": "ar1", "tenant_id": T, "name": "Ar. Kiran", "phone": "9000000011",
                                          "visited": False, "last_contact": "2026-10-01"}))
    asyncio.run(db.architects.insert_one({"id": "arX", "tenant_id": "other", "name": "Ar. Elsewhere"}))
    # The architect's number is also on a customer card: an architect visit must still not link to it.
    asyncio.run(db.customers.insert_one({"id": "c1", "tenant_id": T, "name": "Kiran (home)", "phone": "9000000011"}))
    return TestClient(server.app), db


ALONE = {"date": "2026-11-20", "name": "x", "visit_kind": "architect", "reference_id": "ar1",
         "requirement": "Looking at sofas for a client", "division": "Furniture"}


def test_an_architect_alone_is_logged_against_the_architect():
    c, db = _client()
    r = c.post("/api/visitors", headers=ADMIN, json=ALONE)
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["visit_kind"] == "architect"
    assert (v["name"], v["reference"], v["phone"]) == ("Ar. Kiran", "Ar. Kiran", "9000000011")
    assert v["customer_id"] == ""                         # never a customer, even with a matching number
    assert asyncio.run(db.customers.count_documents({})) == 1
    arch = asyncio.run(db.architects.find_one({"id": "ar1"}, {"_id": 0}))
    assert arch["visited"] is True and arch["last_contact"] == "2026-11-20"


def test_an_architect_visit_never_becomes_a_lead():
    c, db = _client()
    v = c.post("/api/visitors", headers=ADMIN, json=ALONE).json()
    r = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN)
    assert r.status_code == 400
    assert asyncio.run(db.leads.count_documents({})) == 0


def test_an_architect_visit_needs_this_companys_architect():
    c, _ = _client()
    assert c.post("/api/visitors", headers=ADMIN, json={**ALONE, "reference_id": ""}).status_code == 400
    assert c.post("/api/visitors", headers=ADMIN, json={**ALONE, "reference_id": "arX"}).status_code == 400
    assert c.post("/api/visitors", headers=ADMIN, json={**ALONE, "visit_kind": "friend"}).status_code == 400


def test_a_stage_change_on_an_architect_visit_keeps_working():
    c, _ = _client()
    v = c.post("/api/visitors", headers=ADMIN, json=ALONE).json()
    r = c.put(f"/api/visitors/{v['id']}", headers=ADMIN, json={"stage": "Qualified"})
    assert r.status_code == 200, r.text


def test_architect_with_the_customer_is_carried_to_the_lead():
    c, db = _client()
    v = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-21", "name": "ZZ Sita", "phone": "9000000022", "location": "Kondapur",
        "reference": "Ar. Kiran", "reference_id": "ar1", "architect_came": True}).json()
    assert v["architect_came"] is True and v.get("visit_kind", "") == ""
    arch = asyncio.run(db.architects.find_one({"id": "ar1"}, {"_id": 0}))
    assert arch["visited"] is True and arch["last_contact"] == "2026-11-21"
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    assert lead["architect_id"] == "ar1" and lead["architect_came"] is True
    assert any("Came to the store with architect Ar. Kiran" in e["text"] for e in lead["remarks_history"])
    listed = {l["id"]: l for l in c.get("/api/leads", headers=ADMIN).json()}
    assert listed[lead["id"]]["architect_came"] is True                     # the lead list / page see it


def test_came_with_needs_an_architect_picked():
    c, _ = _client()
    v = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-21", "name": "ZZ Ravi", "phone": "9000000023",
                                                     "architect_came": True}).json()
    assert v["architect_came"] is False


def test_joining_an_open_lead_adds_the_architect_only_where_blank():
    c, db = _client()
    asyncio.run(db.leads.insert_one({"id": "L1", "tenant_id": T, "name": "ZZ Sita", "phone": "9000000022",
                                     "date": "2026-11-01", "source": "Google", "reference": "Google", "stage": "New"}))
    v = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-21", "name": "ZZ Sita", "phone": "9000000022", "reference": "Ar. Kiran",
        "reference_id": "ar1", "architect_came": True}).json()
    c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN)
    stored = asyncio.run(db.leads.find_one({"id": "L1"}, {"_id": 0}))
    assert stored["architect_id"] == "ar1" and stored["architect_came"] is True
    assert stored["source"] == "Google" and stored["reference"] == "Google"     # a person's choices stay


def test_walk_in_report_counts_architect_visits_apart():
    rows = [{"date": "2026-11-20", "visit_kind": "architect", "reference_id": "ar1"},
            {"date": "2026-11-20", "reference_id": "ar1", "architect_came": True, "phone": "9000000022"},
            {"date": "2026-11-20", "phone": "9000000023"}]
    out = analytics.walkins_summary(rows, [], [], set(), date(2026, 11, 1), date(2026, 11, 30))
    k = {x["key"] if "key" in x else x.get("id"): x for x in out["kpis"]}
    vals = {key: (x.get("value") if isinstance(x, dict) else None) for key, x in k.items()}
    assert vals["footfall"] == 3 and vals["architect_visits"] == 1 and vals["with_architect"] == 1
    assert vals["regular"] == 1
    conv = {r["key"]: r for r in out["tables"]["by_type"]}
    assert "leads" not in conv["architect"] and conv["with_architect"]["leads"] == 0


def test_pure_helpers():
    assert visitor_lead.is_architect_visit({"visit_kind": "Architect"})
    assert not visitor_lead.architect_came({"architect_came": True})            # no architect picked
    assert visitor_lead.architect_came({"architect_came": True, "reference_id": "ar1"})


def test_changing_the_leads_architect_clears_came_with():
    c, db = _client()
    asyncio.run(db.architects.insert_one({"id": "ar2", "tenant_id": T, "name": "Ar. Meena"}))
    v = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-21", "name": "ZZ Sita", "phone": "9000000022", "reference": "Ar. Kiran",
        "reference_id": "ar1", "architect_came": True}).json()
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    r = c.put(f"/api/leads/{lead['id']}", headers=ADMIN, json={"architect_id": "ar2", "architect_name": "Ar. Meena",
                                                                  "architect_came": True})
    assert r.status_code == 200, r.text
    assert asyncio.run(db.leads.find_one({"id": lead["id"]}, {"_id": 0}))["architect_came"] is False


def test_live_walkins_and_dashboard_routes_leave_architect_visits_out():
    c, _ = _client()
    c.post("/api/visitors", headers=ADMIN, json={**ALONE, "date": date.today().isoformat()})
    c.post("/api/visitors", headers=ADMIN, json={"date": date.today().isoformat(), "name": "ZZ Ravi",
                                                 "phone": "9000000023", "reference_id": "ar1", "architect_came": True})
    k = {x["key"]: x["value"] for x in c.get("/api/analytics/hub/walkins?period=month", headers=ADMIN).json()["kpis"]}
    assert (k["footfall"], k["architect_visits"], k["with_architect"]) == (2, 1, 1)
    over = {x["key"]: x["value"] for x in c.get("/api/analytics/hub/overview?period=month", headers=ADMIN).json()["kpis"]}
    assert over["walkins"] == 1


# ── The architect entered once (docs/VISITOR_TO_LEAD.md "Enter the architect once") ──────────────────────────────

def test_a_lead_with_source_architect_takes_the_architect_as_its_reference():
    c, db = _client()
    r = c.post("/api/leads", headers=ADMIN, json={"date": "2026-11-21", "name": "ZZ Ravi", "first_name": "ZZ",
                                                  "surname": "Ravi", "phone": "9000000031", "source": "Architect",
                                                  "reference": "", "architect_id": "ar1", "architect_name": "Ar. Kiran"})
    assert r.status_code == 200, r.text
    lead = r.json()
    assert (lead["reference"], lead["reference_type"], lead["reference_id"]) == ("Ar. Kiran", "architect", "ar1")
    assert lead["architect_id"] == "ar1"
    # Another company's architect is never linked: the Reference is still required then.
    r2 = c.post("/api/leads", headers=ADMIN, json={"date": "2026-11-21", "name": "ZZ Ravi2", "phone": "9000000032",
                                                   "source": "Architect", "reference": "", "architect_id": "arX",
                                                   "architect_name": ""})
    assert r2.status_code == 422


def test_an_edit_that_picks_the_architect_fills_an_empty_reference():
    c, db = _client()
    asyncio.run(db.leads.insert_one({"id": "L2", "tenant_id": T, "name": "ZZ Old", "phone": "9000000033",
                                     "date": "2026-11-01", "source": "Walk-in", "reference": "", "stage": "New"}))
    e = c.put("/api/leads/L2", headers=ADMIN, json={"source": "Architect", "architect_id": "ar1",
                                                    "architect_name": "Ar. Kiran"}).json()
    assert e["reference"] == "Ar. Kiran" and e["reference_id"] == "ar1" and e["reference_type"] == "architect"


def test_joining_an_open_lead_adds_a_referring_architect_who_did_not_come():
    c, db = _client()
    asyncio.run(db.leads.insert_one({"id": "L3", "tenant_id": T, "name": "ZZ Gita", "phone": "9000000034",
                                     "date": "2026-11-01", "source": "Google", "reference": "Google", "stage": "New"}))
    v = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-11-21", "name": "ZZ Gita", "phone": "9000000034", "reference": "Ar. Kiran",
        "reference_id": "ar1"}).json()
    out = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    assert out["id"] == "L3" and out["joined"] is True
    stored = asyncio.run(db.leads.find_one({"id": "L3"}, {"_id": 0}))
    assert stored["architect_id"] == "ar1" and not stored.get("architect_came")
    assert stored["source"] == "Google" and stored["reference"] == "Google"


def test_a_returning_customer_brings_their_last_architect_and_location():
    c, db = _client()
    asyncio.run(db.customers.insert_one({"id": "c2", "tenant_id": T, "name": "ZZ Latha", "phone": "9000000035"}))
    asyncio.run(db.leads.insert_one({"id": "L4", "tenant_id": T, "name": "ZZ Latha", "phone": "9000000035",
                                     "customer_id": "c2", "date": "2026-10-01", "source": "Architect",
                                     "reference": "Ar. Kiran", "reference_type": "architect", "reference_id": "ar1",
                                     "architect_id": "ar1", "architect_name": "Ar. Kiran", "location": "Kondapur"}))
    asyncio.run(db.visitors.insert_one({"id": "V9", "tenant_id": T, "name": "ZZ Latha", "phone": "9000000035",
                                        "customer_id": "c2", "date": "2026-09-01", "location": "Old place"}))
    rows = c.get("/api/customers/search?q=ZZ%20Latha", headers=ADMIN).json()
    recent = next(r for r in rows if r["id"] == "c2")["recent"]
    assert recent["architect_id"] == "ar1" and recent["location"] == "Kondapur" and recent["reference_type"] == "architect"
    # The other company's records never show.
    assert all(r.get("tenant_id", T) == T for r in rows)


def test_architect_fills_helper():
    assert visitor_lead.architect_fills({}, {"reference_id": "ar1", "reference": "Ar. K"}) == \
        {"architect_id": "ar1", "architect_name": "Ar. K"}
    assert visitor_lead.architect_fills({"architect_id": "ar2"}, {"reference_id": "ar1"}) == {}
    assert visitor_lead.architect_fills({}, {"reference_id": "ar1", "visit_kind": "architect"}) == {}
