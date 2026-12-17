"""A scanned price tag opens the stock item it names (docs/PRICE_TAGS.md "Where a scan opens")."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import tenancy  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["inv_scan"])


def run(c):
    return asyncio.run(c)


async def _item(sku, user=ADMIN, **kw):
    await server.db.inventory.insert_one(tenancy.stamp(
        {"id": f"i-{sku}", "sku": sku, "name": "Sofa 3-seater", "qty": 2, "status": "In Stock", **kw}, "inventory", user))


def test_by_code_finds_the_item_in_any_case_in_this_company_only():
    async def go():
        await _item("MF-0644")
        await _item("MF-0700", user=OTHER)
        hit = await server.inventory_by_code(code=" mf-0644 ", user=ADMIN)
        assert (hit["id"], hit["sku"], hit["name"]) == ("i-MF-0644", "MF-0644", "Sofa 3-seater")
        for code, user in (("MF-0700", ADMIN), ("MF-06", ADMIN), ("MF-0644", OTHER), (".*", ADMIN)):
            with pytest.raises(HTTPException) as e:
                await server.inventory_by_code(code=code, user=user)
            assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            await server.inventory_by_code(code="  ", user=ADMIN)
        assert e.value.status_code == 400
    run(go())


def test_by_code_needs_the_stock_grant(monkeypatch):
    async def refuse(module, action, user):
        raise HTTPException(status_code=403, detail="Not permitted")
    monkeypatch.setattr(server, "_require_permission", refuse)

    async def go():
        await _item("MF-0644")
        with pytest.raises(HTTPException) as e:
            await server.inventory_by_code(code="MF-0644", user={**ADMIN, "role": "user"})
        assert e.value.status_code == 403
    run(go())
