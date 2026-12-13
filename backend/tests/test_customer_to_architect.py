"""Phone search in any typing on every search box, and changing a customer into an architect (Salesforce "Change record
type"; docs/CONTACTS.md "Customer → architect", docs/PHONE_NUMBERS.md "Finding a number").

jags (2026-12-07): "+91 85199 81203" did not find an architect (the name did); some architects were saved as
customers and everyone who keeps contact information must be able to change them.
"""
import asyncio
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ROLE = {"id": "r-sales", "tenant_id": T, "name": "ZZ Sales", "permissions": [
    {"module": m, "view": True, "create": m != "architects", "edit": m != "architects", "delete": False,
     "approve": False, "export": False, "scope": "all"} for m in ("customers", "architects", "leads", "quotes")]}
VIEWER = {"id": "r-view", "tenant_id": T, "name": "ZZ Viewer", "permissions": [
    {"module": m, "view": True, "create": False, "edit": False, "delete": False, "approve": False, "export": False,
     "scope": "all"} for m in ("customers", "architects")]}


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["cust_to_arch"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"},
        {"id": "s1", "tenant_id": T, "username": "zzsales", "name": "ZZ Sales", "role": "user", "role_id": "r-sales"},
        {"id": "v1", "tenant_id": T, "username": "zzview", "name": "ZZ View", "role": "user", "role_id": "r-view"},
        {"id": "o1", "tenant_id": "other", "username": "zzother", "name": "ZZ Other", "role": "admin"}]))
    asyncio.run(db.roles.insert_many([dict(ROLE), dict(VIEWER)]))
    return db, TestClient(server.app)


def hdr(uid="a1", name="zzboss", role="admin"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


def run(c):
    return asyncio.run(c)


# ── search digits ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("typed,digits", [("+91 85199 81203", "8519981203"), ("85199 81203", "8519981203"),
                                          ("918519981203", "8519981203"), ("085199 81203", "8519981203"),
                                          ("+91 85199", "85199"), ("0091 85199 8", "851998"), ("81203", "81203")])
def test_search_digits_drop_the_country_code(typed, digits):
    assert lc.search_digits(typed) == digits


@pytest.mark.parametrize("stored", ["8519981203", "+91 85199 81203", "+91-85199-81203", "08519981203", "918519981203"])
@pytest.mark.parametrize("typed", ["+91 85199 81203", "85199 81203", "8519981203", "+91 85199", "81203"])
def test_phone_search_regex_finds_every_stored_typing(stored, typed):
    assert re.search(lc.phone_search_regex(typed), stored)


def test_phone_search_regex_skips_names_and_short_codes():
    assert lc.phone_search_regex("Ravi") == "" and lc.phone_search_regex("C-12") == ""


@pytest.mark.parametrize("typed", ["+91 85199 81203", "85199 81203", "8519981203", "+91 85199"])
def test_every_search_box_finds_an_architect_by_number(world, typed):
    db, c = world
    a = c.post("/api/architects", headers=hdr(), json={"name": "ZZ Ar Mohan", "phone": "8519981203",
                                                       "firm": "ZZ Studio"}).json()
    # an older architect stored with spaces (never normalised) is found too
    run(db.architects.insert_one({"id": "a-old", "tenant_id": T, "division": "", "name": "ZZ Ar Old",
                                  "phone": "+91 85199 81203", "created_at": "2026-01-01"}))
    q = typed.replace("+", "%2B").replace(" ", "%20")
    found = {r["id"] for r in c.get(f"/api/search?q={q}", headers=hdr()).json() if r["type"] == "architect"}
    assert {a["id"], "a-old"} <= found
    contacts = c.get(f"/api/contacts?q={q}", headers=hdr()).json()
    assert "ZZ Ar Mohan" in [x["name"] for x in contacts]
    refs = c.get(f"/api/leads/reference-options?q={q}", headers=hdr()).json()
    assert {a["id"], "a-old"} <= {r["id"] for r in refs if r["type"] == "architect"}


# ── customer → architect ────────────────────────────────────────────────────
def _customer_with_deals(db, c, user_hdr=None):
    cust = c.post("/api/customers", headers=hdr(), json={"name": "ZZ Ar Ramesh", "phone": "+91 85199 81203",
                                                         "company": "ZZ Ramesh Designs"}).json()
    for coll, doc in (("leads", {"id": "l1", "name": "ZZ Ar Ramesh", "stage": "New"}),
                      ("quotes", {"id": "q1", "customer": "ZZ Ar Ramesh", "status": "Draft"}),
                      ("sales", {"id": "s1", "customer": "ZZ Ar Ramesh", "value": 1000})):
        run(db[coll].insert_one({**doc, "tenant_id": T, "division": "Furniture", "customer_id": cust["id"],
                                 "created_at": "2026-12-01"}))
    return cust


