"""Architect Studio: the catalogue cards, moodboards and the branded PDF.

HTTP-level, real app, in-memory database, synthetic products (no real catalogue or customer data). Covers:
catalogue loading and filtering, missing and invalid pictures, moodboard create / edit / persist / reorder /
duplicate / delete, double submits and concurrent edits, authorisation by Role and scope, project and
customer links (F22), exclusion of cost / vendor / margin from every response and the PDF."""
import asyncio
import base64
import io
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import studio  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
OTHER = "other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
SECRET_COST, SECRET_VENDOR = 12345.0, "Secret Supplier Pvt Ltd"


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def png(w, h, colour=(180, 40, 40)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def _user(uid, username, role="user", tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": [], "created_at": NOW, **extra}


WHO = {"boss": ("adm", "admin"), "rep1": ("rep1", "user"), "rep2": ("rep2", "user"), "mgr": ("mgr", "user"),
       "viewer": ("vw", "user"), "leadsonly": ("lo", "user"), "stockonly": ("so", "user"), "noprojects": ("np", "user"),
       "legacy": ("leg", "user"), "outsider": ("out", "admin")}
QUOTE_ALL = [grant("quotes", "view", "create", "edit", "delete")]


async def _seed(db):
    await db.users.insert_many([
        _user("adm", "boss", "admin", pages=None),
        _user("rep1", "rep1", role_id="r-own", name="Rep One"),
        _user("rep2", "rep2", role_id="r-own", name="Rep Two"),
        _user("mgr", "mgr", role_id="r-all", name="Team Mgr"),
        _user("vw", "viewer", role_id="r-view"),
        _user("lo", "leadsonly", role_id="r-leads"),
        _user("so", "stockonly", role_id="r-stock"),
        _user("np", "noprojects", role_id="r-noproj"),
        _user("leg", "legacy"),
        _user("out", "outsider", "admin", tenant=OTHER, pages=None),
    ])
    await db.roles.insert_many([
        {"id": "r-own", "tenant_id": TENANT, "name": "Own", "permissions": [grant("quotes", "view", "create", "edit", "delete", scope="own"),
                                                                              grant("projects", "view", scope="own")]},
        {"id": "r-all", "tenant_id": TENANT, "name": "All", "permissions": QUOTE_ALL},
        {"id": "r-view", "tenant_id": TENANT, "name": "Viewer", "permissions": [grant("quotes", "view")]},
        {"id": "r-leads", "tenant_id": TENANT, "name": "Leads", "permissions": [grant("leads", "view")]},
        {"id": "r-stock", "tenant_id": TENANT, "name": "Stock", "permissions": [grant("inventory", "view")]},
        {"id": "r-noproj", "tenant_id": TENANT, "name": "No projects", "permissions": QUOTE_ALL},
    ])
    big = png(900, 300)
    thumb = server.vcat.thumb(big)
    secret = {"cost": SECRET_COST, "vendor": SECRET_VENDOR, "vendor_id": "v1", "vendor_code": "VEN-9", "vendor_item_code": "SUP-77",
              "markup": 2.6, "margin": 61.0, "match_key": "k"}
    items = [
        {"sku": "MV-0001", "name": "Oak Dining Table", "subtitle": "Six seater", "division": "Furniture", "category": "Dining",
         "dimensions": "1800 × 900 mm", "features": ["Material: Oak", "Finish: Matt"], "description": "Solid oak top.",
         "mrp": 31200.0, "unit": "pcs", "status": "Active", "images": [big, png(100, 100)], "thumb": thumb, **secret},
        {"sku": "MV-0002", "name": "Sliding Window 3 Track", "division": "D&W", "category": "Windows", "dimensions": "1500 × 1200 mm",
         "features": ["Glass: 5 mm clear"], "mrp": 18000.0, "status": "Active", "images": [], "thumb": "", **secret},
        {"sku": "MV-0003", "name": "Lime Wash Sand", "division": "MAP", "category": "Finishes", "features": ["Finish: Lime wash"],
         "mrp": 900.0, "status": "Active", "images": [png(200, 200, (210, 190, 150))], "thumb": server.vcat.thumb(png(200, 200)), **secret},
        {"sku": "MV-0004", "name": "Retired Chair", "division": "Furniture", "category": "Seating", "mrp": 100.0, "status": "Archived",
         "images": [big], "thumb": thumb, **secret},
        {"sku": "MV-0005", "name": "Broken Picture Sofa", "division": "Furniture", "category": "Living Room", "mrp": 55000.0, "status": "Active",
         "images": ["data:image/png;base64,AAAA", "http://example.com/hotlink.jpg"], "thumb": "", **secret},
    ]
    await db.virtual_items.insert_many([{"id": f"vi{n}", "tenant_id": TENANT, **it} for n, it in enumerate(items)])
    await db.inventory.insert_one({"id": "inv1", "tenant_id": TENANT, "sku": "ST-1", "name": "Stock Stool", "category": "Seating",
                                   "division": "Furniture", "mrp": 4000.0, "cost": 1500.0, "vendor": SECRET_VENDOR, "image_url": big})
    await db.customers.insert_many([{"id": "c1", "tenant_id": TENANT, "name": "Test Customer One", "phone": "9000000001", "created_at": NOW},
                                    {"id": "c2", "tenant_id": TENANT, "name": "Test Customer Two", "phone": "9000000002", "created_at": NOW}])
    await db.projects.insert_many([
        {"id": "p1", "tenant_id": TENANT, "project_no": "P-1", "project_name": "Villa One", "customer": "Test Customer One", "customer_id": "c1",
         "assigned_engineer": "Rep One", "division": "Furniture", "created_at": NOW},
        {"id": "p2", "tenant_id": TENANT, "project_no": "P-2", "project_name": "Villa Two", "customer": "Test Customer Two", "customer_id": "c2",
         "assigned_engineer": "Rep Two", "division": "Furniture", "created_at": NOW},
    ])


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["studio"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _do(client, who, method, path, body=None):
    uid, role = WHO[who]
    headers = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, path, headers=headers, **({"json": body} if body is not None else {}))


def _board(client, who="rep1", **extra):
    r = _do(client, who, "POST", "/api/moodboards", {"name": "Living room", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _add(client, bid, sku, who="rep1", **extra):
    r = _do(client, who, "POST", f"/api/moodboards/{bid}/items", {"sku": sku, **extra})
    assert r.status_code == 200, (sku, r.status_code, r.text)
    return r.json()


# --- catalogue: loading, filtering, pictures ---------------------------------------------------------------

def test_the_catalogue_pages_filters_and_counts(world):
    client, _ = world
    r = _do(client, "rep1", "GET", "/api/studio/products?page_size=2").json()
    assert r["total"] == 4 and r["pages"] == 2 and len(r["items"]) == 2          # the archived chair is not offered
    assert r["facets"]["divisions"] == {"D&W": 1, "Furniture": 2, "MAP": 1}
    only_map = _do(client, "rep1", "GET", "/api/studio/products?division=MAP").json()
    assert [p["sku"] for p in only_map["items"]] == ["MV-0003"] and only_map["facets"]["categories"] == {"Finishes": 1}
    assert [p["sku"] for p in _do(client, "rep1", "GET", "/api/studio/products?q=oak").json()["items"]] == ["MV-0001"]
    assert [p["sku"] for p in _do(client, "rep1", "GET", "/api/studio/products?category=Windows").json()["items"]] == ["MV-0002"]
    page2 = _do(client, "rep1", "GET", "/api/studio/products?page_size=3&page=2").json()
    assert len(page2["items"]) == 1 and page2["page"] == 2
    assert _do(client, "rep1", "GET", "/api/studio/products?page_size=9999").json()["page_size"] == studio.PAGE_SIZE_MAX


def test_cards_carry_a_small_picture_and_flag_estimates(world):
    client, _ = world
    cards = {p["sku"]: p for p in _do(client, "rep1", "GET", "/api/studio/products").json()["items"]}
    assert cards["MV-0001"]["thumb"].startswith("data:image/") and len(cards["MV-0001"]["thumb"]) < 60000
    assert cards["MV-0002"]["thumb"] == "" and cards["MV-0002"]["needs_estimate"] is True      # no picture: an empty state, not a crash
    assert cards["MV-0001"]["needs_estimate"] is False


def test_product_detail_has_the_gallery_and_survives_bad_pictures(world):
    client, _ = world
    d = _do(client, "rep1", "GET", "/api/studio/products/MV-0001").json()
    assert len(d["images"]) == 2 and d["features"] == ["Material: Oak", "Finish: Matt"] and d["dimensions"] == "1800 × 900 mm"
    assert _do(client, "rep1", "GET", "/api/studio/products/MV-0002").json()["images"] == []
    bad = _do(client, "rep1", "GET", "/api/studio/products/MV-0005").json()
    assert all(i.startswith("data:image/") for i in bad["images"]) and "hotlink" not in str(bad)     # a remote URL is never passed on
    stock = _do(client, "rep1", "GET", "/api/studio/products/ST-1").json()
    assert stock["name"] == "Stock Stool" and len(stock["images"]) == 1
    assert _do(client, "rep1", "GET", "/api/studio/products/NOPE").status_code == 404


@pytest.mark.parametrize("who,code", [("boss", 200), ("rep1", 200), ("viewer", 200), ("leadsonly", 200), ("stockonly", 200),
                                      ("legacy", 403), ("outsider", 200)])
def test_who_may_browse_the_catalogue(world, who, code):
    client, _ = world
    r = _do(client, who, "GET", "/api/studio/products")
    assert r.status_code == code, who
    if who == "outsider":
        assert r.json()["total"] == 0                                    # another company's catalogue is empty to them, not shared


# --- nothing private leaves the server ---------------------------------------------------------------------------

def _no_secrets(text: str):
    for needle in (str(int(SECRET_COST)), SECRET_VENDOR, "VEN-9", "SUP-77", "vendor", "margin", "markup", '"cost"', "match_key"):
        assert needle not in text, f"{needle!r} leaked"


def test_cost_vendor_and_margin_never_reach_the_browser(world):
    client, _ = world
    for who in ("boss", "rep1", "viewer"):
        _no_secrets(_do(client, who, "GET", "/api/studio/products").text)
        _no_secrets(_do(client, who, "GET", "/api/studio/products/MV-0001").text)
        _no_secrets(_do(client, who, "GET", "/api/studio/products/ST-1").text)
    b = _board(client, "rep1")
    _add(client, b["id"], "MV-0001")
    _add(client, b["id"], "ST-1")
    _no_secrets(_do(client, "rep1", "GET", f"/api/moodboards/{b['id']}").text)
    _no_secrets(_do(client, "rep1", "GET", "/api/moodboards").text)


def test_prices_show_only_when_switched_on_and_the_person_may_see_quotations(world):
    client, _ = world
    price = lambda who: [p.get("price") for p in _do(client, who, "GET", "/api/studio/products?q=oak").json()["items"]][0]        # noqa: E731
    assert price("boss") is None and price("rep1") is None                       # off by default
    assert _do(client, "rep1", "PUT", "/api/studio/config", {"show_prices": True}).status_code == 403      # administrators only
    assert _do(client, "boss", "PUT", "/api/studio/config", {"show_prices": True}).status_code == 200
    assert price("boss") == 31200.0 and price("rep1") == 31200.0 and price("viewer") == 31200.0
    assert price("leadsonly") is None and price("stockonly") is None             # browsing is allowed, prices need quotation access
    assert _do(client, "leadsonly", "GET", "/api/studio/config").json()["show_prices"] is False


# --- moodboards: create, persist, edit --------------------------------------------------------------------

def test_a_moodboard_is_saved_and_comes_back(world):
    client, db = world
    b = _board(client, "rep1", notes="Client likes warm tones", customer_id="c1", project_id="p1")
    assert b["revision"] == 1 and b["status"] == "Draft" and b["customer_name"] == "Test Customer One" and b["project_no"] == "P-1"
    _add(client, b["id"], "MV-0001", variant={"finish": "Matt", "colour": "Natural Oak"}, note="Over the rug")
    _add(client, b["id"], "MV-0003")
    fresh = TestClient(server.app)                                               # a different client: nothing lives in the browser
    got = _do(fresh, "rep1", "GET", f"/api/moodboards/{b['id']}").json()
    assert [i["sku"] for i in got["items"]] == ["MV-0001", "MV-0003"] and got["revision"] == 3
    first = got["items"][0]
    assert first["variant"] == {"finish": "Matt", "colour": "Natural Oak"} and first["note"] == "Over the rug"
    assert first["product"]["name"] == "Oak Dining Table" and first["product"]["thumb"] and first["available"] is True
    row = asyncio.run(db.moodboards.find_one({"id": b["id"]}))
    assert row["tenant_id"] == TENANT and row["created_by"] == "Rep One" and len(row["items"]) == 2
    assert asyncio.run(db.virtual_items.count_documents({})) == 5 and asyncio.run(db.inventory.count_documents({})) == 1     # no product was copied


def test_adding_the_same_selection_twice_changes_nothing_but_a_new_option_is_a_new_line(world):
    client, _ = world
    b = _board(client)
    first = _add(client, b["id"], "MV-0001", variant={"finish": "Matt"})
    again = _add(client, b["id"], "MV-0001", variant={"finish": "matt"})
    assert again["added"] is False and again["item_id"] == first["item_id"] and again["revision"] == first["revision"]
    other = _add(client, b["id"], "MV-0001", variant={"finish": "Gloss"})
    assert other["added"] is True and other["item_count"] == 2
    assert _do(client, "rep1", "POST", f"/api/moodboards/{b['id']}/items", {"sku": "MV-0004"}).status_code == 404       # archived
    assert _do(client, "rep1", "POST", f"/api/moodboards/{b['id']}/items", {"sku": "NOPE"}).status_code == 404
    assert _do(client, "rep1", "POST", f"/api/moodboards/{b['id']}/items", {"sku": ""}).status_code == 400
    assert _do(client, "rep1", "POST", f"/api/moodboards/{b['id']}/items", {"sku": "MV-0001", "variant": "oak"}).status_code == 400


def test_creating_with_the_same_request_id_twice_makes_one_board(world):
    client, db = world
    one = _do(client, "rep1", "POST", "/api/moodboards", {"name": "Dup", "client_request_id": "req-1"}).json()
    two = _do(client, "rep1", "POST", "/api/moodboards", {"name": "Dup", "client_request_id": "req-1"}).json()
    assert one["id"] == two["id"] and one["created"] is True and two["created"] is False
    assert asyncio.run(db.moodboards.count_documents({"name": "Dup"})) == 1
    other = _do(client, "rep2", "POST", "/api/moodboards", {"name": "Dup", "client_request_id": "req-1"}).json()
    assert other["id"] != one["id"]                                              # the id is per person


def test_two_people_adding_at_the_same_moment_both_keep_their_product(world, monkeypatch):
    client, db = world
    b = _board(client, "mgr")
    real = type(db.moodboards).update_one

    async def slow(self, *a, **k):                                               # a real database answers after the loop has moved on
        await asyncio.sleep(0)
        return await real(self, *a, **k)

    monkeypatch.setattr(type(db.moodboards), "update_one", slow)
    users = {"mgr": {"id": "mgr", "tenant_id": TENANT, "role": "user", "role_id": "r-all", "name": "Team Mgr"},
             "boss": {"id": "adm", "tenant_id": TENANT, "role": "admin", "name": "Boss"}}

    async def both():
        return await asyncio.gather(server.add_moodboard_item(b["id"], {"sku": "MV-0001"}, user=users["mgr"]),
                                    server.add_moodboard_item(b["id"], {"sku": "MV-0003"}, user=users["boss"]))

    asyncio.run(both())
    row = asyncio.run(db.moodboards.find_one({"id": b["id"]}))
    assert sorted(i["sku"] for i in row["items"]) == ["MV-0001", "MV-0003"] and row["revision"] == 3


def test_a_stale_save_is_refused_with_the_current_revision(world):
    client, _ = world
    b = _board(client)
    _add(client, b["id"], "MV-0001")
    stale = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"name": "Renamed", "expected_revision": 1})
    assert stale.status_code == 409 and stale.json()["detail"]["revision"] == 2
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"name": "Renamed"}).status_code == 400          # revision is required
    ok = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"name": "Renamed", "expected_revision": 2})
    assert ok.status_code == 200 and ok.json()["name"] == "Renamed" and ok.json()["revision"] == 3
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"name": "  ", "expected_revision": 3}).status_code == 400


