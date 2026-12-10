"""One primary quotation per lead (docs/LEAD_TO_CASH.md "One primary quotation per lead"): options on the same lead never
add up in the pipeline, Make primary moves the count, and a won lead leaves the pipeline. Synthetic data."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import sales_dashboard  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["primary_quote"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    asyncio.run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _lead(c):
    r = c.post("/api/leads", headers=ADMIN, json={"date": "2026-12-07", "name": "ZZ Deal", "phone": "9000000031",
                                                  "division": "Furniture", "stage": "New",
                                                  "source": "Walk-in", "reference": "Walk-in"})
    assert r.status_code == 200, r.text
    return r.json()


def _quote(c, lead, date_="2026-12-07"):
    r = c.post("/api/quotes", headers=ADMIN, json={"date": date_, "customer": "ZZ Deal", "phone": "9000000031",
                                                   "division": "Furniture", "stage": "Quoted", "lead_id": lead["id"]})
    assert r.status_code == 200, r.text
    return r.json()


def _primary(db, lead_id):
    return [q["id"] for q in asyncio.run(db.quotes.find({"lead_id": lead_id, "is_primary": True}, {"_id": 0}).to_list(10))]


def test_first_quotation_is_primary_and_options_are_not(ctx):
    c, db = ctx
    lead = _lead(c)
    a, b = _quote(c, lead), _quote(c, lead)
    assert _primary(db, lead["id"]) == [a["id"]]
    ctx_a = c.get(f"/api/quotes/{a['id']}/context", headers=ADMIN).json()["primary"]
    assert ctx_a == {"is_primary": True, "open_on_lead": 2, "open_in_division": 2, "division": "Furniture",
                     "primary_id": a["id"]}
    assert c.get(f"/api/quotes/{b['id']}/context", headers=ADMIN).json()["primary"]["is_primary"] is False


def test_make_primary_moves_it_and_is_logged(ctx):
    c, db = ctx
    lead = _lead(c)
    a, b = _quote(c, lead), _quote(c, lead)
    r = c.post(f"/api/quotes/{b['id']}/make-primary", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert _primary(db, lead["id"]) == [b["id"]]
    assert asyncio.run(db.activities.count_documents({"entity_id": b["id"], "action": "make_primary"})) == 1
    # A quotation with no lead has nothing to choose between.
    asyncio.run(db.quotes.update_one({"id": a["id"]}, {"$set": {"lead_id": ""}}))
    assert c.post(f"/api/quotes/{a['id']}/make-primary", headers=ADMIN).status_code == 400


def test_lead_to_quote_route_marks_primary(ctx):
    c, db = ctx
    lead = _lead(c)
    q = c.post(f"/api/convert/lead-to-quote/{lead['id']}", headers=ADMIN).json()
    assert _primary(db, lead["id"]) == [q["id"]]


def test_unique_index_refuses_two_primaries(ctx):
    c, db = ctx
    from pymongo.errors import DuplicateKeyError

    async def go():
        await db.quotes.insert_one({"id": "x1", "tenant_id": T, "lead_id": "L", "primary_lead_id": "L"})
        with pytest.raises(DuplicateKeyError):
            await db.quotes.insert_one({"id": "x2", "tenant_id": T, "lead_id": "L", "primary_lead_id": "L"})
    asyncio.run(go())


def test_pipeline_counts_each_deal_once():
    quotes = [
        {"id": "a", "lead_id": "L1", "date": "2026-12-01", "stage": "Quoted", "value": 100000},
        {"id": "b", "lead_id": "L1", "date": "2026-12-02", "stage": "Quoted", "value": 120000},     # newest option
        {"id": "c", "lead_id": "L2", "date": "2026-12-02", "stage": "Quoted", "value": 50000, "is_primary": True},
        {"id": "d", "lead_id": "L2", "date": "2026-12-03", "stage": "Quoted", "value": 70000},
        {"id": "e", "lead_id": "", "date": "2026-12-03", "stage": "Quoted", "value": 10000},
        {"id": "f", "lead_id": "L3", "date": "2026-12-03", "stage": "Quoted", "value": 99999},     # lead already won
        {"id": "g", "lead_id": "L4", "date": "2026-12-03", "stage": "Lost", "value": 5},
    ]
    assert [q["id"] for q in lc.pipeline_quotes(quotes, closed_leads=["L3"])] == ["b", "c", "e"]
    out = sales_dashboard.build(visitors=[], leads=[{"id": "L3", "stage": "Won", "date": "2026-12-01"}], quotes=quotes,
                                sales=[], period="month", today=date(2026, 12, 7))
    assert out["quotes"]["open_value"] == 180000.0
    assert out["quotes"]["open"] == 3 and out["quotes"]["open_alternatives"] == 3


def test_tracker_picks_the_primary_before_the_period_filter():
    import analytics
    from datetime import date
    quotes = [
        {"id": "P", "lead_id": "L1", "date": "2026-10-20", "is_primary": True, "grand_total": 100000, "stage": "Quoted"},
        {"id": "A", "lead_id": "L1", "date": "2026-11-05", "grand_total": 40000, "stage": "Quoted"},
        {"id": "B", "lead_id": "L2", "date": "2026-11-06", "grand_total": 30000, "stage": "Quoted"},
    ]
    out = analytics.division_tracker(quotes, [], [], [], {}, date(2026, 11, 1), date(2026, 11, 30),
                                     today=date(2026, 11, 10))
    rows = {r["id"]: r for r in out["tables"]["pipeline"]}
    assert rows["A"]["alternate"] is True and rows["B"]["alternate"] is False
    total = next(k for k in out["kpis"] if k["key"] == "pipeline")
    assert total["value"] == 30000                     # L1's primary is dated before November: nothing of L1 counted
