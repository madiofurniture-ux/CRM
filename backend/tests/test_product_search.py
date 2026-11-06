"""Product picker search: words across name / category / colour / vendor code, filters by category, vendor code and
colour, and the filter choices (facets). Supplier names stay admin/accountant-only, in results and facets alike."""
import asyncio
import base64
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


def test_facets_scope_to_a_division_like_lookup_already_does(db):
    """Reported: picking products by picture for a MAP quote offered Furniture's own category chips too
    (Sofa, Dining) — the facets endpoint scanned every division's items together. It must split the same
    way GET /inventory/lookup already does: an item explicitly tagged for one division is left out of
    another's facets; an untagged item (the fixture's MF-*/GX-1, from before per-division tagging existed)
    still shows for every division — that part is unchanged, intentional behaviour."""
    run(db.inventory.insert_many([
        {"id": "MP-1", "tenant_id": "acme", "sku": "MP-1", "name": "Cimento", "category": "MAP Texture",
         "division": "MAP", "material_finish": "Cimento", "qty": 0, "mrp": 255.0},
        {"id": "DW-1", "tenant_id": "acme", "sku": "DW-1", "name": "Sliding Window", "category": "Windows",
         "division": "D&W", "qty": 1, "mrp": 9000.0},
    ]))
    map_facets = run(facets(division="MAP", user=ADMIN))
    assert "MAP Texture" in map_facets["categories"]
    assert "Windows" not in map_facets["categories"]                   # D&W's own tagged item is left out
    assert {"Dining", "Sofa"} <= set(map_facets["categories"])         # the untagged fixture items still show

    dw_facets = run(facets(division="D&W", user=ADMIN))
    assert "Windows" in dw_facets["categories"] and "MAP Texture" not in dw_facets["categories"]

    assert run(facets(user=ADMIN))["categories"] == sorted({"Dining", "Sofa", "MAP Texture", "Windows"})


def _png_data_url(w=1200, h=900, colour=(120, 60, 30)):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def test_gallery_thumbnails_are_small_and_follow_the_picture(db):
    from models import InventoryCreate
    create = next(r.endpoint for r in server.api.routes if getattr(r, "path", "") == "/api/inventory" and "POST" in r.methods)
    update = next(r.endpoint for r in server.api.routes if getattr(r, "path", "") == "/api/inventory/{item_id}" and "PUT" in r.methods)
    big = _png_data_url()
    item = run(create(InventoryCreate(sku="MF-9", name="Accent chair", vendor_code="V-07", image_url=big), user=ADMIN))
    row = run(db.inventory.find_one({"id": item["id"]}))
    assert row["thumb"].startswith("data:image/jpeg") and len(row["thumb"]) < len(big) / 3
    got = run(lookup(q="accent", thumbs=True, user=FLOOR))[0]
    assert got["thumb"] == row["thumb"] and "image_url" not in got
    assert "thumb" not in run(lookup(q="accent", user=FLOOR))[0]                 # the text picker stays light
    # An edit that sends no picture (the Stock list carries thumbnails, not pictures) keeps it.
    run(update(item["id"], {**{k: v for k, v in row.items() if k != "_id"}, "image_url": ""}, user=ADMIN))
    assert run(db.inventory.find_one({"id": item["id"]}))["thumb"] == row["thumb"]
    # Deleting the picture in the item's gallery clears the thumbnail with it.
    delete_pic = next(r.endpoint for r in server.api.routes
                      if getattr(r, "path", "") == "/api/inventory/{item_id}/pictures/{index}" and "DELETE" in r.methods)
    run(delete_pic(item["id"], 0, user=ADMIN))
    assert run(db.inventory.find_one({"id": item["id"]}))["thumb"] == ""


def test_old_pictures_get_a_thumbnail_on_first_gallery_view(db):
    run(db.inventory.update_one({"sku": "MF-1"}, {"$set": {"image_url": _png_data_url(colour=(10, 90, 10))}}))
    got = next(r for r in run(lookup(q="T-2090", thumbs=True, user=ADMIN)) if r["sku"] == "MF-1")
    assert got["thumb"].startswith("data:image/jpeg")
    assert run(db.inventory.find_one({"sku": "MF-1"}))["thumb_key"]


def test_gallery_paging_source_and_in_stock(db):
    run(db.inventory.update_one({"sku": "MF-3"}, {"$set": {"qty": 0}}))
    assert skus(run(lookup(source="stock", limit=2, user=ADMIN))) == ["MF-2", "MF-3"]            # C-85, SLEEPO
    assert skus(run(lookup(source="stock", limit=2, offset=2, user=ADMIN))) == ["MF-1"]
    assert skus(run(lookup(source="virtual", user=ADMIN))) == ["MV-0001"]
    assert set(skus(run(lookup(in_stock=True, user=ADMIN)))) == {"MF-1", "MF-2"}             # no made-to-order, no zero stock


def test_division_keeps_a_quotes_own_division_and_leaves_untagged_stock_visible(db):
    """A Furniture quotation's product search shouldn't offer D&W aluminium or MAP texture as a line. MF-1/2/3
    and MV-0001 (the shared fixture above) carry no division at all, same as a real item added through the
    Inventory page (no Division field there) — they must stay visible to every division rather than vanish once
    filtering exists. A Virtual Catalogue item is always division-tagged at import, so it's held to the filter
    strictly: MV-0001 (untagged) drops out of every division-filtered result, same as a tagged one from another
    division would."""
    run(db.inventory.insert_many([
        {"id": "fn1", "tenant_id": "acme", "sku": "MF-9", "name": "Tagged Recliner", "division": "Furniture",
         "qty": 2, "mrp": 8000.0, "cost": 3000.0},
        {"id": "dw1", "tenant_id": "acme", "sku": "DW-1", "name": "Aluminium Sliding Window", "division": "D&W",
         "qty": 2, "mrp": 5000.0, "cost": 2000.0},
        {"id": "map1", "tenant_id": "acme", "sku": "MP-1", "name": "Cimento Finish", "division": "MAP",
         "qty": 2, "mrp": 500.0, "cost": 200.0},
    ]))
    run(db.virtual_items.insert_one(
        {"id": "v2", "tenant_id": "acme", "sku": "MV-0002", "name": "Madio Slim 26 Profile", "division": "D&W",
         "status": "Active", "mrp": 4000.0}))
    furniture = set(skus(run(lookup(division="Furniture", user=ADMIN))))
    assert furniture == {"MF-1", "MF-2", "MF-3", "MF-9"}                 # D&W / MAP (tagged) left out; untagged stock stays
    assert "MV-0001" not in furniture and "MV-0002" not in furniture     # Virtual Catalogue is strict either way
    dw = set(skus(run(lookup(division="D&W", user=ADMIN))))
    assert dw == {"DW-1", "MV-0002", "MF-1", "MF-2", "MF-3"}             # its own item, plus the untagged stock
    assert "MF-9" not in dw and "MV-0001" not in dw
    assert set(skus(run(lookup(division="MAP", user=ADMIN)))) == {"MP-1", "MF-1", "MF-2", "MF-3"}
    # No division given: unfiltered, same as before this existed.
    all_skus = skus(run(lookup(user=ADMIN)))
    assert "DW-1" in all_skus and "MP-1" in all_skus and "MV-0002" in all_skus
    # A division alias normalises the same way the quotation presets do.
    assert set(skus(run(lookup(division="dw", user=ADMIN)))) == dw
