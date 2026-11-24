"""Data check and walk-ins (docs/DATA_CHECK.md "Walk-ins"): Link everything ties each walk-in to the lead made from
it, shares the customer card between the two, and gives every walk-in its contact card. Only empty links are
filled; nothing is deleted or merged; a number on several walk-ins or leads is left for a person. Synthetic data."""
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


def test_walk_in_leads_plan():
    leads = [{"id": "l1", "visitor_id": "v1", "phone": "9000000001"},           # lead names the walk-in only
             {"id": "l2", "phone": "9000000002", "division": "Furniture"},      # one-to-one by phone
             {"id": "l3", "phone": "9000000003"},                               # two walk-ins on its number
             {"id": "l4", "phone": "9000000004", "division": "MAP"},            # divisions clash
             {"id": "l5", "phone": "9000000005"}, {"id": "l6", "phone": "9000000005"}]   # two leads
    visitors = [{"id": "v1", "phone": "9000000001"},
                {"id": "v2", "phone": "+91 90000 00002", "divisions": ["Furniture", "D&W"]},
                {"id": "v3a", "phone": "9000000003"}, {"id": "v3b", "phone": "9000000003"},
                {"id": "v4", "phone": "9000000004", "division": "D&W"},
                {"id": "v5", "phone": "9000000005"},
                {"id": "v6", "phone": "9000000002", "visit_kind": "architect"},  # an architect's own visit: ignored
                {"id": "v7", "converted_lead_id": "l9", "phone": "9000000009"}]  # its lead isn't there
    plan = data_check.walk_in_leads(leads, visitors)
    assert plan["pairs"] == {"v1": "l1"} and plan["back"] == [("v1", "l1")]
    assert plan["by_phone"] == [("v2", "l2")]
    assert {u["phone"] for u in plan["unsure"]} == {"9000000003", "9000000004", "9000000005"}
    # A closed lead is never matched by phone: Convert would bring it back for what may be a new visit.
    closed = data_check.walk_in_leads([{**leads[1], "stage": "Won"}], visitors[1:2], lambda st: st not in ("Won", "Lost"))
    assert not closed["by_phone"] and closed["unsure"][0]["leads"][0]["stage"] == "Won"


