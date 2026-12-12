"""The shared people search (GET /customers/search: Log Visitor, New Lead, quotations, Calls) answers in a fixed
number of database reads, however many customers match (docs/PHONE_NUMBERS.md "Searching as you type").

Regression (11 Dec 26, Log Visitor on an iPhone): a part of a number such as "9885" matched 20 customers and cost 81
round trips (two counts and two "last visit" reads per customer), so every pause while typing took seconds.
"""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
READS = {"n": 0}


class _Counting:
    def __init__(self, target):
        self._t = target

    def __getattr__(self, name):
        attr = getattr(self._t, name)
        # Roles aren't counted: they are remembered per company between requests (tenant_cache.py).
        if name in ("find", "find_one", "count_documents", "aggregate", "distinct") and getattr(self._t, "name", "") != "roles":
            def counted(*a, **k):
                READS["n"] += 1
                return attr(*a, **k)
            return counted
        return attr


class _CountingDB:
    def __init__(self, db):
        self._db = db

    def __getattr__(self, name):
        return getattr(self._db, name) if name.startswith("_") else _Counting(getattr(self._db, name))

    def __getitem__(self, name):
        return _Counting(self._db[name])


@pytest.fixture
def raw_db(monkeypatch):
    db = AsyncMongoMockClient()["customer_search_speed"]
    monkeypatch.setattr(server, "db", _CountingDB(db))
    return db


async def _seed(db):
    custs = [stamp({"id": f"c{i}", "name": f"ZZ Person {i}", "phone": f"98850{i:05d}"}, "customers", ADMIN)
             for i in range(30)]
    await db.customers.insert_many(custs)
    for i in range(30):
        await db.leads.insert_one(stamp({"id": f"l{i}", "customer_id": f"c{i}", "name": f"ZZ Person {i}",
                                         "phone": f"98850{i:05d}", "location": f"Area {i}", "date": "2026-12-01"},
                                        "leads", ADMIN))
    # c3: one quotation linked to them, one not linked yet but on their number; c4: two projects.
    await db.quotes.insert_one(stamp({"id": "q1", "customer_id": "c3", "phone": "9885000003"}, "quotes", ADMIN))
    await db.quotes.insert_one(stamp({"id": "q2", "customer_id": "", "phone": "+91 98850 00003"}, "quotes", ADMIN))
    for k in range(2):
        await db.projects.insert_one(stamp({"id": f"p{k}", "customer_id": "c4"}, "projects", ADMIN))


def test_a_part_of_a_number_is_answered_in_a_few_reads(raw_db):
    async def run():
        await _seed(raw_db)
        READS["n"] = 0
        rows = await server.customer_resolver(q="9885", include_walkins=True, user=ADMIN)
        assert len(rows) == 20
        assert READS["n"] <= 8, f"{READS['n']} database reads for one search"
        by_id = {r["id"]: r for r in rows}
        assert by_id["c3"]["quote_count"] == 2           # linked, and unlinked on the same number
        assert by_id["c4"]["project_count"] == 2
        assert by_id["c5"]["quote_count"] == 0 and by_id["c5"]["project_count"] == 0
        assert by_id["c7"]["recent"]["location"] == "Area 7"   # their newest lead
    asyncio.run(run())


def test_a_full_number_finds_only_its_owner(raw_db):
    async def run():
        await _seed(raw_db)
        READS["n"] = 0
        rows = await server.customer_resolver(q="98850 00012", include_walkins=True, user=ADMIN)
        assert [r["id"] for r in rows] == ["c12"]
        assert READS["n"] <= 12, f"{READS['n']} database reads for one search"
    asyncio.run(run())
