"""Orders that Approve made by mistake (docs/LEAD_TO_CASH.md "Orders made by Approve"): before PR #133 approving a
discount also made an order. The admin list finds those (no Convert on record, an approval in the minutes around the
order) and reopens the ticked ones through Reopen quotation. Synthetic data only."""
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
STAFF = {"id": "u5", "tenant_id": "madio", "name": "ZZ Sales", "role": "sales", "username": "zzsales"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["mistaken_orders"])


def run(c):
    return asyncio.run(c)


async def _quote(qid, lead_id=None):
    lead_id = lead_id or f"L-{qid}"
    await server.db.leads.insert_one(tenancy.stamp(
        {"id": lead_id, "name": f"ZZ {qid}", "phone": "9876543210", "stage": "Negotiation"}, "leads", ADMIN))
    q = {"id": qid, "quote_no": f"ZZ-{qid}", "date": "2026-12-10", "customer": f"ZZ {qid}", "phone": "9876543210",
         "lead_id": lead_id, "tax_pct": 18, "version": 1, "stage": "Negotiation", "division": "Furniture"}
    await server.db.quotes.insert_one(tenancy.stamp(q, "quotes", ADMIN))
    await server.db.quote_lines.insert_one(tenancy.stamp(
        {"id": f"{qid}-L0", "quote_id": qid, "version": 1, "description": "ZZ Wardrobe", "qty": 1,
         "rate": 50000, "unit": "pcs", "created_at": "2026-12-10T00:00"}, "quote_lines", ADMIN))


async def _made_by_approve(qid):
    """What the old Approve did: the sign-off and its activity, then an order with no Convert activity."""
    await _quote(qid)
    await server.db.quotes.update_one({"id": qid}, {"$set": {"approval": "approved", "approved_by": "admin",
                                                              "approved_at": server.now_iso()}})
    await server.record_activity("quote", qid, "approve", ADMIN, before={"approval": "pending"},
                                 after={"approval": "approved"})
    quote = await server.db.quotes.find_one({"id": qid}, {"_id": 0})
    sale, _ = await server._generate_sales_order_and_project(quote, ADMIN)
    return sale


def test_an_order_made_by_approve_is_listed_and_a_converted_one_is_not():
    async def go():
        bug = await _made_by_approve("Q1")
        await _quote("Q2")
        await server.quote_to_sale("Q2", user=ADMIN)               # Convert to Sale: genuine
        out = await server.list_mistaken_orders(user=ADMIN)
        assert [r["sale_id"] for r in out["orders"]] == [bug["id"]]
        row = out["orders"][0]
        assert row["how"] == "approve" and row["sure"] == "high" and row["can_reopen"] and not row["money_received"]
        assert row["quote_no"] == "ZZ-Q1" and row["value"] > 0
    run(go())


def test_money_received_is_shown_and_keeps_the_order():
    async def go():
        bug = await _made_by_approve("Q1")
        await server.db.sales.update_one({"id": bug["id"]}, {"$set": {"paid": 1000}})
        row = (await server.list_mistaken_orders(user=ADMIN))["orders"][0]
        assert row["money_received"] and not row["can_reopen"] and "money received" in row["blockers"]
        res = await server.reopen_mistaken_orders({"quote_ids": ["Q1"]}, user=ADMIN)
        assert res["reopened"] == 0 and not res["results"][0]["ok"]
        assert await server.db.sales.count_documents({"id": bug["id"]}) == 1
    run(go())


def test_bulk_reopen_undoes_only_listed_orders():
    async def go():
        await _made_by_approve("Q1")
        await _made_by_approve("Q3")
        await _quote("Q2")
        await server.quote_to_sale("Q2", user=ADMIN)
        res = await server.reopen_mistaken_orders({"quote_ids": ["Q1", "Q2", "Q3"]}, user=ADMIN)
        assert res["reopened"] == 2
        assert [r["ok"] for r in res["results"]] == [True, False, True]
        assert await server.db.sales.count_documents({}) == 1        # Q2's genuine order stands
        q = await server.db.quotes.find_one({"id": "Q1"}, {"_id": 0})
        assert q["status"] == "Negotiation"
        assert (await server.list_mistaken_orders(user=ADMIN))["count"] == 0
    run(go())


def test_staff_without_convert_access_cant_see_or_reopen():
    async def go():
        await _made_by_approve("Q1")
        with pytest.raises(HTTPException) as e:
            await server.list_mistaken_orders(user=STAFF)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException):
            await server.reopen_mistaken_orders({"quote_ids": ["Q1"]}, user=STAFF)
    run(go())


def test_reopen_takes_the_orders_referral_payout_and_keeps_the_share_on_the_quotation():
    async def go():
        bug = await _made_by_approve("Q1")
        await server.db.commission_payouts.insert_one(tenancy.stamp(
            {"id": "C1", "sale_id": bug["id"], "project_id": "", "payee_type": "architect", "status": "Earned",
             "commission_amount": 4000, "referral": True}, "commission_payouts", ADMIN))
        await server.db.referral_shares.insert_one(tenancy.stamp(
            {"id": "R1", "quote_id": "Q1", "sale_id": bug["id"], "pct": 10}, "referral_shares", ADMIN))
        await server.quote_reopen("Q1", user=ADMIN)
        assert await server.db.commission_payouts.count_documents({"id": "C1"}) == 0
        share = await server.db.referral_shares.find_one({"id": "R1"}, {"_id": 0})
        assert share["quote_id"] == "Q1" and share["sale_id"] == ""
    run(go())


def test_a_paid_referral_payout_on_the_order_keeps_it():
    async def go():
        bug = await _made_by_approve("Q1")
        await server.db.commission_payouts.insert_one(tenancy.stamp(
            {"id": "C1", "sale_id": bug["id"], "payee_type": "architect", "status": "Paid"}, "commission_payouts", ADMIN))
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q1", user=ADMIN)
        assert "incentives" in e.value.detail
    run(go())
