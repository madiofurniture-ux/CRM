"""Contacts on every record (docs/CONTACTS.md "Contacts on every record"). Synthetic data only.

jags (2026-12-01): contacts were not added to or linked from quotations, walk-ins, sales or leads, and a quotation
converted to a sale should give a project linked to the quotation, the sale, the customer and the architect.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import auth
import server

T = "zzlook"


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["contact_lookups"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"},
        {"id": "o1", "tenant_id": "zzother", "username": "zzother", "name": "ZZ Other", "role": "admin"}]))
    return db, TestClient(server.app)


def hdr(uid="a1", name="zzboss", role="admin"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


def run(c):
    return asyncio.run(c)


def _arch(c):
    r = c.post("/api/architects", headers=hdr(), json={"name": "ZZ Arun Interiors", "phone": "9000000403"})
    assert r.status_code == 200, r.text
    return r.json()


def _lead(c, arch=None):
    body = {"name": "ZZ Meera", "phone": "9000000401", "division": "Furniture", "source": "Walk-in",
            "assigned_to": "ZZ Boss", "date": "2026-12-01", "reference": "Walk-in"}
    if arch:
        body.update(reference_type="architect", reference_id=arch["id"], reference=arch["name"])
    r = c.post("/api/leads", headers=hdr(), json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _quote(c, lead, no="ZQ-401"):
    r = c.post("/api/quotes", headers=hdr(), json={
        "quote_no": no, "date": "2026-12-01", "customer": "ZZ Meera", "phone": "9000000401", "lead_id": lead["id"],
        "division": "Furniture", "subtotal": 100000, "discount": 0, "value": 100000})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_new_lead_and_its_quotation_carry_the_customers_contact(world):
    db, c = world
    lead = _lead(c)
    stored = run(db.leads.find_one({"id": lead["id"]}, {"_id": 0}))
    cust = run(db.customers.find_one({"id": stored["customer_id"]}, {"_id": 0}))
    # The new Prospect customer has its card at once (not only once Contacts is opened), and the lead points at it.
    assert cust["contact_id"] and stored["contact_id"] == cust["contact_id"]
    card = run(db.contacts.find_one({"id": cust["contact_id"]}, {"_id": 0}))
    assert card["customer_id"] == cust["id"] and card["tenant_id"] == T
    q = _quote(c, lead)
    assert run(db.quotes.find_one({"id": q["id"]}))["contact_id"] == card["id"]
    # Typed by a client: ignored, the lookup is server-owned.
    c.put(f"/api/leads/{lead['id']}", headers=hdr(), json={"contact_id": "someone-else", "remarks": "x"})
    assert run(db.leads.find_one({"id": lead["id"]}))["contact_id"] == card["id"]


def test_conversion_makes_a_project_linked_to_quote_sale_customer_architect_and_contact(world):
    db, c = world
    arch = _arch(c)
    lead = _lead(c, arch)
    q = _quote(c, lead)
    assert run(db.quotes.find_one({"id": q["id"]}))["architect_id"] == arch["id"]
    r = c.post(f"/api/convert/quote-to-sale/{q['id']}", headers=hdr())
    assert r.status_code == 200, r.text
    sale = run(db.sales.find_one({"quote_id": q["id"]}, {"_id": 0}))
    project = run(db.projects.find_one({"sale_id": sale["id"]}, {"_id": 0}))
    assert project, "a project is made with the sale"
    cust_id = run(db.leads.find_one({"id": lead["id"]}))["customer_id"]
    card_id = run(db.customers.find_one({"id": cust_id}))["contact_id"]
    assert sale["project_id"] == project["id"] and sale["architect_id"] == arch["id"]
    assert sale["contact_id"] == card_id
    assert (project["quote_id"], project["customer_id"], project["lead_id"], project["contact_id"]) == \
        (q["id"], cust_id, lead["id"], card_id)
    assert project["architect_id"] == arch["id"] and project["architect_name"] == "ZZ Arun Interiors"
    assert run(db.quotes.find_one({"id": q["id"]}))["project_id"] == project["id"]
    # Related lists: the project shows on the quotation, the customer and the architect pages.
    qctx = c.get(f"/api/quotes/{q['id']}/context", headers=hdr()).json()
    assert [p["id"] for p in qctx["records"]["projects"]] == [project["id"]]
    actx = c.get(f"/api/architects/{arch['id']}/context", headers=hdr()).json()
    assert [p["id"] for p in actx["records"]["projects"]] == [project["id"]]
    assert [s["id"] for s in actx["records"]["sales"]] == [sale["id"]]
    # The project's Contacts: the customer and the architect.
    roles = c.get(f"/api/records/project/{project['id']}/contact-roles", headers=hdr()).json()["contacts"]
    assert [(x["kind"], x["role"]) for x in roles] == [("primary", "Customer"), ("architect", "Architect")]


def test_a_sale_typed_in_gets_its_project_too(world):
    db, c = world
    r = c.post("/api/sales", headers=hdr(), json={"sale_no": "ZS-1", "date": "2026-12-01", "customer": "ZZ Tara",
                                                  "phone": "9000000409", "division": "Furniture", "value": 50000,
                                                  "stage": "Confirmed"})
    assert r.status_code == 200, r.text
    sale = run(db.sales.find_one({"sale_no": "ZS-1"}, {"_id": 0}))
    project = run(db.projects.find_one({"sale_id": sale["id"]}, {"_id": 0}))
    assert project and sale["project_id"] == project["id"] and project["stage"] == "Survey"
    assert r.json()["project_id"] == project["id"]


def test_people_are_added_to_a_record_and_shown_on_their_contact_page(world):
    db, c = world
    arch = _arch(c)
    lead = _lead(c, arch)
    base = f"/api/records/lead/{lead['id']}/contact-roles"
    out = c.get(base, headers=hdr()).json()
    assert out["can_add"] and [x["role"] for x in out["contacts"]] == ["Customer", "Architect"]
    out = c.post(base, headers=hdr(), json={"name": "ZZ Site Engineer", "phone": "9000000407",
                                            "role": "Site engineer"}).json()
    eng = next(x for x in out["contacts"] if x["name"] == "ZZ Site Engineer")
    assert eng["kind"] == "record" and eng["role"] == "Site engineer" and eng["removable"]
    # The same number again is the same card, never a second one.
    c.post(base, headers=hdr(), json={"name": "ZZ Engineer", "phone": "9000000407", "role": "Engineer"})
    assert run(db.contacts.count_documents({"phone_key": "9000000407"})) == 1
    # Her Contact page lists the lead with her role there; the architect's lists the lead as Architect.
    page = c.get(f"/api/contacts/{eng['id']}/context", headers=hdr()).json()
    assert [(r["id"], r.get("contact_role")) for r in page["records"]["leads"]] == [(lead["id"], "Engineer")]
    assert page["related_to"][0]["type"] == "lead"
    arch_card = run(db.architects.find_one({"id": arch["id"]}))["contact_id"]
    apage = c.get(f"/api/contacts/{arch_card}/context", headers=hdr()).json()
    assert [(r["id"], r.get("contact_role")) for r in apage["records"]["leads"]] == [(lead["id"], "Architect")]
    # The customer's own page lists it as theirs.
    cust_card = run(db.leads.find_one({"id": lead["id"]}))["contact_id"]
    cpage = c.get(f"/api/contacts/{cust_card}/context", headers=hdr()).json()
    assert [r["id"] for r in cpage["records"]["leads"]] == [lead["id"]]
    # Taken off: the card stays.
    out = c.delete(f"{base}/{eng['id']}", headers=hdr()).json()
    assert "ZZ Site Engineer" not in [x["name"] for x in out["contacts"]] and "ZZ Engineer" not in \
        [x["name"] for x in out["contacts"]]
    assert run(db.contacts.count_documents({"id": eng["id"]})) == 1
    # Another company never reaches the record.
    assert c.get(base, headers=hdr("o1", "zzother")).status_code == 404


def test_walk_in_contact_roles(world):
    db, c = world
    r = c.post("/api/visitors", headers=hdr(), json={"name": "ZZ Walker", "phone": "9000000411",
                                                     "division": "Furniture", "date": "2026-12-01"})
    assert r.status_code == 200, r.text
    v = run(db.visitors.find_one({"phone": {"$regex": "9000000411$"}}, {"_id": 0}))
    out = c.get(f"/api/records/visitor/{v['id']}/contact-roles", headers=hdr()).json()
    assert [x["kind"] for x in out["contacts"]] == ["primary"] and out["contacts"][0]["id"] == v["contact_id"]


def test_backfill_links_older_records_once(world):
    db, c = world
    lead = _lead(c)
    stored = run(db.leads.find_one({"id": lead["id"]}, {"_id": 0}))
    arch = _arch(c)
    run(db.quotes.insert_one({"id": "OLDQ", "tenant_id": T, "quote_no": "ZQ-OLD", "customer": "ZZ Meera",
                              "customer_id": stored["customer_id"], "division": "Furniture",
                              "architect_id": arch["id"], "architect_name": arch["name"]}))
    run(db.sales.insert_one({"id": "OLDS", "tenant_id": T, "sale_no": "ZS-OLD", "customer": "ZZ Meera",
                             "customer_id": stored["customer_id"], "quote_id": "OLDQ", "division": "Furniture",
                             "stage": "Confirmed", "value": 1000}))
    run(db.leads.update_one({"id": lead["id"]}, {"$unset": {"contact_id": 1}}))
    run(db.record_contacts.insert_one({"id": "rc1", "tenant_id": T, "subject_type": "quote", "subject_id": "OLDQ",
                                       "contact_name": "ZZ Arun", "contact_phone": "9000000403", "role": "Designer"}))
    out = c.post("/api/contacts-record-links", headers=hdr()).json()
    assert out["leads"] == 1 and out["quotes"] == 1 and out["sales"] == 1 and out["projects_made"] == 1
    assert out["people_added"] == 1 and out["architects"] >= 1
    card = stored["contact_id"]
    assert run(db.leads.find_one({"id": lead["id"]}))["contact_id"] == card
    assert run(db.sales.find_one({"id": "OLDS"}))["architect_id"] == arch["id"]
    proj = run(db.projects.find_one({"sale_id": "OLDS"}, {"_id": 0}))
    assert proj["architect_id"] == arch["id"] and proj["contact_id"] == card
    again = c.post("/api/contacts-record-links", headers=hdr()).json()
    assert again["leads"] == again["quotes"] == again["sales"] == again["projects"] == 0
    assert again["people_added"] == 0 and again["projects_made"] == 0
    assert c.post("/api/contacts-record-links", headers=hdr("o1", "zzother")).json()["quotes"] == 0
