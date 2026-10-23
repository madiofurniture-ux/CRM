"""A phone field holding several numbers ("98490 12345 / 98480 54321") is not matched to a customer, and made into a
Prospect, by one of its numbers: whose is it? relations.backfill (go-live load, startup, POST /admin/relations/backfill,
Data Check) and the live link on every save leave it unlinked, for Data Check's list. A field with one number
behaves exactly as before. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import relations as rel  # noqa: E402
import server  # noqa: E402

A = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
G = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin", "username": "g"}
ADMIN_PERMS = None


def t(d, tenant="acme"):
    return {"tenant_id": tenant, **d}


@pytest.fixture()
def db(monkeypatch):
    d = AsyncMongoMockClient()["relations_multi_phone"]
    monkeypatch.setattr(server, "db", d)
    return d


def run(c):
    return asyncio.run(c)


async def _seed(db):
    await db.customers.insert_many([
        t({"id": "c1", "name": "ZZ First Owner", "phone": "9000000001", "created_at": "2026-01-01"}),
        t({"id": "c2", "name": "ZZ Second Owner", "phone": "9000000002", "created_at": "2026-01-01"}),
        t({"id": "gx", "name": "ZZ Globex", "phone": "9000000003"}, tenant="globex")])
    await db.leads.insert_many([
        t({"id": "one", "name": "ZZ One", "phone": "+91 90000 00001", "date": "2026-10-01"}),
        t({"id": "two", "name": "ZZ Two", "phone": "9000000001 / 9000000002", "date": "2026-10-01"}),
        t({"id": "first", "name": "ZZ First", "phone": "9000000099 / 9000000001", "date": "2026-10-01"}),
        t({"id": "new", "name": "ZZ New", "phone": "9000000055", "date": "2026-10-01"}),
        t({"id": "newmulti", "name": "ZZ NewMulti", "phone": "9000000066, 9000000067", "date": "2026-10-01"}),
        t({"id": "kept", "name": "ZZ Kept", "phone": "9000000001 / 9000000002", "customer_id": "c2"}),
        t({"id": "same", "name": "ZZ Same Twice", "phone": "9000000001, 90000 00001", "date": "2026-10-01"})])


def test_phone_reading():
    assert rel.phone_numbers("") == ("empty", []) and rel.single_phone(None) == ""
    assert rel.single_phone("+91 98490 12345") == "9849012345"
    assert rel.single_phone("98490 12345, 98490 12345") == "9849012345"        # the same number twice is one
    assert rel.single_phone("98490 12345 / 98480 54321") == ""
    assert rel.single_phone("98490123459848054321") == ""
    assert rel.single_phone("98490") == ""


def test_backfill_links_one_number_and_leaves_several_alone(db):
    run(_seed(db))
    before = run(db.customers.count_documents({"tenant_id": "acme"}))
    report = run(rel.backfill(db, A))
    lead = lambda i: run(db.leads.find_one({"id": i}))
    assert lead("one")["customer_id"] == "c1"                                   # unchanged behaviour
    assert lead("same")["customer_id"] == "c1"                                  # one number written twice
    assert not lead("two").get("customer_id")                                   # two owners: not the last one's
    assert not lead("first").get("customer_id")                                 # first number unknown, last known
    assert not lead("newmulti").get("customer_id")
    assert lead("kept")["customer_id"] == "c2"                                  # a valid link is never changed
    new = run(db.customers.find_one({"tenant_id": "acme", "name": "ZZ New"}))
    assert new and new["stage"] == "Prospect" and lead("new")["customer_id"] == new["id"]
    assert not run(db.customers.find_one({"tenant_id": "acme", "name": "ZZ NewMulti"}))
    assert run(db.customers.count_documents({"tenant_id": "acme"})) == before + 1
    assert report["prospect customers created"] == 1
    # Running again changes nothing; the other company is untouched.
    again = run(rel.backfill(db, A))
    assert "prospect customers created" not in again
    assert run(db.customers.count_documents({"tenant_id": "acme"})) == before + 1
    assert run(db.customers.count_documents({"tenant_id": "globex"})) == 1


def test_live_link_uses_only_a_single_number(db):
    """A lead form already refuses two numbers; the same rule sits in the live link for any other record."""
    run(db.customers.insert_one(t({"id": "c1", "name": "ZZ First Owner", "phone": "9000000001"})))
    assert run(rel.customer_by_phone(db, "9000000001", A))["id"] == "c1"
    assert run(rel.customer_by_phone(db, "+91 90000 00001", A))["id"] == "c1"
    assert run(rel.customer_by_phone(db, "9000000077 / 9000000001", A)) is None
    assert run(rel.customer_by_phone(db, "9000000001", G)) is None                    # another company


def test_a_customers_other_number_does_not_make_a_second_card(db):
    """alt_phone: backfill (admin route, startup run) and the live save leave such a lead for a person to link."""
    run(db.customers.insert_many([
        t({"id": "c1", "name": "ZZ Owner", "phone": "9000000001", "alt_phone": "+91 90000 00091", "created_at": "2026-01-01"}),
        t({"id": "gx", "name": "ZZ Globex", "phone": "9000000005", "alt_phone": "9000000093"}, tenant="globex")]))
    run(db.leads.insert_many([
        t({"id": "alt", "name": "ZZ Alt", "phone": "9000000091", "date": "2026-10-01"}),
        t({"id": "main", "name": "ZZ Main", "phone": "9000000001", "date": "2026-10-01"}),
        t({"id": "gl", "name": "ZZ Other Co Number", "phone": "9000000093", "date": "2026-10-01"})]))
    run(db.quotes.insert_one(t({"id": "q", "customer": "ZZ Alt Quote", "phone": "9000000091"})))
    run(rel.backfill(db, A))
    lead = lambda i: run(db.leads.find_one({"id": i}))
    assert not lead("alt").get("customer_id") and not run(db.quotes.find_one({"id": "q"})).get("customer_id")
    assert lead("main")["customer_id"] == "c1"                                   # its own number still links
    assert run(db.customers.count_documents({"tenant_id": "acme", "name": {"$regex": "ZZ Alt"}})) == 0
    # Another company's other number is invisible here: that lead is new to this company and gets its card.
    assert lead("gl")["customer_id"] and lead("gl")["customer_id"] != "gx"
    # A new enquiry saved live on that number creates nothing either.
    assert run(rel.customer_with_alt_phone(db, "9000000091", A))["id"] == "c1"
    assert run(rel.customer_with_alt_phone(db, "9000000091", G)) is None
    again = run(rel.backfill(db, A))
    assert "prospect customers created" not in again
