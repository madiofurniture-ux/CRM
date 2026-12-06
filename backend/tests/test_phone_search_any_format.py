"""Finding a person by phone however the number was typed or stored (docs/PHONE_NUMBERS.md "Finding a number").

The bug: an existing customer stored before PR #72 as "+91 98851 62668" (or "98851-62668") was not found by
typing 9885162668 on Log Visitor / New Lead / New Quotation or in the global search, and the walk-in / lead /
quotation then failed to link to them (or a second Prospect card was made). Customers whose card has no number
but whose deals do, and people on a lead / walk-in / contact without a customer card, were not found either.
"""
import asyncio
import re
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import relations as rel  # noqa: E402
import server  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "other", "name": "Other", "role": "admin"}


@pytest.fixture(autouse=True)
def _mongomock_db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["phone_search_any_format"])
    yield


async def _put(coll, doc, user=ADMIN):
    doc = {"created_at": "2026-01-01T00:00:00+00:00", **doc}
    stamp(doc, coll, user)
    await server.db[coll].insert_one(dict(doc))
    return doc


@pytest.mark.parametrize("stored", ["9885162668", "+91 98851 62668", "+91-98851-62668", "098851 62668",
                                     "919885162668", "9885162668 "])
def test_phone_regex_matches_every_typing(stored):
    assert re.search(lc.phone_regex("9885162668"), stored)
    assert re.search(lc.phone_regex("+91 98851 62668"), stored)
    assert re.search(lc.phone_regex("98851", whole=False), stored)


def test_phone_regex_whole_number_is_not_a_different_number():
    rx = lc.phone_regex("9885162668")
    assert not re.search(rx, "98851626689")
    assert not re.search(rx, "9885162668 / 9000000000")      # a field of two numbers: a person decides
    assert lc.phone_regex("") == ""


@pytest.mark.parametrize("typed", ["9885162668", "+91 98851 62668", "+919885162668", "98851 62668", "98851"])
def test_customer_search_finds_a_number_stored_with_spaces(typed):
    async def run():
        await _put("customers", {"id": "c-surya", "name": "Surya Prakash", "phone": "+91 98851 62668"})
        rows = await server.customer_resolver(q=typed, user=ADMIN)
        assert [r["id"] for r in rows] == ["c-surya"]
        assert rows[0]["kind"] == "customer"
    asyncio.run(run())


def test_customer_search_name_words_in_any_order():
    async def run():
        await _put("customers", {"id": "c-surya", "name": "Prakash Surya", "phone": "9885162668"})
        rows = await server.customer_resolver(q="Surya Prakash", user=ADMIN)
        assert [r["id"] for r in rows] == ["c-surya"]
    asyncio.run(run())


def test_customer_found_through_the_number_on_their_lead():
    """The customer card holds another number; the lead linked to it holds the one typed."""
    async def run():
        await _put("customers", {"id": "c-surya", "name": "Surya Prakash", "phone": "9000011111"})
        await _put("leads", {"id": "l1", "name": "Surya Prakash", "phone": "98851 62668", "customer_id": "c-surya"})
        rows = await server.customer_resolver(q="9885162668", user=ADMIN)
        assert [r["id"] for r in rows] == ["c-surya"]
        assert rows[0]["matched_by"] == "Lead"
    asyncio.run(run())


def test_people_without_a_customer_card_are_offered_only_when_asked():
    async def run():
        await _put("visitors", {"id": "v1", "name": "Surya Prakash", "phone": "98851 62668", "location": "Kondapur"})
        assert await server.customer_resolver(q="9885162668", user=ADMIN) == []
        for typed in ("9885162668", "+91 98851 62668"):
            rows = await server.customer_resolver(q=typed, include_walkins=True, user=ADMIN)
            assert len(rows) == 1
            assert rows[0]["kind"] == "walk_in" and rows[0]["id"] == "" and rows[0]["source_id"] == "v1"
            assert rows[0]["name"] == "Surya Prakash" and rows[0]["recent"]["location"] == "Kondapur"
    asyncio.run(run())


def test_search_never_reaches_another_company():
    async def run():
        await _put("customers", {"id": "c-x", "name": "Surya Prakash", "phone": "9885162668"}, OTHER)
        await _put("leads", {"id": "l-x", "name": "Surya Prakash", "phone": "9885162668"}, OTHER)
        assert await server.customer_resolver(q="9885162668", include_walkins=True, user=ADMIN) == []
        assert [r for r in await server.global_search(q="9885162668", user=ADMIN) if r["type"] != "employee"] == []
    asyncio.run(run())


def test_global_search_finds_customer_lead_walkin_and_quote_by_number():
    async def run():
        await _put("customers", {"id": "c-surya", "name": "Surya Prakash", "phone": "+91 98851 62668"})
        await _put("leads", {"id": "l1", "name": "Surya Prakash", "phone": "98851-62668", "customer_id": "c-surya"})
        await _put("visitors", {"id": "v1", "name": "Surya Prakash", "phone": "9885162668", "date": "2026-12-01"})
        await _put("quotes", {"id": "q1", "quote_no": "AF-2612-300", "customer": "Surya Prakash",
                              "phone": "9885162668", "customer_id": "c-surya"})
        rows = await server.global_search(q="9885162668", user=ADMIN)
        kinds = {r["type"]: r["id"] for r in rows}
        assert kinds.get("customer") == "c-surya"
        assert kinds.get("lead") == "l1"
        assert kinds.get("visitor") == "v1"
        assert kinds.get("quotation") == "q1"
    asyncio.run(run())


def test_a_new_lead_links_the_customer_stored_with_spaces_instead_of_making_another():
    async def run():
        await _put("customers", {"id": "c-surya", "name": "Surya Prakash", "phone": "+91 98851 62668"})
        lead = {"name": "Surya", "phone": "9885162668"}
        await rel.link(server.db, "leads", lead, ADMIN)
        assert lead["customer_id"] == "c-surya"
        assert await server.db.customers.count_documents({}) == 1
    asyncio.run(run())


def test_lead_phone_lookup_finds_older_formats():
    async def run():
        await _put("customers", {"id": "c-surya", "name": "Surya Prakash", "phone": "098851 62668"})
        out = await server.lead_phone_lookup(phone="9885162668", country_code="+91", user=ADMIN)
        assert out == {"found": True, "name": "Surya Prakash", "source": "customer", "id": "c-surya"}
    asyncio.run(run())
