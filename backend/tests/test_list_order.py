"""Lists come in the record's own date (newest first), then its document number, never in whatever order the records
were written (lifecycle.LIST_ORDER). A go-live import stamps a whole day of records alike, so created_at alone can't order
them. Synthetic data, in-memory database."""
import asyncio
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
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
SAME = "2026-11-02T10:00:00+05:30"          # what the go-live import stamps on every record of one day


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["list_order"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    return TestClient(server.app), db


def put(db, coll, rows):
    asyncio.run(db[coll].insert_many([{"tenant_id": T, "created_at": SAME, **r} for r in rows]))


def ids(client, path):
    r = client.get(path, headers=ADMIN)
    assert r.status_code == 200, r.text
    return [x["id"] for x in r.json()]


def test_the_order_is_date_then_number_then_made_then_id():
    assert lc.list_order("quotes") == [("date", -1), ("quote_no", -1), ("created_at", -1), ("id", -1)]
    assert lc.list_order("vendors") == [("code", 1), ("created_at", -1), ("id", -1)]
    assert lc.list_order("something_new") == [("created_at", -1), ("id", -1)]
    for name, spec in lc.LIST_ORDER.items():
        assert len({f for f, _ in lc.list_order(name)}) == len(lc.list_order(name)), name      # no field twice


def test_quotations_come_newest_date_first_then_highest_number(api):
    client, db = api
    put(db, "quotes", [   # written in no particular order, all stamped alike
        {"id": "old", "quote_no": "AF-2610-181", "date": "2026-10-20"},
        {"id": "b", "quote_no": "AF-2611-011", "date": "2026-11-05"},
        {"id": "a", "quote_no": "AF-2611-012", "date": "2026-11-05"},
        {"id": "new", "quote_no": "AF-2611-013", "date": "2026-11-09"},
        {"id": "undated", "quote_no": "AF-2611-014"}])
    assert ids(client, "/api/quotes") == ["new", "a", "b", "old", "undated"]


def test_a_record_dated_in_the_past_is_not_pushed_to_the_top_by_when_it_was_typed(api):
    client, db = api
    put(db, "visitors", [{"id": "typed-today", "date": "2026-09-01", "created_at": "2026-11-10T09:00:00+00:00"},
                         {"id": "typed-earlier", "date": "2026-11-08", "created_at": "2026-11-08T09:00:00+00:00"}])
    assert ids(client, "/api/visitors") == ["typed-earlier", "typed-today"]


def test_orders_invoices_purchase_orders_and_challans_follow_their_numbers(api):
    client, db = api
    put(db, "sales", [{"id": "s1", "sale_no": "SO-2611-001", "date": "2026-11-03"}, {"id": "s2", "sale_no": "SO-2611-002", "date": "2026-11-03"}])
    put(db, "purchase_orders", [{"id": "p1", "po_no": "PO-2611-001", "date": "2026-11-01"}, {"id": "p2", "po_no": "PO-2611-009", "date": "2026-11-01"},
                                {"id": "p3", "po_no": "PO-2610-120", "date": "2026-10-30"}])
    put(db, "invoices", [{"id": "i1", "invoice_no": "INV/26-27/0009", "date": "2026-11-04"}, {"id": "i2", "invoice_no": "INV/26-27/0010", "date": "2026-11-04"}])
    assert ids(client, "/api/sales") == ["s2", "s1"]
    assert ids(client, "/api/purchase-orders") == ["p2", "p1", "p3"]
    assert ids(client, "/api/invoices") == ["i2", "i1"]


def test_records_with_no_date_to_go_by_are_in_code_order(api):
    client, db = api
    put(db, "customers", [{"id": "c1", "code": "C-0001"}, {"id": "c10", "code": "C-0010"}, {"id": "c2", "code": "C-0002"}])
    put(db, "vendors", [{"id": "v2", "code": "V-02"}, {"id": "v1", "code": "V-01"}, {"id": "v10", "code": "V-10"}])
    put(db, "inventory", [{"id": "k2", "sku": "MF-0002"}, {"id": "k1", "sku": "MF-0001"}])
    assert ids(client, "/api/customers") == ["c10", "c2", "c1"]          # newest customer first
    assert ids(client, "/api/vendors") == ["v1", "v2", "v10"]
    assert ids(client, "/api/inventory") == ["k1", "k2"]


def test_payments_movements_and_projects_have_a_steady_order_too(api):
    client, db = api
    put(db, "payments", [{"id": "y1", "payment_id": "PY-2611-001", "date": "2026-11-02"}, {"id": "y2", "payment_id": "PY-2611-002", "date": "2026-11-02"},
                         {"id": "y0", "payment_id": "PY-2610-050", "date": "2026-10-15"}])
    put(db, "stock_movements", [{"id": "m1", "movement_no": "SM-001", "date": "2026-11-02"}, {"id": "m2", "movement_no": "SM-002", "date": "2026-11-02"}])
    put(db, "projects", [{"id": "j1", "project_no": "PRJ-2610-004"}, {"id": "j2", "project_no": "PRJ-2611-001"}])
    assert ids(client, "/api/payments") == ["y2", "y1", "y0"]
    assert ids(client, "/api/stock-movements") == ["m2", "m1"]
    assert ids(client, "/api/projects") == ["j2", "j1"]
