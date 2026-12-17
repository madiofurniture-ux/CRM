"""Stock codes are used once per company (docs/INVENTORY_REVAMP_PLAN.md step 4): the rule sits with the other
uniqueness rules, so Admin → Data check lists any codes two items already share before the database enforces it,
and a save that would reuse a code gets a plain 409 naming the item that has it. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

T = server.DEFAULT_TENANT
A = {"id": "u1", "tenant_id": T, "name": "Admin", "role": "admin", "username": "admin"}


def run(c):
    return asyncio.run(c)


@pytest.fixture()
def db(monkeypatch):
    mock = AsyncMongoMockClient()["unique_codes"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def test_the_rule_is_one_of_the_uniqueness_rules():
    rules = {(c, f) for c, f, *_ in server.INTEGRITY_INDEXES}
    assert ("inventory", "sku") in rules


def test_codes_already_shared_are_listed_for_the_admin_and_nothing_is_renamed(db):
    run(db.inventory.insert_many([
        {"id": "a", "tenant_id": T, "sku": "MF-0010", "name": "Sofa A"},
        {"id": "b", "tenant_id": T, "sku": "MF-0010", "name": "Sofa B"},
        {"id": "c", "tenant_id": T, "sku": "MF-0011", "name": "Chair"},
        {"id": "d", "tenant_id": T, "sku": "", "name": "No code yet"},
        {"id": "e", "tenant_id": T, "sku": "", "name": "No code either"},
        {"id": "x", "tenant_id": "other-co", "sku": "MF-0010", "name": "Not ours"}]))
    out = run(server.admin_integrity(A))
    rule = next(r for r in out["rules"] if r["collection"] == "inventory")
    assert rule["rule"] == "A stock code is used once"
    assert rule["duplicates"] == [{"value": "MF-0010", "count": 2, "ids": ["a", "b"]}]   # blanks and other companies apart
    codes = sorted(i["sku"] for i in run(db.inventory.find({"tenant_id": T}, {"_id": 0}).to_list(10)))
    assert codes == ["", "", "MF-0010", "MF-0010", "MF-0011"]                          # nothing changed


def test_a_reused_code_says_which_item_has_it(db):
    run(db.inventory.insert_one({"id": "a", "tenant_id": T, "sku": "MF-0010", "name": "Sofa A"}))
    with pytest.raises(HTTPException) as e:
        run(server._raise_duplicate("inventory", {"id": "new", "sku": "MF-0010"}, A))
    assert e.value.status_code == 409
    assert e.value.detail["message"] == "Stock code MF-0010 is already used by Sofa A."
    assert e.value.detail["existing_id"] == "a"
