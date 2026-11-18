"""Contacts (docs/CONTACTS.md): one card per person with roles; customers and architects find or make their card; the
card and the records stay in step; existing people are linked once by exact phone; another company sees nothing."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import contacts  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["contacts"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"},
        {"id": "o1", "tenant_id": "other", "username": "zzother", "name": "ZZ Other", "role": "admin"}]))
    return db, TestClient(server.app)


def hdr(uid="a1", name="zzboss", role="admin"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


def run(c):
    return asyncio.run(c)


def test_a_new_customer_gets_a_contact_with_its_own_id_and_an_architect_with_the_same_number_joins_it(world):
    db, c = world
    cust = c.post("/api/customers", headers=hdr(), json={"name": "ZZ Ravi Kumar", "phone": "9000000101"}).json()
    card = run(db.contacts.find_one({"id": cust["id"]}, {"_id": 0}))
    assert card["roles"] == ["customer"] and card["customer_id"] == cust["id"] and card["tenant_id"] == T
    assert run(db.customers.find_one({"id": cust["id"]}))["contact_id"] == cust["id"]
    arch = c.post("/api/architects", headers=hdr(), json={"name": "ZZ Ravi Kumar", "phone": "+91 90000 00101",
                                                          "firm": "ZZ Studio"}).json()
    assert run(db.contacts.count_documents({})) == 1
    card = run(db.contacts.find_one({"id": cust["id"]}, {"_id": 0}))
    assert card["roles"] == ["customer", "architect"] and card["architect_id"] == arch["id"]
    assert run(db.architects.find_one({"id": arch["id"]}))["contact_id"] == cust["id"]


def test_a_contact_becomes_a_customer_and_an_architect_with_its_own_id_and_edits_flow_to_both(world):
    db, c = world
    ct = c.post("/api/contacts", headers=hdr(), json={"name": "ZZ Anita Rao", "phone": "9000000102",
                                                      "company": "ZZ Interiors"}).json()
    assert ct["roles"] == []
    out = c.post(f"/api/contacts/{ct['id']}/roles", headers=hdr(), json={"role": "customer", "division": "MAP"}).json()
    assert out["roles"] == ["customer"] and out["customer_id"] == ct["id"]
    cust = run(db.customers.find_one({"id": ct["id"]}, {"_id": 0}))
    assert cust["code"].startswith("C-") and cust["division"] == "MAP" and cust["contact_id"] == ct["id"]
    out = c.post(f"/api/contacts/{ct['id']}/roles", headers=hdr(), json={"role": "architect", "type": "Designer"}).json()
    assert out["roles"] == ["customer", "architect"]
    assert run(db.architects.find_one({"id": ct["id"]}))["type"] == "Designer"
    assert c.post(f"/api/contacts/{ct['id']}/roles", headers=hdr(), json={"role": "customer"}).status_code == 409
    # The card is the place to edit the person: the customer and the architect follow.
    r = c.put(f"/api/contacts/{ct['id']}", headers=hdr(), json={"name": "ZZ Anita R", "phone": "9000000103"})
    assert r.status_code == 200
    assert run(db.customers.find_one({"id": ct["id"]}))["name"] == "ZZ Anita R"
    assert run(db.customers.find_one({"id": ct["id"]}))["phone"].endswith("9000000103")
    assert run(db.architects.find_one({"id": ct["id"]}))["name"] == "ZZ Anita R"
    out = c.post(f"/api/contacts/{ct['id']}/roles", headers=hdr(), json={"role": "referrer",
                                                                          "referrer_note": "Sends friends"}).json()
    assert "referrer" in out["roles"] and out["referrer_note"] == "Sends friends"


def test_one_contact_per_number_and_a_customer_needs_one(world):
    db, c = world
    c.post("/api/contacts", headers=hdr(), json={"name": "ZZ One", "phone": "9000000104"})
    r = c.post("/api/contacts", headers=hdr(), json={"name": "ZZ Two", "phone": "+91 90000 00104"})
    assert r.status_code == 409 and r.json()["detail"]["existing_name"] == "ZZ One"
    nophone = c.post("/api/contacts", headers=hdr(), json={"name": "ZZ No Phone"}).json()
    r = c.post(f"/api/contacts/{nophone['id']}/roles", headers=hdr(), json={"role": "customer"})
    assert r.status_code == 400
    assert c.post("/api/contacts", headers=hdr(), json={"name": ""}).status_code == 400


def test_another_company_never_sees_or_changes_a_contact(world):
    db, c = world
    ct = c.post("/api/contacts", headers=hdr(), json={"name": "ZZ Mine", "phone": "9000000105"}).json()
    other = hdr("o1", "zzother")
    assert c.get("/api/contacts", headers=other).json() == []
    assert c.get(f"/api/contacts/{ct['id']}", headers=other).status_code == 404
    assert c.put(f"/api/contacts/{ct['id']}", headers=other, json={"name": "x"}).status_code == 404
    assert c.post(f"/api/contacts/{ct['id']}/roles", headers=other, json={"role": "referrer"}).status_code == 404
    # the same number is free in the other company
    assert c.post("/api/contacts", headers=other, json={"name": "ZZ Theirs", "phone": "9000000105"}).status_code == 200


def test_search_by_name_company_or_digits_and_filter_by_role(world):
    db, c = world
    c.post("/api/customers", headers=hdr(), json={"name": "ZZ Kiran", "phone": "9000000106", "company": "ZZ Homes"})
    c.post("/api/contacts", headers=hdr(), json={"name": "ZZ Latha", "phone": "9000000107"})
    names = lambda r: [x["name"] for x in r.json()]  # noqa: E731
    assert names(c.get("/api/contacts?q=homes", headers=hdr())) == ["ZZ Kiran"]
    assert names(c.get("/api/contacts?q=0107", headers=hdr())) == ["ZZ Latha"]
    assert names(c.get("/api/contacts?role=customer", headers=hdr())) == ["ZZ Kiran"]
    assert names(c.get("/api/contacts", headers=hdr())) == ["ZZ Kiran", "ZZ Latha"]


def test_backfill_links_existing_people_by_exact_phone_once(world):
    db, c = world
    run(db.customers.insert_many([
        {"id": "c1", "tenant_id": T, "name": "ZZ Old Customer", "phone": "9000000108", "created_at": "1"},
        {"id": "c2", "tenant_id": T, "name": "ZZ Several", "phone": "9000000109 / 9000000110", "created_at": "2"},
        {"id": "cx", "tenant_id": "other", "name": "ZZ Not Ours", "phone": "9000000108", "created_at": "1"}]))
    run(db.architects.insert_many([
        {"id": "r1", "tenant_id": T, "name": "ZZ Old Customer", "phone": "+91 90000 00108", "firm": "ZZ F", "created_at": "1"},
        {"id": "r2", "tenant_id": T, "name": "ZZ No Phone Arch", "phone": "", "created_at": "2"}]))
    preview = c.get("/api/contacts-backfill", headers=hdr()).json()
    assert preview == {"create": 3, "link": 4, "both": 1, "check": []}
    assert run(db.contacts.count_documents({})) == 0                       # a preview writes nothing
    assert c.post("/api/contacts-backfill", headers=hdr()).json()["created"] == 3
    card = run(db.contacts.find_one({"id": "c1"}, {"_id": 0}))
    assert card["roles"] == ["customer", "architect"] and card["architect_id"] == "r1" and card["company"] == ""
    assert run(db.architects.find_one({"id": "r1"}))["contact_id"] == "c1"
    assert run(db.contacts.find_one({"id": "c2"}))["phone_key"] == ""          # several numbers: matches nothing
    assert run(db.customers.find_one({"id": "cx"})).get("contact_id") is None   # another company's untouched
    again = c.post("/api/contacts-backfill", headers=hdr()).json()
    assert again["created"] == 0 and again["linked"] == 0
    assert c.get("/api/contacts-backfill", headers=hdr("o1", "zzother")).json()["create"] == 1


def test_plan_never_puts_two_customers_on_one_card():
    plan = contacts.plan_backfill(
        [{"id": "c1", "name": "A", "phone": "9000000111"}, {"id": "c2", "name": "B", "phone": "9000000111"}], [], [])
    assert [d["id"] for d in plan["create"]] == ["c1"]
    assert plan["check"] == [{"collection": "customers", "id": "c2", "name": "B", "phone": "9000000111",
                              "why": "another customer has the same number"}]
