"""Converting a quotation to an order: a Lost or unpriced quotation can't be converted, and the order belongs to
whoever owned the quotation (Salesforce keeps the opportunity owner on the order), with the converter recorded.
Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import tenancy  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "ZZ Admin", "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["quote_conversion_rules"])


def run(c):
    return asyncio.run(c)


async def _quote(qid="Q1", lines=1, **kw):
    q = {"id": qid, "quote_no": f"ZZ-{qid}", "date": "2026-11-01", "customer": "ZZ Anita", "phone": "9876543210",
         "tax_pct": 18, "version": 1, "stage": "Quoted", **kw}
    await server.db.quotes.insert_one(tenancy.stamp(q, "quotes", ADMIN))
    for n in range(lines):
        await server.db.quote_lines.insert_one(tenancy.stamp(
            {"id": f"{qid}-L{n}", "quote_id": qid, "version": 1, "description": "ZZ Wardrobe", "qty": 1,
             "rate": 50000, "unit": "pcs", "created_at": f"2026-11-01T00:0{n}"}, "quote_lines", ADMIN))


def test_a_lost_quotation_cant_become_an_order():
    async def go():
        await _quote(stage="Lost")
        with pytest.raises(HTTPException) as e:
            await server.quote_to_sale("Q1", user=ADMIN)
        assert e.value.status_code == 409
        assert await server.db.sales.count_documents({}) == 0
    run(go())


def test_a_quotation_with_nothing_priced_cant_become_an_order():
    async def go():
        await _quote(lines=0)
        with pytest.raises(HTTPException) as e:
            await server.quote_to_sale("Q1", user=ADMIN)
        assert e.value.status_code == 409
        assert await server.db.sales.count_documents({}) == 0
    run(go())


def test_the_order_belongs_to_the_quotation_owner_and_records_who_converted():
    async def go():
        await _quote(by_user="ZZ Ravi", by_user_id="u7")
        sale = await server.quote_to_sale("Q1", user=ADMIN)
        assert sale["by_user"] == "ZZ Ravi" and sale["by_user_id"] == "u7"
        assert sale["converted_by"] == "ZZ Admin" and sale["converted_by_id"] == "u1"
        assert sale["value"] > 0
        # Pressing Convert again returns the same order, even though the quotation now reads won.
        again = await server.quote_to_sale("Q1", user=ADMIN)
        assert again["id"] == sale["id"]
    run(go())


def test_an_unowned_quotation_goes_to_the_converter():
    async def go():
        await _quote()
        sale = await server.quote_to_sale("Q1", user=ADMIN)
        assert sale["by_user"] == "ZZ Admin" and sale["by_user_id"] == "u1"
    run(go())


def test_order_owner_rules():
    me = {"id": "u1", "name": "ZZ Admin"}
    assert server._order_owner({"by_user": "ZZ Ravi", "by_user_id": "u7"}, me) == {"by_user": "ZZ Ravi", "by_user_id": "u7"}
    assert server._order_owner({"by_user": "ZZ Ravi"}, me) == {"by_user": "ZZ Ravi", "by_user_id": ""}
    assert server._order_owner({"by_user": "ZZ Admin"}, me) == {"by_user": "ZZ Admin", "by_user_id": "u1"}
    assert server._order_owner({}, me) == {"by_user": "ZZ Admin", "by_user_id": "u1"}
