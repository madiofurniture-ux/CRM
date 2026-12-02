"""Phone numbers in standard form (docs/PHONE_NUMBERS.md): a number typed with its own +code takes that code, every
saved number carries its country code, and the admin clean-up puts older numbers right (preview, apply, undo), never
touching numbers it can't read. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import phone_cleanup  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
H = {"Authorization": "Bearer " + auth.create_token("a1", "zzboss", "admin")}


@pytest.fixture
def c(monkeypatch):
    db = AsyncMongoMockClient()["phones_std"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"}))
    with TestClient(server.app) as client:
        yield client, db


@pytest.mark.parametrize("raw,code,want", [
    ("98765 43210", "+91", ("+91", "9876543210")),
    ("+91 98765-43210", "+91", ("+91", "9876543210")),
    ("09876543210", "+91", ("+91", "9876543210")),
    ("919876543210", None, ("+91", "9876543210")),
    ("0091 98765 43210", "+91", ("+91", "9876543210")),
    ("+971 50 123 4567", "+91", ("+971", "501234567")),           # pasted with its own code
    ("971501234567", "+971", ("+971", "501234567")),              # code typed twice
    ("050 123 4567", "+971", ("+971", "501234567")),              # trunk 0
    ("+1 (415) 555-1234", "+91", ("+1", "4155551234")),
    ("", "+44", ("+44", "")),
])
def test_split_phone(raw, code, want):
    assert lc.split_phone(raw, code) == want


@pytest.mark.parametrize("raw", ["98765 / 97654 32109", "12345", "abc", "4023456789"])
def test_split_phone_refuses(raw):
    with pytest.raises(ValueError):
        lc.split_phone(raw, "+91")


def test_e164():
    assert lc.phone_e164("98765 43210") == "+919876543210"
    assert lc.phone_e164("501234567", "+971") == "+971501234567"
    assert lc.phone_e164("12") == ""


def test_pasted_international_number_takes_its_code(c):
    client, _ = c
    r = client.post("/api/customers", headers=H, json={"name": "ZZ Dubai", "phone": "+971 50 123 4567"})
    assert r.status_code == 200, r.text
    assert (r.json()["phone"], r.json()["phone_country_code"]) == ("501234567", "+971")


def test_changing_only_the_code_is_checked(c):
    client, _ = c
    a = client.post("/api/architects", headers=H, json={"name": "ZZ Arch", "phone": "9876543210"}).json()
    bad = client.put(f"/api/architects/{a['id']}", headers=H, json={**a, "phone_country_code": "+44"})
    assert bad.status_code == 200 and bad.json()["phone_country_code"] == "+44"          # 10 digits fit +44 too
    v = client.post("/api/visitors", headers=H, json={"date": "2026-12-01", "name": "ZZ V", "first_name": "ZZ",
                                                     "phone": "501234567", "phone_country_code": "+971"}).json()
    back = client.put(f"/api/visitors/{v['id']}", headers=H, json={**v, "phone_country_code": "+91"})
    assert back.status_code == 400 and "Indian mobile" in back.text


def _seed(db):
    async def go():
        await db.customers.insert_many([
            {"id": "c1", "tenant_id": T, "name": "ZZ Spaced", "phone": "+91 98765 43210"},
            {"id": "c2", "tenant_id": T, "name": "ZZ Fine", "phone": "9876500001", "phone_country_code": "+91"},
            {"id": "c3", "tenant_id": T, "name": "ZZ Two", "phone": "98765 00002 / 98765 00003"},
            {"id": "c4", "tenant_id": T, "name": "ZZ Gulf", "phone": "971501234567"},
            {"id": "cx", "tenant_id": "other", "name": "ZZ Other co", "phone": "+91 98765 43211"},
        ])
        await db.contacts.insert_one({"id": "k1", "tenant_id": T, "name": "ZZ Card", "phone": "09876500009",
                                      "phone_key": "9876500009"})
        await db.leads.insert_one({"id": "l1", "tenant_id": T, "name": "ZZ Lead", "phone": "9876500010"})
        await db.visitors.insert_one({"id": "v1", "tenant_id": T, "name": "ZZ Walk", "phone": ""})
    asyncio.run(go())


def test_clean_up_preview_apply_undo(c):
    client, db = c
    _seed(db)
    pv = client.get("/api/admin/phone-numbers", headers=H).json()
    assert pv["fix"] == 3 and pv["review"] == 2 and pv["ok"] == 1
    cust = pv["collections"]["customers"]
    assert [f["id"] for f in cust["fix"]] == ["c1"]
    whys = {r["id"]: r["why"] for r in cust["review"]}
    assert "more than one" in whys["c3"] and "+971" in whys["c4"]

    done = client.post("/api/admin/phone-numbers", headers=H).json()
    assert done["fixed"] == 3 and done["fix"] == 0 and done["review"] == 2
    c1 = asyncio.run(db.customers.find_one({"id": "c1"}))
    assert (c1["phone"], c1["phone_country_code"]) == ("9876543210", "+91")
    assert asyncio.run(db.leads.find_one({"id": "l1"}))["phone_country_code"] == "+91"
    k1 = asyncio.run(db.contacts.find_one({"id": "k1"}))
    assert (k1["phone"], k1["phone_key"]) == ("9876500009", "9876500009")
    assert asyncio.run(db.customers.find_one({"id": "c3"}))["phone"] == "98765 00002 / 98765 00003"   # untouched
    assert asyncio.run(db.customers.find_one({"id": "cx"}))["phone"] == "+91 98765 43211"             # other company

    # A number edited after the run is left alone by undo.
    asyncio.run(db.leads.update_one({"id": "l1"}, {"$set": {"phone": "9876500099"}}))
    assert client.post("/api/admin/phone-numbers/undo", headers=H).json()["restored"] == 2
    c1 = asyncio.run(db.customers.find_one({"id": "c1"}))
    assert c1["phone"] == "+91 98765 43210" and "phone_country_code" not in c1
    assert asyncio.run(db.leads.find_one({"id": "l1"}))["phone"] == "9876500099"
    assert client.post("/api/admin/phone-numbers/undo", headers=H).status_code == 400


def test_clean_up_is_admin_only(c):
    client, db = c
    asyncio.run(db.users.insert_one({"id": "u1", "tenant_id": T, "username": "zzsales", "name": "ZZ Sales",
                                     "role": "user"}))
    h = {"Authorization": "Bearer " + auth.create_token("u1", "zzsales", "user")}
    assert client.get("/api/admin/phone-numbers", headers=h).status_code == 403
    assert client.post("/api/admin/phone-numbers", headers=h).status_code == 403


def test_plan_one_leaves_standard_numbers():
    assert phone_cleanup.plan_one({"phone": "9876543210", "phone_country_code": "+91"}) is None
    assert phone_cleanup.plan_one({"phone": ""}) is None
    assert phone_cleanup.plan_one({"phone": "9876543210"}) == {"status": "fix", "phone": "9876543210",
                                                               "phone_country_code": "+91"}
