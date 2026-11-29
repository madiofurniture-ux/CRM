"""Visitor type and the footfall report (docs/FOOTFALL.md): every walk-in carries one of six visitor types, the server
keeps the older fields in step with it, walk-ins saved before it read sensibly, and Analytics → Walk-ins counts
everyone who came by type. Synthetic data, real app, in-memory database."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analytics  # noqa: E402
import auth  # noqa: E402
import server  # noqa: E402
import visit_types as vt  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
BASE = {"date": "2026-11-20", "first_name": "ZZ", "surname": "Ravi", "name": "ZZ Ravi", "phone": "9000000041",
        "location": "Kondapur"}


def _client():
    db = AsyncMongoMockClient()["visit_types"]
    server.db = db
    server.app.state.db = db
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    asyncio.run(db.architects.insert_one({"id": "ar1", "tenant_id": T, "name": "Ar. Kiran", "phone": "9000000011"}))
    asyncio.run(db.customers.insert_one({"id": "c9", "tenant_id": T, "name": "Meena Rao", "phone": "9000000099"}))
    asyncio.run(db.customers.insert_one({"id": "cX", "tenant_id": "other", "name": "Elsewhere", "phone": "9000000098"}))
    return TestClient(server.app), db


def _post(c, **extra):
    return c.post("/api/visitors", headers=ADMIN, json={**BASE, **extra})


def test_each_type_sets_the_fields_the_rest_of_the_app_reads():
    c, _ = _client()
    v = _post(c, visit_type="regular").json()
    assert (v["visit_type"], v["reference_id"], v["referred_by"], v["architect_came"]) == ("regular", "", "", False)
    v = _post(c, visit_type="architect_referral", reference_id="ar1", reference="Ar. Kiran", architect_came=True).json()
    assert (v["visit_type"], v["reference_id"], v["architect_came"]) == ("architect_referral", "ar1", False)
    v = _post(c, visit_type="with_architect", reference_id="ar1", reference="Ar. Kiran").json()
    assert (v["visit_type"], v["architect_came"]) == ("with_architect", True)
    v = _post(c, visit_type="navaki").json()
    assert (v["visit_type"], v["referred_by"], v["reference"]) == ("navaki", "Navaki", "Navaki")
    v = _post(c, visit_type="customer_referral", referrer_customer_id="c9").json()
    assert (v["visit_type"], v["referrer_customer_id"], v["reference"]) == ("customer_referral", "c9", "Meena Rao")
    v = _post(c, visit_type="architect", reference_id="ar1").json()
    assert (v["visit_type"], v["visit_kind"], v["name"]) == ("architect", "architect", "Ar. Kiran")


@pytest.mark.parametrize("extra, msg", [
    ({"visit_type": "architect_referral"}, "who referred them"),
    ({"visit_type": "with_architect"}, "who came with them"),
    ({"visit_type": "customer_referral"}, "customer who referred"),
    ({"visit_type": "customer_referral", "referrer_customer_id": "cX"}, "customer who referred"),   # another company
    ({"visit_type": "friend"}, "visit_type must be"),
])
def test_a_type_needs_its_referrer(extra, msg):
    c, _ = _client()
    r = _post(c, **extra)
    assert r.status_code == 400 and msg in r.text


def test_changing_to_regular_drops_the_old_referral():
    c, _ = _client()
    v = _post(c, visit_type="with_architect", reference_id="ar1", reference="Ar. Kiran").json()
    r = c.put(f"/api/visitors/{v['id']}", headers=ADMIN, json={"visit_type": "regular"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert (v["visit_type"], v["reference_id"], v["reference"], v["architect_came"]) == ("regular", "", "", False)


def test_a_save_without_a_type_gets_one_from_its_fields():
    c, _ = _client()
    assert _post(c).json()["visit_type"] == "regular"
    assert _post(c, reference_id="ar1", architect_came=True).json()["visit_type"] == "with_architect"
    assert _post(c, referred_by="Navaki").json()["visit_type"] == "navaki"


def test_old_walk_ins_read_sensibly():
    assert vt.type_of({}) == "regular"
    assert vt.type_of({"reference": "Walk In"}) == "regular"
    assert vt.type_of({"reference": "Ar. Ramesh"}) == "architect_referral"
    assert vt.type_of({"reference_id": "ar1"}) == "architect_referral"
    assert vt.type_of({"reference_id": "ar1", "architect_came": True}) == "with_architect"
    assert vt.type_of({"visit_kind": "architect", "reference_id": "ar1"}) == "architect"
    assert vt.type_of({"phone": "9000000055"}, {"9000000055"}) == "navaki"
    # A picked type wins over the fields, except that a "regular" one on a Navaki referral's number is Navaki.
    assert vt.type_of({"visit_type": "with_architect", "phone": "9000000055"}, {"9000000055"}) == "with_architect"
    assert vt.type_of({"visit_type": "regular", "phone": "9000000055"}, {"9000000055"}) == "navaki"


def test_a_customer_referral_carries_to_the_lead():
    c, _ = _client()
    v = _post(c, visit_type="customer_referral", referrer_customer_id="c9").json()
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    assert (lead["reference"], lead["reference_type"], lead["reference_id"]) == ("Meena Rao", "customer", "c9")


def test_footfall_report_counts_everyone_by_type():
    rows = [
        {"date": "2026-11-02", "visit_type": "regular", "phone": "9000000001", "converted_lead_id": "L1"},
        {"date": "2026-11-03"},                                                         # old walk-in: regular
        {"date": "2026-11-04", "visit_type": "architect_referral", "reference_id": "ar1"},
        {"date": "2026-11-05", "visit_type": "customer_referral", "referrer_customer_id": "c9",
         "converted_lead_id": "L2"},
        {"date": "2026-11-06", "visit_type": "navaki", "referred_by": "Navaki"},
        {"date": "2026-11-07", "visit_type": "architect", "visit_kind": "architect", "reference_id": "ar1"},
        {"date": "2026-11-08", "visit_type": "with_architect", "reference_id": "ar1", "architect_came": True},
        {"date": "2026-10-20", "visit_type": "regular"},                               # the period before
    ]
    out = analytics.walkins_summary(rows, [], [], set(), date(2026, 11, 1), date(2026, 11, 30))
    k = {x["key"]: x for x in out["kpis"]}
    assert (k["footfall"]["value"], k["footfall"]["prev"]) == (7, 1)
    assert [k[key]["value"] for key in ("regular", "architect_referral", "customer_referral", "navaki",
                                        "architect_visits", "with_architect", "leads")] == [2, 1, 1, 1, 1, 1, 2]
    table = {r["key"]: r for r in out["tables"]["by_type"]}
    assert [r["key"] for r in out["tables"]["by_type"]] == list(vt.VISIT_TYPES)
    assert (table["regular"]["visits"], table["regular"]["leads"], table["regular"]["lead_rate"]) == (2, 1, 50.0)
    assert "leads" not in table["architect"]
    assert sum(r["footfall"] for r in out["series"]["trend"]) == 7
    assert sum(r["with_architect"] for r in out["series"]["trend"]) == 1
    assert [t["key"] for t in out["types"]] == list(vt.VISIT_TYPES)


def test_live_report_route():
    c, _ = _client()
    today = date.today().isoformat()
    _post(c, date=today, visit_type="navaki")
    _post(c, date=today, visit_type="architect", reference_id="ar1")
    r = c.get(f"/api/analytics/hub/walkins?start={today}&end={today}", headers=ADMIN)
    assert r.status_code == 200, r.text
    k = {x["key"]: x["value"] for x in r.json()["kpis"]}
    assert (k["footfall"], k["navaki"], k["architect_visits"]) == (2, 1, 1)
