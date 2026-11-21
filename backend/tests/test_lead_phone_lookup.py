"""GET /leads/phone-lookup: the Leads form's live "this phone is already
saved under a different name" prompt — checked as the rep types, before
Save raises the open-lead alert (_alert_open_lead; one customer may have many leads).

It only ever reports a match; the frontend decides whether to apply it, and
nothing here writes anything.
"""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import CustomerCreate, LeadCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["lead_phone_lookup_test"])


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


create_lead = _route("/api/leads", "POST")
create_customer = _route("/api/customers", "POST")
phone_lookup = _route("/api/leads/phone-lookup")


def run(c):
    return asyncio.run(c)


def test_no_match_reports_not_found():
    out = run(phone_lookup(phone="9000000001", country_code="+91", exclude_id="", user=ADMIN))
    assert out == {"found": False}


def test_matches_an_existing_lead_by_normalized_phone():
    run(create_lead(LeadCreate(date="2026-01-01", name="Charith Reddy", phone="98765 43210",
                               source="Walk-in", reference="Showroom"), user=ADMIN))
    out = run(phone_lookup(phone="9876543210", country_code="+91", exclude_id="", user=ADMIN))
    assert out == {"found": True, "name": "Charith Reddy", "source": "lead", "id": out["id"]}


def test_matches_an_existing_customer_when_no_lead_has_it():
    run(create_customer(CustomerCreate(name="Asha Rao", phone="9000000002"), user=ADMIN))
    out = run(phone_lookup(phone="9000000002", country_code="+91", exclude_id="", user=ADMIN))
    assert out["found"] is True and out["name"] == "Asha Rao" and out["source"] == "customer"


def test_exclude_id_skips_the_lead_being_edited():
    lead = run(create_lead(LeadCreate(date="2026-01-01", name="Self Edit", phone="9876543210",
                                      source="Walk-in", reference="Showroom"), user=ADMIN))
    out = run(phone_lookup(phone="9876543210", country_code="+91", exclude_id=lead["id"], user=ADMIN))
    assert out == {"found": False}


def test_never_crosses_a_tenant_boundary():
    run(create_lead(LeadCreate(date="2026-01-01", name="Acme Person", phone="9876543210",
                               source="Walk-in", reference="Showroom"), user=ADMIN))
    out = run(phone_lookup(phone="9876543210", country_code="+91", exclude_id="", user=OTHER))
    assert out == {"found": False}


def test_non_indian_code_still_looks_up_the_loosely_normalized_number():
    run(create_lead(LeadCreate(date="2026-01-01", name="Foreign Caller", phone="4155552671",
                               phone_country_code="+1", source="Walk-in", reference="Showroom"), user=ADMIN))
    out = run(phone_lookup(phone="415-555-2671", country_code="+1", exclude_id="", user=ADMIN))
    assert out["found"] is True and out["name"] == "Foreign Caller"


def test_an_unparseable_phone_is_just_not_found_not_an_error():
    # +91 country code with a garbled number fails normalize_phone_for_country's
    # strict rule — the lookup swallows that as "no match", it never 400s
    # while someone is mid-keystroke.
    out = run(phone_lookup(phone="123", country_code="+91", exclude_id="", user=ADMIN))
    assert out == {"found": False}
