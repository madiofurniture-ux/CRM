"""Data check matching (docs/DATA_CHECK.md): phone numbers read the way they are typed, architect references with
their reason, links already made on connected records first, ambiguous references left to a person (and never
turned into a duplicate Architects card), and the report reads only. Synthetic data, in-memory database."""
import asyncio
import copy
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import data_check as dc  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN_U = {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
SALES = {"Authorization": "Bearer " + auth.create_token("u2", "sales", "user")}


def t(d, tenant=T):
    return {"tenant_id": tenant, **d}


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["data_check_matching"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([dict(ADMIN_U),
                                    {"id": "u2", "tenant_id": T, "username": "sales", "name": "Sales", "role": "user"}])
        await db.architects.insert_many([
            t({"id": "g1", "name": "Gangadhar", "firm": ""}),
            t({"id": "s1", "name": "Suresh Rao", "firm": ""}), t({"id": "s2", "name": "Suresh Rao", "firm": ""}),
            t({"id": "k1", "name": "Karthik Reddy", "firm": "Kaveri Designs"}),
            t({"id": "x1", "name": "Vamshi", "firm": ""}, tenant="othercorp")])
        await db.customers.insert_many([
            t({"id": "c1", "name": "ZZ Anil", "phone": "9000000001", "alt_phone": "9000000091"}),
            t({"id": "c2", "name": "ZZ Ramesh", "phone": "9000000002"}),
            t({"id": "c3", "name": "ZZ Shared A", "phone": "9000000003"}),
            t({"id": "c4", "name": "ZZ Shared B", "phone": "9000000003"})])
        await db.visitors.insert_many([
            t({"id": "v1", "name": "ZZ Walk", "phone": "", "reference": "Someone", "reference_id": "g1"}),
            t({"id": "v2", "name": "ZZ Walk Two", "phone": "", "reference": "Walk-in"}),
            t({"id": "v3", "name": "ZZ Foreign", "phone": "", "reference": "", "reference_id": "x1"})])
        await db.leads.insert_many([
            t({"id": "l1", "name": "ZZ Short", "phone": "900000012"}),
            t({"id": "l2", "name": "ZZ Two", "phone": "9000000001 / 9000000013"}),
            t({"id": "l3", "name": "ZZ Alt", "phone": "+91 90000 00091"}),
            t({"id": "l4", "name": "ZZ Ramesh", "phone": "9000000044"}),       # same name as c2, other phone
            t({"id": "l5", "name": "ZZ Shared", "phone": "9000000003"}),
            t({"id": "l6", "name": "ZZ Via Walk", "phone": "", "visitor_id": "v1", "reference": "Ar. Karthik"}),
            t({"id": "l7", "name": "ZZ Suresh", "phone": "", "reference": "Ar. Suresh Rao"}),
            t({"id": "l8", "name": "ZZ Kept", "phone": "", "visitor_id": "v1", "architect_id": "k1",
               "architect_name": "Karthik Reddy"}),
            t({"id": "l9", "name": "ZZ Walk Two Lead", "phone": "", "visitor_id": "v2", "architect_id": "k1"}),
            t({"id": "l10", "name": "ZZ No Space", "phone": "", "reference": "Ar.Sadasivam"}),
            t({"id": "l11", "name": "ZZ Typo", "phone": "", "reference": "Ar Gangadar"}),
            t({"id": "l12", "name": "ZZ Foreign Walk", "phone": "", "visitor_id": "v3", "reference": ""}),
            t({"id": "l13", "name": "ZZ Channel", "phone": "", "reference": "Architect referral"})])
        await db.quotes.insert_one(t({"id": "q1", "customer": "ZZ", "lead_id": "l8", "reference": "Ar. Gangadhar"}))
        await db.projects.insert_many([t({"id": "p1", "customer": "ZZ", "quote_id": "q1"}),
                                       t({"id": "p2", "customer": "ZZ", "architect_name": "Kaveri Designs"})])
    asyncio.run(seed())
    return TestClient(server.app), db


def test_phone_numbers_are_read_as_typed():
    assert dc.phone_numbers("") == ("empty", []) and dc.phone_numbers(None) == ("empty", [])
    assert dc.phone_numbers("98490 1234") == ("short", ["984901234"])
    assert dc.phone_numbers("+91 98490 12345") == ("one", ["9849012345"])
    assert dc.phone_numbers("098490-12345") == ("one", ["9849012345"])
    assert dc.phone_numbers("9849012345 / 9848054321") == ("several", ["9849012345", "9848054321"])
    assert dc.phone_numbers("98490 12345, 98490 12345") == ("one", ["9849012345"])
    assert dc.phone_numbers("98490123459848054321") == ("several", ["9849012345", "9848054321"])


def test_architect_references_with_their_reason():
    idx = dc.ArchitectIndex([{"id": "g1", "name": "Gangadhar"}, {"id": "k1", "name": "Karthik Reddy", "firm": "Kaveri Designs"},
                             {"id": "s1", "name": "Suresh Rao"}, {"id": "s2", "name": "Suresh Rao"}])
    for ref in ("Ar Gangadhar", "AR.  GANGADHAR", "Ar.Gangadhar", "ar-gangadhar", "Architect Gangadhar (Hyd)"):
        assert idx.lookup(ref)["match"]["id"] == "g1", ref
    assert idx.lookup("Ar Gangadhar")["why"] == "the same name"
    assert idx.lookup("kaveri designs")["why"] == "the same firm"
    assert idx.lookup("Ar Karthik")["why"] == "the only architect with this first name"
    two = idx.lookup("Ar. Suresh Rao")                       # two cards with the same name: nobody
    assert two["match"] is None and {c["id"] for c in two["candidates"]} == {"s1", "s2"}
    short = dc.ArchitectIndex([{"id": "k1", "name": "Suresh Kumar"}]).lookup("Ar Suresh K")
    assert short["match"] is None and [c["id"] for c in short["candidates"]] == ["k1"]   # a person decides
    assert dc.ArchitectIndex([{"id": "k1", "name": "Suresh Kumar"}]).lookup("Ar Ramesh K")["candidates"] == []
    assert idx.lookup("Gangadar")["match"] is None            # a near spelling is never a match …
    assert [a["id"] for a in idx.similar("Gangadar")] == ["g1"]   # … only a suggestion
    assert dc.looks_like_architect("Architect referral") and dc.NOT_A_PERSON.match(dc.ref_key("Architect referral"))
    for ref in ("Ar.Sadasivam", "Ar Vamshi", "Architect Sairaj", "Arch. Amrender"):
        assert dc.looks_like_architect(ref), ref
    assert dc.new_architect_name("Ar.Sadasivam") == "Sadasivam"
    assert not dc.looks_like_architect("Arun Kumar") and not dc.looks_like_architect("Archana")


def test_report_explains_each_gap_and_reads_only(api):
    client, db = api
    colls = ("leads", "visitors", "projects", "quotes", "customers", "architects")
    before = {c: asyncio.run(db[c].find({}, {"_id": 0}).to_list(100)) for c in colls}
    r = client.get("/api/admin/data-check", headers=ADMIN).json()
    after = {c: asyncio.run(db[c].find({}, {"_id": 0}).to_list(100)) for c in colls}
    assert after == before                                                    # reading changes nothing
    gaps = {g["id"]: g for g in r["lead_gaps"]}
    assert gaps["l1"]["why"] == "phone has 9 digits, needs 10" and gaps["l1"]["phone"] == "900000012"
    assert gaps["l2"]["why"].startswith("several numbers in one field (9000000001, 9000000013)")
    assert [c["id"] for c in gaps["l2"]["candidates"]] == ["c1"]
    assert gaps["l3"]["why"].startswith("another customer's other number")
    assert [(c["id"], c["why"]) for c in gaps["l3"]["candidates"]] == [("c1", "has it as the other number")]
    assert gaps["l4"]["why"] == "no customer card yet" and gaps["l4"]["candidates"] == []   # a name is not a match
    assert gaps["l5"]["why"] == "phone shared by several customers"
    assert {c["id"] for c in gaps["l5"]["candidates"]} == {"c3", "c4"}
    assert gaps["l6"]["why"] == "no phone number"
    assert r["visitor_gaps"] == [] and r["summary"]["visitors"]["no_phone"] == 3   # counted, not listed
    s = r["summary"]["leads"]
    assert (s["unreadable_phone"], s["other_number"], s["shared_phone"]) == (2, 1, 1)


def test_links_follow_connected_records_first(api):
    client, db = api
    r = client.get("/api/admin/data-check", headers=ADMIN).json()
    links = {(x["collection"], x["id"]): x for x in r["architect_links"]}
    # The walk-in is linked to Gangadhar: that beats the lead's own "Ar. Karthik".
    assert (links[("leads", "l6")]["architect_id"], links[("leads", "l6")]["why"]) == (
        "g1", "the walk-in it came from is linked")
    # The walk-in v2 gets the architect of the lead made from it.
    assert (links[("visitors", "v2")]["architect_id"], links[("visitors", "v2")]["why"]) == ("k1", "its lead is linked")
    # Project p1's quotation came from lead l8 (Karthik): that beats the quotation's "Ar. Gangadhar".
    assert (links[("projects", "p1")]["architect_id"], links[("projects", "p1")]["why"]) == (
        "k1", "the lead it came from is linked")
    assert (links[("projects", "p2")]["architect_id"], links[("projects", "p2")]["why"]) == ("k1", "the same firm")
    assert ("leads", "l8") not in links                                       # already linked: left alone
    assert ("leads", "l12") not in links                                      # another company's architect id: unused
    assert ("leads", "l7") not in links
    (amb,) = r["ambiguous_architects"]
    assert amb["reference"] == "Ar. Suresh Rao" and {c["id"] for c in amb["candidates"]} == {"s1", "s2"}
    unmatched = {u["name"]: u for u in r["unmatched_architects"]}
    assert set(unmatched) == {"Sadasivam", "Gangadar"}                         # Suresh is not offered as new
    assert [a["id"] for a in unmatched["Gangadar"]["similar"]] == ["g1"]


def test_fix_never_makes_a_duplicate_architect_and_can_run_again(api):
    client, db = api
    r = client.post("/api/admin/data-check/fix", headers=ADMIN,
                    json={"create_architects": ["Suresh Rao", "Gangadhar", "Sadasivam", "Karthik R"]})
    assert r.status_code == 200, r.text
    done = r.json()["done"]
    assert done["architects_created"] == 1
    assert {s["name"]: s["why"] for s in done["architects_skipped"]} == {
        "Suresh Rao": "could be Suresh Rao, Suresh Rao", "Gangadhar": "already in Architects as Gangadhar",
        "Karthik R": "could be Karthik Reddy"}
    names = sorted(a["name"] for a in asyncio.run(db.architects.find({"tenant_id": T}).to_list(50)))
    assert names == ["Gangadhar", "Karthik Reddy", "Sadasivam", "Suresh Rao", "Suresh Rao"]
    one = lambda coll, i: asyncio.run(db[coll].find_one({"id": i}))
    assert one("leads", "l6")["architect_id"] == "g1" and one("leads", "l6")["architect_name"] == "Gangadhar"
    assert one("projects", "p1")["architect_id"] == "k1"
    assert one("projects", "p2")["architect_name"] == "Kaveri Designs"            # its own text is kept
    assert one("leads", "l8")["architect_id"] == "k1"                         # existing link unchanged
    assert not one("leads", "l7").get("architect_id")                         # ambiguous stays open
    assert not one("leads", "l12").get("architect_id")
    sada = asyncio.run(db.architects.find_one({"tenant_id": T, "name": "Sadasivam"}))
    assert one("leads", "l10")["architect_id"] == sada["id"]
    again = client.post("/api/admin/data-check/fix", headers=ADMIN,
                        json={"create_architects": ["Sadasivam"]}).json()["done"]
    assert again["architects_created"] == 0 and not again["architect_links"]
    assert asyncio.run(db.architects.count_documents({"tenant_id": T, "name": "Sadasivam"})) == 1


def test_only_an_admin_and_only_inside_the_company(api):
    client, db = api
    assert client.get("/api/admin/data-check", headers=SALES).status_code == 403
    assert client.post("/api/admin/data-check/fix", headers=SALES, json={"create_architects": ["X"]}).status_code == 403
    assert asyncio.run(db.architects.count_documents({})) == 5
    other = {"id": "o1", "tenant_id": "othercorp", "name": "OC", "role": "admin"}
    r = asyncio.run(dc.report(server.db, other))
    assert r["summary"]["leads"]["total"] == 0 and r["architect_links"] == []