def test_selections_can_be_noted_changed_removed_and_reordered(world):
    client, _ = world
    b = _board(client)
    ids = [_add(client, b["id"], s)["item_id"] for s in ("MV-0001", "MV-0002", "MV-0003")]
    r = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}/items/{ids[0]}", {"note": "Main table", "variant": {"colour": "Walnut"}})
    assert r.status_code == 200 and r.json()["items"][0]["note"] == "Main table" and r.json()["items"][0]["variant"] == {"colour": "Walnut"}
    rev = r.json()["revision"]
    order = [ids[2], ids[0], ids[1]]
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}/order", {"order": order}).status_code == 400          # revision is required
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}/order", {"order": order, "expected_revision": rev - 1}).status_code == 409
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}/order", {"order": order[:2], "expected_revision": rev}).status_code == 409
    moved = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}/order", {"order": order, "expected_revision": rev}).json()
    assert [i["id"] for i in moved["items"]] == order
    gone = _do(client, "rep1", "DELETE", f"/api/moodboards/{b['id']}/items/{ids[1]}").json()
    assert gone["removed"] is True and gone["item_count"] == 2
    again = _do(client, "rep1", "DELETE", f"/api/moodboards/{b['id']}/items/{ids[1]}").json()
    assert again["removed"] is False                                             # a retry after a lost reply is not an error
    twin = _add(client, b["id"], "MV-0003", variant={"finish": "Sand"})["item_id"]
    clash = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}/items/{twin}", {"variant": {}})
    assert clash.status_code == 409                                              # it would duplicate the plain MV-0003 line


