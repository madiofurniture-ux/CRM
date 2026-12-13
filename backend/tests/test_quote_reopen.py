"""Reopening a quotation that became an order by mistake (docs/LEAD_TO_CASH.md "Reopening a quotation"): the order
and what was made with it go to the recycle bin and the quotation goes back to Negotiation, but only while nothing real
hangs off the order. Synthetic data only."""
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
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["quote_reopen"])


def run(c):
    return asyncio.run(c)


async def _converted(qid="Q1"):
    await server.db.leads.insert_one(tenancy.stamp(
        {"id": "L1", "name": "ZZ Anita", "phone": "9876543210", "stage": "Negotiation"}, "leads", ADMIN))
    q = {"id": qid, "quote_no": f"ZZ-{qid}", "date": "2026-11-01", "customer": "ZZ Anita", "phone": "9876543210",
         "lead_id": "L1", "tax_pct": 18, "version": 1, "stage": "Negotiation"}
    await server.db.quotes.insert_one(tenancy.stamp(q, "quotes", ADMIN))
    await server.db.quote_lines.insert_one(tenancy.stamp(
        {"id": f"{qid}-L0", "quote_id": qid, "version": 1, "description": "ZZ Wardrobe", "qty": 1,
         "rate": 50000, "unit": "pcs", "created_at": "2026-11-01T00:00"}, "quote_lines", ADMIN))
    return await server.quote_to_sale(qid, user=ADMIN)


def test_reopen_undoes_the_order_and_puts_the_quotation_back_to_negotiation():
    async def go():
        sale = await _converted()
        project = await server.db.projects.find_one({"sale_id": sale["id"]})
        assert project
        out = await server.quote_reopen("Q1", user=ADMIN)
        assert out["removed"]["order"] == sale["sale_no"]
        assert await server.db.sales.count_documents({}) == 0
        assert await server.db.projects.count_documents({}) == 0
        assert await server.db.cashbooks.count_documents({"project_id": project["id"]}) == 0
        assert await server.db.tasks.count_documents({"ref": {"$in": [sale["id"], project["id"]]}}) == 0
        assert await server.db.sales_order_items.count_documents({"sale_id": sale["id"]}) == 0
        q = await server.db.quotes.find_one({"id": "Q1"}, {"_id": 0})
        assert q["stage"] == "Negotiation" and q["status"] == "Negotiation" and not q.get("project_id")
        assert out["quote"]["derived_status"] != "Won"
        lead = await server.db.leads.find_one({"id": "L1"}, {"_id": 0})
        assert lead["stage"] == "Negotiation"
        # Everything removed can be restored from the recycle bin.
        binned = {d["collection"] async for d in server.db.recycle_bin.find({}, {"_id": 0, "collection": 1})}
        assert {"sales", "projects"} <= binned
        # The quotation is editable again, and Convert to Sale makes a fresh order.
        again = await server.quote_to_sale("Q1", user=ADMIN)
        assert again["id"] != sale["id"]
    run(go())


def test_an_order_with_money_received_cant_be_reopened():
    async def go():
        sale = await _converted()
        await server.db.sales.update_one({"id": sale["id"]}, {"$set": {"paid": 1000}})
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q1", user=ADMIN)
        assert e.value.status_code == 409 and "money received" in e.value.detail
        assert await server.db.sales.count_documents({}) == 1
    run(go())


def test_an_order_with_an_invoice_or_po_cant_be_reopened():
    async def go():
        sale = await _converted()
        await server.db.invoices.insert_one(tenancy.stamp({"id": "I1", "sale_id": sale["id"]}, "invoices", ADMIN))
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q1", user=ADMIN)
        assert "invoices" in e.value.detail
        await server.db.invoices.delete_many({})
        await server.db.sales_order_items.update_many({"sale_id": sale["id"]}, {"$set": {"po_id": "PO1"}})
        if await server.db.sales_order_items.count_documents({"sale_id": sale["id"]}):
            with pytest.raises(HTTPException) as e:
                await server.quote_reopen("Q1", user=ADMIN)
            assert "purchase orders" in e.value.detail
    run(go())


def test_spends_on_the_project_or_a_paid_incentive_keep_the_order():
    async def go():
        sale = await _converted()
        project = await server.db.projects.find_one({"sale_id": sale["id"]})
        await server.db.petty_cash.insert_one(tenancy.stamp(
            {"id": "P1", "project_id": project["id"], "amount": 500}, "petty_cash", ADMIN))
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q1", user=ADMIN)
        assert "spends on the project" in e.value.detail
        await server.db.petty_cash.delete_many({})
        await server.db.commission_payouts.insert_one(tenancy.stamp(
            {"id": "C1", "project_id": project["id"], "status": "Paid"}, "commission_payouts", ADMIN))
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q1", user=ADMIN)
        assert "incentives" in e.value.detail
        assert await server.db.sales.count_documents({}) == 1
    run(go())


def test_a_project_that_was_there_before_the_order_is_kept():
    async def go():
        sale = await _converted()
        await server.db.projects.update_one({"sale_id": sale["id"]}, {"$set": {"quote_id": "OTHER"}})
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q1", user=ADMIN)
        assert "there before the order" in e.value.detail
    run(go())


def test_staff_without_convert_access_cant_reopen():
    async def go():
        await _converted()
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q1", user=STAFF)
        assert e.value.status_code == 403
    run(go())


def test_a_quotation_with_no_order_has_nothing_to_reopen():
    async def go():
        await server.db.quotes.insert_one(tenancy.stamp({"id": "Q9", "stage": "Quoted"}, "quotes", ADMIN))
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q9", user=ADMIN)
        assert e.value.status_code == 409
    run(go())


def test_a_spend_from_another_wallet_booked_to_the_project_keeps_the_order():
    async def go():
        sale = await _converted()
        project = await server.db.projects.find_one({"sale_id": sale["id"]})
        await server.db.cashbook_entries.insert_one(tenancy.stamp(
            {"id": "E1", "cashbook_id": "GENERAL", "project_id": project["id"], "amount": 800}, "cashbook_entries", ADMIN))
        with pytest.raises(HTTPException) as e:
            await server.quote_reopen("Q1", user=ADMIN)
        assert "wallet entries" in e.value.detail
        assert await server.db.sales.count_documents({}) == 1
    run(go())


def test_tasks_linked_by_project_go_to_the_recycle_bin_too():
    async def go():
        sale = await _converted()
        project = await server.db.projects.find_one({"sale_id": sale["id"]})
        await server.db.tasks.insert_one(tenancy.stamp(
            {"id": "T9", "title": "ZZ site visit", "project_id": project["id"], "ref": ""}, "tasks", ADMIN))
        await server.quote_reopen("Q1", user=ADMIN)
        assert await server.db.tasks.count_documents({"id": "T9"}) == 0
        assert await server.db.recycle_bin.count_documents({"collection": "tasks"}) >= 1
    run(go())
