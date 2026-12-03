"""Pictures stay out of the reads that don't show them (docs/PERFORMANCE.md "Memory, again (3 Dec)"): the activity
trail, the stock movements summary, the product lookup and global search. Reading them filled the 512 MB server."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

PIC = "data:image/jpeg;base64," + "A" * 5000
ADMIN = {"id": "u1", "name": "Admin", "role": "admin", "tenant_id": "t1"}


@pytest.fixture
def db(monkeypatch):
    d = AsyncMongoMockClient()["mem_test"]
    monkeypatch.setattr(server, "db", d)
    return d


def run(c):
    return asyncio.run(c)


def item(**kw):
    return {"id": "i1", "sku": "S1", "name": "Sofa 3+1", "qty": 2, "images": [PIC, PIC], "image_url": PIC,
            "thumb": "data:image/jpeg;base64,xx", "tenant_id": "t1", **kw}


def test_slim_for_log_drops_pictures_and_keeps_the_rest():
    out = server._slim_for_log(item())
    assert "images" not in out and "thumb" not in out
    assert out["picture_count"] == 2 and out["image_url"] == "(picture)"
    assert out["name"] == "Sofa 3+1" and out["qty"] == 2
    link = server._slim_for_log({"image_url": "https://x/y.jpg", "name": "a"})
    assert link["image_url"] == "https://x/y.jpg"
    plain = {"name": "lead"}
    assert server._slim_for_log(plain) is plain and server._slim_for_log(None) is None


def test_activity_trail_is_written_and_read_without_pictures(db):
    run(server.record_activity("inventory", "i1", "update", ADMIN, before=item(), after=item(qty=3)))
    row = run(db.activities.find_one({}))
    assert "images" not in row["before"] and "images" not in row["after"]
    assert PIC not in str(row)
    assert row["after"]["qty"] == 3
    # a row logged before this rule still comes back without its pictures
    run(db.activities.insert_one({"id": "old", "entity": "inventory", "entity_id": "i1", "action": "update",
                                  "before": item(), "after": item(qty=4), "at": "2026-12-01", "tenant_id": "t1"}))
    rows = run(server.list_activities(entity="inventory", entity_id="i1", user=ADMIN))
    assert len(rows) == 2 and PIC not in str(rows)
    assert {r["after"]["qty"] for r in rows} == {3, 4}


def test_stock_summary_reads_no_pictures(db):
    run(db.inventory.insert_one(item()))
    run(db.stock_movements.insert_one({"id": "m1", "type": "Receipt", "product_id": "S1", "qty": 2,
                                       "tenant_id": "t1"}))
    out = run(server.stock_summary(user=ADMIN))
    assert out["products"] == [{"product_id": "S1", "name": "Sofa 3+1", "on_hand": 2}]
    assert out["total_movements"] == 1 and out["by_type"] == {"Receipt": 1}
