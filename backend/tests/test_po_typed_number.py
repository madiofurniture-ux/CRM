"""An administrator can enter a purchase order raised outside the CRM under its own number; everyone else gets the next
number as before (docs/PO_IMPORT.md "Numbering from now on")."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from models import PurchaseOrderCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
STAFF = {"id": "u2", "tenant_id": "acme", "name": "Staff", "role": "user", "username": "staff"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["po_no_test"])


def run(c):
    return asyncio.run(c)


def _create():
    return next(r.endpoint for r in server.api.routes if getattr(r, "path", None) == "/api/purchase-orders" and "POST" in r.methods)


def _po(**kw):
    return PurchaseOrderCreate(vendor_name="ZZ Vendor", line_items=[{"description": "x", "qty": 1, "rate": 100}], **kw)


def test_an_administrator_can_keep_the_orders_own_number_and_numbering_carries_on_after_it():
    async def go():
        create = _create()
        a = await create(_po(po_no="AF / 26-27 / 213"), user=ADMIN)
        assert a["po_no"] == "AF/26-27/213"                               # spaces around the slashes are tidied
        b = await create(_po(po_no="AF/26-27/216"), user=ADMIN)
        assert b["po_no"] == "AF/26-27/216"
        c = await create(_po(), user=ADMIN)                               # blank: the next number after the highest
        assert c["po_no"].endswith("/217") and c["po_no"].startswith("AF/")
        nxt = next(r.endpoint for r in server.api.routes if getattr(r, "path", None) == "/api/purchase-orders/next-number")
        assert (await nxt(user=ADMIN))["next"].endswith("/218")
    run(go())


def test_a_number_that_exists_is_refused_even_typed_differently():
    async def go():
        create = _create()
        await create(_po(po_no="AF/26-27/213"), user=ADMIN)
        for again in ("AF/26-27/213", "af / 26-27 / 213"):
            with pytest.raises(HTTPException) as e:
                await create(_po(po_no=again), user=ADMIN)
            assert e.value.status_code == 409 and "already exists" in e.value.detail
        other = await create(_po(po_no="AF/26-27/213"), user=OTHER)        # another company's own series
        assert other["po_no"] == "AF/26-27/213"
    run(go())


def test_everyone_else_cannot_choose_a_number_and_odd_ones_are_refused():
    async def go():
        create = _create()
        mine = await create(_po(po_no="AF/26-27/999"), user=STAFF)
        assert mine["po_no"] != "AF/26-27/999" and mine["po_no"].startswith("PO-")
        for bad in ("<script>", "AF/26-27/213;drop", "x"):
            with pytest.raises(HTTPException) as e:
                await create(_po(po_no=bad), user=ADMIN)
            assert e.value.status_code == 400
    run(go())


def test_editing_never_changes_the_number():
    async def go():
        create = _create()
        update = next(r.endpoint for r in server.api.routes if getattr(r, "path", None) == "/api/purchase-orders/{item_id}" and "PUT" in r.methods)
        po = await create(_po(po_no="AF/26-27/213"), user=ADMIN)
        out = await update(po["id"], {"po_no": "AF/26-27/999", "remarks": "x"}, user=ADMIN)
        assert out["po_no"] == "AF/26-27/213"
    run(go())
