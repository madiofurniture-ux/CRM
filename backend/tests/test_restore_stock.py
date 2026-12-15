"""Putting back the stock a go-live load archived, without touching anything else. On 19 Oct 2026 a load made for
leads (workbooks without the Stock list) replaced MADIO's ~600 stock items, pictures included, with a handful. The
restore brings the archived items and their stock history back next to what is there now; and a load that would
shrink the stock that way is refused unless asked for. Synthetic data, in-memory database."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

T = server.DEFAULT_TENANT
A = {"id": "u1", "tenant_id": T, "name": "Admin", "role": "admin", "username": "admin"}
PIC = "data:image/jpeg;base64,/9j/AAAA"


def run(c):
    return asyncio.run(c)


def item(iid, sku, name, tenant=T, **extra):
    return {"id": iid, "tenant_id": tenant, "sku": sku, "name": name, "qty": 1, "mrp": 1000, "location": "Showroom",
            "created_at": "2026-10-01T00:00:00+00:00", **extra}


@pytest.fixture()
def db(monkeypatch):
    mock = AsyncMongoMockClient()["restore_stock"]
    monkeypatch.setattr(server, "db", mock)

    async def seed():
        old = [item("i1", "MF-0001", "Recliner Sofa", image_url=PIC, thumb="t1", thumb_key="k1"),
               item("i2", "MF-0002", "King Bed", image_url=PIC),
               item("i3", "MF-0003", "Dining Table Oak", image_url=PIC),       # same product is in the CRM now
               item("i4", "MF-0004", "Lounge Chair", image_url=PIC)]
        moves = [{"id": "m1", "tenant_id": T, "type": "Receipt", "product_id": "MF-0001", "qty": 1, "movement_no": "MV-OPEN-0001"},
                 {"id": "m2", "tenant_id": T, "type": "Receipt", "product_id": "MF-0002", "qty": 2, "movement_no": "MV-OPEN-0002"},
                 {"id": "m3", "tenant_id": T, "type": "Reservation", "product_id": "MF-0002", "qty": 1, "ref_sale_id": "gone"}]
        await server.db.data_resets.insert_one({"id": "R1", "tenant_id": T, "at": "2026-10-18T21:00:00+00:00", "status": "loaded"})
        await server.db.data_reset_archive.insert_many(
            [{"reset_id": "R1", "tenant_id": T, "collection": "inventory", "doc": d} for d in old]
            + [{"reset_id": "R1", "tenant_id": T, "collection": "stock_movements", "doc": d} for d in moves]
            + [{"reset_id": "R1", "tenant_id": "other-co", "collection": "inventory", "doc": item("x1", "MF-0009", "Not ours", tenant="other-co")}])
        # What the leads load left: its own MF-0001 (a different product) and the dining table without its picture.
        await server.db.inventory.insert_many([item("n1", "MF-0001", "Dining Table Glass"),
                                               item("n2", "MF-0050", "Dining Table Oak")])
        await server.db.leads.insert_one({"id": "L1", "tenant_id": T, "name": "Loaded lead"})
    run(seed())
    return mock


restore = server.go_live_restore_stock


def test_dry_run_says_what_would_happen_and_changes_nothing(db):
    out = run(restore("R1", {"dry_run": True}, user=A))
    assert out["to_add"] == 3 and out["already_here"] == 1 and out["pictures_back"] == 1
    assert out["new_codes"] == [{"name": "Recliner Sofa", "from": "MF-0001", "to": "MF-0051"}]
    assert run(db.inventory.count_documents({})) == 2


def test_restore_puts_back_items_pictures_and_history_and_keeps_everything_else(db):
    with pytest.raises(HTTPException):
        run(restore("R1", {"confirm": "yes"}, user=A))
    run(restore("R1", {"confirm": "restore stock"}, user=A))
    inv = {i["name"]: i for i in run(db.inventory.find({}, {"_id": 0}).to_list(50))}
    assert set(inv) == {"Dining Table Glass", "Dining Table Oak", "Recliner Sofa", "King Bed", "Lounge Chair"}
    assert inv["Dining Table Glass"]["sku"] == "MF-0001"                          # today's product keeps its code
    assert inv["Recliner Sofa"]["sku"] == "MF-0051" and inv["Recliner Sofa"]["image_url"] == PIC
    assert inv["Recliner Sofa"]["thumb"] == "t1" and inv["Recliner Sofa"]["id"] == "i1"
    assert inv["Dining Table Oak"]["sku"] == "MF-0050" and inv["Dining Table Oak"]["image_url"] == PIC   # picture back
    assert "Not ours" not in inv
    moves = {m["id"]: m for m in run(db.stock_movements.find({}, {"_id": 0}).to_list(50))}
    assert moves["m1"]["product_id"] == "MF-0051" and moves["m2"]["product_id"] == "MF-0002"
    assert "m3" not in moves                                                     # held for an order that's gone
    assert run(db.leads.count_documents({})) == 1                                # the loaded leads stay
    again = run(restore("R1", {"confirm": "RESTORE STOCK"}, user=A))             # a second run adds nothing
    assert again["to_add"] == 0 and run(db.inventory.count_documents({})) == 5


def test_a_load_that_would_shrink_the_stock_is_refused_unless_asked(db, monkeypatch):
    run(db.inventory.insert_many([item(f"s{n}", f"ST-{n:03d}", f"Stock {n}") for n in range(30)]))

    async def build(named_files, user):
        return {"records": {"inventory": [], "leads": [{"name": "x"}]}, "files": ["leads.xlsx"], "report": {},
                "warnings": [], "office": {}}
    monkeypatch.setattr(server, "_go_live_build", build)
    with pytest.raises(HTTPException) as e:
        run(server._go_live_apply([], A, include_hr=False, apply_office=False))
    assert "Replace the stock too" in e.value.detail and "32" in e.value.detail
    assert run(db.inventory.count_documents({})) == 32                           # nothing archived or cleared
    check = run(server._go_live_stock_check({"records": {"inventory": []}}, A))
    assert check == {"current": 32, "incoming": 0, "shrinks": True}


def test_two_archived_items_on_one_code_come_back_with_two_codes(db):
    """Stock codes are unique per company (docs/INVENTORY_REVAMP_PLAN.md step 4), so a second archived item carrying
    the same code is put back under the next free one instead of failing the whole restore."""
    run(db.data_reset_archive.insert_one({"reset_id": "R1", "tenant_id": T, "collection": "inventory",
                                          "doc": item("i5", "MF-0004", "Lounge Chair Twin")}))
    run(restore("R1", {"confirm": "restore stock"}, user=A))
    inv = {i["name"]: i["sku"] for i in run(db.inventory.find({}, {"_id": 0}).to_list(50))}
    assert {inv["Lounge Chair"], inv["Lounge Chair Twin"]} & {"MF-0004"} == {"MF-0004"}   # one keeps the code
    assert len(set(inv.values())) == len(inv)