def test_a_final_board_is_locked_until_reopened(world):
    client, _ = world
    b = _board(client)
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"status": "Final", "expected_revision": 1}).status_code == 400       # empty
    _add(client, b["id"], "MV-0001")
    fin = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"status": "Final", "expected_revision": 2}).json()
    assert fin["status"] == "Final" and fin["editable"] is False
    assert _do(client, "rep1", "POST", f"/api/moodboards/{b['id']}/items", {"sku": "MV-0003"}).status_code == 409
    assert _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"name": "Sneaky", "expected_revision": fin["revision"]}).status_code == 409
    item = fin["items"][0]["id"]
    assert _do(client, "rep1", "DELETE", f"/api/moodboards/{b['id']}/items/{item}").status_code == 409
    back = _do(client, "rep1", "PUT", f"/api/moodboards/{b['id']}", {"status": "Draft", "expected_revision": fin["revision"]})
    assert back.status_code == 200 and back.json()["editable"] is True


def test_duplicate_and_delete(world):
    client, db = world
    b = _board(client, "rep1", customer_id="c1", project_id="p1")
    _add(client, b["id"], "MV-0001", note="Keep")
    copy = _do(client, "rep1", "POST", f"/api/moodboards/{b['id']}/duplicate").json()
    assert copy["id"] != b["id"] and copy["name"] == "Living room (copy)" and copy["status"] == "Draft" and copy["revision"] == 1
    assert copy["items"][0]["note"] == "Keep" and copy["items"][0]["id"] != _do(client, "rep1", "GET", f"/api/moodboards/{b['id']}").json()["items"][0]["id"]
    assert copy["project_id"] == "p1"
    assert _do(client, "rep1", "DELETE", f"/api/moodboards/{copy['id']}").status_code == 200
    assert _do(client, "rep1", "GET", f"/api/moodboards/{copy['id']}").status_code == 404
    assert asyncio.run(db.moodboards.count_documents({"id": b["id"]})) == 1


