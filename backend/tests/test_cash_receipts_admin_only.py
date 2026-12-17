"""Cash ("Other") customer receipts are the admin's and promoters' alone (owner, Dec 17 2026): without "view_cash"
the receipts list leaves them out, a cash receipt can't be recorded (plain or as the Other part of a split
payment), and a cash receipt can't be opened, re-split or deleted by id."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import tenancy  # noqa: E402
from models import OtherComponent, PaymentCreate, SplitPaymentCreate  # noqa: E402

ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
CLERK = {"id": "u2", "tenant_id": "madio", "name": "Clerk", "role": "user", "role_id": "role-accounts", "username": "clerk"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["cashreceipts"])


def run(c):
    return asyncio.run(c)


async def _seed():
    await server.db.roles.insert_one({"id": "role-accounts", "tenant_id": "madio", "name": "accounts", "permissions": [
        grant("sales", "view", "create", "delete"), grant("invoice-gen", "view", "create", "delete"),
        grant("cashbook", "view", "create", "delete")]})
    for p in ({"id": "P1", "date": "2026-12-10", "amount": 5000, "mode": "Bank", "customer_name": "Asha"},
              {"id": "P2", "date": "2026-12-11", "amount": 9000, "mode": "Other", "customer_name": "Asha"}):
        await server.db.payments.insert_one(tenancy.stamp(dict(p), "payments", ADMIN))


def test_list_leaves_cash_receipts_out_for_the_accounts_team():
    async def go():
        await _seed()
        assert {p["id"] for p in await server.list_payments(user=ADMIN)} == {"P1", "P2"}
        assert [p["id"] for p in await server.list_payments(user=CLERK)] == ["P1"]
    run(go())


def test_no_cash_receipt_without_view_cash():
    async def go():
        await _seed()
        with pytest.raises(HTTPException) as e:
            await server.create_payment(PaymentCreate(date="2026-12-12", amount=1000, mode="Other"), user=CLERK)
        assert e.value.status_code == 403 and e.value.detail == server.CASH_RECEIPT_ONLY
        with pytest.raises(HTTPException) as e:
            await server.create_payment(PaymentCreate(date="2026-12-12", amount=1000, mode="Cash"), user=CLERK)
        assert e.value.status_code == 403
        assert server.cash_receipt_hidden({"mode": "Bank"}, CLERK) is False
        assert server.cash_receipt_hidden({"mode": "Other"}, ADMIN) is False
    run(go())


def test_cash_receipt_cannot_be_opened_or_deleted_by_id():
    async def go():
        await _seed()
        for call in (server.get_payment_allocations(payment_id="P2", user=CLERK),
                     server.put_payment_allocations(payment_id="P2", body={"allocations": []}, user=CLERK),
                     server.delete_payment(item_id="P2", user=CLERK)):
            with pytest.raises(HTTPException) as e:
                await call
            assert e.value.status_code == 404
        assert await server.db.payments.find_one({"id": "P2"})
    run(go())


def test_no_other_part_on_a_split_payment_without_view_cash():
    async def go():
        await _seed()
        payload = SplitPaymentCreate(project_id="p1", payment_mode="OTHER", receipt_date="2026-12-12",
                                     other_component=OtherComponent(other_amount=2000))
        with pytest.raises(HTTPException) as e:
            await server.create_split_payment(payload, user=CLERK)
        assert e.value.status_code == 403 and e.value.detail == server.CASH_RECEIPT_ONLY
    run(go())
