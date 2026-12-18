"""The combo board (docs/STUDIO_KITS.md, "Combo board"): builders browse furniture as pictures by kind of piece,
collection and price to make or fix a combo piece by piece; kit cards carry cover pictures; the board's own slot ids
survive a save. Landing cost and supplier names never reach the reply."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402,F401
from test_architect_studio import TENANT, _do, world  # noqa: E402,F401
from test_studio_kits import _cost_rep, kits  # noqa: E402,F401
from test_studio_combos import _items, _leaks  # noqa: E402

STRICT_ROLES = True
THUMB = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="


def _seed(db):
    asyncio.run(db.vendors.insert_many([
        {"id": "v-lc", "tenant_id": TENANT, "code": "VE36", "name": "Kraft International", "vendor_type": "Supplier"},
        {"id": "v-tz", "tenant_id": TENANT, "code": "VEN-TZ", "name": "Trezure", "vendor_type": "Supplier"}]))
    rows = _items("v-lc", "LC") + _items("v-tz", "TZ")
    for r in rows:
        if r["sku"] == "LCS30":
            r["thumb"] = THUMB
    asyncio.run(db.virtual_items.insert_many(rows))
    asyncio.run(db.inventory.insert_one({"id": "inv-1", "tenant_id": TENANT, "sku": "STK-1", "name": "Teak 3 Seater Sofa",
                                         "division": "Furniture", "category": "Sofas", "mrp": 85000.0, "cost": 40000.0}))


def _browse(client, query=""):
    r = _do(client, "boss", "GET", "/api/studio/kits/browse" + query)
    assert r.status_code == 200, r.text
    return r.json()


def test_browse_filters_by_kind_and_collection_and_never_shows_cost_or_supplier_names(kits):
    client, db = kits
    _seed(db)
    every = _browse(client, "?page_size=48")
    assert every["total"] >= 2 * 30 + 1
    assert every["kinds"]["bed"] == 16 and every["kinds"]["recliner"] == 16 and every["kinds"]["dining"] >= 8
    beds = _browse(client, "?kind=bed&page_size=48")
    assert beds["total"] == 16 and all(i["kind"] == "bed" for i in beds["items"])
    mine = _browse(client, "?collection=v-lc&kind=sofa&page_size=48")
    assert mine["total"] == 8 and {i["collection_label"] for i in mine["items"]} == {"VE36"}
    stock = _browse(client, "?collection=stock")
    assert "STK-1" in [i["sku"] for i in stock["items"]] and all(i["stock"] and i["collection"] == "stock" for i in stock["items"])
    assert {"VE36", "VEN-TZ"} <= {c["label"] for c in every["collections"]}
    shown = _do(client, "boss", "GET", "/api/studio/kits/browse?page_size=48").text
    assert not _leaks(shown) and "Kraft" not in shown and "Trezure" not in shown and "\"cost\"" not in shown
    one = next(i for i in _browse(client, "?q=LCS30")["items"])
    assert one["thumb"].startswith("data:image/")


def test_like_presets_the_kind_and_nearest_price_comes_first(kits):
    client, db = kits
    _seed(db)
    d = _browse(client, "?like=LCBK1")
    assert d["preset"] == {"kind": "bed", "near": 90000.0}
    near = _browse(client, "?kind=bed&near=90000")
    assert near["items"][0]["price"] == 90000.0
    cheap = _browse(client, "?kind=bed&sort=price")
    prices = [i["price"] for i in cheap["items"]]
    assert prices == sorted(prices)
    assert _browse(client, "?kind=bed&page=2&page_size=10")["page"] == 2


def test_only_kit_builders_browse(kits):
    client, db = kits
    _seed(db)
    assert _do(client, "rep1", "GET", "/api/studio/kits/browse").status_code == 403
    assert _cost_rep(client, "GET", "/api/studio/kits/browse").status_code == 200


def test_the_board_keeps_its_own_slot_ids_and_the_kit_list_shows_cover_pictures(kits):
    client, db = kits
    _seed(db)
    r = _do(client, "boss", "POST", "/api/studio/kits", {"name": "Board combo", "flat_type": "2BHK", "slots": []})
    assert r.status_code == 200, r.text
    kit = r.json()
    slots = [{"id": "board-1", "label": "Sofa", "room": "Living room", "qty": 1, "default_sku": "LCS30", "options": ["LCS31"]},
             {"id": "board-2", "label": "King bed", "room": "Master bedroom", "qty": 1, "default_sku": "TZBK0"}]
    r = _do(client, "boss", "PUT", f"/api/studio/kits/{kit['id']}", {"slots": slots, "expected_revision": kit["revision"]})
    assert r.status_code == 200, r.text
    assert [s["id"] for s in r.json()["slots"]] == ["board-1", "board-2"]
    listed = next(k for k in _do(client, "boss", "GET", "/api/studio/kits").json()["kits"] if k["id"] == kit["id"])
    assert listed["cover"] == [THUMB]