def test_the_item_limit_holds(world, monkeypatch):
    client, _ = world
    monkeypatch.setattr(studio, "MAX_ITEMS", 2)
    b = _board(client)
    _add(client, b["id"], "MV-0001")
    _add(client, b["id"], "MV-0002")
    assert _do(client, "rep1", "POST", f"/api/moodboards/{b['id']}/items", {"sku": "MV-0003"}).status_code == 400


def test_a_product_withdrawn_later_still_shows_on_the_board(world):
    client, db = world
    b = _board(client)
    _add(client, b["id"], "MV-0001")
    asyncio.run(db.virtual_items.delete_one({"sku": "MV-0001"}))
    item = _do(client, "rep1", "GET", f"/api/moodboards/{b['id']}").json()["items"][0]
    assert item["available"] is False and item["product"]["name"] == "Oak Dining Table"


# --- authorisation ------------------------------------------------------------------------------------------------

def test_a_board_belongs_to_its_owner_within_the_roles_scope(world):
    client, _ = world
    b = _board(client, "rep1")
    _add(client, b["id"], "MV-0001")
    for who in ("rep2",):
        for method, path, body in (("GET", f"/api/moodboards/{b['id']}", None), ("GET", f"/api/moodboards/{b['id']}/pdf", None),
                                   ("PUT", f"/api/moodboards/{b['id']}", {"name": "x", "expected_revision": 3}),
                                   ("POST", f"/api/moodboards/{b['id']}/items", {"sku": "MV-0003"}),
                                   ("DELETE", f"/api/moodboards/{b['id']}", None), ("POST", f"/api/moodboards/{b['id']}/duplicate", None)):
            assert _do(client, who, method, path, body).status_code == 404, (who, method, path)
        assert b["id"] not in [x["id"] for x in _do(client, who, "GET", "/api/moodboards").json()]
    for who in ("mgr", "boss"):                                                  # scope "all" and administrators
        assert _do(client, who, "GET", f"/api/moodboards/{b['id']}").status_code == 200
    assert b["id"] in [x["id"] for x in _do(client, "mgr", "GET", "/api/moodboards").json()]
    assert _do(client, "outsider", "GET", f"/api/moodboards/{b['id']}").status_code == 404                  # another company
    assert _do(client, "outsider", "GET", "/api/moodboards").json() == []


