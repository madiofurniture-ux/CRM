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
    assert preview == {"create": 3, "link": 4, "both": 1, "visitors": 0, "check": []}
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


# ── Step 2: one id per person ────────────────────────────────────────────────────────────────────────────────────
def _split_person(db):
    """An architect added first, then the same person added as a customer: two ids, one card (the architect's)."""
    run(db.architects.insert_one({"id": "A1", "tenant_id": T, "name": "ZZ Split", "phone": "9000000201",
                                  "contact_id": "A1", "created_at": "1"}))
    run(db.customers.insert_one({"id": "C1", "tenant_id": T, "name": "ZZ Split", "phone": "9000000201",
                                 "contact_id": "A1", "code": "C-0001", "created_at": "2"}))
    run(db.contacts.insert_one({"id": "A1", "tenant_id": T, "name": "ZZ Split", "phone": "9000000201",
                                "phone_key": "9000000201", "roles": ["architect", "customer"],
                                "architect_id": "A1", "customer_id": "C1"}))
    run(db.leads.insert_many([{"id": "L1", "tenant_id": T, "name": "x", "architect_id": "A1"},
                              {"id": "L2", "tenant_id": T, "name": "y", "architect_id": "other"}]))
    run(db.visitors.insert_one({"id": "V1", "tenant_id": T, "name": "x", "reference_id": "A1"}))
    run(db.projects.insert_one({"id": "P1", "tenant_id": T, "name": "x", "architect_id": "A1", "customer_id": "C1"}))
    run(db.documents.insert_one({"id": "D1", "tenant_id": T, "entity_type": "architect", "entity_id": "A1"}))
    run(db.people_links.insert_one({"id": "K1", "tenant_id": T, "a_kind": "customer", "a_id": "C9",
                                    "b_kind": "architect", "b_id": "A1"}))
    run(db.quotes.insert_one({"id": "Q1", "tenant_id": T, "customer_id": "C1"}))
    # another company's architect with the same id is never touched
    run(db.leads.insert_one({"id": "LX", "tenant_id": "other", "name": "z", "architect_id": "A1"}))


def test_align_gives_a_person_the_customers_id_and_every_architect_link_follows(world):
    db, c = world
    _split_person(db)
    pre = c.get("/api/contacts-align", headers=hdr()).json()
    assert (pre["cards"], pre["architects"], pre["check"]) == (1, 1, [])
    assert run(db.architects.find_one({"id": "A1"})) is not None                 # a preview writes nothing
    out = c.post("/api/contacts-align", headers=hdr()).json()
    assert out["moved"] == 1
    get = lambda coll, i: run(db[coll].find_one({"id": i, "tenant_id": T}, {"_id": 0}))  # noqa: E731
    assert get("contacts", "A1") is None and get("contacts", "C1")["architect_id"] == "C1"
    assert get("architects", "A1") is None and get("architects", "C1")["contact_id"] == "C1"
    assert get("customers", "C1")["contact_id"] == "C1" and get("customers", "C1")["code"] == "C-0001"
    assert get("leads", "L1")["architect_id"] == "C1" and get("leads", "L2")["architect_id"] == "other"
    assert get("visitors", "V1")["reference_id"] == "C1" and get("projects", "P1")["architect_id"] == "C1"
    assert get("documents", "D1")["entity_id"] == "C1" and get("people_links", "K1")["b_id"] == "C1"
    assert get("quotes", "Q1")["customer_id"] == "C1"                             # customer ids never change
    assert run(db.leads.find_one({"id": "LX"}))["architect_id"] == "A1"          # another company untouched
    again = c.get("/api/contacts-align", headers=hdr()).json()
    assert (again["cards"], again["architects"]) == (0, 0) and again["last_run"]["count"] == 1


def test_align_undo_puts_everything_back(world):
    db, c = world
    _split_person(db)
    c.post("/api/contacts-align", headers=hdr())
    assert c.post("/api/contacts-align/undo", headers=hdr()).json() == {"restored": 1}
    get = lambda coll, i: run(db[coll].find_one({"id": i, "tenant_id": T}, {"_id": 0}))  # noqa: E731
    assert get("contacts", "A1")["architect_id"] == "A1" and get("contacts", "C1") is None
    assert get("architects", "A1")["contact_id"] == "A1" and get("architects", "C1") is None
    assert get("customers", "C1")["contact_id"] == "A1"
    assert get("leads", "L1")["architect_id"] == "A1" and get("visitors", "V1")["reference_id"] == "A1"
    assert get("documents", "D1")["entity_id"] == "A1" and get("people_links", "K1")["b_id"] == "A1"
    assert c.post("/api/contacts-align/undo", headers=hdr()).status_code == 400   # nothing left to undo


def test_align_is_admin_only_and_skips_what_it_cannot_do_safely():
    plan = contacts.plan_alignment(
        [{"id": "K1", "name": "Gone", "customer_id": "C404"},
         {"id": "K2", "name": "Clash", "customer_id": "C2", "architect_id": "A2"},
         {"id": "C3", "name": "Fine", "customer_id": "C3"}],
        {"C2", "C3"}, {"A2": {}, "C2": {}})
    assert plan["moves"] == []
    assert [x["why"] for x in plan["check"]] == ["its customer record is missing",
                                                  "another architect record already has the customer's id"]