def test_a_customer_becomes_an_architect_and_keeps_every_link(world):
    db, c = world
    cust = _customer_with_deals(db, c)
    r = c.post(f"/api/customers/{cust['public_id']}/change-to-architect", headers=hdr("s1", "zzsales", "user"),
               json={"type": "Designer", "note": "Brings clients"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created"] and out["logged"] == {"leads": 1, "quotes": 1}
    arch = run(db.architects.find_one({"id": out["architect_id"]}, {"_id": 0}))
    assert arch["name"] == "ZZ Ar Ramesh" and arch["firm"] == "ZZ Ramesh Designs" and arch["type"] == "Designer"
    assert arch["tenant_id"] == T and arch["phone"].endswith("8519981203")
    # one person, one card with both roles; the architect takes the card's id
    card = run(db.contacts.find_one({"customer_id": cust["id"]}, {"_id": 0}))
    assert card["architect_id"] == arch["id"] == card["id"] and card["roles"] == ["customer", "architect"]
    assert run(db.contacts.count_documents({})) == 1
    stored = run(db.customers.find_one({"id": cust["id"]}, {"_id": 0}))
    assert stored["record_type"] == "architect" and stored["architect_id"] == arch["id"]
    # links untouched, change on the timelines and in the history
    for coll, rid in (("leads", "l1"), ("quotes", "q1"), ("sales", "s1")):
        assert run(db[coll].find_one({"id": rid}))["customer_id"] == cust["id"]
    tl = c.get("/api/activity/lead/l1", headers=hdr()).json()
    entries = tl.get("entries") or tl.get("items") or tl
    assert any("Record type changed" == e.get("title") and "Brings clients" in e.get("text", "") for e in entries)
    assert run(db.activities.count_documents({"entity": "customer", "entity_id": cust["id"],
                                                "action": "record_type_changed"})) == 1
    # twice is refused, not a second architect
    again = c.post(f"/api/customers/{cust['id']}/change-to-architect", headers=hdr(), json={})
    assert again.status_code == 409 and run(db.architects.count_documents({})) == 1


def test_an_architect_already_under_the_number_is_used_not_duplicated(world):
    db, c = world
    run(db.architects.insert_one({"id": "a-old", "tenant_id": T, "division": "", "name": "ZZ Ar Ramesh",
                                  "phone": "85199-81203", "firm": "", "created_at": "2026-01-01"}))
    cust = _customer_with_deals(db, c)
    out = c.post(f"/api/customers/{cust['id']}/change-to-architect", headers=hdr(), json={"firm": "ZZ R&D"}).json()
    assert out["architect_id"] == "a-old" and not out["created"]
    assert run(db.architects.count_documents({})) == 1
    assert run(db.architects.find_one({"id": "a-old"}))["firm"] == "ZZ R&D"


def test_who_may_change_it(world):
    db, c = world
    cust = _customer_with_deals(db, c)
    r = c.post(f"/api/customers/{cust['id']}/change-to-architect", headers=hdr("v1", "zzview", "user"), json={})
    assert r.status_code == 403
    r = c.post(f"/api/customers/{cust['id']}/change-to-architect", headers=hdr("o1", "zzother"), json={})
    assert r.status_code == 404
    assert run(db.architects.count_documents({})) == 0


def test_contact_information_edits_reach_both_records_with_one_edit_grant(world):
    """The sales Role edits customers but not architects: the card's number still changes on both records."""
    db, c = world
    cust = _customer_with_deals(db, c)
    out = c.post(f"/api/customers/{cust['id']}/change-to-architect", headers=hdr(), json={}).json()
    r = c.put(f"/api/contacts/{out['contact_id']}", headers=hdr("s1", "zzsales", "user"),
              json={"name": "ZZ Ar Ramesh K", "email": "ramesh@example.com"})
    assert r.status_code == 200, r.text
    assert run(db.architects.find_one({"id": out["architect_id"]}))["name"] == "ZZ Ar Ramesh K"
    assert run(db.customers.find_one({"id": cust["id"]}))["email"] == "ramesh@example.com"
    assert c.put(f"/api/contacts/{out['contact_id']}", headers=hdr("v1", "zzview", "user"),
                 json={"name": "x"}).status_code == 403


ARCH_ONLY = {"id": "r-arch", "tenant_id": T, "name": "ZZ Arch desk", "permissions": [
    {"module": "architects", "view": True, "create": True, "edit": True, "delete": False, "approve": False,
     "export": False, "scope": "all"}]}


def test_a_customer_with_no_card_joins_the_architects_card(world):
    """Made before Contacts (no card): the customer and the new architect end on one card."""
    db, c = world
    run(db.customers.insert_one({"id": "c-old", "tenant_id": T, "division": "Furniture", "name": "ZZ Ar Old Cust",
                                 "phone": "+91 85199 81204", "code": "C-0009", "created_at": "2026-01-01"}))
    run(db.leads.insert_one({"id": "l-ph", "tenant_id": T, "division": "Furniture", "name": "ZZ Ar Old Cust",
                             "phone": "85199-81204", "customer_id": "", "created_at": "2026-02-01"}))
    out = c.post("/api/customers/c-old/change-to-architect", headers=hdr(), json={}).json()
    cards = run(db.contacts.find({}, {"_id": 0}).to_list(10))
    assert len(cards) == 1 and cards[0]["customer_id"] == "c-old" and cards[0]["architect_id"] == out["architect_id"]
    assert run(db.customers.find_one({"id": "c-old"}))["contact_id"] == cards[0]["id"]
    # a deal on their number with no customer link (the customer page lists it) gets the timeline note too
    assert out["logged"]["leads"] == 1
    assert run(db.leads.find_one({"id": "l-ph"}))["log"][-1]["kind"] == "record-type"


def test_an_architects_only_role_changes_it_from_the_contact_card(world):
    db, c = world
    run(db.roles.insert_one(dict(ARCH_ONLY)))
    run(db.users.insert_one({"id": "d1", "tenant_id": T, "username": "zzdesk", "name": "ZZ Desk", "role": "user",
                             "role_id": "r-arch"}))
    cust = _customer_with_deals(db, c)
    desk = hdr("d1", "zzdesk", "user")
    card = c.get(f"/api/contacts/{cust['id']}", headers=desk).json()
    assert card["can_change_to_architect"] is True and "customer" not in card["links"]
    r = c.post(f"/api/contacts/{cust['id']}/change-to-architect", headers=desk, json={"type": "Designer"})
    assert r.status_code == 200, r.text
    assert run(db.customers.find_one({"id": cust["id"]}))["record_type"] == "architect"
    assert c.get(f"/api/contacts/{cust['id']}", headers=desk).json()["can_change_to_architect"] is False
    viewer = c.get(f"/api/contacts/{cust['id']}", headers=hdr("v1", "zzview", "user")).json()
    assert viewer["can_change_to_architect"] is False


# ── bulk: many customers → architects from the list views ──────────────────
BULK = "/api/contacts-bulk/change-to-architect"


def _cust(c, name, phone, company=""):
    return c.post("/api/customers", headers=hdr(), json={"name": name, "phone": phone, "company": company}).json()


def test_bulk_changes_many_and_reports_each_row(world):
    db, c = world
    a = _cust(c, "ZZ Bulk A", "9000000011", "ZZ A Studio")
    b = _cust(c, "ZZ Bulk B", "9000000012")
    done = _cust(c, "ZZ Bulk Done", "9000000013")
    c.post(f"/api/customers/{done['id']}/change-to-architect", headers=hdr(), json={})
    r = c.post(BULK, headers=hdr("s1", "zzsales", "user"),
               json={"customer_ids": [a["public_id"], b["id"], done["id"], "nope"], "type": "Designer", "note": "Bulk tidy"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["changed"], out["skipped"], out["failed"]) == (2, 1, 1)
    by = {row["id"]: row for row in out["results"]}
    assert by[a["public_id"]]["status"] == "changed" and by[done["id"]]["status"] == "skipped"
    assert by["nope"]["status"] == "failed" and by["nope"]["message"]
    arch_a = run(db.architects.find_one({"id": by[a["public_id"]]["architect_id"]}, {"_id": 0}))
    assert arch_a["type"] == "Designer" and arch_a["firm"] == "ZZ A Studio"   # each keeps their own company
    for cust in (a, b):
        assert run(db.customers.find_one({"id": cust["id"]}))["record_type"] == "architect"
    assert run(db.architects.count_documents({})) == 3


def test_bulk_from_contact_cards_skips_non_customers_and_repeats(world):
    db, c = world
    a = _cust(c, "ZZ Card A", "9000000021")
    card = run(db.contacts.find_one({"customer_id": a["id"]}, {"_id": 0}))
    plain = c.post("/api/contacts", headers=hdr(), json={"name": "ZZ Just Person", "phone": "9000000022"}).json()
    out = c.post(BULK, headers=hdr(), json={"contact_ids": [card["id"], plain["id"]],
                                            "customer_ids": [a["id"]]}).json()
    statuses = sorted(r["status"] + ":" + r["message"] for r in out["results"])
    assert out["changed"] == 1 and out["skipped"] == 2 and out["failed"] == 0, statuses
    assert any("Not a customer" in s for s in statuses) and any("twice" in s for s in statuses)


def test_bulk_needs_edit_grant_stays_in_company_and_is_capped(world):
    db, c = world
    a = _cust(c, "ZZ Guard A", "9000000031")
    assert c.post(BULK, headers=hdr("v1", "zzview", "user"), json={"customer_ids": [a["id"]]}).status_code == 403
    other = c.post(BULK, headers=hdr("o1", "zzother"), json={"customer_ids": [a["id"]]}).json()
    assert other["failed"] == 1 and other["changed"] == 0
    assert run(db.customers.find_one({"id": a["id"]})).get("record_type") != "architect"
    assert c.post(BULK, headers=hdr(), json={"customer_ids": []}).status_code == 400
    many = [f"x{i}" for i in range(server.BULK_CHANGE_TO_ARCHITECT_MAX + 1)]
    assert c.post(BULK, headers=hdr(), json={"customer_ids": many}).status_code == 400
