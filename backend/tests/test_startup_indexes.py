"""server.ensure_indexes: the indexes every screen leans on (docs/PERFORMANCE.md "Indexes") are made at start-up,
once, and one that fails never stops the others."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402


@pytest.fixture
def db(monkeypatch):
    d = AsyncMongoMockClient()["index_test"]
    monkeypatch.setattr(server, "db", d)
    return d


def run(c):
    return asyncio.run(c)


def keys_of(db, coll):
    return [list(map(tuple, v["key"])) for v in run(db[coll].index_information()).values()]


def test_plan_covers_every_company_collection_by_id_and_every_list_by_its_order():
    plan = server.index_plan()
    for coll in tenancy.TENANT_COLLECTIONS:
        assert (coll, [("tenant_id", 1), ("id", 1)]) in plan
    assert ("leads", [("tenant_id", 1), ("date", -1), ("lead_id", -1), ("created_at", -1), ("id", -1)]) in plan
    for coll, keys in plan:
        if coll in tenancy.TENANT_COLLECTIONS:
            assert keys[0] == ("tenant_id", 1), f"{coll}: the company comes first in every index"
    # a list's index is exactly the order its list is sent in, so the two cannot drift apart
    for coll in lc.LIST_ORDER:
        if coll in tenancy.TENANT_COLLECTIONS:
            assert (coll, [("tenant_id", 1), *lc.list_order(coll)]) in plan


def test_indexes_are_made_and_a_second_start_changes_nothing(db):
    first = run(server.ensure_indexes())
    assert first["ok"] == first["wanted"] > 0
    assert [("tenant_id", 1), ("id", 1)] in keys_of(db, "leads")
    assert [("tenant_id", 1), ("quote_id", 1)] in keys_of(db, "quote_lines")
    assert [("id", 1)] in keys_of(db, "users")
    assert [("id", 1)] in keys_of(db, "sessions")
    before = {c: len(keys_of(db, c)) for c in ("leads", "quotes", "users", "sessions")}
    again = run(server.ensure_indexes())
    assert again == first
    assert {c: len(keys_of(db, c)) for c in before} == before


def test_no_index_is_unique_so_old_duplicate_records_still_save(db):
    run(server.ensure_indexes())
    run(db.leads.insert_many([{"tenant_id": "acme", "id": "same"}, {"tenant_id": "acme", "id": "same"}]))
    assert run(db.leads.count_documents({"tenant_id": "acme", "id": "same"})) == 2
    for coll, _ in server.index_plan():
        assert not any(v.get("unique") for v in run(db[coll].index_information()).values())


def test_one_refused_index_does_not_stop_the_rest(db, monkeypatch):
    real = db.leads.create_index

    class Leads:
        def __getattr__(self, name):
            return getattr(db.leads, name)

        async def create_index(self, keys, **kw):
            if list(keys) == [("tenant_id", 1), ("id", 1)]:
                raise RuntimeError("refused")
            return await real(keys, **kw)

    class Db:
        def __getitem__(self, name):
            return Leads() if name == "leads" else db[name]

    monkeypatch.setattr(server, "db", Db())
    result = run(server.ensure_indexes())
    assert result["ok"] == result["wanted"] - 1
    assert [("tenant_id", 1), ("quote_id", 1)] in keys_of(db, "quote_lines")
    assert [("tenant_id", 1), ("id", 1)] not in keys_of(db, "leads")