@pytest.mark.parametrize("who,create,edit_own", [("boss", 200, True), ("rep1", 200, True), ("mgr", 200, True),
                                                  ("viewer", 403, False), ("leadsonly", 403, False), ("stockonly", 403, False),
                                                  ("legacy", 403, False)])
def test_who_may_make_and_change_boards(world, who, create, edit_own):
    client, _ = world
    assert _do(client, who, "POST", "/api/moodboards", {"name": "x"}).status_code == create
    mine = _board(client, "mgr")
    r = _do(client, who, "POST", f"/api/moodboards/{mine['id']}/items", {"sku": "MV-0001"})
    assert (r.status_code == 200) == (edit_own and who in ("boss", "mgr")), (who, r.status_code)
    if who in ("viewer", "leadsonly", "stockonly", "legacy"):
        assert _do(client, who, "GET", "/api/moodboards").status_code == (200 if who == "viewer" else 403)


def test_a_viewer_reads_boards_but_cannot_change_them(world):
    client, _ = world
    b = _board(client, "mgr")
    assert _do(client, "viewer", "GET", f"/api/moodboards/{b['id']}").status_code == 200
    for method, path, body in (("PUT", f"/api/moodboards/{b['id']}", {"name": "x", "expected_revision": 1}),
                               ("POST", f"/api/moodboards/{b['id']}/items", {"sku": "MV-0001"}),
                               ("DELETE", f"/api/moodboards/{b['id']}", None)):
        assert _do(client, "viewer", method, path, body).status_code == 403


