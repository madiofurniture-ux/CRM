"""One customer, many leads (docs/MULTIPLE_LEADS.md): a customer can come back for another room, another division or a
new home, and each enquiry is its own lead with its own quotation → order chain, all under the same customer. The only
check left is a duplicate alert: an OPEN lead on the same number in the same division answers 409 `open_lead_exists`
until the person confirms a new enquiry. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
PHONE = "9876500001"


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["multiple_leads"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "o1", "tenant_id": "othercorp", "username": "other", "name": "Other", "role": "admin"}]))
    return TestClient(server.app), db


def lead(c, headers=ADMIN, **extra):
    body = {"date": "2026-11-20", "first_name": "Ravi", "surname": "Kumar", "phone": PHONE, "source": "Walk-in",
            "reference": "Showroom", "location": "Kondapur", "divisions": ["Furniture"], **extra}
    return c.post("/api/leads", headers=headers, json=body)


def test_a_second_open_lead_in_the_same_division_asks_first_then_saves_under_the_same_customer(ctx):
    c, db = ctx
    first = lead(c, requirement="Living room sofa")
    assert first.status_code == 200, first.text
    again = lead(c, requirement="Bedroom wardrobe")
    assert again.status_code == 409
    d = again.json()["detail"]
    assert d["code"] == "open_lead_exists" and d["leads"][0]["id"] == first.json()["id"]
    assert "open lead" in d["message"]
    ok = lead(c, requirement="Bedroom wardrobe", confirm_new_lead=True)
    assert ok.status_code == 200, ok.text
    a, b = first.json(), ok.json()
    assert a["id"] != b["id"] and a["customer_id"] and a["customer_id"] == b["customer_id"]
    stored = asyncio.run(db.leads.find_one({"id": b["id"]}))
    assert "confirm_new_lead" not in stored
    assert asyncio.run(db.customers.count_documents({"tenant_id": T})) == 1      # one customer, two leads


def test_another_division_or_a_closed_lead_needs_no_confirmation(ctx):
    c, db = ctx
    a = lead(c).json()
    dw = lead(c, divisions=["D&W"])                                             # doors and windows: another deal
    assert dw.status_code == 200, dw.text
    asyncio.run(db.leads.update_many({"tenant_id": T}, {"$set": {"stage": "Won"}}))
    later = lead(c, requirement="New villa, full furniture")                     # came back after buying
    assert later.status_code == 200, later.text
    assert len({a["customer_id"], dw.json()["customer_id"], later.json()["customer_id"]}) == 1


def test_another_companys_lead_never_counts(ctx):
    c, _ = ctx
    assert lead(c, headers=OTHER).status_code == 200
    assert lead(c).status_code == 200


def test_changing_a_lead_to_a_number_with_an_open_lead_asks_too(ctx):
    c, _ = ctx
    lead(c)
    other = lead(c, phone="9876500002").json()
    r = c.put(f"/api/leads/{other['id']}", headers=ADMIN, json={"phone": PHONE})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "open_lead_exists"
    r = c.put(f"/api/leads/{other['id']}", headers=ADMIN, json={"phone": PHONE, "confirm_new_lead": True})
    assert r.status_code == 200, r.text
    # Editing anything else on a lead that shares its number never asks.
    r = c.put(f"/api/leads/{other['id']}", headers=ADMIN, json={"requirement": "Dining set"})
    assert r.status_code == 200, r.text


def test_each_lead_keeps_its_own_quotation_and_sees_the_customers_other_leads(ctx):
    c, _ = ctx
    a = lead(c, requirement="Sofa").json()
    b = lead(c, requirement="Wardrobe", confirm_new_lead=True).json()
    qa = c.post(f"/api/convert/lead-to-quote/{a['id']}", headers=ADMIN).json()
    qb = c.post(f"/api/convert/lead-to-quote/{b['id']}", headers=ADMIN).json()
    assert qa["id"] != qb["id"] and (qa["lead_id"], qb["lead_id"]) == (a["id"], b["id"])
    assert qa["customer_id"] == qb["customer_id"] == a["customer_id"]
    ctx_a = c.get(f"/api/leads/{a['id']}/context", headers=ADMIN).json()
    assert [q["id"] for q in ctx_a["records"]["quotes"]] == [qa["id"]]
    assert [l["id"] for l in ctx_a["other_leads"]] == [b["id"]]
    cust = c.get(f"/api/customers/{a['customer_id']}/context", headers=ADMIN).json()
    assert {l["id"] for l in cust["records"]["leads"]} == {a["id"], b["id"]}


def test_a_returning_walk_in_joins_an_open_lead_but_gets_a_new_one_once_it_is_closed(ctx):
    c, db = ctx
    v1 = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-01", "name": "Ravi Kumar", "phone": PHONE,
                                                       "divisions": ["Furniture"]}).json()
    l1 = c.post(f"/api/convert/visitor-to-lead/{v1['id']}", headers=ADMIN).json()
    v2 = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-05", "name": "Ravi Kumar", "phone": PHONE,
                                                       "divisions": ["Furniture"]}).json()
    assert c.post(f"/api/convert/visitor-to-lead/{v2['id']}", headers=ADMIN).json()["id"] == l1["id"]
    asyncio.run(db.leads.update_one({"id": l1["id"]}, {"$set": {"stage": "Won"}}))
    v3 = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-20", "name": "Ravi Kumar", "phone": PHONE,
                                                       "divisions": ["Furniture"]}).json()
    l3 = c.post(f"/api/convert/visitor-to-lead/{v3['id']}", headers=ADMIN).json()
    assert l3["id"] != l1["id"] and l3["visitor_id"] == v3["id"] and l3["customer_id"] == l1["customer_id"]


def test_a_call_joins_the_open_lead_or_starts_a_new_one(ctx):
    c, db = ctx
    first = lead(c).json()
    call = c.post("/api/calls", headers=ADMIN, json={"date": "2026-11-20", "name": "Ravi Kumar", "phone": PHONE,
                                                      "direction": "Incoming", "outcome": "Interested"}).json()
    r = c.post(f"/api/calls/{call['id']}/convert", headers=ADMIN).json()
    assert r["lead_id"] == first["id"] and r["created"] is False
    asyncio.run(db.leads.update_one({"id": first["id"]}, {"$set": {"stage": "Lost", "lost_reason": "Budget"}}))
    call2 = c.post("/api/calls", headers=ADMIN, json={"date": "2026-11-21", "name": "Ravi Kumar", "phone": PHONE,
                                                       "direction": "Incoming", "outcome": "Interested"}).json()
    r2 = c.post(f"/api/calls/{call2['id']}/convert", headers=ADMIN).json()
    assert r2["created"] is True and r2["lead_id"] != first["id"]


def test_the_alert_only_describes_leads_the_person_may_see(ctx, monkeypatch):
    c, _ = ctx
    lead(c, assigned_to="Kiran")                                                # someone else's open lead

    async def own_scope(user, roles, module):
        return ["Priya", "", None]
    monkeypatch.setattr(server, "_scope_owners", own_scope)
    r = lead(c)
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["leads"] == [] and d["hidden"] == 1 and "Kiran" not in d["message"] and "Ravi" not in d["message"]
    assert lead(c, confirm_new_lead=True).status_code == 200
