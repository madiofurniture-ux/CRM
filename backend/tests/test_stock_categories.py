"""Stock categories (stock_categories.py, docs/STOCK_CATEGORIES.md): what a name suggests, which items want a look,
and the admin's bulk fix that also brings the category list in step. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import stock_categories as sc  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
STAFF = {"Authorization": "Bearer " + auth.create_token("s1", "staff", "sales")}


@pytest.mark.parametrize("name,expected", [
    ("SOFA SET ES0500 3 STR", "Sofas"), ("L shape recliner sofa", "Recliners"), ("DINING CHAIR CH763 GREY", "Dining Chairs"),
    ("Dining table 8 seater", "Dining Tables"), ("FANCY CHAIR F2276", "Chairs"), ("Coffee table marble", "Coffee Tables"),
    ("End Table", "Side Tables"), ("BED GC2216 KING SIZE", "Beds"), ("POUF C017 BROWN", "Benches & Ottomans"),
    ("CABINET BCBG258", "Cabinets & Storage"), ("Ficus Microcarpa", "Decor & Accessories"), ("Round mirror", "Dressers & Mirrors"),
    ("Marmarino Naturale 20 kg", sc.MAP_CATEGORY), ("ZZ-4471", ""), ("", ""),
])
def test_what_a_name_suggests(name, expected):
    assert sc.suggest(name) == expected


def test_division_decides_for_map_and_dw():
    assert sc.suggest("Oyester Silver 1 kg", "MAP") == sc.MAP_CATEGORY
    assert sc.suggest("Sliding 3 track", "D&W") == sc.DW_CATEGORY
    assert sc.suggest("Bedside table", "Furniture") == "Side Tables"      # "bed" alone would have said Beds


@pytest.mark.parametrize("name,expected", [
    ("Table Lamp (iron + fabric)", "Lighting"), ("Dinning Chair", "Dining Chairs"), ("Bedside table", "Side Tables"),
    ("1.5EL1U The console will have cupholder, wireless charger", "Sofas"), ("Console Table", "Console Tables"),
])
def test_names_that_used_to_be_misread(name, expected):
    assert sc.suggest(name) == expected


def test_a_companys_own_names_are_kept():
    in_use = {"Sofa Sets": 210, "Decor": 113, "Artifacts": 85, "Dining": 54, "Lights": 54}
    assert sc.own_name("Sofas", in_use) == "Sofa Sets"            # not renamed to the standard word
    assert sc.own_name("Lighting", in_use) == "Lights"
    assert sc.own_name("Dining Chairs", in_use) == "Dining"
    assert sc.own_name("Decor & Accessories", in_use) == "Decor"  # the one most of the stock is under
    assert sc.own_name("Beds", in_use) == "Beds"                  # nothing of its own: the standard name
    assert sc.acceptable("Sofa Sets", "Sofas") and sc.acceptable("Dining", "Dining Tables") and sc.acceptable("Side Tables", "Tables")
    assert not sc.acceptable("Sofa Sets", "Beds") and not sc.acceptable("Decor", "Dining Chairs")


def test_only_misfiled_items_are_listed():
    items = [{"id": "1", "name": "ZZ Sofa 3 str", "category": "Sofa Sets"}, {"id": "2", "name": "BED king", "category": "Sofa Sets"},
             {"id": "3", "name": "Table lamp", "category": "Lights"}, {"id": "4", "name": "DINING CHAIR", "category": "Decor"},
             {"id": "5", "name": "ZZ-99", "category": "Decor"}, {"id": "6", "name": "Dining table", "category": "Dining"}]
    rows = sc.review(items, ["Sofa Sets", "Lights", "Decor", "Dining"])
    assert [(r["id"], r["why"], r["suggested"]) for r in rows] == [
        ("2", "the name reads as Beds", "Beds"), ("4", "the name reads as Dining Chairs", "Dining")]


def test_which_items_want_a_look():
    known = ["Sofas", "Chairs"]
    assert sc.needs_review({"category": "", "model_no": "X"}, known) == "no category"
    assert sc.needs_review({"category": "Milano", "model_no": "MILANO"}, known) == "model name used as the category"
    assert sc.needs_review({"category": "Loungers", "model_no": "L-1"}, known) == "not in the category list"
    assert sc.needs_review({"category": "sofas", "model_no": "S-1"}, known) == ""


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_categories"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "staff", "name": "Staff", "role": "sales"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "ZZ-1", "name": "ZZ Sofa 3 seater", "model_no": "S-100", "category": "", "division": "Furniture", "qty": 2, "mrp": 100},
            {"id": "i2", "tenant_id": T, "sku": "ZZ-2", "name": "ZZ Dining chair", "model_no": "Milano", "category": "Milano", "division": "Furniture", "qty": 6},
            {"id": "i3", "tenant_id": T, "sku": "ZZ-3", "name": "ZZ Accent chair", "model_no": "C-9", "category": "Chairs", "division": "Furniture", "qty": 1},
            {"id": "i4", "tenant_id": T, "sku": "ZZ-4", "name": "ZZ-4471", "model_no": "", "category": "", "division": "Furniture", "qty": 1},
            {"id": "x1", "tenant_id": "othercorp", "sku": "OC-1", "name": "OC Sofa", "category": "", "division": "Furniture", "qty": 1}])
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def test_review_lists_only_what_wants_a_look(api):
    client, db = api
    r = client.get("/api/inventory/categories/review", headers=ADMIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 4
    assert [(x["sku"], x["why"], x["suggested"]) for x in body["rows"]] == [
        ("ZZ-1", "no category", "Sofas"), ("ZZ-2", "model name used as the category", "Dining Chairs"),
        ("ZZ-4", "no category", "")]
    assert body["with_suggestion"] == 2
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["category"] == ""        # a review changes nothing


def test_apply_sets_categories_and_tidies_the_list(api):
    client, db = api
    r = client.post("/api/inventory/categories/apply", headers=ADMIN, json={"changes": [
        {"id": "i1", "category": "sofas"}, {"id": "i2", "category": "Dining Chairs"}, {"id": "i4", "category": "ZZ Odds"}]})
    assert r.status_code == 200, r.text
    assert r.json()["changed"] == 3
    got = {d["id"]: d for d in asyncio.run(db.inventory.find({"tenant_id": T}).to_list(10))}
    assert got["i1"]["category"] == "Sofas"                                # the standard spelling, not as typed
    assert got["i1"]["qty"] == 2 and got["i1"]["mrp"] == 100               # only the category moved
    assert got["i2"]["category"] == "Dining Chairs" and got["i4"]["category"] == "ZZ Odds"
    values = client.get("/api/picklists", headers=ADMIN).json()["inventory_categories"]["values"]
    assert "ZZ Odds" in values and "Sofas" in values and "Beds" in values   # in use, plus the standard ones on offer
    assert "Milano" not in values                                          # no item uses the model name any more
    assert client.get("/api/inventory/categories/review", headers=ADMIN).json()["rows"] == []


def test_a_blank_category_or_an_unknown_item_saves_nothing(api):
    client, db = api
    assert client.post("/api/inventory/categories/apply", headers=ADMIN,
                       json={"changes": [{"id": "i1", "category": "Sofas"}, {"id": "i2", "category": " "}]}).status_code == 400
    assert client.post("/api/inventory/categories/apply", headers=ADMIN,
                       json={"changes": [{"id": "i1", "category": "Sofas"}, {"id": "nope", "category": "Sofas"}]}).status_code == 400
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["category"] == ""


def test_another_company_and_non_admins_are_kept_out(api):
    client, db = api
    assert [x["sku"] for x in client.get("/api/inventory/categories/review", headers=OTHER).json()["rows"]] == ["OC-1"]
    assert client.post("/api/inventory/categories/apply", headers=OTHER,
                       json={"changes": [{"id": "i1", "category": "Sofas"}]}).status_code == 400
    assert asyncio.run(db.inventory.find_one({"id": "i1"}))["category"] == ""
    assert client.get("/api/inventory/categories/review", headers=STAFF).status_code == 403
    assert client.post("/api/inventory/categories/apply", headers=STAFF,
                       json={"changes": [{"id": "i1", "category": "Sofas"}]}).status_code == 403


def test_an_item_already_where_its_name_says_is_not_listed_again():
    """A category that is also the model number, on an item whose name agrees with it: nothing to change."""
    items = [{"id": "1", "name": "ZZ Sofa 3 str", "model_no": "Sofas", "category": "Sofas"},
             {"id": "2", "name": "ZZ Sofa corner", "model_no": "S-2", "category": "Sofas"}]
    assert sc.review(items, ["Sofas"]) == []


def test_an_item_with_no_category_takes_its_vendors_usual_one():
    filed = [{"id": f"f{i}", "name": f"ZZ piece {i}", "model_no": f"M{i}", "category": "Decor", "vendor_id": "v5"} for i in range(4)]
    items = [*filed,
             {"id": "n1", "name": "ZZ Cook skate board", "model_no": "K1", "category": "", "vendor_id": "v5"},
             {"id": "n2", "name": "ZZ Thing", "model_no": "K2", "category": "", "vendor_id": "v9"},
             {"id": "n3", "name": "ZZ Bed king", "model_no": "K3", "category": "", "vendor_id": "v5"}]
    rows = {r["id"]: r for r in sc.review(items, ["Decor"])}
    assert (rows["n1"]["suggested"], rows["n1"]["basis"]) == ("Decor", "vendor")
    assert (rows["n2"]["suggested"], rows["n2"]["basis"]) == ("", "")            # that vendor has nothing filed
    assert (rows["n3"]["suggested"], rows["n3"]["basis"]) == ("Beds", "name")    # the name wins over the vendor


def test_a_vendor_with_mixed_stock_suggests_nothing():
    items = [{"id": "a", "name": "ZZ a", "category": "Decor", "vendor_id": "v1"}, {"id": "b", "name": "ZZ b", "category": "Lights", "vendor_id": "v1"},
             {"id": "c", "name": "ZZ c", "category": "Rugs", "vendor_id": "v1"}, {"id": "n", "name": "ZZ n", "category": "", "vendor_id": "v1"}]
    assert [r["suggested"] for r in sc.review(items, ["Decor", "Lights", "Rugs"])] == [""]
