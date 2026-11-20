"""Duplicate people (docs/CONTACTS.md "Duplicates"): opening Contacts twice at once makes no second card; a Tally debtor
under another name joins the customer with its phone number; the admin clean-up folds copies and duplicate cards,
merges customers sharing a number (records follow), undoes exactly, and never touches another company."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import contact_dedupe as dd  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["dedupe"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"},
        {"id": "o1", "tenant_id": "other", "username": "zzother", "name": "ZZ Other", "role": "admin"},
        {"id": "u9", "tenant_id": T, "username": "zzsales", "name": "ZZ Sales", "role": "sales"}]))
    return db, TestClient(server.app)


def hdr(uid="a1", name="zzboss", role="admin"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


def run(c):
    return asyncio.run(c)


ADMIN = {"id": "a1", "tenant_id": T, "name": "ZZ Boss", "role": "admin"}


def test_two_link_ups_at_once_make_each_card_once(world):
    db, _ = world
    run(db.customers.insert_many([{"id": f"c{i}", "tenant_id": T, "name": f"ZZ P{i}", "phone": f"900000020{i}",
                                   "source": "tally"} for i in range(5)]))

    async def both():
        await asyncio.gather(server._contacts_autolink(ADMIN), server._contacts_autolink(ADMIN),
                             server._contacts_link_existing(ADMIN))
    run(both())
    assert run(db.contacts.count_documents({})) == 5
    assert len(run(db.contacts.distinct("id"))) == 5


def test_a_tally_debtor_under_another_name_joins_the_customer_with_its_number(world):
    db, _ = world
    run(db.customers.insert_one({"id": "crm1", "tenant_id": T, "name": "ZZ Ravi Kumar", "phone": "9000000301"}))
    rec = {"name": "ZZ Ravi K (Kondapur)", "gstin": "", "phone": "+91 90000 00301", "email": "", "address": "ZZ St",
           "outstanding": 1200.0}
    counts, errors = {"created": 0, "updated": 0, "skipped": 0}, []
    run(server._ingest_ledgers([rec], ADMIN, counts, errors))
    assert counts == {"created": 0, "updated": 1, "skipped": 0} and not errors
    c = run(db.customers.find_one({"id": "crm1"}))
    assert c["tally_ledger_name"] == rec["name"] and c["address"] == "ZZ St" and c["name"] == "ZZ Ravi Kumar"
    assert run(db.customers.count_documents({})) == 1
    # A second, different ledger with the same number is not folded into a customer already tied to the first.
    run(server._ingest_ledgers([{**rec, "name": "ZZ Ravi Site 2"}], ADMIN, counts, errors))
    assert run(db.customers.count_documents({})) == 2


def _seed(db):
    run(db.customers.insert_many([
        {"id": "crm1", "tenant_id": T, "name": "ZZ Ravi Kumar", "phone": "9000000401", "code": "C-1",
         "created_at": "2026-01-01", "contact_id": "crm1"},
        {"id": "tal1", "tenant_id": T, "name": "ZZ R K Enterprises", "phone": "+91 90000 00401", "source": "tally",
         "gstin": "36ZZZZZ0000Z1Z5", "tally_ledger_name": "ZZ R K Enterprises", "tally_outstanding": 500,
         "created_at": "2026-11-19", "contact_id": "tal1"},
        {"id": "x1", "tenant_id": T, "name": "ZZ Asha", "phone": "9000000402", "created_at": "2026-01-02"},
        {"id": "x2", "tenant_id": T, "name": "ZZ Bharat", "phone": "09000000402", "created_at": "2026-01-03"},
        {"id": "o1c", "tenant_id": "other", "name": "ZZ Other", "phone": "9000000401"},
        {"id": "o2c", "tenant_id": "other", "name": "ZZ Other 2", "phone": "9000000401", "source": "tally"}]))
    card = {"tenant_id": T, "division": "", "name": "ZZ Ravi Kumar", "phone": "9000000401", "phone_key": "9000000401",
            "roles": ["customer"], "customer_id": "crm1", "id": "crm1", "created_at": "2026-01-01"}
    run(db.contacts.insert_many([
        dict(card), dict(card),                                   # the same card twice (the race)
        {**card, "id": "tal1", "name": "ZZ R K Enterprises", "customer_id": "tal1", "created_at": "2026-11-19"},
        {**card, "id": "ar1", "roles": ["architect"], "customer_id": None, "architect_id": "ar1",
         "email": "zz@x.in", "created_at": "2026-02-01"}]))
    run(db.architects.insert_one({"id": "ar1", "tenant_id": T, "name": "ZZ Ravi Kumar", "phone": "9000000401",
                                  "contact_id": "ar1"}))
    run(db.quotes.insert_one({"id": "q1", "tenant_id": T, "customer_id": "tal1", "quote_no": "Q-1"}))
    run(db.invoices.insert_one({"id": "i1", "tenant_id": T, "customer_id": "tal1", "source": "tally"}))
    run(db.documents.insert_one({"id": "d1", "tenant_id": T, "entity_type": "customer", "entity_id": "tal1"}))
    run(db.tally_ledgers.insert_one({"id": "tl1", "tenant_id": T, "side": "debtor", "key": "zz r k enterprises",
                                     "linked_id": "tal1"}))
    run(db.leads.insert_one({"id": "l1", "tenant_id": T, "customer_id": "crm1"}))


def test_preview_lists_groups_and_writes_nothing(world):
    db, c = world
    _seed(db)
    before = run(db.contacts.count_documents({}))
    p = c.get("/api/contacts-dedupe", headers=hdr()).json()
    by_key = {g["key"]: g for g in p["customers"]}
    g = by_key["9000000401"]
    assert g["keep"]["id"] == "crm1" and [d["id"] for d in g["drop"]] == ["tal1"] and g["suggest"]
    assert by_key["9000000402"]["suggest"] is False            # different names: a person decides
    assert p["copies"] == 1 and p["card_merges"] == 1 and p["cards_removed"] == 2
    assert run(db.contacts.count_documents({})) == before
    assert c.get("/api/contacts-dedupe", headers=hdr("u9", "zzsales", "sales")).status_code == 403


def test_apply_merges_customers_folds_cards_and_undo_puts_it_all_back(world):
    db, c = world
    _seed(db)
    snap = {k: sorted(run(db[k].find({}, {"_id": 0}).to_list(100)), key=str)
            for k in ("customers", "contacts", "architects", "quotes", "invoices", "documents", "tally_ledgers")}
    out = c.post("/api/contacts-dedupe", headers=hdr(), json={"customer_keys": ["9000000401"]}).json()
    assert out["customers"] == 1 and out["copies"] == 1 and out["cards"] == 2
    assert run(db.customers.find_one({"id": "tal1"})) is None
    kept = run(db.customers.find_one({"id": "crm1"}))
    assert kept["name"] == "ZZ Ravi Kumar" and kept["tally_ledger_name"] == "ZZ R K Enterprises"
    assert kept["gstin"] == "36ZZZZZ0000Z1Z5" and kept["code"] == "C-1"
    for coll in ("quotes", "invoices"):
        assert run(db[coll].find_one({}))["customer_id"] == "crm1"
    assert run(db.documents.find_one({}))["entity_id"] == "crm1"
    assert run(db.tally_ledgers.find_one({}))["linked_id"] == "crm1"
    cards = run(db.contacts.find({"tenant_id": T}, {"_id": 0}).to_list(10))
    assert len(cards) == 1
    assert cards[0]["id"] == "crm1" and cards[0]["roles"] == ["customer", "architect"]
    assert cards[0]["architect_id"] == "ar1" and cards[0]["email"] == "zz@x.in"
    assert run(db.architects.find_one({"id": "ar1"}))["contact_id"] == "crm1"
    # The unticked pair and the other company are untouched.
    assert run(db.customers.count_documents({"id": {"$in": ["x1", "x2"]}})) == 2
    assert run(db.customers.count_documents({"tenant_id": "other"})) == 2
    # The next Tally refresh finds the kept customer by its ledger name: no new customer.
    counts, errors = {"created": 0, "updated": 0, "skipped": 0}, []
    run(server._ingest_ledgers([{"name": "ZZ R K Enterprises", "gstin": "", "phone": "", "email": "", "address": "",
                                 "outstanding": 700.0}], ADMIN, counts, errors))
    assert counts["created"] == 0 and counts["updated"] == 1
    # Running it again finds nothing more to do.
    again = c.get("/api/contacts-dedupe", headers=hdr()).json()
    assert again["copies"] == 0 and again["card_merges"] == 0
    assert "9000000401" not in {g["key"] for g in again["customers"]}

    undo = c.post("/api/contacts-dedupe/undo", headers=hdr())
    assert undo.status_code == 200
    after = {k: sorted(run(db[k].find({}, {"_id": 0}).to_list(100)), key=str) for k in snap}
    for k in ("contacts", "architects", "quotes", "invoices", "documents"):
        assert after[k] == snap[k], k
    custs = {x["id"]: x for x in after["customers"]}
    assert set(custs) == {x["id"] for x in snap["customers"]}
    assert "tally_ledger_name" not in custs["crm1"] and custs["tal1"]["tally_ledger_name"] == "ZZ R K Enterprises"
    assert c.post("/api/contacts-dedupe/undo", headers=hdr()).status_code == 400


def test_other_company_admin_sees_only_their_own(world):
    db, c = world
    _seed(db)
    p = c.get("/api/contacts-dedupe", headers=hdr("o1", "zzother")).json()
    assert [g["key"] for g in p["customers"]] == ["9000000401"]
    assert {g["keep"]["id"] for g in p["customers"]} | {d["id"] for g in p["customers"] for d in g["drop"]} \
        == {"o1c", "o2c"}
    c.post("/api/contacts-dedupe", headers=hdr("o1", "zzother"), json={"customer_keys": ["9000000401"]})
    assert run(db.customers.count_documents({"tenant_id": T})) == 4
    assert run(db.contacts.count_documents({"tenant_id": T})) == 4


def test_cards_for_two_different_customers_are_left_for_a_person():
    cards = [{"_id": 1, "id": "a", "phone": "9000000501", "customer_id": "c1"},
             {"_id": 2, "id": "b", "phone": "9000000501", "customer_id": "c2"}]
    p = dd.plan_cards(cards)
    assert not p["merge"] and p["check"][0]["why"].startswith("two different customers")
    assert dd.plan_cards(cards, {"c2": "c1"})["merge"][0]["keep"] == "a"


def test_names_agree_loosely():
    assert dd.names_agree("Mr. Ravi Kumar", "ravi kumar")
    assert dd.names_agree("Ravi", "Ravi Kumar K")
    assert not dd.names_agree("Asha", "Bharat")
