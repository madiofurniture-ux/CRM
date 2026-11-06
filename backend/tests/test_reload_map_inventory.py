"""backend/tools/reload_map_inventory.py: replace every MAP-division Inventory item with the Nov 2026
texture price list, through the app's own POST/DELETE /inventory routes (so tenancy, SKU uniqueness and
the "vendor code is required" rule all behave exactly as the Inventory screen would)."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import tools.reload_map_inventory as rmi  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["reload_map_inventory_tests"])
    return server.db


def run(c):
    return asyncio.run(c)


def test_existing_map_items_are_found_and_other_divisions_are_not():
    run(server.db.inventory.insert_many([
        {"id": "m1", "tenant_id": "madio", "sku": "OLD-1", "name": "Old Cimento", "division": "MAP"},
        {"id": "m2", "tenant_id": "madio", "sku": "OLD-2", "name": "Old Marmarino", "division": "map"},  # case
        {"id": "f1", "tenant_id": "madio", "sku": "MF-1", "name": "A Chair", "division": "Furniture"},
    ]))
    found = run(rmi.existing_map_items(server.db, ADMIN))
    assert {f["sku"] for f in found} == {"OLD-1", "OLD-2"}


def test_dry_run_deletes_and_creates_nothing():
    run(server.db.inventory.insert_one({"id": "m1", "tenant_id": "madio", "sku": "OLD-1", "name": "Old",
                                        "division": "MAP"}))
    existing = run(rmi.existing_map_items(server.db, ADMIN))
    dc = run(rmi.delete_items(server.db, ADMIN, existing, commit=False))
    cc = run(rmi.create_items(server.db, ADMIN, commit=False))
    assert dc == {"deleted": 1, "error": 0} and cc == {"created": 17, "error": 0}
    assert run(server.db.inventory.count_documents({})) == 1   # the old item is still there
    assert run(server.db.vendors.count_documents({})) == 0     # no vendor created on a dry run either


def test_commit_deletes_old_items_and_creates_the_price_list_tenant_stamped():
    run(server.db.inventory.insert_many([
        {"id": "m1", "tenant_id": "madio", "sku": "OLD-1", "name": "Old Cimento", "division": "MAP"},
        {"id": "f1", "tenant_id": "madio", "sku": "MF-1", "name": "A Chair", "division": "Furniture"},
    ]))
    existing = run(rmi.existing_map_items(server.db, ADMIN))
    dc = run(rmi.delete_items(server.db, ADMIN, existing, commit=True))
    cc = run(rmi.create_items(server.db, ADMIN, commit=True))
    assert dc == {"deleted": 1, "error": 0} and cc == {"created": 17, "error": 0}

    assert run(server.db.inventory.find_one({"id": "m1"})) is None          # the old MAP item is gone
    assert run(server.db.inventory.find_one({"id": "f1"})) is not None      # a different division is untouched

    items = run(server.db.inventory.find({"division": "MAP"}, {"_id": 0}).to_list(50))
    assert len(items) == 17
    lime = next(i for i in items if i["name"] == "Lime Wash")
    assert (lime["mrp"], lime["sku"], lime["tenant_id"], lime["unit"]) == (160.0, "MAP-001", "madio", "sqft")
    assert all(i["tenant_id"] == "madio" for i in items)                    # no tenant-less document, ever
    assert all(i["vendor_code"] for i in items)                             # none silently blanked out

    # A single in-house vendor backs every item — not one per item.
    vendors = run(server.db.vendors.find({}, {"_id": 0}).to_list(10))
    assert len(vendors) == 1 and vendors[0]["name"] == "Madio (in-house)"
    assert {i["vendor_id"] for i in items} == {vendors[0]["id"]}


def test_an_existing_madio_vendor_is_reused_not_duplicated():
    run(server.db.vendors.insert_one({"id": "v1", "tenant_id": "madio", "name": "Madio Furniture",
                                      "code": "VEN-009"}))
    cc = run(rmi.create_items(server.db, ADMIN, commit=True))
    assert cc == {"created": 17, "error": 0}
    assert run(server.db.vendors.count_documents({})) == 1
    item = run(server.db.inventory.find_one({"sku": "MAP-001"}, {"_id": 0}))
    assert (item["vendor_id"], item["vendor_code"]) == ("v1", "VEN-009")


def test_create_succeeds_against_a_tenant_with_its_own_customized_stock_categories():
    # Reproduces a real production failure: once a tenant has saved its own non-empty stock-categories
    # list in Master Data, _check_picklists validates any non-blank category against exactly that list —
    # a hardcoded category here ("MAP Texture") that isn't in it 400s every create. The fix is to never
    # set a category at all (a blank value skips the check), so this must pass regardless of what the
    # tenant's own list contains.
    run(server.db.settings.insert_one({"tenant_id": "madio", "key": "picklists",
                                       "lists": {"inventory_categories": ["Sofa Sets", "Dining", "Cots"]}}))
    cc = run(rmi.create_items(server.db, ADMIN, commit=True))
    assert cc == {"created": 17, "error": 0}
    items = run(server.db.inventory.find({"division": "MAP"}, {"_id": 0}).to_list(50))
    assert len(items) == 17
    assert all(i.get("category") == "" for i in items)


def test_re_running_after_a_commit_reports_sku_collisions_without_crashing(capsys):
    run(rmi.create_items(server.db, ADMIN, commit=True))
    cc = run(rmi.create_items(server.db, ADMIN, commit=True))
    assert cc == {"created": 0, "error": 17}
    assert "already exists" in capsys.readouterr().out
    assert run(server.db.vendors.count_documents({})) == 1   # still reused, not duplicated