# --- customers and projects ---------------------------------------------------------------------------------------------

def test_linking_a_project_needs_access_to_that_project(world):
    client, _ = world
    assert _do(client, "rep1", "POST", "/api/moodboards", {"name": "x", "project_id": "p1"}).status_code == 200
    assert _do(client, "rep1", "POST", "/api/moodboards", {"name": "x", "project_id": "p2"}).status_code == 404        # Rep Two's project (F22)
    assert _do(client, "noprojects", "POST", "/api/moodboards", {"name": "x", "project_id": "p1"}).status_code == 403   # no Projects grant at all
    assert _do(client, "boss", "POST", "/api/moodboards", {"name": "x", "project_id": "p2"}).status_code == 200
    assert _do(client, "rep1", "POST", "/api/moodboards", {"name": "x", "customer_id": "nope"}).status_code == 404
    assert _do(client, "rep1", "POST", "/api/moodboards", {"name": "x", "customer_id": "c2", "project_id": "p1"}).status_code == 400
    both = _do(client, "rep1", "POST", "/api/moodboards", {"name": "x", "project_id": "p1"}).json()
    assert both["customer_id"] == "c1" and both["customer_name"] == "Test Customer One"           # the customer follows the project


def test_a_reader_who_cannot_open_the_project_sees_no_project_details(world):
    client, _ = world
    b = _board(client, "boss", project_id="p2")
    seen = _do(client, "mgr", "GET", f"/api/moodboards/{b['id']}").json()                     # mgr has no Projects grant
    assert seen["project_restricted"] is True and seen["project_no"] == "" and seen["project_name"] == ""
    admin = _do(client, "boss", "GET", f"/api/moodboards/{b['id']}").json()
    assert admin["project_no"] == "P-2" and not admin.get("project_restricted")
    # re-linking and filtering work for the owner
    mine = _board(client, "rep1")
    r = _do(client, "rep1", "PUT", f"/api/moodboards/{mine['id']}", {"project_id": "p1", "expected_revision": 1})
    assert r.status_code == 200 and r.json()["project_no"] == "P-1"
    assert [x["id"] for x in _do(client, "rep1", "GET", "/api/moodboards?project_id=p1").json()] == [mine["id"]]
    cleared = _do(client, "rep1", "PUT", f"/api/moodboards/{mine['id']}", {"project_id": "", "expected_revision": 2}).json()
    assert cleared["project_id"] == "" and cleared["project_no"] == ""


