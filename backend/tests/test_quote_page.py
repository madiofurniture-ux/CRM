"""The quotation record page (GET /quotes/{id}/context) and version compare (GET /quotes/{id}/versions/compare).

The page reads the quote as the workspace does: another company's quote, a quote outside an "own" Role's scope and
a quote outside a Role's divisions read as not found. It brings the lead it came from, the order made from it and
what followed the order, each only for people whose Role opens that module, and never a landing price."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import quote_versions  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
TODAY = date.today().isoformat()
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")

ADMIN = {"id": "adm", "tenant_id": TENANT, "name": "Admin", "role": "admin", "username": "admin"}
OUTSIDER = {"id": "out", "tenant_id": "other-co", "name": "Outsider", "role": "admin", "username": "out"}
REP = {"id": "rep", "tenant_id": TENANT, "name": "Rep One", "role": "user", "username": "rep", "role_id": "r-own"}
QUOTES_ONLY = {"id": "qo", "tenant_id": TENANT, "name": "Quotes Only", "role": "user", "username": "qo", "role_id": "r-q"}
MAP_ONLY = {"id": "mp", "tenant_id": TENANT, "name": "Map Rep", "role": "user", "username": "mp", "role_id": "r-map"}


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    mock = AsyncMongoMockClient()["quote_page_test"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


quote_context = _route("/api/quotes/{quote_id}/context")
compare = _route("/api/quotes/{quote_id}/versions/compare")
revise = _route("/api/quotes/{quote_id}/revise", "POST")


async def _seed(db):
    await db.users.insert_many([{**u, "pin_hash": "x"} for u in (ADMIN, REP, QUOTES_ONLY, MAP_ONLY)])
    await db.roles.insert_many([
        {"id": "r-own", "tenant_id": TENANT, "name": "Own sales",
         "permissions": [grant("quotes", "view", "edit", scope="own"), grant("leads", "view"),
                         grant("sales", "view"), grant("customers", "view")]},
        {"id": "r-q", "tenant_id": TENANT, "name": "Quotes", "permissions": [grant("quotes", "view")]},
        {"id": "r-map", "tenant_id": TENANT, "name": "MAP", "divisions": ["MAP"],
         "permissions": [grant("quotes", "view")]},
    ])
    await db.leads.insert_one({"id": "L1", "tenant_id": TENANT, "name": "Ravi", "phone": "9876543210",
                               "stage": "Quoted", "date": TODAY, "assigned_to": "Rep One", "division": "Furniture"})
    await db.customers.insert_one({"id": "C1", "tenant_id": TENANT, "name": "Ravi", "phone": "9876543210", "code": "C-1"})
    base = {"tenant_id": TENANT, "date": TODAY, "division": "Furniture", "customer": "Ravi", "phone": "9876543210",
            "tax_pct": 18.0}
    await db.quotes.insert_many([
        {**base, "id": "Q1", "quote_no": "Q-1", "version": 2, "by_user": "Rep One", "lead_id": "L1",
         "customer_id": "C1", "project_id": "P1", "stage": "Negotiation"},
        {**base, "id": "Q2", "quote_no": "Q-2", "by_user": "Someone Else"},
        {**base, "id": "Q3", "quote_no": "Q-3", "by_user": "Rep One", "tenant_id": "other-co"},
    ])
    line = {"tenant_id": TENANT, "quote_id": "Q1"}
    await db.quote_lines.insert_many([
        {**line, "id": "a1", "version": 1, "description": "Sofa", "sku": "SF-1", "qty": 1, "rate": 50000,
         "cost_rate": 30000, "created_at": "2026-11-01T10:00:00"},
        {**line, "id": "a2", "version": 1, "description": "Lamp", "qty": 2, "rate": 2000, "created_at": "2026-11-01T10:00:00"},
        # v2: the sofa copied forward at a new rate, the lamp dropped, a table added
        {**line, "id": "b1", "version": 2, "origin_line_id": "a1", "description": "Sofa", "sku": "SF-1", "qty": 1,
         "rate": 45000, "cost_rate": 30000, "created_at": "2026-11-05T10:00:00"},
        {**line, "id": "b3", "version": 2, "description": "Table", "qty": 1, "rate": 12000, "created_at": "2026-11-05T10:00:00"},
    ])
    await db.sales.insert_one({"id": "S1", "tenant_id": TENANT, "sale_no": "SO-1", "quote_id": "Q1", "value": 57000,
                               "paid": 20000, "date": TODAY, "by_user": "Rep One", "division": "Furniture",
                               "cost_total": 30000})
    await db.projects.insert_one({"id": "P1", "tenant_id": TENANT, "project_no": "PR-1", "project_name": "Ravi home",
                                  "sale_id": "S1", "created_at": TODAY, "cost": 30000})
    await db.purchase_orders.insert_one({"id": "PO1", "tenant_id": TENANT, "po_no": "PO-1", "sale_id": "S1",
                                         "date": TODAY, "status": "Issued", "landing_total": 31000, "grand_total": 30000})


def test_quote_page_brings_the_quote_its_lead_customer_order_and_what_followed():
    async def go():
        await _seed(server.db)
        out = await quote_context("Q1", user=ADMIN)
        assert out["quote"]["quote_no"] == "Q-1"
        assert [l["id"] for l in out["lines"]] == ["b1", "b3"]                 # the current version's lines
        assert [r["id"] for r in out["records"]["leads"]] == ["L1"]
        assert out["customer"]["code"] == "C-1"
        assert [r["id"] for r in out["records"]["sales"]] == ["S1"]
        assert [r["id"] for r in out["records"]["projects"]] == ["P1"]
        assert [r["id"] for r in out["records"]["purchase_orders"]] == ["PO1"]
        assert "landing_total" not in out["records"]["purchase_orders"][0]    # side lists carry no cost
        assert "cost_total" not in out["records"]["sales"][0]
        assert "cost" not in out["records"]["projects"][0]
        assert out["sale"]["sale_no"] == "SO-1"
        assert out["deal"] == {"quoted": out["totals"]["grand_total"], "ordered": 57000.0, "received": 20000.0,
                               "balance": 37000.0}
        assert [v["version"] for v in out["version_list"]] == [2, 1]
        assert out["version_list"][0]["current"] and out["version_list"][1]["lines_total"] == 54000.0
    asyncio.run(go())


def test_quote_page_follows_scope_divisions_grants_and_tenant():
    async def go():
        await _seed(server.db)
        mine = await quote_context("Q1", user=REP)
        assert mine["customer"]["id"] == "C1" and [r["id"] for r in mine["records"]["sales"]] == ["S1"]
        assert "purchase_orders" not in mine["records"] and "projects" not in mine["records"]   # no grants
        assert all("cost_rate" not in l for l in mine["lines"])                                # no landing price
        with pytest.raises(HTTPException) as e:
            await quote_context("Q2", user=REP)                                  # someone else's quote
        assert e.value.status_code == 404
        only = await quote_context("Q1", user=QUOTES_ONLY)
        assert only["customer"] is None and only["records"] == {}
        assert set(only["deal"]) == {"quoted"}                                    # no order money without sales
        assert only["sale"]["sale_no"] == "SO-1"                                  # still offers the order, not a second conversion
        with pytest.raises(HTTPException):
            await quote_context("Q1", user=MAP_ONLY)                              # Furniture quote, MAP-only Role
        with pytest.raises(HTTPException):
            await quote_context("Q1", user=OUTSIDER)                              # another company
        with pytest.raises(HTTPException):
            await quote_context("Q3", user=ADMIN)
    asyncio.run(go())


def test_compare_two_versions_shows_added_removed_changed_and_the_total():
    async def go():
        await _seed(server.db)
        out = await compare("Q1", user=ADMIN)                                    # default: previous vs current
        assert (out["older"], out["newer"]) == (1, 2)
        assert [r["description"] for r in out["added"]] == ["Table"]
        assert [r["description"] for r in out["removed"]] == ["Lamp"]
        assert len(out["changed"]) == 1
        fields = {c["field"]: (c["before"], c["after"]) for c in out["changed"][0]["changes"]}
        assert fields["rate"] == (50000.0, 45000.0) and fields["amount"] == (50000.0, 45000.0)
        assert out["totals"] == {"older": 54000.0, "newer": 57000.0, "difference": 3000.0,
                                 "older_lines": 2, "newer_lines": 2}
        assert "cost_rate" not in str(out)                                       # never a landing price
        assert (await compare("Q1", older=2, newer=1, user=ADMIN))["older"] == 1  # given either way round
        with pytest.raises(HTTPException) as e:
            await compare("Q1", older=1, newer=5, user=ADMIN)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            await compare("Q1", older=2, newer=2, user=ADMIN)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException):
            await compare("Q1", user=OUTSIDER)
        with pytest.raises(HTTPException):
            await compare("Q2", user=REP)
    asyncio.run(go())


def test_revise_follows_each_line_so_a_renamed_line_reads_as_changed():
    async def go():
        db = server.db
        await _seed(db)
        await db.sales.delete_many({"quote_id": "Q1"})                           # a quotation with an order can't be revised
        await revise("Q1", user=ADMIN)                                           # v2 -> v3
        v3 = await db.quote_lines.find({"quote_id": "Q1", "version": 3}, {"_id": 0}).to_list(10)
        assert {l["origin_line_id"] for l in v3} == {"a1", "b3"}                  # the sofa keeps its first id
        sofa = next(l for l in v3 if l["origin_line_id"] == "a1")
        await db.quote_lines.update_one({"id": sofa["id"]}, {"$set": {"description": "Sofa 3-seater", "qty": 2}})
        out = await compare("Q1", older=1, newer=3, user=ADMIN)
        assert out["added"] == [] or [r["description"] for r in out["added"]] == ["Table"]
        changed = out["changed"][0]
        assert changed["before"]["description"] == "Sofa" and changed["after"]["description"] == "Sofa 3-seater"
        assert {c["field"] for c in changed["changes"]} >= {"description", "qty", "rate", "amount"}
    asyncio.run(go())


def test_old_copies_without_an_origin_pair_by_product_code_or_description():
    lines = [
        {"id": "x1", "version": 1, "description": "Chair", "group": "Living", "qty": 4, "rate": 3000},
        {"id": "x2", "version": 1, "description": "Chair", "group": "Dining", "qty": 6, "rate": 2500},
        {"id": "y1", "version": 2, "description": "Chair ", "group": "Living", "qty": 4, "rate": 3000},
        {"id": "y2", "version": 2, "description": "Chair", "group": "Dining", "qty": 8, "rate": 2500},
    ]
    out = quote_versions.compare(lines, 1, 2)
    assert out["added"] == [] and out["removed"] == []
    assert len(out["unchanged"]) == 1 and len(out["changed"]) == 1
    assert {c["field"] for c in out["changed"][0]["changes"]} == {"qty", "amount"}


def test_a_product_swapped_on_a_followed_line_reads_as_changed():
    lines = [
        {"id": "p1", "version": 1, "description": "Chair", "sku": "CH-1", "qty": 1, "rate": 3000},
        {"id": "p2", "version": 2, "origin_line_id": "p1", "description": "Chair", "sku": "CH-2", "qty": 1, "rate": 3000},
    ]
    out = quote_versions.compare(lines, 1, 2)
    assert out["unchanged"] == []
    assert [c["field"] for c in out["changed"][0]["changes"]] == ["sku"]
