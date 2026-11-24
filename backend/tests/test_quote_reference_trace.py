"""Architect / referral on a quotation and the quotation page's trace back (docs/QUOTATIONS.md).

A quotation keeps who referred it (an architect, a partner, ...) whatever its customer is, a name-only customer
included: picked on the form, or taken from its lead / project when it is made. The quotation page lists the
visits, other quotations, orders and meetings of the same person or deal, each only with that module's grant."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
TODAY = date.today().isoformat()
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
ADMIN = {"id": "adm", "tenant_id": TENANT, "name": "Admin", "role": "admin", "username": "admin"}
QUOTES_ONLY = {"id": "qo", "tenant_id": TENANT, "name": "Quotes Only", "role": "user", "username": "qo", "role_id": "r-q"}


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["quote_ref_test"]
    monkeypatch.setattr(server, "db", mock)
    asyncio.run(_seed(mock))
    return mock


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


quote_context = _route("/api/quotes/{quote_id}/context")


async def _seed(db):
    await db.users.insert_many([{**u, "pin_hash": "x"} for u in (ADMIN, QUOTES_ONLY)])
    await db.roles.insert_one({"id": "r-q", "tenant_id": TENANT, "name": "Quotes", "permissions": [grant("quotes", "view")]})
    await db.architects.insert_one({"id": "A1", "tenant_id": TENANT, "name": "Ar. Meera", "phone": "9000000001",
                                    "contact_id": "K1"})
    await db.leads.insert_one({"id": "L1", "tenant_id": TENANT, "name": "Mrs Rao", "phone": "", "stage": "New",
                               "date": TODAY, "division": "Furniture", "source": "Architect", "reference": "Ar. Meera",
                               "reference_type": "architect", "reference_id": "A1", "architect_id": "A1",
                               "visitor_id": "V1"})
    await db.visitors.insert_one({"id": "V1", "tenant_id": TENANT, "name": "Mrs Rao", "date": TODAY, "stage": "Qualified",
                                  "converted_lead_id": "L1"})
    await db.meets.insert_one({"id": "M1", "tenant_id": TENANT, "title": "Site walk with Meera", "date": TODAY,
                               "architect_id": "A1", "status": "Scheduled", "created_by": "Admin", "created_by_id": "adm"})


def _shape(doc, existing=None, user=ADMIN):
    asyncio.run(server._shape_quote_reference(doc, existing, user))
    return doc


def test_an_architect_picked_on_the_quotation_is_kept_with_a_name_only_customer():
    doc = _shape({"customer": "Mr Reddy", "reference": "Ar. Meera", "reference_type": "architect", "reference_id": "A1"})
    assert doc["architect_id"] == "A1" and doc["architect_name"] == "Ar. Meera" and doc["reference_type"] == "architect"


def test_a_link_to_a_record_that_is_not_there_is_dropped_and_the_text_kept():
    doc = _shape({"customer": "Mr Reddy", "reference": "Someone", "reference_type": "architect", "reference_id": "nope"})
    assert doc["reference"] == "Someone" and doc["reference_type"] == "" and doc["architect_id"] == ""


def test_a_new_quotation_takes_the_architect_from_its_lead():
    doc = _shape({"customer": "Mrs Rao", "lead_id": "L1", "reference": "Architect"})
    assert doc["reference_type"] == "architect" and doc["reference_id"] == "A1" and doc["architect_id"] == "A1"
    assert doc["reference"] == "Ar. Meera"           # the lead's source word is replaced by who referred them


def test_typing_new_reference_text_drops_the_old_link():
    existing = {"reference": "Ar. Meera", "reference_type": "architect", "reference_id": "A1", "architect_id": "A1"}
    doc = _shape({"reference": "Instagram"}, existing)
    assert doc["reference_type"] == "" and doc["reference_id"] == "" and doc["architect_id"] == ""


def test_the_page_shows_the_architect_and_traces_visits_quotations_orders_and_meetings(db):
    base = {"tenant_id": TENANT, "date": TODAY, "division": "Furniture", "customer": "Mrs Rao", "phone": "",
            "tax_pct": 18.0, "by_user": "Admin", "lead_id": "L1"}
    asyncio.run(db.quotes.insert_many([
        {**base, "id": "Q1", "quote_no": "Q-1", "reference": "Ar. Meera", "reference_type": "architect",
         "reference_id": "A1", "architect_id": "A1"},
        {**base, "id": "Q2", "quote_no": "Q-2"},
    ]))
    asyncio.run(db.sales.insert_one({"id": "S1", "tenant_id": TENANT, "sale_no": "SO-1", "quote_id": "Q2", "date": TODAY,
                                     "value": 1000, "by_user": "Admin"}))
    out = asyncio.run(quote_context("Q1", ADMIN))
    ref = out["reference_link"]
    assert ref["type"] == "architect" and ref["name"] == "Ar. Meera" and ref["contact_id"] == "K1" and ref["openable"]
    t = out["trace"]
    assert [r["id"] for r in t["visitors"]] == ["V1"]
    assert [r["id"] for r in t["quotes"]] == ["Q2"]                  # the other quotation, not this one
    assert [r["id"] for r in t["sales"]] == ["S1"]
    assert [r["id"] for r in t["meets"]] == ["M1"] and t["meets"][0]["with_architect"] is True


def test_a_name_only_quotation_finds_others_under_the_same_name(db):
    base = {"tenant_id": TENANT, "date": TODAY, "division": "Furniture", "phone": "", "tax_pct": 18.0, "by_user": "Admin"}
    asyncio.run(db.quotes.insert_many([
        {**base, "id": "N1", "quote_no": "Q-11", "customer": "Mr Reddy"},
        {**base, "id": "N2", "quote_no": "Q-12", "customer": "mr reddy"},
        {**base, "id": "N3", "quote_no": "Q-13", "customer": "Mr Reddy Jr"},
        {**base, "id": "N4", "quote_no": "Q-14", "customer": "Mr Reddy", "phone": "9876500000"},
    ]))
    t = asyncio.run(quote_context("N1", ADMIN))["trace"]
    assert [r["id"] for r in t["quotes"]] == ["N2"]


def test_trace_lists_only_what_the_role_opens(db):
    asyncio.run(db.quotes.insert_one({"tenant_id": TENANT, "id": "Q9", "quote_no": "Q-9", "date": TODAY, "division": "Furniture",
                                      "customer": "Mrs Rao", "phone": "", "tax_pct": 18.0, "by_user": "Quotes Only",
                                      "lead_id": "L1", "reference_type": "architect", "reference_id": "A1",
                                      "reference": "Ar. Meera", "architect_id": "A1"}))
    out = asyncio.run(quote_context("Q9", QUOTES_ONLY))
    assert set(out["trace"]) == {"quotes"}                            # no visits, orders or meetings grant
    assert out["reference_link"]["name"] == "Ar. Meera" and not out["reference_link"].get("openable")


def test_an_architect_id_sent_by_a_client_is_ignored():
    doc = _shape({"customer": "Mr Reddy", "architect_id": "A1", "architect_name": "Ar. Meera"})
    assert "architect_id" not in doc or doc["architect_id"] == ""
    existing = {"reference": "Instagram"}
    doc = _shape({"architect_id": "A1"}, existing)
    assert "architect_id" not in doc


def test_name_only_trace_finds_walk_ins_by_name_and_orders_by_project_or_phone(db):
    base = {"tenant_id": TENANT, "date": TODAY, "division": "Furniture", "tax_pct": 18.0, "by_user": "Admin"}
    asyncio.run(db.quotes.insert_many([
        {**base, "id": "N1", "quote_no": "Q-11", "customer": "Mr Reddy", "phone": ""},
        {**base, "id": "P1", "quote_no": "Q-21", "customer": "Mr Shah", "phone": "9876511111", "project_id": "PR1"},
    ]))
    asyncio.run(db.visitors.insert_many([
        {"id": "V7", "tenant_id": TENANT, "name": "mr reddy", "date": TODAY, "phone": ""},
        {"id": "V8", "tenant_id": TENANT, "name": "Mr Reddy", "date": TODAY, "phone": "9000000099"},
    ]))
    asyncio.run(db.sales.insert_many([
        {"id": "S7", "tenant_id": TENANT, "sale_no": "SO-7", "project_id": "PR1", "date": TODAY, "by_user": "Admin"},
        {"id": "S8", "tenant_id": TENANT, "sale_no": "SO-8", "phone": "9876511111", "date": TODAY, "by_user": "Admin"},
    ]))
    assert [r["id"] for r in asyncio.run(quote_context("N1", ADMIN))["trace"]["visitors"]] == ["V7"]
    assert sorted(r["id"] for r in asyncio.run(quote_context("P1", ADMIN))["trace"]["sales"]) == ["S7", "S8"]
