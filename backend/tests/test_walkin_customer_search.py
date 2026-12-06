"""A person known only from a walk-in (typed straight in, no customer record) is found by the Log Visitor / New Lead
search, is tied to their customer once one is made, and a lead with quotations on it can't be deleted
(docs/VISITOR_TO_LEAD.md "Returning walk-ins", docs/QUOTE_LEADS.md).

Regression: a walk-in logged without "create new customer" had no customer record, and /customers/search only
looked at customers, so searching their number said "No matching customer" and they were typed in again.
"""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER = {"id": "u2", "tenant_id": "other-co", "name": "Other Admin", "role": "admin"}


@pytest.fixture(autouse=True)
def _mongomock_db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["walkin_customer_search_test"])
    yield


def _route(path: str, method: str = "GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route registered")


create_customer = _route("/api/customers", "POST")
create_visitor = _route("/api/visitors", "POST")
delete_lead = _route("/api/leads/{item_id}", "DELETE")


async def _walk_in(user=ADMIN, name="ZZ Walkin Person", phone="9000000011", **extra):
    return await create_visitor(payload=server.VisitorCreate(date="2026-11-20", name=name, phone=phone, **extra),
                                user=user)


def test_walk_in_without_customer_is_found_when_asked_for():
    async def run():
        v = await _walk_in(location="Kondapur")
        assert v.get("customer_id", "") == ""

        # Plain customer search is unchanged: still customers only.
        assert await server.customer_resolver(q="9000000011", user=ADMIN) == []

        rows = await server.customer_resolver(q="9000000011", include_walkins=True, user=ADMIN)
        assert len(rows) == 1
        r = rows[0]
        assert r["id"] == "" and r["kind"] == "walk_in" and r["source_id"] == v["id"]
        assert r["name"] == "ZZ Walkin Person" and r["phone"].endswith("9000000011")
        assert r["recent"]["location"] == "Kondapur"

        # By name and by a formatted number too.
        assert [x["source_id"] for x in await server.customer_resolver(q="ZZ Walkin", include_walkins=True,
                                                                        user=ADMIN)] == [v["id"]]
        assert len(await server.customer_resolver(q="+91 90000 00011", include_walkins=True, user=ADMIN)) == 1
    asyncio.run(run())


def test_one_row_per_number_and_none_when_a_customer_has_it():
    async def run():
        await _walk_in()
        await _walk_in(name="ZZ Walkin Person again")
        rows = await server.customer_resolver(q="9000000011", include_walkins=True, user=ADMIN)
        assert len(rows) == 1

        c = await create_customer(payload=server.CustomerCreate(name="ZZ Walkin Person", phone="9000000011"),
                                  user=ADMIN)
        rows = await server.customer_resolver(q="9000000011", include_walkins=True, user=ADMIN)
        assert [x["id"] for x in rows] == [c["id"]]
    asyncio.run(run())


def test_making_the_customer_links_earlier_walk_ins():
    async def run():
        a = await _walk_in()
        b = await _walk_in(name="ZZ Walkin Person again")
        other_number = await _walk_in(name="ZZ Someone Else", phone="9000000012")
        c = await create_customer(payload=server.CustomerCreate(name="ZZ Walkin Person", phone="9000000011"),
                                  user=ADMIN)
        for vid in (a["id"], b["id"]):
            row = await server.db.visitors.find_one({"id": vid}, {"_id": 0})
            assert row["customer_id"] == c["id"]
        row = await server.db.visitors.find_one({"id": other_number["id"]}, {"_id": 0})
        assert row.get("customer_id", "") == ""
    asyncio.run(run())


def test_a_link_already_made_is_never_moved_and_a_shared_number_links_nothing():
    async def run():
        first = await create_customer(payload=server.CustomerCreate(name="ZZ First", phone="9000000013"), user=ADMIN)
        linked = await _walk_in(phone="9000000013", customer_id=first["id"])
        loose = await _walk_in(name="ZZ Loose", phone="9000000013")
        # An older duplicate card with the same number (the screens refuse a new one): whose is the walk-in?
        second = stamp({"id": "cust-dup", "name": "ZZ Second", "phone": "9000000013"}, "customers", ADMIN)
        await server.db.customers.insert_one(dict(second))
        await server.db.visitors.update_one({"id": loose["id"]}, {"$set": {"customer_id": ""}})
        await server._link_earlier_walkins(second, ADMIN)
        assert (await server.db.visitors.find_one({"id": linked["id"]}))["customer_id"] == first["id"]
        assert (await server.db.visitors.find_one({"id": loose["id"]}))["customer_id"] == ""
    asyncio.run(run())


def test_another_company_never_sees_or_links_the_walk_in():
    async def run():
        v = await _walk_in()
        assert await server.customer_resolver(q="9000000011", include_walkins=True, user=OTHER) == []
        await create_customer(payload=server.CustomerCreate(name="ZZ Theirs", phone="9000000011"), user=OTHER)
        row = await server.db.visitors.find_one({"id": v["id"]}, {"_id": 0})
        assert row.get("customer_id", "") == ""
    asyncio.run(run())


def test_architect_visit_is_not_offered_as_a_customer():
    async def run():
        await server.db.visitors.insert_one(stamp({"id": "v-ar", "name": "ZZ Ar Visitor", "phone": "9000000014",
                                                   "visit_kind": "architect", "customer_id": ""}, "visitors", ADMIN))
        assert await server.customer_resolver(q="9000000014", include_walkins=True, user=ADMIN) == []
    asyncio.run(run())


def test_lead_with_a_quotation_cannot_be_deleted():
    async def run():
        lead = stamp({"id": "lead-1", "name": "ZZ Lead", "phone": "9000000015", "stage": "New",
                      "division": "Furniture"}, "leads", ADMIN)
        await server.db.leads.insert_one(dict(lead))
        await server.db.quotes.insert_one(dict(stamp({"id": "q-1", "lead_id": "lead-1"}, "quotes", ADMIN)))
        with pytest.raises(HTTPException) as e:
            await delete_lead("lead-1", user=ADMIN)
        assert e.value.status_code == 409
        assert await server.db.leads.find_one({"id": "lead-1"}) is not None

        # Without anything on it, it can be deleted as before.
        await server.db.quotes.delete_many({})
        assert (await delete_lead("lead-1", user=ADMIN)) == {"ok": True}
    asyncio.run(run())
