"""Why a lead or quotation was lost: moving one into a lost stage asks for a reason from the Master Data "Lost
reasons" list (plus an optional note), and Analytics → Leads and the Sales Tracker show what the reasons add up to.
Synthetic data."""
import asyncio
import sys
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analytics as an  # noqa: E402
import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER_ADMIN = {"Authorization": "Bearer " + auth.create_token("o1", "oboss", "admin")}


def _client(monkeypatch):
    db = AsyncMongoMockClient()["lost_reasons"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    today = lc.today_iso()

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oboss", "name": "Other Boss", "role": "admin"}])
        base = {"tenant_id": T, "phone": "9000000001", "source": "Walk-in", "reference": "ZZ", "division": "MAP",
                "assigned_to": "Boss", "date": today, "created_at": "2026-01-01T00:00:00+00:00", "value": 50000}
        await db.leads.insert_many([
            {**base, "id": "l1", "name": "ZZ Lead One", "stage": "Negotiation"},
            {**base, "id": "l2", "name": "ZZ Lead Two", "phone": "9000000002", "stage": "Lost",
             "lost_reason": "Budget changed", "value": 20000},
            {**base, "id": "l3", "name": "ZZ Lead Three", "phone": "9000000003", "stage": "Lost", "value": 10000},
            {**base, "id": "x1", "tenant_id": "othercorp", "name": "ZZ Other", "stage": "Negotiation"}])
        await db.quotes.insert_one({"id": "q1", "tenant_id": T, "quote_no": "QT-ZZ-1", "date": today,
                                    "customer": "ZZ Lead One", "division": "MAP", "by_user": "Boss",
                                    "stage": "Quoted", "value": 80000, "created_at": "2026-01-01T00:00:00+00:00"})
    asyncio.run(seed())
    return TestClient(server.app), db


def _doc(db, coll, rid):
    return asyncio.run(db[coll].find_one({"id": rid}, {"_id": 0}))


def test_moving_a_lead_to_lost_asks_why_and_stamps_who_and_when(monkeypatch):
    c, db = _client(monkeypatch)

    r = c.put("/api/leads/l1", json={"stage": "Lost"}, headers=ADMIN)
    assert r.status_code == 400, r.text
    assert r.json()["detail"]["code"] == "lost_reason_required"
    assert _doc(db, "leads", "l1")["stage"] == "Negotiation"           # nothing written

    r = c.put("/api/leads/l1", json={"stage": "Lost", "lost_reason": "Banana"}, headers=ADMIN)
    assert r.status_code == 400 and "lost reasons" in r.json()["detail"]   # only the Master Data list

    r = c.put("/api/leads/l1", json={"stage": "Lost", "lost_reason": "price too high",
                                     "lost_note": "  Went 15% cheaper elsewhere  "}, headers=ADMIN)
    assert r.status_code == 200, r.text
    saved = _doc(db, "leads", "l1")
    assert saved["stage"] == "Lost" and saved["lost_reason"] == "Price too high"    # list spelling kept
    assert saved["lost_note"] == "Went 15% cheaper elsewhere"
    assert saved["lost_by"] == "Boss" and saved["lost_at"]

    # An unrelated edit of a lost lead isn't asked again, and keeps the reason.
    r = c.put("/api/leads/l1", json={"requirement": "Wall texture"}, headers=ADMIN)
    assert r.status_code == 200 and _doc(db, "leads", "l1")["lost_reason"] == "Price too high"

    # Reopening clears it, so the next loss is asked afresh.
    r = c.put("/api/leads/l1", json={"stage": "Negotiation"}, headers=ADMIN)
    assert r.status_code == 200
    reopened = _doc(db, "leads", "l1")
    assert [reopened[k] for k in ("lost_reason", "lost_note", "lost_at", "lost_by")] == ["", "", "", ""]
    assert c.put("/api/leads/l1", json={"stage": "Lost"}, headers=ADMIN).status_code == 400


def test_old_lost_leads_and_imports_are_not_blocked(monkeypatch):
    c, db = _client(monkeypatch)
    # l3 was lost before reasons were asked: editing it still works without one.
    assert c.put("/api/leads/l3", json={"requirement": "Doors", "stage": "Lost"}, headers=ADMIN).status_code == 200
    # Creating a lead straight at Lost (CSV import, old history) isn't asked.
    r = c.post("/api/leads", json={"name": "ZZ Imported", "phone": "9000000009", "source": "Walk-in",
                                   "reference": "ZZ", "stage": "Lost", "date": lc.today_iso()}, headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["stage"] == "Lost" and r.json()["lost_at"]


def test_another_companys_lead_cannot_be_marked(monkeypatch):
    c, db = _client(monkeypatch)
    r = c.put("/api/leads/x1", json={"stage": "Lost", "lost_reason": "Price too high"}, headers=ADMIN)
    assert r.status_code == 404
    assert _doc(db, "leads", "x1")["stage"] == "Negotiation"
    r = c.put("/api/leads/l1", json={"stage": "Lost", "lost_reason": "Price too high"}, headers=OTHER_ADMIN)
    assert r.status_code == 404 and _doc(db, "leads", "l1")["stage"] == "Negotiation"


def test_a_quotation_marked_lost_asks_why_too(monkeypatch):
    c, db = _client(monkeypatch)
    quote = c.get("/api/quotes/q1", headers=ADMIN).json()
    # The Pipeline sends the whole record back with the new stage.
    r = c.put("/api/quotes/q1", json={**quote, "stage": "Lost"}, headers=ADMIN)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "lost_reason_required"
    r = c.put("/api/quotes/q1", json={**quote, "stage": "Lost", "lost_reason": "Bought from a competitor",
                                      "lost_note": "x" * 800}, headers=ADMIN)
    assert r.status_code == 200, r.text
    saved = _doc(db, "quotes", "q1")
    assert (saved["stage"], saved["lost_reason"], len(saved["lost_note"])) == ("Lost", "Bought from a competitor", 500)
    assert lc.quote_status(saved) == "Lost"
    # Won is not a loss: no reason asked, and the old one goes.
    r = c.put("/api/quotes/q1", json={"stage": "Won"}, headers=ADMIN)
    assert r.status_code == 200 and _doc(db, "quotes", "q1")["lost_reason"] == ""


def test_the_reasons_list_is_master_data(monkeypatch):
    c, db = _client(monkeypatch)
    lists = c.get("/api/picklists", headers=ADMIN).json()
    assert "Price too high" in lists["lost_reasons"]["values"] and "Other" in lists["lost_reasons"]["values"]
    assert c.put("/api/picklists/lost_reasons", json={"values": ["Too far", "Other"]},
                 headers=ADMIN).status_code == 200
    assert c.put("/api/leads/l1", json={"stage": "Lost", "lost_reason": "Price too high"},
                 headers=ADMIN).status_code == 400
    assert c.put("/api/leads/l1", json={"stage": "Lost", "lost_reason": "Too far"}, headers=ADMIN).status_code == 200


def test_analytics_leads_tab_shows_why_leads_were_lost(monkeypatch):
    c, db = _client(monkeypatch)
    c.put("/api/leads/l1", json={"stage": "Lost", "lost_reason": "Price too high"}, headers=ADMIN)
    r = c.get("/api/analytics/hub/leads", headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["tables"]["lost_reasons"] == [
        {"name": "Price too high", "count": 1, "value": 50000, "share": 33.3},
        {"name": "Budget changed", "count": 1, "value": 20000, "share": 33.3},
        {"name": "Not recorded", "count": 1, "value": 10000, "share": 33.3}]


def test_lost_reasons_summary_and_tracker():
    rows = an.lost_reasons([{"lost_reason": "Price too high", "v": 10}, {"lost_reason": "Price too high", "v": 5},
                            {"lost_reason": "", "v": 7}], lambda d: d["v"])
    assert rows == [{"name": "Price too high", "count": 2, "value": 15, "share": 66.7},
                    {"name": "Not recorded", "count": 1, "value": 7, "share": 33.3}]
    assert an.lost_reasons([], lambda d: 0) == []

    d = "2026-06-10"
    quotes = [{"id": "a", "date": d, "stage": "Lost", "lost_reason": "Delivery time too long", "value": 1000,
               "division": "D&W"},
              {"id": "b", "date": d, "status": "Expired", "stage": "Quoted", "value": 500, "division": "D&W"},
              {"id": "c", "date": d, "stage": "Lost", "lost_reason": "Price too high", "value": 900,
               "division": "MAP"},                                       # another division
              {"id": "e", "date": d, "stage": "Quoted", "value": 300, "division": "D&W"}]  # still open
    out = an.division_tracker(quotes, [], [], [], {}, date(2026, 4, 1), date(2026, 9, 30), division="D&W",
                              today=date(2026, 10, 1))
    assert out["tables"]["lost_reasons"] == [
        {"name": "Delivery time too long", "count": 1, "value": 1000, "share": 50.0},
        {"name": "Offer expired", "count": 1, "value": 500, "share": 50.0}]
