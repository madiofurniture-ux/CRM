"""Automatic stock codes (docs/STOCK_SKU.md): a new stock item saved without a SKU gets the next code in its
division's series (Business Settings → Divisions → SKU prefix), handed out once; typed codes and existing codes are
kept as they are. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}


# ── the series rules (no database) ──
def test_series_follows_how_the_company_writes_the_prefix():
    assert lc.sku_series("MF", ["MF-0643", "MF-0012", "MFX-0900", "MF-0643-R1", "AB-9999"]) == ("MF-", 4, 643)
    assert lc.sku_series("map", ["MAP0007", "MAP0012"]) == ("MAP", 4, 12)       # no separator kept
    assert lc.sku_series("DW", []) == ("DW-", 4, 0)                             # nothing yet: DW-0001 next
    assert lc.sku_series("MF", ["MF-12", "MF-13", "MF-0014"]) == ("MF-", 2, 14)  # the width used most


def test_next_code_skips_what_is_taken_and_never_goes_back():
    assert lc.next_sku("MF", ["MF-0643", "mf-0644"]) == "MF-0645"
    assert lc.next_sku("MF", ["MF-0643"], after=700) == "MF-0701"      # the counter had moved further already
    assert lc.next_sku("DW", []) == "DW-0001"
    assert lc.next_sku("MF", ["MF-9999"]) == "MF-10000"                 # wider once the series runs out


def test_prefix_is_cleaned_and_bad_ones_refused():
    assert lc.clean_sku_prefix(" mf- ") == "MF"
    assert lc.clean_sku_prefix("D&W") == "D&W"
    for bad in ("", "9X", "TOOLONGPREFIX1", "A.B"):
        assert lc.clean_sku_prefix(bad) == ""
    with pytest.raises(ValueError):
        lc.sku_series("", [])


def test_unusable_division_prefixes_are_named():
    divs = [{"name": "Madio Furniture", "custom_sku_prefix": "MF"}, {"name": "Madio Doors & Windows", "custom_sku_prefix": "9DW"},
            {"name": "MAP", "custom_sku_prefix": ""}, {"name": "Lucente", "custom_sku_prefix": "LUCENTEKITCHENS"}]
    bad = lc.sku_prefix_problems(divs)
    assert len(bad) == 2 and '"9DW"' in bad[0] and "Madio Doors & Windows" in bad[0] and "Lucente" in bad[1]
    assert lc.division_sku_setting(divs, "Madio Doors & Windows") == "9DW"
    assert lc.division_sku_prefix(divs, "Madio Doors & Windows") == ""


def test_division_prefix_is_found_by_slug_id_or_name():
    divs = [{"id": "dw", "name": "Madio Doors & Windows", "slug": "D&W", "custom_sku_prefix": "dw"},
            {"id": "furniture", "name": "Madio Furniture", "slug": "Furniture", "custom_sku_prefix": ""}]
    assert lc.division_sku_prefix(divs, "d&w") == "DW"
    assert lc.division_sku_prefix(divs, "dw") == "DW"
    assert lc.division_sku_prefix(divs, "Madio Doors & Windows") == "DW"
    assert lc.division_sku_prefix(divs, "Furniture") == ""                  # no prefix set
    assert lc.division_sku_prefix(divs, "") == ""


# ── through the API ──
@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_sku"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "MF-0643", "name": "ZZ Sofa", "qty": 1, "division": "Furniture"},
            {"id": "i2", "tenant_id": T, "sku": "MF-0012", "name": "ZZ Chair", "qty": 1, "division": "Furniture"},
            {"id": "x1", "tenant_id": "othercorp", "sku": "MF-0900", "name": "OC Sofa", "qty": 1}])
        await db.virtual_items.insert_one({"id": "v1", "tenant_id": T, "sku": "MF-0650", "name": "ZZ Catalogue bed"})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _new(client, headers=ADMIN, **extra):
    body = {"name": "ZZ New item", "vendor_code": "V-1", "qty": 0, **extra}
    return client.post("/api/inventory", headers=headers, json=body)


def test_a_new_item_without_a_code_gets_the_next_in_its_division(api):
    client, db = api
    r = _new(client, division="Furniture")
    assert r.status_code == 200, r.text
    assert r.json()["sku"] == "MF-0651"                 # past MF-0643 and the Virtual Catalogue's MF-0650
    assert _new(client, division="Furniture", sku="  ").json()["sku"] == "MF-0652"
    assert _new(client, division="D&W").json()["sku"] == "DW-0001"
    assert _new(client, division="MAP").json()["sku"] == "MAP-0001"
    assert _new(client).json()["sku"] == "MF-0653"      # no division: carries on the company's main series
    other = _new(client, headers=OTHER, division="Furniture").json()["sku"]
    assert other == "MF-0901"                           # another company's codes and counter are its own


def test_a_typed_code_is_kept_and_a_taken_one_refused(api):
    client, db = api
    r = _new(client, division="Furniture", sku="SOFA-A1")
    assert r.status_code == 200 and r.json()["sku"] == "SOFA-A1"
    r = _new(client, division="Furniture", sku="mf-0643")
    assert r.status_code == 400 and "already exists" in r.json()["detail"]
    # A code typed ahead of the series is never handed out again.
    assert _new(client, division="Furniture", sku="MF-0700").status_code == 200
    assert _new(client, division="Furniture").json()["sku"] == "MF-0701"


def test_editing_an_item_never_changes_its_code(api):
    client, db = api
    r = client.put("/api/inventory/i1", headers=ADMIN, json={"name": "ZZ Sofa renamed", "division": "D&W"})
    assert r.status_code == 200, r.text
    saved = asyncio.run(db.inventory.find_one({"id": "i1"}))
    assert saved["sku"] == "MF-0643" and saved["name"] == "ZZ Sofa renamed"
    assert client.put("/api/inventory/i1", headers=ADMIN, json={"sku": ""}).status_code == 400


def test_the_form_preview_hands_nothing_out(api):
    client, db = api
    first = client.get("/api/inventory/next-sku?division=Furniture", headers=ADMIN).json()
    again = client.get("/api/inventory/next-sku?division=Furniture", headers=ADMIN).json()
    assert first == again == {"sku": "MF-0651", "prefix": "MF"}
    assert client.get("/api/inventory/next-sku?division=D%26W", headers=ADMIN).json()["sku"] == "DW-0001"
    assert _new(client, division="Furniture").json()["sku"] == "MF-0651"
    assert client.get("/api/inventory/next-sku?division=Furniture", headers=ADMIN).json()["sku"] == "MF-0652"


def test_the_division_prefix_set_in_business_settings_is_used(api):
    client, db = api
    profile = client.get("/api/settings/business-profile", headers=ADMIN).json()
    for d in profile["divisions"]:
        if d["slug"] == "D&W":
            d["custom_sku_prefix"] = "MDW"
    asyncio.run(db.business_profiles.update_one({"tenant_id": T}, {"$set": {"divisions": profile["divisions"]}}))
    assert _new(client, division="D&W").json()["sku"] == "MDW-0001"


def test_items_saved_together_never_share_a_code(api):
    client, db = api

    async def many():
        user = {"id": "a1", "tenant_id": T, "role": "admin", "name": "Boss"}
        return await asyncio.gather(*[server._next_item_sku("Furniture", user) for _ in range(8)])

    codes = asyncio.run(many())
    assert len(set(codes)) == 8 and min(codes) == "MF-0651"


def test_a_typed_code_and_the_same_automatic_code_saved_at_once_never_both_land(api):
    client, db = api
    me = {"id": "a1", "tenant_id": T, "role": "admin", "name": "Boss"}
    someone = {"id": "s9", "tenant_id": T, "role": "admin", "name": "Other"}
    # Someone typed MF-0651 (the code the form showed) and their save is still on its way to the database.
    assert server._hold_sku("MF-0651", someone)
    # A blank save at that moment (anyone's, theirs too) skips the held code.
    assert asyncio.run(server._next_item_sku("Furniture", someone)) == "MF-0652"
    # The other way round: an automatic code being saved can't be typed by someone else meanwhile.
    r = _new(client, division="Furniture", sku="MF-0652")
    assert r.status_code == 400 and "being given to another item" in r.json()["detail"]
    # Once the item is written its code is let go, and the database check takes over.
    server._release_sku("MF-0652", someone)
    assert _new(client, division="Furniture", sku="MF-0652").status_code == 200
    assert server._SKU_HOLDS[T].get("mf-0652") is None
    # The same person saving again after a refused save takes their own hold over.
    assert server._hold_sku("SOFA-Z9", me) and server._hold_sku("SOFA-Z9", me)
    assert not server._hold_sku("SOFA-Z9", someone)


def test_a_prefix_no_code_can_start_with_is_refused_not_ignored(api):
    client, db = api
    profile = client.get("/api/settings/business-profile", headers=ADMIN).json()
    divisions = [dict(d, custom_sku_prefix="9DW") if d["slug"] == "D&W" else d for d in profile["divisions"]]
    r = client.put("/api/settings/business-profile", headers=ADMIN,
                   json={"divisions": divisions, "division_label": "Division"})
    assert r.status_code == 400 and '"9DW"' in r.json()["detail"]
    # One saved earlier (before this check) stops the automatic code with a message, never a code from another series.
    asyncio.run(db.business_profiles.update_one({"tenant_id": T}, {"$set": {"divisions": divisions}}))
    r = _new(client, division="D&W")
    assert r.status_code == 400 and "Business Settings" in r.json()["detail"]
    assert _new(client, division="D&W", sku="DW-0100").status_code == 200        # a typed code still saves
