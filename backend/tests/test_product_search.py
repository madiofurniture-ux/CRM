"""Product picker search: words across name / category / colour / vendor code, filters by category, vendor code and
colour, and the filter choices (facets). Supplier names stay admin/accountant-only, in results and facets alike."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
FLOOR = {"id": "u2", "tenant_id": "acme", "name": "Floor", "role": "user", "username": "floor", "role_id": ""}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin", "username": "g"}


def _route(path):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and "GET" in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(path)


lookup = _route("/api/inventory/lookup")
facets = _route("/api/inventory/lookup/facets")


def _item(sku, name, **kw):
    return {"id": sku, "tenant_id": "acme", "sku": sku, "name": name, "qty": 2, "mrp": 1000.0, "cost": 400.0, **kw}


@pytest.fixture(autouse=True)
def db(monkeypatch):
    mock = AsyncMongoMockClient()["product_search"]
    monkeypatch.setattr(server, "db", mock)
    asyncio.run(mock.inventory.insert_many([
        _item("MF-1", "T-2090 Dining Table", category="Dining", vendor_code="V-07", vendor="Tomo Furniture Co",
              material_finish="Walnut veneer"),
        _item("MF-2", "C-85 Dining Chair", category="Dining", vendor_code="V-07", vendor="Tomo Furniture Co",
              material_finish="Cappuccino fabric"),
        _item("MF-3", "SLEEPO Sofa bed", category="Sofa", vendor_code="V-11", vendor="Leisure Works",
              material_finish="Green velvet"),
        {**_item("GX-1", "Globex Dining Table", category="Dining", vendor_code="V-07"), "tenant_id": "globex"},
    ]))
    asyncio.run(mock.virtual_items.insert_one(
        {"id": "v1", "tenant_id": "acme", "sku": "MV-0001", "name": "Oslo Dining Chair", "category": "Dining",
         "status": "Active", "mrp": 9000.0, "features": ["Finish: Walnut"]}))
    return mock


def skus(rows):
    return [r["sku"] for r in rows]


def run(coro):
    return asyncio.run(coro)


def test_words_match_across_name_category_colour_and_code():
    assert set(skus(run(lookup(q="dining walnut", user=ADMIN)))) == {"MF-1", "MV-0001"}  # MF-2 is cappuccino
    assert set(skus(run(lookup(q="cappuccino", user=ADMIN)))) == {"MF-2"}
    assert set(skus(run(lookup(q="V-11", user=FLOOR)))) == {"MF-3"}        # vendor code: everyone


def test_filters_narrow_by_category_vendor_and_colour():
    assert set(skus(run(lookup(category="dining", user=ADMIN)))) == {"MF-1", "MF-2", "MV-0001"}
    assert set(skus(run(lookup(vendor="V-07", user=ADMIN)))) == {"MF-1", "MF-2"}       # made-to-order items have no vendor
    assert set(skus(run(lookup(colour="walnut", user=ADMIN)))) == {"MF-1", "MV-0001"}
    assert set(skus(run(lookup(q="chair", category="Dining", colour="cappuccino", user=ADMIN)))) == {"MF-2"}


def test_vendor_names_stay_with_admin_and_accounts():
    assert set(skus(run(lookup(q="Tomo", user=ADMIN)))) == {"MF-1", "MF-2"}
    assert run(lookup(q="Tomo", user=FLOOR)) == []                          # a supplier name can't be searched for
    row = run(lookup(q="SLEEPO", user=FLOOR))[0]
    assert row["vendor_code"] == "V-11" and "vendor" not in row and "cost" not in row
    f = run(facets(user=FLOOR))
    assert f["vendors"] == [{"code": "V-07"}, {"code": "V-11"}]
    assert run(facets(user=ADMIN))["vendors"][0] == {"code": "V-07", "name": "Tomo Furniture Co"}


def test_facets_list_this_company_only():
    f = run(facets(user=ADMIN))
    assert f["categories"] == ["Dining", "Sofa"]
    assert f["colours"] == ["Cappuccino fabric", "Green velvet", "Walnut veneer"]
    assert run(facets(user=OTHER))["vendors"] == [{"code": "V-07"}]
    assert skus(run(lookup(q="dining", user=OTHER))) == ["GX-1"]
