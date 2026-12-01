"""Related contacts (docs/CONTACTS.md "Related contacts"): a customer's alternate contact, an architect's other
contacts and the "People" rows become their own Contact cards related to the customer / architect with a role
(Salesforce Account Contact Relationship). Admin run, preview first, undo; nothing is deleted; another company never
sees it."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import contact_relations as crel  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["contact_relations"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"},
        {"id": "u2", "tenant_id": T, "username": "zzsales", "name": "ZZ Sales", "role": "user"},
        {"id": "o1", "tenant_id": "other", "username": "zzother", "name": "ZZ Other", "role": "admin"}]))
    return db, TestClient(server.app)


def hdr(uid="a1", name="zzboss", role="admin"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


def run(c):
    return asyncio.run(c)


def _setup(db, c):
    cust = c.post("/api/customers", headers=hdr(), json={"name": "ZZ Ravi", "phone": "9000000201",
                                                         "alt_contact_name": "ZZ Sita (wife)",
                                                         "alt_phone": "9000000202"}).json()
    arch = c.post("/api/architects", headers=hdr(), json={"name": "ZZ Arun", "phone": "9000000203",
                                                          "alternate_contacts": [{"name": "ZZ Site Eng",
                                                                                  "phone": "9000000204"},
                                                                                 {"name": "ZZ Ravi",
                                                                                  "phone": "9000000201"}]}).json()
    lead = {"id": "L1", "tenant_id": T, "name": "ZZ Ravi", "phone": "9000000201", "division": "Furniture",
            "customer_id": cust["id"]}
    run(db.leads.insert_one(dict(lead)))
    run(db.record_contacts.insert_many([
        {"id": "rc1", "tenant_id": T, "subject_type": "lead", "subject_id": lead["id"], "contact_name": "ZZ Sita",
         "contact_phone": "+91 90000 00202", "role": "Decision maker"},
        {"id": "rc2", "tenant_id": T, "subject_type": "lead", "subject_id": lead["id"], "contact_name": "ZZ Driver",
         "contact_phone": "", "role": "Driver"},
        {"id": "rc3", "tenant_id": T, "subject_type": "lead", "subject_id": "gone", "contact_name": "ZZ Lost",
         "contact_phone": "9000000299", "role": ""}]))
    return cust, arch, lead


def test_preview_then_apply_relates_each_person_once_and_keeps_the_old_fields(world):
    db, c = world
    cust, arch, _ = _setup(db, c)
    before = run(db.contacts.count_documents({}))
    pre = c.get("/api/contacts-related", headers=hdr()).json()
    assert run(db.contacts.count_documents({})) == before          # preview writes nothing
    # Sita (alt contact + People row on the same number → one card, one relation), the site engineer, the driver
    # (name only), and Ravi on the architect is an existing card (the customer himself).
    assert pre["new_cards"] == 3 and pre["links"] == 4 and pre["existing_cards"] == 1
    assert [x["name"] for x in pre["check"]] == ["ZZ Lost"]
    out = c.post("/api/contacts-related", headers=hdr()).json()
    assert out["related"] == 4 and out["made"] == 3
    sita = run(db.contacts.find_one({"phone_key": "9000000202"}, {"_id": 0}))
    assert sita["roles"] == [] and sita["tenant_id"] == T
    # Her "People" row on the lead also puts her card on that lead (docs/CONTACTS.md "Contacts on every record").
    assert [(r["type"], r["id"], r["role"]) for r in sita["relations"]] == [("customer", cust["id"], "Alternate contact"),
                                                                           ("lead", "L1", "Decision maker")]
    ravi = run(db.contacts.find_one({"id": cust["id"]}, {"_id": 0}))
    assert [(r["type"], r["id"]) for r in ravi["relations"]] == [("architect", arch["id"])]
    # Nothing on the old records is cleared.
    assert run(db.customers.find_one({"id": cust["id"]}))["alt_phone"] == "9000000202"
    assert run(db.record_contacts.count_documents({})) == 3
    # Running it again plans nothing.
    again = c.get("/api/contacts-related", headers=hdr()).json()
    assert again["links"] == 0 and again["new_cards"] == 0 and again["last_run"]["count"] == 4
    # Shown on the customer page and on both contact pages.
    ctx = c.get(f"/api/customers/{cust['id']}/context", headers=hdr()).json()
    assert {r["name"] for r in ctx["related_contacts"]} == {"ZZ Sita (wife)", "ZZ Driver"}
    page = c.get(f"/api/contacts/{cust['id']}/context", headers=hdr()).json()
    assert {r["name"] for r in page["related_contacts"]} == {"ZZ Sita (wife)", "ZZ Driver"}
    assert [(r["type"], r["name"]) for r in page["related_to"]] == [("architect", "ZZ Arun")]
    sp = c.get(f"/api/contacts/{sita['id']}/context", headers=hdr()).json()
    assert sp["related_to"][0]["name"] == "ZZ Ravi" and sp["related_to"][0]["role"] == "Alternate contact"


def test_undo_takes_relations_off_and_removes_only_unused_cards(world):
    db, c = world
    cust, _, _ = _setup(db, c)
    before = run(db.contacts.count_documents({}))
    c.post("/api/contacts-related", headers=hdr())
    driver = run(db.contacts.find_one({"name": "ZZ Driver"}, {"_id": 0}))
    c.post(f"/api/contacts/{driver['id']}/roles", headers=hdr(), json={"role": "referrer", "referrer_note": "x"})
    out = c.post("/api/contacts-related/undo", headers=hdr()).json()
    assert out == {"restored": 4, "cards_removed": 2, "cards_kept": 1}
    assert run(db.contacts.count_documents({})) == before + 1
    assert not run(db.contacts.find_one({"id": cust["id"]}, {"_id": 0})).get("relations")
    assert c.post("/api/contacts-related/undo", headers=hdr()).status_code == 400
    # The align undo never picks up a related run.
    assert c.post("/api/contacts-align/undo", headers=hdr()).status_code == 400


def test_add_and_remove_a_related_contact_by_hand(world):
    db, c = world
    cust = c.post("/api/customers", headers=hdr(), json={"name": "ZZ Meena", "phone": "9000000211"}).json()
    new = c.post("/api/contacts", headers=hdr(), json={"name": "ZZ Son", "phone": "9000000212",
                                                       "related_to": {"type": "customer", "id": cust["id"],
                                                                      "role": "Son"}}).json()
    assert new["relations"][0]["role"] == "Son"
    assert c.post(f"/api/contacts/{cust['id']}/relations", headers=hdr(),
                  json={"type": "customer", "id": cust["id"]}).status_code == 400      # not their own record
    assert c.post(f"/api/contacts/{new['id']}/relations", headers=hdr(),
                  json={"type": "customer", "id": "nope"}).status_code == 404
    out = c.post(f"/api/contacts/{new['id']}/relations", headers=hdr(),
                 json={"type": "customer", "id": cust["id"], "role": "Elder son"}).json()
    assert [r["role"] for r in out["relations"]] == ["Elder son"]
    out = c.delete(f"/api/contacts/{new['id']}/relations/customer/{cust['id']}", headers=hdr()).json()
    assert out["relations"] == [] and run(db.contacts.find_one({"id": new["id"]}))   # the card stays


def test_admin_only_and_another_company_sees_nothing(world):
    db, c = world
    cust, _, _ = _setup(db, c)
    assert c.get("/api/contacts-related", headers=hdr("u2", "zzsales", "user")).status_code == 403
    assert c.post("/api/contacts-related", headers=hdr("u2", "zzsales", "user")).status_code == 403
    other = c.get("/api/contacts-related", headers=hdr("o1", "zzother")).json()
    assert other["links"] == 0
    c.post("/api/contacts-related", headers=hdr("o1", "zzother"))
    assert run(db.contacts.count_documents({"tenant_id": "other"})) == 0
    assert c.post(f"/api/contacts/{cust['id']}/relations", headers=hdr("o1", "zzother"),
                  json={"type": "customer", "id": cust["id"]}).status_code == 404


def test_plan_skips_the_owner_and_bad_numbers():
    found = crel.people([{"id": "C1", "name": "A", "phone": "9000000001", "alt_contact_name": "Self",
                          "alt_phone": "9000000001"},
                         {"id": "C2", "name": "B", "phone": "9000000002", "alt_contact_name": "Two",
                          "alt_phone": "12"}], [], [], {})
    plan = crel.plan(found, [], {})
    assert plan["links"] == [] and [x["why"] for x in plan["check"]] == ["'12' is not one phone number"]


def test_a_number_from_another_country_is_left_to_add_by_hand():
    assert crel.indian("9000000001") and crel.indian("+91 90000 00001") and crel.indian("09000000001")
    assert not crel.indian("+1 415 555 0100") and not crel.indian("+44 20 7946 0958")
    found = crel.people([{"id": "C1", "name": "A", "phone": "9000000001", "alt_contact_name": "Cousin",
                          "alt_phone": "+1 415 555 0100"}], [], [], {})
    plan = crel.plan(found, [], {})
    assert plan["links"] == [] and "outside India" in plan["check"][0]["why"]
