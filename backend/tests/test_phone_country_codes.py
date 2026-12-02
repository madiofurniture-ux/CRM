"""A phone number's country code on walk-ins, customers, architects and contacts (leads already had it): +91 numbers
must be Indian mobiles, other codes take 6-14 digits, the code is stored beside the number. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
H = {"Authorization": "Bearer " + auth.create_token("a1", "zzboss", "admin")}


@pytest.fixture
def c(monkeypatch):
    db = AsyncMongoMockClient()["phones"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"}))
    with TestClient(server.app) as client:
        yield client, db


def test_each_record_takes_a_foreign_number_with_its_code(c):
    client, db = c
    v = client.post("/api/visitors", headers=H, json={"date": "2026-11-19", "name": "ZZ Gulf Visitor", "first_name": "ZZ",
                                                     "phone": "50 123 4567", "phone_country_code": "+971"})
    assert v.status_code == 200, v.text
    assert (v.json()["phone"], v.json()["phone_country_code"]) == ("501234567", "+971")
    cu = client.post("/api/customers", headers=H, json={"name": "ZZ Doha", "phone": "33123456", "phone_country_code": "+974"})
    assert cu.status_code == 200, cu.text
    assert cu.json()["phone_country_code"] == "+974"
    ar = client.post("/api/architects", headers=H, json={"name": "ZZ London Arch", "phone": "7911123456", "phone_country_code": "+44"})
    assert ar.status_code == 200, ar.text
    assert ar.json()["phone_country_code"] == "+44"
    ct = client.post("/api/contacts", headers=H, json={"name": "ZZ Sydney", "phone": "412345678", "phone_country_code": "+61"})
    assert ct.status_code == 200, ct.text
    assert asyncio.run(db.contacts.find_one({"name": "ZZ Sydney"}))["phone_country_code"] == "+61"


def test_india_stays_strict_and_a_bad_code_is_refused(c):
    client, _ = c
    bad = client.post("/api/customers", headers=H, json={"name": "ZZ Short", "phone": "501234567"})          # +91 by default
    assert bad.status_code == 400 and "Indian mobile" in bad.text
    odd = client.post("/api/customers", headers=H, json={"name": "ZZ Odd", "phone": "501234567", "phone_country_code": "UAE"})
    assert odd.status_code == 400 and "+91" in odd.text
    bare = client.post("/api/customers", headers=H, json={"name": "ZZ Bare", "phone": "501234567", "phone_country_code": "971"})
    assert bare.status_code == 200 and bare.json()["phone_country_code"] == "+971"        # "971" read as +971
    ok = client.post("/api/customers", headers=H, json={"name": "ZZ Hyd", "phone": "+91 98765 43210"})
    assert ok.status_code == 200 and ok.json()["phone"] == "9876543210" and ok.json()["phone_country_code"] == "+91"
