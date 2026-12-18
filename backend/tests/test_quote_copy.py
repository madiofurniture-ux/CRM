"""Copy a quotation (POST /quotes/{id}/copy, docs/QUOTATIONS.md "Copying a quotation").

A copy is a new quotation that starts from an existing one: a new number, today's date and its own validity, the
current version's lines (pictures and specs too) and the pricing set-up, prepared by whoever copies it. It takes
nothing from the old deal's history (order, approval, follow-ups, cash split, team credit) and keeps a link back.
It can be for another customer. Stock limits apply as on any new quotation, and landing prices stay hidden from
Roles without that access. Synthetic data."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
TODAY = date.today().isoformat()
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")

ADMIN = {"id": "adm", "tenant_id": TENANT, "name": "Admin", "role": "admin", "username": "admin"}
OUTSIDER = {"id": "out", "tenant_id": "other-co", "name": "Outsider", "role": "admin", "username": "out"}
REP = {"id": "rep", "tenant_id": TENANT, "name": "Rep One", "role": "user", "username": "rep", "role_id": "r-rep"}
VIEWER = {"id": "vw", "tenant_id": TENANT, "name": "Viewer", "role": "user", "username": "vw", "role_id": "r-view"}


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    mock = AsyncMongoMockClient()["quote_copy_test"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


copy_quote = _route("/api/quotes/{quote_id}/copy", "POST")
quote_context = _route("/api/quotes/{quote_id}/context")


async def _seed(db, *, chairs_in_stock=10):
    await db.users.insert_many([{**u, "pin_hash": "x"} for u in (ADMIN, REP, VIEWER)])
    await db.roles.insert_many([
        {"id": "r-rep", "tenant_id": TENANT, "name": "Sales",
         "permissions": [grant("quotes", "view", "create", "edit", scope="own"), grant("customers", "view"),
                         grant("leads", "view")]},
        {"id": "r-view", "tenant_id": TENANT, "name": "Look only", "permissions": [grant("quotes", "view")]},
    ])
    await db.customers.insert_many([
        {"id": "C1", "tenant_id": TENANT, "name": "Ravi", "phone": "9876543210", "code": "C-1"},
        {"id": "C2", "tenant_id": TENANT, "name": "Meera", "phone": "9123456780", "code": "C-2"},
        {"id": "C9", "tenant_id": "other-co", "name": "Elsewhere", "phone": "9000000000"},
    ])
    await db.leads.insert_one({"id": "L1", "tenant_id": TENANT, "name": "Ravi", "phone": "9876543210",
                               "stage": "Quoted", "date": TODAY, "assigned_to": "Rep One", "division": "Furniture"})
    await db.inventory.insert_one({"id": "i-CH", "tenant_id": TENANT, "sku": "CH-1", "name": "Teak chair",
                                   "qty": chairs_in_stock, "mrp": 10000, "unit": "pcs", "status": "In Stock"})
    await db.quotes.insert_one({
        "id": "Q1", "tenant_id": TENANT, "quote_no": "AF-0001", "date": "2026-11-01", "valid_until": "2026-11-16",
        "division": "Furniture", "customer": "Ravi", "phone": "9876543210", "customer_id": "C1", "lead_id": "L1",
        "reference": "Studio Arc", "reference_type": "", "by_user": "Rep One", "stage": "Negotiation", "version": 2,
        "tax_pct": 18.0, "discount_pct": 10.0, "remarks": "Delivery in 3 weeks",
        "terms": ["Delivery in 3 weeks", "50% advance"], "mode": "Walk-in", "other": 5000, "bank": 20000,
        "approval": "approved", "approved_by": "Admin", "approved_at": "2026-11-02T10:00:00",
        "team_credit": [{"id": "rep", "name": "Rep One", "pct": 60}, {"id": "adm", "name": "Admin", "pct": 40}],
        "confidence_level": 80, "next_follow_up": "2026-11-10", "priced_by_lines": True,
        "log": [{"at": "2026-11-03T10:00:00", "by": "Rep One", "text": "Called, likes the chairs", "kind": "call"}],
    })
    line = {"tenant_id": TENANT, "quote_id": "Q1"}
    await db.quote_lines.insert_many([
        {**line, "id": "old", "version": 1, "description": "Old sofa", "qty": 1, "rate": 90000,
         "created_at": "2026-11-01T10:00:00"},
        {**line, "id": "c1", "version": 2, "origin_line_id": "old-c", "description": "Teak chair", "sku": "CH-1",
         "qty": 4, "rate": 10000, "cost_rate": 6000, "vendor_id": "V1", "image": "data:image/png;base64,AAAA",
         "size": "18 x 18 in", "opening_id": "OP-7", "created_at": "2026-11-05T10:00:00"},
        {**line, "id": "c2", "version": 2, "description": "Floor lamp", "qty": 2, "rate": 2000,
         "created_at": "2026-11-05T10:00:01"},
    ])
    await db.quote_costings.insert_one({"tenant_id": TENANT, "quote_id": "Q1", "markup": 25})


async def _copy(quote_id="Q1", user=ADMIN, **body):
    return await copy_quote(quote_id, body or None, user=user)


def test_copy_for_the_same_customer_is_a_new_quotation_with_the_lines_and_pricing():
    async def go():
        db = server.db
        await _seed(db)
        out = await _copy(user=REP)
        assert out["id"] != "Q1" and out["quote_no"] and out["quote_no"] != "AF-0001"
        assert out["date"] == lc.today_iso() and out["valid_until"] != "2026-11-16"
        assert out["version"] == 1 and out["stage"] != "Negotiation"
        assert out["by_user"] == "Rep One"                                   # prepared by whoever copied it
        assert (out["customer"], out["phone"], out["customer_id"]) == ("Ravi", "9876543210", "C1")
        assert out["lead_id"] == "L1"                                        # another option on the same open deal
        assert out["reference"] == "Studio Arc"
        assert out["terms"] == ["Delivery in 3 weeks", "50% advance"] and out["tax_pct"] == 18.0
        assert out["discount_pct"] == 10.0
        assert out["copied_from_id"] == "Q1" and out["copied_from_no"] == "AF-0001"
        assert out["copied_lines"] == 2
        # Nothing from the old deal's history.
        assert out["approved_by"] == "" and out["approval"] in ("", "pending")
        assert not out.get("other") and not out.get("bank") and not out.get("team_credit")
        assert out.get("confidence_level") is None and not out.get("next_follow_up")
        assert [e["kind"] for e in out["log"]] == ["copy"] and "AF-0001" in out["log"][0]["text"]

        lines = await db.quote_lines.find({"quote_id": out["id"]}, {"_id": 0}).sort("created_at", 1).to_list(10)
        assert [l["description"] for l in lines] == ["Teak chair", "Floor lamp"]   # the current version, in order
        assert all(l["version"] == 1 and l["id"] not in ("c1", "c2") and l["tenant_id"] == TENANT for l in lines)
        chair = lines[0]
        assert chair["image"].startswith("data:image") and chair["size"] == "18 x 18 in"
        assert chair["cost_rate"] == 6000 and chair["opening_id"] == "OP-7"   # kept server-side, same deal
        assert "origin_line_id" not in chair
        assert out["grand_total"] > 0 and out["priced_by_lines"] is True
        costing = await db.quote_costings.find_one({"quote_id": out["id"]}, {"_id": 0})
        assert costing and costing["markup"] == 25

        src = await db.quotes.find_one({"id": "Q1"}, {"_id": 0})
        assert src["quote_no"] == "AF-0001" and src["version"] == 2 and src["approval"] == "approved"
        assert src["log"][-1]["kind"] == "copy" and out["quote_no"] in src["log"][-1]["text"]
        assert await db.quote_lines.count_documents({"quote_id": "Q1"}) == 3  # the original's lines untouched
    asyncio.run(go())


def test_copy_of_a_quotation_that_became_an_order_starts_a_new_deal():
    async def go():
        db = server.db
        await _seed(db)
        await db.sales.insert_one({"id": "S1", "tenant_id": TENANT, "sale_no": "SO-1", "quote_id": "Q1",
                                   "value": 50000, "date": TODAY, "by_user": "Rep One", "division": "Furniture"})
        await db.leads.update_one({"id": "L1"}, {"$set": {"stage": "Won"}})
        out = await _copy()
        # Not tied to the won deal: like any new quotation it gets the customer's open lead, here a new one.
        assert out["customer_id"] == "C1" and out["lead_id"] and out["lead_id"] != "L1" and not out.get("project_id")
        lines = await db.quote_lines.find({"quote_id": out["id"]}, {"_id": 0}).to_list(10)
        assert all("opening_id" not in l for l in lines)                    # another order's openings aren't these
        assert await db.sales.count_documents({"quote_id": out["id"]}) == 0
    asyncio.run(go())


def test_copy_for_another_customer_takes_that_customers_card_and_drops_the_old_deal():
    async def go():
        db = server.db
        await _seed(db)
        out = await _copy(customer_id="C2")
        assert (out["customer"], out["phone"], out["customer_id"]) == ("Meera", "9123456780", "C2")
        assert out.get("lead_id") != "L1" and not out.get("reference")       # Meera's own lead, not Ravi's deal
        assert [e["text"] for e in out["log"] if e["kind"] == "copy"] == ["Copied from AF-0001 for Meera"]
        lines = await db.quote_lines.find({"quote_id": out["id"]}, {"_id": 0}).to_list(10)
        assert len(lines) == 2 and all("opening_id" not in l for l in lines)

        before = await db.quotes.count_documents({})
        for unknown in ("NOPE", "C9"):                                       # not a customer, another company's
            with pytest.raises(HTTPException) as e:
                await _copy(customer_id=unknown)
            assert e.value.status_code == 404
        assert await db.quotes.count_documents({}) == before
    asyncio.run(go())


def test_copy_respects_the_stock_limit_and_writes_nothing_when_refused():
    async def go():
        db = server.db
        await _seed(db, chairs_in_stock=3)                                   # the quote asks for 4 chairs
        with pytest.raises(HTTPException) as e:
            await _copy()
        assert e.value.status_code == 409 and "Not enough stock" in e.value.detail
        assert await db.quotes.count_documents({}) == 1
        assert await db.quote_lines.count_documents({}) == 3
    asyncio.run(go())


def test_copy_never_shows_a_landing_price_to_a_role_without_that_access():
    async def go():
        await _seed(server.db)
        out = await _copy(user=REP)
        assert "cost_rate" not in str(out) and "markup" not in out
        page = await quote_context(out["id"], user=REP)
        assert page["lines"] and all("cost_rate" not in l and "vendor_id" not in l for l in page["lines"])
        boss = await quote_context(out["id"], user=ADMIN)
        assert any(l.get("cost_rate") == 6000 for l in boss["lines"])
    asyncio.run(go())


def test_copy_needs_the_quote_in_reach_and_the_create_grant():
    async def go():
        db = server.db
        await _seed(db)
        with pytest.raises(HTTPException) as e:
            await _copy(user=OUTSIDER)                                       # another company's quotation
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            await _copy(user=VIEWER)                                         # may look, may not create
        assert e.value.status_code == 403
        await db.quotes.update_one({"id": "Q1"}, {"$set": {"by_user": "Someone Else"}})
        with pytest.raises(HTTPException) as e:
            await _copy(user=REP)                                            # outside an "own" Role's scope
        assert e.value.status_code == 404
        assert await db.quotes.count_documents({}) == 1
    asyncio.run(go())


def test_quote_page_shows_where_a_copy_came_from():
    async def go():
        db = server.db
        await _seed(db)
        out = await _copy(user=REP)
        page = await quote_context(out["id"], user=REP)
        assert page["copied_from"] == {"id": "Q1", "quote_no": "AF-0001", "customer": "Ravi"}
        await db.quotes.update_one({"id": "Q1"}, {"$set": {"by_user": "Someone Else"}})
        page = await quote_context(out["id"], user=REP)                      # the original is out of reach now
        assert page["copied_from"] == {"id": "", "quote_no": "AF-0001", "customer": ""}
        assert (await quote_context("Q1", user=ADMIN))["copied_from"] is None
    asyncio.run(go())