def test_contact_gap_reasons():
    g = data_check.contact_gap
    assert g({"name": "A", "phone": "9000000001"}) == ""
    assert g({"name": "", "phone": "9000000001"}) == "no name"
    assert g({"name": "A", "phone": ""}) == "no phone number"
    assert g({"name": "A", "phone": "98490"}).startswith("phone has 5 digits")
    assert g({"name": "A", "phone": "9000000001 / 9000000002"}).startswith("several numbers")
    assert g({"name": "", "phone": "", "customer_id": "c1"}) == ""            # takes its customer's card
    assert g({"visit_kind": "architect", "name": "Ar X"}) == "an architect's visit with no architect picked"


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["data_check_walk_ins"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    def t(d):
        return {"tenant_id": T, **d}

    async def seed():
        await db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"})
        await db.customers.insert_many([t({"id": "c1", "name": "Anil", "phone": "9000000101"}),
                                        t({"id": "c2", "name": "Bina", "phone": "9000000202"})])
        await db.leads.insert_many([
            t({"id": "l1", "name": "Anil", "phone": "", "visitor_id": "v1", "customer_id": "c1"}),   # no phone
            t({"id": "l2", "name": "Bina K", "phone": "9000000299"}),          # walk-in v2 has her card
            t({"id": "l3", "name": "Chand", "phone": "9000000303"}),           # one-to-one with v3 by phone
            t({"id": "l4", "name": "Dev", "phone": "9000000404"}),
            t({"id": "l5", "name": "Dev again", "phone": "9000000404"}),      # two leads: by hand
            t({"id": "l6", "name": "Esha", "phone": "9000000505", "stage": "Lost"})])   # closed: never matched
        await db.visitors.insert_many([
            t({"id": "v1", "name": "Anil", "phone": "98765"}),                 # its lead has the card
            t({"id": "v2", "name": "Bina", "phone": "9000000202", "converted_lead_id": "l2"}),
            t({"id": "v3", "name": "Chand", "phone": "9000000303"}),
            t({"id": "v4", "name": "Dev", "phone": "9000000404"}),
            t({"id": "v5", "name": "Esha", "phone": "9000000505"}),            # nobody yet: a role-less card
            t({"id": "v6", "name": "", "phone": ""}),                          # can't get a card: listed
            {"id": "vx", "tenant_id": "othercorp", "name": "Chand", "phone": "9000000303"}])
    asyncio.run(seed())
    return TestClient(server.app), db


def test_report_counts_walk_in_gaps(api):
    client, _ = api
    r = client.get("/api/admin/data-check", headers=ADMIN).json()
    v = r["summary"]["visitors"]
    assert (v["with_lead"], v["lead_linkable"], v["lead_by_hand"]) == (1, 2, 2)
    assert (v["with_contact"], v["contact_linkable"], v["contact_left"]) == (0, 5, 1)
    assert [g["id"] for g in r["contact_gaps"]] == ["v6"] and r["contact_gaps"][0]["why"] == "no phone number"
    unsure = {u["phone"]: {x["id"] for x in u["leads"]} for u in r["walk_in_lead_unsure"]}
    assert unsure == {"9000000404": {"l4", "l5"}, "9000000505": {"l6"}}
    gaps = {g["id"]: g["why"] for g in r["visitor_gaps"]}
    assert gaps["v1"] == data_check.CHAINED_CUSTOMER["visitors"]
    assert {g["id"]: g["why"] for g in r["lead_gaps"]}["l2"] == data_check.CHAINED_CUSTOMER["leads"]


def test_fix_ties_walk_ins_to_leads_customers_and_contacts(api):
    client, db = api
    r = client.post("/api/admin/data-check/fix", headers=ADMIN, json={})
    assert r.status_code == 200, r.text
    done = r.json()["done"]
    one = lambda coll, i: asyncio.run(db[coll].find_one({"id": i}))
    assert one("visitors", "v1")["converted_lead_id"] == "l1"             # the missing half of the link
    assert (one("visitors", "v3")["converted_lead_id"], one("leads", "l3")["visitor_id"]) == ("l3", "v3")
    assert one("visitors", "v1")["customer_id"] == "c1"                    # from its lead
    assert one("leads", "l2")["customer_id"] == "c2"                       # from its walk-in, no Prospect card
    assert asyncio.run(db.customers.count_documents({"tenant_id": T, "phone": "9000000299"})) == 0
    assert not one("visitors", "v4").get("converted_lead_id")              # two leads on the number: by hand
    assert not one("visitors", "v5").get("converted_lead_id") and not one("leads", "l6").get("visitor_id")  # closed
    assert done["walk_in_links"] == {"walk-ins linked to their lead": 1, "walk-ins matched to a lead by phone": 1}
    for vid in ("v1", "v2", "v3", "v4", "v5"):
        assert one("visitors", vid).get("contact_id"), vid
    c1 = asyncio.run(db.customers.find_one({"id": "c1"}))
    assert one("visitors", "v1")["contact_id"] == c1["contact_id"]          # the customer's own card
    assert not one("visitors", "v6").get("contact_id")
    assert done["contacts"]["walk-ins given a contact card"] == 5
    assert not one("visitors", "vx").get("converted_lead_id")              # other company untouched
    after = r.json()["report"]["summary"]["visitors"]
    assert (after["lead_linkable"], after["contact_linkable"], after["contact_left"]) == (0, 0, 1)
    # Running it again changes nothing.
    again = client.post("/api/admin/data-check/fix", headers=ADMIN, json={}).json()["done"]
    assert not again["walk_in_links"] and not any(again["contacts"].values())
    assert asyncio.run(db.visitors.count_documents({"tenant_id": T})) == 6   # nothing deleted or merged
