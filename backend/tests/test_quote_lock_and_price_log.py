"""A quotation that became an order is locked, older versions are history, and line price changes are logged on the
quotation (docs/LEAD_TO_CASH.md "Locked once it is an order", "Price changes are logged"). Synthetic data."""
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
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["quote_lock"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    return TestClient(server.app), db


def _quote(c):
    q = c.post("/api/quotes", headers=ADMIN, json={
        "date": "2026-12-07", "customer": "ZZ Buyer", "phone": "9000000021", "division": "Furniture",
        "stage": "Quoted"}).json()
    line = c.post("/api/quote-lines", headers=ADMIN, json={
        "quote_id": q["id"], "version": 1, "description": "ZZ Sofa", "qty": 1, "rate": 50000}).json()
    return q, line


def test_price_change_is_logged_on_the_quotation(ctx):
    c, db = ctx
    q, line = _quote(c)
    r = c.put(f"/api/quote-lines/{line['id']}", headers=ADMIN, json={**line, "rate": 45000})
    assert r.status_code == 200, r.text
    act = asyncio.run(db.activities.find_one({"entity": "quote", "entity_id": q["id"], "action": "line_update"}, {"_id": 0}))
    assert act["before"]["rate"] == 50000 and act["after"]["rate"] == 45000 and act["by_id"] == "a1"
    timeline = c.get(f"/api/activity/quote/{q['id']}", headers=ADMIN).json()
    item = next(i for i in timeline["items"] if i["title"] == "Price changed")
    assert "ZZ Sofa" in item["text"] and "50000" in item["text"] and "45000" in item["text"]
    # Re-saving the same values logs nothing new.
    c.put(f"/api/quote-lines/{line['id']}", headers=ADMIN, json={**line, "rate": 45000})
    assert asyncio.run(db.activities.count_documents({"entity_id": q["id"], "action": "line_update"})) == 1
    # Removing a line is logged too.
    assert c.delete(f"/api/quote-lines/{line['id']}", headers=ADMIN).status_code == 200
    assert asyncio.run(db.activities.count_documents({"entity_id": q["id"], "action": "line_delete"})) == 1


def test_converted_quotation_lines_and_money_are_locked(ctx):
    c, db = ctx
    q, line = _quote(c)
    sale = c.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ADMIN)
    assert sale.status_code == 200, sale.text
    before = asyncio.run(db.quotes.find_one({"id": q["id"]}, {"_id": 0}))
    r = c.put(f"/api/quote-lines/{line['id']}", headers=ADMIN, json={**line, "rate": 1})
    assert r.status_code == 409 and sale.json()["sale_no"] in r.json()["detail"]
    assert c.post("/api/quote-lines", headers=ADMIN, json={"quote_id": q["id"], "version": 1, "description": "X",
                                                           "qty": 1, "rate": 1}).status_code == 409
    assert c.delete(f"/api/quote-lines/{line['id']}", headers=ADMIN).status_code == 409
    r = c.put(f"/api/quotes/{q['id']}", headers=ADMIN, json={**before, "discount": 5000})
    assert r.status_code == 409
    # An edit that leaves the money as it was (notes, contacts) still goes through.
    r = c.put(f"/api/quotes/{q['id']}", headers=ADMIN, json={**before, "notes": "ZZ called back"})
    assert r.status_code == 200, r.text
    after = asyncio.run(db.quotes.find_one({"id": q["id"]}, {"_id": 0}))
    assert after["grand_total"] == before["grand_total"]


def test_earlier_version_lines_are_history(ctx):
    c, db = ctx
    q, line = _quote(c)
    assert c.post(f"/api/quotes/{q['id']}/revise", headers=ADMIN).status_code == 200
    r = c.put(f"/api/quote-lines/{line['id']}", headers=ADMIN, json={**line, "rate": 1})
    assert r.status_code == 409 and "version 1" in r.json()["detail"]
    assert c.delete(f"/api/quote-lines/{line['id']}", headers=ADMIN).status_code == 409
    v2 = asyncio.run(db.quote_lines.find_one({"quote_id": q["id"], "version": 2}, {"_id": 0}))
    r = c.put(f"/api/quote-lines/{v2['id']}", headers=ADMIN, json={**v2, "rate": 48000})
    assert r.status_code == 200, r.text


def test_another_company_cannot_reach_the_lines(ctx):
    c, db = ctx
    q, line = _quote(c)
    asyncio.run(db.users.insert_one({"id": "b1", "tenant_id": "lucente", "username": "lk", "name": "LK", "role": "admin"}))
    other = {"Authorization": "Bearer " + auth.create_token("b1", "lk", "admin")}
    assert c.put(f"/api/quote-lines/{line['id']}", headers=other, json={**line, "rate": 1}).status_code == 404
    assert asyncio.run(db.activities.count_documents({"action": "line_update"})) == 0


def test_direct_pricing_routes_are_locked_once_it_is_an_order(ctx):
    c, db = ctx
    q, line = _quote(c)
    assert c.post(f"/api/quotes/{q['id']}/save-total", headers=ADMIN, json={"discount": 1000}).status_code == 200
    assert c.post(f"/api/convert/quote-to-sale/{q['id']}", headers=ADMIN).status_code == 200
    before = asyncio.run(db.quotes.find_one({"id": q["id"]}, {"_id": 0}))
    r = c.post(f"/api/quotes/{q['id']}/save-total", headers=ADMIN, json={"discount": 9000})
    assert r.status_code == 409
    r = c.put(f"/api/quotes/{q['id']}/markup", headers=ADMIN, json={"markup": 1.5})
    assert r.status_code == 409
    for path, body in (("vendor-costs/from-rfq", {"rfq_id": "x"}), ("vendor-costs/from-price-list", {"price_list_id": "x"})):
        assert c.post(f"/api/quotes/{q['id']}/{path}", headers=ADMIN, json=body).status_code == 409
    after = asyncio.run(db.quotes.find_one({"id": q["id"]}, {"_id": 0}))
    assert after["grand_total"] == before["grand_total"] and after.get("discount") == before.get("discount")


def test_mfg_repricing_logs_each_line(ctx):
    c, db = ctx
    q, line = _quote(c)
    asyncio.run(db.quote_lines.update_one({"id": line["id"]}, {"$set": {"cost_rate": 1000, "rate_auto": True}}))
    asyncio.run(server._reprice_mfg_lines({**q, "version": 1}, {"markup": 2.0}, {"id": "a1", "tenant_id": T,
                                                                                 "name": "Boss", "role": "admin"},
                                          all_lines=True))
    act = asyncio.run(db.activities.find_one({"entity_id": q["id"], "action": "line_update"}, {"_id": 0}))
    assert act and act["before"]["rate"] == 50000 and "cost_rate" not in act["after"]
