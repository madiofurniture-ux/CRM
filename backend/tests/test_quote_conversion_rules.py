"""Converting a quotation to an order: a Lost or unpriced quotation can't be converted, and the order belongs to
whoever owned the quotation (Salesforce keeps the opportunity owner on the order), with the converter recorded.
Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import tenancy  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "ZZ Admin", "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["quote_conversion_rules"])


def run(c):
    return asyncio.run(c)


async def _quote(qid="Q1", lines=1, **kw):
    q = {"id": qid, "quote_no": f"ZZ-{qid}", "date": "2026-11-01", "customer": "ZZ Anita", "phone": "9876543210",
         "tax_pct": 18, "version": 1, "stage": "Quoted", **kw}
    await server.db.quotes.insert_one(tenancy.stamp(q, "quotes", ADMIN))
    for n in range(lines):
        await server.db.quote_lines.insert_one(tenancy.stamp(
            {"id": f"{qid}-L{n}", "quote_id": qid, "version": 1, "description": "ZZ Wardrobe", "qty": 1,
             "rate": 50000, "unit": "pcs", "created_at": f"2026-11-01T00:0{n}"}, "quote_lines", ADMIN))


def test_a_lost_quotation_cant_become_an_order():
    async def go():
        await _quote(stage="Lost")
        with pytest.raises(HTTPException) as e:
            await server.quote_to_sale("Q1", user=ADMIN)
        assert e.value.status_code == 409
        assert await server.db.sales.count_documents({}) == 0
    run(go())


def test_a_quotation_with_nothing_priced_cant_become_an_order():
    async def go():
        await _quote(lines=0)
        with pytest.raises(HTTPException) as e:
            await server.quote_to_sale("Q1", user=ADMIN)
        assert e.value.status_code == 409
        assert await server.db.sales.count_documents({}) == 0
    run(go())


def test_a_custom_lost_stage_counts_as_lost():
    async def go():
        # The company calls its lost stage "Dropped by client"; the screen hides Convert, so the API must refuse too.
        await server.db.workflows.insert_one(tenancy.stamp({"entity": "quote", "enforced": False, "stages": [
            {"key": "quoted", "label": "Quoted"},
            {"key": "dropped_by_client", "label": "Dropped by client", "terminal": True, "won": False},
        ]}, "workflows", ADMIN))
        await _quote(stage="Dropped by client")
        with pytest.raises(HTTPException) as e:
            await server.quote_to_sale("Q1", user=ADMIN)
        assert e.value.status_code == 409
        assert await server.db.sales.count_documents({}) == 0
    run(go())


def test_approving_a_discount_never_makes_an_order():
    """Approval signs off the discount only (docs/LEAD_TO_CASH.md "Approving is not winning"): a Lost, an unpriced and
    a priced quotation all stay without an order until someone presses Convert to Sale."""
    async def go():
        await _quote("Q1", stage="Lost", approval="pending")
        await _quote("Q2", lines=0, approval="pending")
        await _quote("Q3", approval="pending")
        for qid in ("Q1", "Q2", "Q3"):
            out = await server.quote_approve(qid, {"approved": True}, user=ADMIN)
            assert "sales_order" not in out and "project" not in out
            assert out["quote"]["approval"] == "approved"
        assert await server.db.sales.count_documents({}) == 0
        assert await server.db.projects.count_documents({}) == 0
        assert (await server.db.quotes.find_one({"id": "Q1"}))["stage"] == "Lost"     # a closed quotation stays closed
    run(go())


def test_an_approved_quotation_goes_to_negotiation_not_won():
    async def go():
        await _quote(approval="pending")
        out = await server.quote_approve("Q1", {"approved": True}, user=ADMIN)
        assert out["quote"]["stage"] == "Negotiation"
        assert out["quote"]["derived_status"] == "Negotiation"
    run(go())


def test_an_approval_review_stage_goes_back_to_negotiation_once_signed_off():
    async def go():
        await server.db.workflows.insert_one(tenancy.stamp({"entity": "quote", "enforced": False, "stages": [
            {"key": "quoted", "label": "Quoted"}, {"key": "negotiation", "label": "Negotiation"},
            {"key": "review_and_admin_approval", "label": "Review and Admin approval"},
            {"key": "won", "label": "Won", "terminal": True, "won": True},
            {"key": "lost", "label": "Lost", "terminal": True, "won": False},
        ]}, "workflows", ADMIN))
        await _quote(stage="Review and Admin approval", approval="pending")
        out = await server.quote_approve("Q1", {"approved": True}, user=ADMIN)
        assert out["quote"]["stage"] == "Negotiation"
        assert await server.db.sales.count_documents({}) == 0
    run(go())


def test_after_approval_convert_makes_the_order_for_the_quotation_owner():
    async def go():
        await _quote(approval="pending", by_user="ZZ Ravi", by_user_id="u7")
        await server.quote_approve("Q1", {"approved": True}, user=ADMIN)
        sale = await server.quote_to_sale("Q1", user=ADMIN)
        assert sale["value"] > 0 and sale["by_user_id"] == "u7"
    run(go())


def test_the_order_belongs_to_the_quotation_owner_and_records_who_converted():
    async def go():
        await _quote(by_user="ZZ Ravi", by_user_id="u7")
        sale = await server.quote_to_sale("Q1", user=ADMIN)
        assert sale["by_user"] == "ZZ Ravi" and sale["by_user_id"] == "u7"
        assert sale["converted_by"] == "ZZ Admin" and sale["converted_by_id"] == "u1"
        assert sale["value"] > 0
        # Pressing Convert again returns the same order, even though the quotation now reads won.
        again = await server.quote_to_sale("Q1", user=ADMIN)
        assert again["id"] == sale["id"]
    run(go())


def test_an_unowned_quotation_goes_to_the_converter():
    async def go():
        await _quote()
        sale = await server.quote_to_sale("Q1", user=ADMIN)
        assert sale["by_user"] == "ZZ Admin" and sale["by_user_id"] == "u1"
    run(go())


def test_order_owner_rules():
    me = {"id": "u1", "name": "ZZ Admin"}
    assert server._order_owner({"by_user": "ZZ Ravi", "by_user_id": "u7"}, me) == {"by_user": "ZZ Ravi", "by_user_id": "u7"}
    assert server._order_owner({"by_user": "ZZ Ravi"}, me) == {"by_user": "ZZ Ravi", "by_user_id": ""}
    assert server._order_owner({"by_user": "ZZ Admin"}, me) == {"by_user": "ZZ Admin", "by_user_id": "u1"}
    assert server._order_owner({}, me) == {"by_user": "ZZ Admin", "by_user_id": "u1"}


def test_saving_totals_moves_the_quotation_to_negotiation_and_makes_no_order():
    async def go():
        await _quote()                                              # Quoted, no discount
        out = await server.quote_save_total("Q1", {"discount": 0, "transport": 0, "tax_pct": 18}, user=ADMIN)
        assert out["stage"] == "Negotiation" and out["derived_status"] == "Negotiation"
        assert await server.db.sales.count_documents({}) == 0
        assert await server.db.projects.count_documents({}) == 0
    run(go())


def test_saving_a_discount_that_needs_sign_off_leaves_the_stage_and_makes_no_order():
    async def go():
        await _quote()
        out = await server.quote_save_total("Q1", {"discount_pct": 50, "transport": 0, "tax_pct": 18}, user=ADMIN)
        assert out["approval"] == "pending" and out["stage"] == "Quoted"
        assert await server.db.sales.count_documents({}) == 0
    run(go())


def test_a_won_or_lost_quotation_is_not_moved_by_a_save():
    async def go():
        await _quote(stage="Lost")
        out = await server.quote_save_total("Q1", {"discount": 0, "transport": 0, "tax_pct": 18}, user=ADMIN)
        assert out["stage"] == "Lost"
    run(go())


def test_an_expired_quotation_is_not_moved_to_negotiation():
    async def go():
        await _quote(status="Expired")
        await server.quote_save_total("Q1", {"discount": 0, "transport": 0, "tax_pct": 18}, user=ADMIN)
        q = await server.db.quotes.find_one({"id": "Q1"}, {"_id": 0})
        assert q["stage"] == "Quoted" and q["status"] == "Expired"
    run(go())