# --- the PDF ---------------------------------------------------------------------------------------------------------------

def _pdf_text(content: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(content)).pages)


def _pdf_board(client):
    b = _board(client, "rep1", customer_id="c1", project_id="p1", notes="Warm palette please")
    _add(client, b["id"], "MV-0001", variant={"finish": "Matt", "colour": "Natural"}, note="Over the rug")
    _add(client, b["id"], "MV-0002")
    _add(client, b["id"], "MV-0003")
    _add(client, b["id"], "MV-0005")                                             # pictures that cannot be read
    _add(client, b["id"], "ST-1")
    return b


def test_the_pdf_is_branded_complete_and_free_of_private_data(world):
    client, _ = world
    b = _pdf_board(client)
    r = _do(client, "rep1", "GET", f"/api/moodboards/{b['id']}/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF"
    assert "attachment" in r.headers["content-disposition"] and r.headers["cache-control"] == "no-store"
    text = _pdf_text(r.content)
    for needle in ("Living room", "P-1", "Villa One", "Test Customer One", "Oak Dining Table", "MV-0001", "Finish: Matt",
                   "Colour: Natural", "Over the rug", "Warm palette please", "1800", "Sliding Window 3 Track", "revision 6",
                   "page 2 of 3", "page 3 of 3"):
        assert needle in text, f"{needle!r} missing from the PDF"
    assert "Picture not available" in text                                       # the unreadable pictures degrade, the PDF still builds
    assert "estimator" in text                                                   # the D&W selection says it is indicative
    for secret in (str(int(SECRET_COST)), SECRET_VENDOR, "VEN-9", "SUP-77", "margin", "Indicative price", "31,200"):
        assert secret not in text, f"{secret!r} printed"


def test_prices_print_only_when_asked_switched_on_and_permitted(world):
    client, _ = world
    b = _pdf_board(client)
    has_price = lambda who, qs: "31,200" in _pdf_text(_do(client, who, "GET", f"/api/moodboards/{b['id']}/pdf{qs}").content)   # noqa: E731
    assert not has_price("boss", "?prices=true")                                  # the company has not switched prices on
    _do(client, "boss", "PUT", "/api/studio/config", {"show_prices": True})
    assert has_price("boss", "?prices=true") and has_price("mgr", "?prices=true")
    assert not has_price("boss", "") and not has_price("boss", "?prices=false")  # off unless asked for
    _do(client, "boss", "PUT", f"/api/moodboards/{b['id']}", {"expected_revision": 6, "status": "Final"})
    text = _pdf_text(_do(client, "boss", "GET", f"/api/moodboards/{b['id']}/pdf?prices=true").content)
    assert "Indicative price" in text and str(int(SECRET_COST)) not in text and SECRET_VENDOR not in text


def test_an_empty_board_still_makes_a_pdf_and_the_export_is_logged(world):
    client, db = world
    b = _board(client)
    r = _do(client, "rep1", "GET", f"/api/moodboards/{b['id']}/pdf")
    assert r.status_code == 200 and "no selections yet" in _pdf_text(r.content)
    assert asyncio.run(db.activities.count_documents({"entity": "moodboard", "entity_id": b["id"], "action": "export"})) == 1


def test_the_logo_is_drawn_in_proportion_and_pictures_are_fitted_not_stretched():
    # studio.render_pdf draws the brand logo with width = logo_w * h / logo_h and pictures through catalogue_pdf._fit,
    # which scales by min(w/iw, h/ih): neither can distort. Pin the helper's behaviour on a wide and a tall picture.
    import catalogue_pdf as cpdf

    class Canvas:
        def drawImage(self, reader, x, y, width, height, mask=None):
            self.box = (width, height)

    class Reader:
        def __init__(self, w, h):
            self.size = (w, h)

        def getSize(self):
            return self.size

    for w, h in ((900, 300), (300, 900), (100, 100)):
        c = Canvas()
        cpdf._fit(c, Reader(w, h), 0, 0, 200, 150)
        assert abs(c.box[0] / c.box[1] - w / h) < 1e-6 and c.box[0] <= 200 + 1e-6 and c.box[1] <= 150 + 1e-6


# --- the other company ----------------------------------------------------------------------------------------------------

def test_another_company_cannot_use_a_product_code_or_a_board_of_ours(world):
    client, _ = world
    theirs = _do(client, "outsider", "POST", "/api/moodboards", {"name": "Theirs"}).json()
    r = _do(client, "outsider", "POST", f"/api/moodboards/{theirs['id']}/items", {"sku": "MV-0001"})
    assert r.status_code == 404                                                  # our catalogue is not theirs
    assert _do(client, "outsider", "GET", "/api/studio/products/MV-0001").status_code == 404
    mine = _board(client, "rep1")
    assert _do(client, "outsider", "POST", f"/api/moodboards/{mine['id']}/items", {"sku": "MV-0001"}).status_code == 404
