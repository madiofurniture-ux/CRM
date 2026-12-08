"""Lead-to-Cash uniqueness (docs/LEAD_TO_CASH.md "One record per conversion"): the database refuses a second lead for one
walk-in, a second order for one quotation and a second copy of a Tally voucher, even when two requests (or two server
instances) pass the "already there?" check together; the route then returns the record that won. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pymongo.errors import DuplicateKeyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("b1", "other", "admin")}


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["l2c_unique"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "b1", "tenant_id": "lucente", "username": "other", "name": "Other", "role": "admin"}]))
    out = asyncio.run(server.ensure_integrity_indexes())
    assert set(out.values()) == {"ok"}, out
    return TestClient(server.app), db


def _admin(db):
    return asyncio.run(db.users.find_one({"id": "a1"}, {"_id": 0}))


def test_indexes_refuse_a_second_copy_but_not_blanks_or_other_companies(ctx):
    c, db = ctx

    async def go():
        await db.sales.insert_one({"id": "s1", "tenant_id": T, "quote_id": "q1"})
        with pytest.raises(DuplicateKeyError):
            await db.sales.insert_one({"id": "s2", "tenant_id": T, "quote_id": "q1"})
        await db.sales.insert_one({"id": "s3", "tenant_id": "lucente", "quote_id": "q1"})   # another company
        await db.sales.insert_one({"id": "s4", "tenant_id": T, "quote_id": ""})             # typed-in orders
        await db.sales.insert_one({"id": "s5", "tenant_id": T, "quote_id": ""})
        await db.sales.insert_one({"id": "s6", "tenant_id": T})
    asyncio.run(go())


def test_two_instances_converting_one_walk_in_make_one_lead(ctx, monkeypatch):
    """Each instance has its own per-company turn, so the turn can't help: the index does."""
    c, db = ctx
    v = c.post("/api/visitors", headers=ADMIN, json={
        "date": "2026-12-06", "name": "ZZ Test", "first_name": "ZZ", "surname": "Test", "phone": "9000000011",
        "location": "Kondapur", "divisions": ["Furniture"]}).json()
    real = server._open_leads_by_phone

    async def slow(*a, **k):
        found = await real(*a, **k)
        await asyncio.sleep(0.01)
        return found
    monkeypatch.setattr(server, "_open_leads_by_phone", slow)
    user = _admin(db)

    async def both():                      # the inner function: no shared turn, as on two servers
        return await asyncio.gather(server._visitor_to_lead(v["id"], user), server._visitor_to_lead(v["id"], user))
    a, b = asyncio.run(both())
    assert a["id"] == b["id"]
    assert asyncio.run(db.leads.count_documents({"visitor_id": v["id"]})) == 1


def test_two_instances_converting_one_quote_make_one_order(ctx, monkeypatch):
    c, db = ctx
    q = c.post("/api/quotes", headers=ADMIN, json={
        "date": "2026-12-06", "customer": "ZZ Buyer", "phone": "9000000012", "division": "Furniture",
        "stage": "Quoted", "value": 1000}).json()
    real_find = server._refresh_quote_totals

    async def slow(*a, **k):               # both requests read "no order yet" before either saves
        await asyncio.sleep(0.01)
        return await real_find(*a, **k)
    monkeypatch.setattr(server, "_refresh_quote_totals", slow)
    user = _admin(db)

    async def both():
        return await asyncio.gather(server._create_sales_order_and_project(q, user),
                                    server._create_sales_order_and_project(q, user))
    (s1, _p1), (s2, _p2) = asyncio.run(both())
    assert s1["id"] == s2["id"]
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 1


def test_integrity_report_lists_duplicates_of_this_company_only(ctx):
    c, db = ctx

    async def seed():
        for coll in ("leads", "sales"):
            await db[coll].drop_indexes()
        await db.leads.insert_many([{"id": "l1", "tenant_id": T, "visitor_id": "v1"},
                                    {"id": "l2", "tenant_id": T, "visitor_id": "v1"},
                                    {"id": "l3", "tenant_id": "lucente", "visitor_id": "v9"},
                                    {"id": "l4", "tenant_id": "lucente", "visitor_id": "v9"}])
    asyncio.run(seed())
    r = c.get("/api/admin/integrity", headers=ADMIN)
    assert r.status_code == 200, r.text
    rules = {x["collection"] + "." + x["field"]: x for x in r.json()["rules"]}
    lead_rule = rules["leads.visitor_id"]
    assert not lead_rule["enforced"]
    assert lead_rule["duplicates"] == [{"value": "v1", "count": 2, "ids": ["l1", "l2"]}]
    assert rules["invoices.tally_guid"]["enforced"]
    other = {x["collection"]: x for x in c.get("/api/admin/integrity", headers=OTHER).json()["rules"]}
    assert other["leads"]["duplicates"][0]["value"] == "v9"
    # After the admin clears the duplicate, Check again builds the index.
    asyncio.run(db.leads.delete_one({"id": "l2"}))
    asyncio.run(db.leads.delete_one({"id": "l4"}))
    r = c.post("/api/admin/integrity/check", headers=ADMIN)
    assert r.json()["result"]["leads.visitor_id"] == "ok"


def test_integrity_report_is_admin_only(ctx, monkeypatch):
    c, db = ctx
    asyncio.run(db.users.insert_one({"id": "u2", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user"}))
    rep = {"Authorization": "Bearer " + auth.create_token("u2", "ravi", "user")}
    assert c.get("/api/admin/integrity", headers=rep).status_code == 403