def test_align_refuses_non_admins(world):
    db, c = world
    run(db.users.insert_one({"id": "u2", "tenant_id": T, "username": "zzsales", "name": "ZZ Sales", "role": "user"}))
    assert c.get("/api/contacts-align", headers=hdr("u2", "zzsales", "user")).status_code == 403
    assert c.post("/api/contacts-align", headers=hdr("u2", "zzsales", "user")).status_code == 403


# ── Step 2b: one screen ──────────────────────────────────────────────────────────────────────────────────────────
def test_people_made_outside_their_screens_get_a_card_when_contacts_opens(world):
    db, c = world
    run(db.customers.insert_one({"id": "t1", "tenant_id": T, "name": "ZZ From Tally", "phone": "9000000401",
                                 "code": "C-0101", "stage": "Active", "division": "MAP", "lifetime_value": 50000,
                                 "created_at": "1"}))
    rows = c.get("/api/contacts", headers=hdr()).json()
    assert [r["name"] for r in rows] == ["ZZ From Tally"]
    assert rows[0]["customer"] == {"id": "t1", "code": "C-0101", "stage": "Active", "division": "MAP",
                                   "lifetime_value": 50000}
    assert run(db.customers.find_one({"id": "t1"}))["contact_id"] == "t1"


def test_summary_counts_each_role_and_the_list_shows_architect_details(world):
    db, c = world
    c.post("/api/customers", headers=hdr(), json={"name": "ZZ Buyer", "phone": "9000000402"})
    c.post("/api/architects", headers=hdr(), json={"name": "ZZ Designer", "phone": "9000000403", "firm": "ZZ Studio",
                                                   "type": "Designer", "assigned_to": "ZZ Boss"})
    c.post("/api/contacts", headers=hdr(), json={"name": "ZZ Nobody"})
    assert c.get("/api/contacts-summary", headers=hdr()).json() == {"all": 3, "customer": 1, "architect": 1,
                                                                    "vendor": 0, "referrer": 0}
    arch = c.get("/api/contacts?role=architect", headers=hdr()).json()
    assert arch[0]["architect"]["type"] == "Designer" and arch[0]["architect"]["assigned_to"] == "ZZ Boss"
    assert c.get("/api/contacts-summary", headers=hdr("o1", "zzother")).json()["all"] == 0


def test_a_new_person_and_their_roles_in_one_save(world):
    db, c = world
    out = c.post("/api/contacts", headers=hdr(), json={
        "name": "ZZ Both", "phone": "9000000404", "company": "ZZ Build",
        "roles": [{"role": "customer", "division": "D&W"}, {"role": "architect", "type": "Builder"}]}).json()
    assert out["roles"] == ["customer", "architect"] and "problems" not in out
    assert run(db.customers.find_one({"id": out["id"]}))["division"] == "D&W"
    assert run(db.architects.find_one({"id": out["id"]}))["type"] == "Builder"
    # a role that can't be added leaves the card made and says why
    out = c.post("/api/contacts", headers=hdr(), json={"name": "ZZ No Number", "roles": [{"role": "customer"}]}).json()
    assert out["roles"] == [] and out["problems"][0].startswith("Customer:")


def test_contact_record_page_lists_the_customers_records_and_walk_ins(world):
    db, c = world
    cust = c.post("/api/customers", headers=hdr(), json={"name": "ZZ Page Person", "phone": "9000000201"}).json()
    run(db.leads.insert_many([
        {"id": "L1", "tenant_id": T, "name": "ZZ Page Person", "phone": "9000000201", "customer_id": cust["id"],
         "date": "2026-11-01", "stage": "New"},
        {"id": "L2", "tenant_id": "other", "name": "ZZ Page Person", "phone": "9000000201", "customer_id": cust["id"]}]))
    run(db.visitors.insert_one({"id": "V1", "tenant_id": T, "name": "ZZ Page Person", "phone": "9000000201",
                                "contact_id": cust["id"], "customer_id": "", "date": "2026-11-02"}))
    r = c.get(f"/api/contacts/{cust['id']}/context", headers=hdr())
    assert r.status_code == 200
    out = r.json()
    assert out["contact"]["links"]["customer"]["id"] == cust["id"]
    assert [x["id"] for x in out["records"]["leads"]] == ["L1"]
    assert [x["id"] for x in out["records"]["visitors"]] == ["V1"]
    assert out["totals"]["leads"] == 1
    # Another company's admin can't open it.
    assert c.get(f"/api/contacts/{cust['id']}/context", headers=hdr("o1", "zzother")).status_code == 404


def test_contact_record_page_for_someone_who_is_not_a_customer_yet(world):
    db, c = world
    ct = c.post("/api/contacts", headers=hdr(), json={"name": "ZZ No Role", "phone": "9000000202"}).json()
    run(db.leads.insert_many([
        {"id": "L3", "tenant_id": T, "name": "ZZ No Role", "phone": "9000000202", "customer_id": "", "date": "2026-11-03"},
        {"id": "L4", "tenant_id": T, "name": "Someone else", "phone": "9000000202", "customer_id": "C-x"}]))
    run(db.payments.insert_one({"id": "P1", "tenant_id": T, "phone": "9000000202", "customer_id": "", "amount": 5}))
    out = c.get(f"/api/contacts/{ct['id']}/context", headers=hdr()).json()
    assert [x["id"] for x in out["records"]["leads"]] == ["L3"]       # a lead another customer holds stays theirs
    assert "payments" not in out["records"]                           # money only through a customer
