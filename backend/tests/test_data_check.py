"""Data check (docs/DATA_CHECK.md): loaded leads and walk-ins tied to their customer card and their architect.
The report only reads; the fix fills empty links (never overwrites one), can add Architects cards the admin picks,
and stays inside the company. Synthetic data, in-memory database."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import data_check  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["data_check"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    def t(d):
        return {"tenant_id": T, **d}

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "u2", "tenant_id": T, "username": "sales", "name": "Sales", "role": "user"}])
        await db.architects.insert_many([t({"id": "ar1", "name": "Ramesh Kumar", "firm": "RK Designs"}),
                                         t({"id": "ar2", "name": "Suresh Rao", "firm": ""}),
                                         t({"id": "ar3", "name": "Suresh Babu", "firm": ""}),
                                         {"id": "arx", "tenant_id": "othercorp", "name": "Kiran Shah", "firm": ""}])
        await db.customers.insert_one(t({"id": "c1", "name": "Anil", "phone": "9876500001"}))
        await db.leads.insert_many([
            t({"id": "l1", "name": "Anil", "phone": "+91 98765 00001", "reference": "Ar. Ramesh"}),
            t({"id": "l2", "name": "Bina", "phone": "9876500002", "reference": "Navaki (Sita)"}),
            t({"id": "l3", "name": "Chand", "phone": "", "reference": "Ar. Suresh"}),          # two Sureshes
            t({"id": "l4", "name": "Dev", "phone": "9876500004", "reference": "Ar. Kiran Shah"}),  # not ours
            t({"id": "l5", "name": "Esha", "phone": "9876500005", "architect_id": "ar2", "architect_name": "Suresh Rao",
               "reference": "RK Designs"})])                                                 # already linked: kept
        await db.visitors.insert_many([
            t({"id": "v1", "name": "Anil", "phone": "9876500001", "reference": "RK Designs"}),
            t({"id": "v2", "name": "Farah", "phone": "9876500006", "reference": "Walk-in"})])
        await db.quotes.insert_one(t({"id": "q1", "customer": "Anil", "reference": "Ramesh Kumar"}))
        await db.projects.insert_one(t({"id": "p1", "customer": "Anil", "quote_id": "q1"}))
    asyncio.run(seed())
    return TestClient(server.app), db


def test_matching_rules():
    idx = data_check.ArchitectIndex([{"id": "ar1", "name": "Ramesh Kumar", "firm": "RK Designs"},
                                     {"id": "ar2", "name": "Suresh Rao"}, {"id": "ar3", "name": "Suresh Babu"}])
    assert idx.match("Ar. Ramesh Kumar (Hyd)")["id"] == "ar1"
    assert idx.match("rk designs")["id"] == "ar1"
    assert idx.match("Ar Ramesh")["id"] == "ar1"                  # the only Ramesh
    assert idx.match("Ar. Suresh") is None                         # two of them: nobody
    assert idx.match("Walk-in") is None and idx.match("Navaki") is None
    assert data_check.new_architect_name("Ar. Kiran Shah (Gachibowli)") == "Kiran Shah"


def test_report_reads_only(api):
    client, db = api
    r = client.get("/api/admin/data-check", headers=ADMIN).json()
    s = r["summary"]
    assert (s["leads"]["total"], s["leads"]["with_architect"], s["leads"]["architect_linkable"]) == (5, 1, 1)
    assert (s["visitors"]["architect_linkable"], s["projects"]["architect_linkable"]) == (1, 1)
    assert s["leads"]["no_phone"] == 1 and s["visitors"]["linkable_now"] == 1
    assert {u["name"] for u in r["unmatched_architects"]} == {"Kiran Shah"}    # other company's Kiran unseen
    # "Ar. Suresh" could be either Suresh: listed for a person to choose, never offered as a new card.
    (amb,) = r["ambiguous_architects"]
    assert amb["reference"] == "Ar. Suresh" and {c["id"] for c in amb["candidates"]} == {"ar2", "ar3"}
    assert asyncio.run(db.leads.find_one({"id": "l1"})).get("architect_id") in (None, "")
    sales = {"Authorization": "Bearer " + auth.create_token("u2", "sales", "user")}
    assert client.get("/api/admin/data-check", headers=sales).status_code == 403


def test_fix_links_customers_and_architects(api):
    client, db = api
    r = client.post("/api/admin/data-check/fix", headers=ADMIN, json={"create_architects": ["Kiran Shah"]})
    assert r.status_code == 200, r.text
    one = lambda coll, i: asyncio.run(db[coll].find_one({"id": i}))
    assert (one("leads", "l1")["architect_id"], one("leads", "l1")["architect_name"]) == ("ar1", "Ramesh Kumar")
    assert one("leads", "l1")["customer_id"] == "c1"                               # by phone, +91 and spaces aside
    assert one("visitors", "v1")["reference_id"] == "ar1" and one("visitors", "v1")["customer_id"] == "c1"
    assert one("projects", "p1")["architect_id"] == "ar1"                          # from its quotation's reference
    assert one("leads", "l5")["architect_id"] == "ar2"                             # an existing link is never changed
    assert not one("leads", "l3").get("architect_id")                              # ambiguous stays open
    kiran = asyncio.run(db.architects.find_one({"tenant_id": T, "name": "Kiran Shah"}))
    assert kiran and one("leads", "l4")["architect_id"] == kiran["id"]             # added card, then linked
    assert one("leads", "l2")["customer_id"]                                       # Prospect card for a new phone
    assert r.json()["done"]["architects_created"] == 1
    # Running it again changes nothing.
    again = client.post("/api/admin/data-check/fix", headers=ADMIN, json={}).json()["done"]
    assert again["architects_created"] == 0 and not again["architect_links"]
