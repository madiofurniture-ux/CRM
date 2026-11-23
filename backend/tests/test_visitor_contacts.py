"""Every walk-in has its person's contact card (docs/CONTACTS.md "Walk-ins"): its customer's card, an architect's own
visit on the architect's card, else the card with its number, else a new card with no role yet. Existing walk-ins are
linked by the admin link-up and when Contacts opens. Another company's cards are never touched."""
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
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "zzboss", "admin")}


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["visitor_contacts"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"}))
    return db, TestClient(server.app)


def run(c):
    return asyncio.run(c)


def test_a_new_walk_in_gets_a_card_and_the_next_visit_shares_it(world):
    db, c = world
    v1 = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-20", "name": "ZZ Meena", "phone": "9000000041",
                                                      "location": "Kondapur"}).json()
    stored = run(db.visitors.find_one({"id": v1["id"]}, {"_id": 0}))
    card = run(db.contacts.find_one({"id": stored["contact_id"]}, {"_id": 0}))
    assert card["name"] == "ZZ Meena" and card["phone_key"] == "9000000041" and card["roles"] == [] and card["tenant_id"] == T
    v2 = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-22", "name": "ZZ Meena", "phone": "9000000041"}).json()
    assert run(db.visitors.find_one({"id": v2["id"]}))["contact_id"] == card["id"]
    assert run(db.contacts.count_documents({})) == 1
    # She later becomes a customer: the same card takes the customer role (one card per person).
    cust = c.post("/api/customers", headers=ADMIN, json={"name": "ZZ Meena", "phone": "9000000041"}).json()
    card = run(db.contacts.find_one({"id": card["id"]}, {"_id": 0}))
    assert card["customer_id"] == cust["id"] and "customer" in card["roles"]
    assert run(db.contacts.count_documents({})) == 1


def test_a_customers_walk_in_uses_the_customers_card(world):
    db, c = world
    cust = c.post("/api/customers", headers=ADMIN, json={"name": "ZZ Ravi", "phone": "9000000042"}).json()
    cid = run(db.customers.find_one({"id": cust["id"]}))["contact_id"]
    v = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-20", "name": "ZZ Ravi", "phone": "9000000042",
                                                     "customer_id": cust["id"]}).json()
    assert run(db.visitors.find_one({"id": v["id"]}))["contact_id"] == cid


def test_an_architects_own_visit_uses_the_architects_card(world):
    db, c = world
    arch = c.post("/api/architects", headers=ADMIN, json={"name": "Ar. ZZ Kiran", "phone": "9000000043",
                                                          "type": "Architect"}).json()
    v = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-20", "name": "x", "visit_kind": "architect",
                                                     "reference_id": arch["id"]}).json()
    assert run(db.visitors.find_one({"id": v["id"]}))["contact_id"] == run(db.architects.find_one({"id": arch["id"]}))["contact_id"]


def test_existing_walk_ins_are_linked_by_the_admin_link_up(world):
    db, c = world
    run(db.visitors.insert_many([
        {"id": "V1", "tenant_id": T, "date": "2026-01-01", "name": "ZZ Old", "phone": "9000000044", "created_at": "1"},
        {"id": "V2", "tenant_id": T, "date": "2026-02-01", "name": "ZZ Old", "phone": "+91 90000 00044", "created_at": "2"},
        {"id": "V3", "tenant_id": T, "date": "2026-02-01", "name": "No number", "phone": "", "created_at": "3"},
        {"id": "VX", "tenant_id": "other", "date": "2026-02-01", "name": "ZZ Else", "phone": "9000000045", "created_at": "4"},
    ]))
    assert c.get("/api/contacts-backfill", headers=ADMIN).json()["visitors"] == 3
    out = c.post("/api/contacts-backfill", headers=ADMIN).json()
    assert out["visitors_linked"] == 2 and out["visitors_left"] == 1
    v1, v2 = run(db.visitors.find_one({"id": "V1"})), run(db.visitors.find_one({"id": "V2"}))
    assert v1["contact_id"] and v1["contact_id"] == v2["contact_id"]
    assert not run(db.visitors.find_one({"id": "VX"})).get("contact_id")
    assert run(db.contacts.count_documents({"tenant_id": "other"})) == 0
    # Running it again changes nothing.
    again = c.post("/api/contacts-backfill", headers=ADMIN).json()
    assert again["visitors_linked"] == 0 and run(db.contacts.count_documents({})) == 1


def test_opening_contacts_links_walk_ins(world):
    db, c = world
    run(db.visitors.insert_one({"id": "V9", "tenant_id": T, "date": "2026-01-01", "name": "ZZ Late", "phone": "9000000046"}))
    rows = c.get("/api/contacts", headers=ADMIN).json()
    assert any(r["name"] == "ZZ Late" for r in rows)
    assert run(db.visitors.find_one({"id": "V9"}))["contact_id"]
