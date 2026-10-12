"""Architect Studio slice 4: structured attributes and filters, picture management, datasheets, storage rules.

HTTP-level, real app, in-memory database, synthetic products only. Covers legacy products with no attributes, validation
(controlled lists, per-division keys, units), filter correctness and division-specific facets, picture upload / order /
primary / alt text / delete with real-content validation, datasheet upload / replace / download / delete with audience and
path-safety rules, cross-company isolation, refusal when storage would not survive a restart, and that none of it can alter
an existing quotation or leak a landing cost."""
import asyncio
import base64
import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import storage  # noqa: E402
import studio_catalogue as sc  # noqa: E402
from test_architect_studio import (  # noqa: E402,F401
    NOW, OTHER, SECRET_COST, SECRET_VENDOR, TENANT, WHO, _add, _board, _do, _user, auth, grant, world,
)

STRICT_ROLES = True
WHO.update({"curator": ("cur", "user"), "nodocs": ("nd", "user")})
LEAKS = (SECRET_VENDOR, "VEN-9", "SUP-77", "12345.0", "match_key")


@pytest.fixture()
def cat(world, tmp_path, monkeypatch):
    client, db = world
    monkeypatch.setattr(storage, "BACKEND_DIR", tmp_path)
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path / "uploads")
    for k in ("RENDER", "REQUIRE_PERSISTENT_STORAGE", "STORAGE_BACKEND", "STORAGE_LOCAL_IS_PERSISTENT"):
        monkeypatch.delenv(k, raising=False)
    asyncio.run(db.users.insert_many([
        _user("cur", "curator", role_id="r-cur", can_view_cost=True, name="Curator"),
        _user("nd", "nodocs", role_id="r-nd", can_view_cost=True, name="No Docs"),
    ]))
    asyncio.run(db.roles.insert_many([
        {"id": "r-cur", "tenant_id": TENANT, "name": "Curator", "permissions": [grant("quotes", "view", "create", "edit"),
                                                                                grant("documents", "view", "create", "edit", "delete")]},
        {"id": "r-nd", "tenant_id": TENANT, "name": "No docs", "permissions": [grant("quotes", "view", "create", "edit")]},
    ]))
    # the same code in ANOTHER company must never be touched by this company's people
    asyncio.run(db.virtual_items.insert_one({"id": "o1", "tenant_id": OTHER, "sku": "MV-0001", "name": "Other Co Table", "division": "Furniture",
                                             "category": "Dining", "status": "Active", "images": [], "thumb": "", "attributes": {"room": "Secret Room"}}))
    return client, db


def raw_image(fmt="PNG", size=(120, 80), colour=(30, 120, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, fmt)
    return buf.getvalue()


PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def _send(client, who, method, path, files=None, data=None):
    uid, role = WHO[who]
    headers = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, path, headers=headers, files=files, data=data)


def _img(client, sku, who="curator", data=None, name="a.png", content=None, ctype="image/png"):
    return _send(client, who, "POST", f"/api/studio/products/{sku}/images",
                 files={"file": (name, content if content is not None else raw_image(), ctype)}, data=data or {})


def _attrs(client, sku, attrs, who="curator"):
    return _do(client, who, "PUT", f"/api/studio/products/{sku}/attributes", {"attributes": attrs})


def _doc(client, sku, who="curator", name="spec.pdf", content=PDF, ctype="application/pdf", **data):
    return _send(client, who, "POST", f"/api/studio/products/{sku}/datasheets", files={"file": (name, content, ctype)},
                 data={"title": "Spec sheet", "doc_type": "Datasheet", "revision": "A", **data})


def _detail(client, sku, who="rep1"):
    r = _do(client, who, "GET", f"/api/studio/products/{sku}")
    assert r.status_code == 200, r.text
    return r.json()


def _row(db, sku, tenant=TENANT):
    return asyncio.run(db.virtual_items.find_one({"sku": sku, "tenant_id": tenant}, {"_id": 0}))


# ── legacy products ──────────────────────────────────────────────────────────────────────────────────

def test_products_with_no_attributes_still_load_and_simply_do_not_match_a_filter(cat):
    client, db = cat
    d = _detail(client, "MV-0001")
    assert d["attributes"] == {} and d["datasheets"] == [] and len(d["images"]) == 2
    assert [i["alt"] for i in d["image_info"]] == ["Oak Dining Table"] * 2 and not any(i["has_alt"] for i in d["image_info"])
    assert d["image_info"][0]["primary"] is True and d["image_rev"] == 0
    r = _do(client, "rep1", "GET", "/api/studio/products?division=Furniture").json()
    assert r["total"] == 2 and r["facets"]["attributes"] == {} and r["facets"]["ranges"] == {}
    none = _do(client, "rep1", "GET", "/api/studio/products?division=Furniture&room=Living%20Room").json()
    assert none["total"] == 0 and none["items"] == []
    assert _do(client, "rep1", "GET", "/api/studio/products").json()["facets"]["attributes"] == {}      # no division: no attribute filters


# ── attributes: validation ───────────────────────────────────────────────────────────────────────────

def test_attribute_validation_is_division_aware(cat):
    client, db = cat
    ok = _attrs(client, "MV-0001", {"room": "Dining", "material": ["Oak", "oak", "Steel"], "width_mm": 1800, "height_mm": "750.04"})
    assert ok.status_code == 200 and ok.json()["attributes"] == {"room": "Dining", "material": ["Oak", "Steel"], "width_mm": 1800.0, "height_mm": 750.0}
    for bad, why in (({"series": "X"}, "series is D&W"), ({"nonsense": 1}, "unknown"), ({"width_mm": 5}, "too small"), ({"width_mm": 99999}, "too big"),
                     ({"width_mm": "wide"}, "not a number"), ({"material": [f"m{i}" for i in range(9)]}, "too many values")):
        assert _attrs(client, "MV-0001", bad).status_code == 400, (bad, why)
    assert _attrs(client, "MV-0001", {"style": "x" * 200}).json()["attributes"]["style"] == "x" * 60          # trimmed, not stored unbounded
    _attrs(client, "MV-0001", {"style": ""})
    assert _attrs(client, "MV-0003", {"sample_available": "yes"}).status_code == 400              # a real Yes/No only
    assert _attrs(client, "MV-0003", {"colour_code": "AL <script>"}).status_code == 400
    assert _attrs(client, "MV-0003", {"finish_type": "Cimento - WS", "sample_available": True, "colour_code": "AL-104", "application": ["Interior"]}).status_code == 200
    assert _attrs(client, "MV-0002", {"configuration": "Sliding Door"}).status_code == 400
    ok = _attrs(client, "MV-0002", {"configuration": "sliding", "series": "Madio Core 40"})
    assert ok.status_code == 200 and ok.json()["attributes"]["configuration"] == "Sliding"
    assert _attrs(client, "MV-0002", {"sample_available": True}).status_code == 400                # a MAP attribute on a D&W product
    # clearing, and a clear that leaves the others alone
    r = _attrs(client, "MV-0001", {"room": "", "material": []})
    assert "room" not in r.json()["attributes"] and r.json()["attributes"]["width_mm"] == 1800.0
    assert _attrs(client, "MV-0001", {"x": 1}).status_code == 400 and _attrs(client, "MV-0001", ["room"]).status_code == 400


def test_controlled_lists_come_from_the_companys_own_picklists_and_free_text_keeps_one_spelling(cat):
    client, db = cat
    assert _attrs(client, "MV-0001", {"room": "Study"}).status_code == 200                       # no list yet: anything is accepted
    r = _do(client, "boss", "PUT", "/api/picklists/studio_rooms", {"values": ["Living Room", "Dining"]})
    assert r.status_code == 200
    bad = _attrs(client, "MV-0005", {"room": "Garage"})
    assert bad.status_code == 400 and "Master Data" in bad.json()["detail"]
    assert _attrs(client, "MV-0005", {"room": "living room"}).json()["attributes"]["room"] == "Living Room"          # the list's spelling
    cfg = _do(client, "rep1", "GET", "/api/studio/config").json()["attribute_schema"]
    room = next(f for f in cfg["Furniture"] if f["key"] == "room")
    assert room["choices"] == ["Living Room", "Dining"] and room["controlled"] is True
    assert next(f for f in cfg["Furniture"] if f["key"] == "style")["choices"] == [] and cfg["D&W"][1]["choices"] == list(sc.CONFIGURATIONS)
    assert _attrs(client, "MV-0001", {"style": "Mid-century"}).status_code == 200
    assert _attrs(client, "MV-0005", {"style": "mid-CENTURY"}).json()["attributes"]["style"] == "Mid-century"            # one spelling


# ── filters ──────────────────────────────────────────────────────────────────────────────────────────

def _seed_attrs(client):
    _attrs(client, "MV-0001", {"room": "Dining", "material": ["Oak"], "width_mm": 1800, "height_mm": 750, "colour": "Natural"})
    _attrs(client, "MV-0005", {"room": "Living Room", "material": ["Fabric", "Oak"], "width_mm": 2200, "colour": "Grey"})
    _attrs(client, "MV-0003", {"finish_type": "Cimento - WS", "sample_available": True, "colour_name": "Sand", "colour_code": "AL-104"})
    _attrs(client, "MV-0002", {"configuration": "Sliding", "series": "Madio Core 40", "width_mm": 1500, "height_mm": 1200})


def _ids(r):
    return sorted(p["sku"] for p in r["items"])


def test_filters_use_real_attributes_and_nothing_else(cat):
    client, _ = cat
    _seed_attrs(client)
    q = lambda s: _do(client, "rep1", "GET", "/api/studio/products?" + s).json()  # noqa: E731
    assert _ids(q("division=Furniture&room=Dining")) == ["MV-0001"]
    assert _ids(q("division=Furniture&material=Oak")) == ["MV-0001", "MV-0005"]                     # a value inside a list
    assert _ids(q("division=Furniture&room=Dining&room=Living%20Room")) == ["MV-0001", "MV-0005"]   # any of
    assert _ids(q("division=Furniture&material=Oak&colour=Grey")) == ["MV-0005"]                    # all filters together
    assert _ids(q("division=Furniture&width_min=2000")) == ["MV-0005"] and _ids(q("division=Furniture&width_max=2000")) == ["MV-0001"]
    assert _ids(q("division=Furniture&width_min=1800&width_max=2200&height_min=700")) == ["MV-0001"]   # a product with no height never matches a height filter
    assert _ids(q("division=MAP&finish_type=Cimento%20-%20WS")) == ["MV-0003"]
    assert _ids(q("division=MAP&sample_available=true")) == ["MV-0003"] and q("division=MAP&sample_available=false")["total"] == 0
    assert _ids(q("division=MAP&colour_code=AL-104")) == ["MV-0003"]
    assert _ids(q("division=D%26W&configuration=Sliding")) == ["MV-0002"]
    r = q("division=Furniture&material=Oak&page_size=1&page=2")
    assert r["total"] == 2 and r["pages"] == 2 and len(r["items"]) == 1
    # filters combine with search and category
    assert _ids(q("division=Furniture&material=Oak&q=sofa")) == ["MV-0005"] and q("division=Furniture&material=Oak&category=Dining")["total"] == 1


def test_filters_are_refused_when_they_do_not_belong_and_facets_are_per_division(cat):
    client, _ = cat
    _seed_attrs(client)
    q = lambda s: _do(client, "rep1", "GET", "/api/studio/products?" + s)  # noqa: E731
    assert q("room=Dining").status_code == 400                                                       # a division must be chosen first
    assert q("division=Furniture&configuration=Sliding").status_code == 400                          # a D&W filter on Furniture
    assert q("division=MAP&width_min=10").status_code == 400                                         # MAP has no size filter
    assert q("division=Furniture&width_min=abc").status_code == 400 and q("division=Furniture&bogus=1").status_code == 400
    assert q("division=Furniture&width_mm=10").status_code == 400
    f = q("division=Furniture").json()["facets"]
    assert set(f["attributes"]) == {"room", "material", "colour"} and f["attributes"]["material"] == {"Oak": 2, "Fabric": 1}
    assert f["ranges"] == {"width_mm": {"min": 1800.0, "max": 2200.0, "count": 2}, "height_mm": {"min": 750.0, "max": 750.0, "count": 1}}
    mp = q("division=MAP").json()["facets"]["attributes"]
    assert set(mp) == {"finish_type", "colour_name", "sample_available"} and mp["sample_available"] == {"Yes": 1}      # codes are not browsed
    dw = q("division=D%26W").json()["facets"]
    assert set(dw["attributes"]) == {"configuration", "series"} and "room" not in dw["attributes"]
    assert dw["attributes"]["configuration"] == {"Sliding": 1}                                       # only values that exist: nothing invented
    assert "Fixed" not in json.dumps(dw)


# ── pictures ─────────────────────────────────────────────────────────────────────────────────────────

def test_pictures_upload_order_primary_alt_text_and_delete(cat):
    client, db = cat
    a = _img(client, "MV-0003", data={"alt": "Sand sample", "caption": "Under daylight"})
    assert a.status_code == 200, a.text
    d = a.json()
    assert len(d["images"]) == 2 and d["image_rev"] == 1
    new_id = d["added_image_id"]
    info = {i["id"]: i for i in d["image_info"]}
    assert info[new_id]["alt"] == "Sand sample" and info[new_id]["caption"] == "Under daylight" and info[new_id]["primary"] is False
    assert d["images"][1].startswith("data:image/jpeg;base64,")                                      # re-encoded: metadata does not survive
    b = _img(client, "MV-0003", name="b.jpg", content=raw_image("JPEG", (200, 100), (200, 50, 50)), ctype="image/jpeg").json()
    third = b["added_image_id"]
    assert _img(client, "MV-0003", name="c.png").status_code == 409                                  # the same picture again: never two copies
    ids = [i["id"] for i in _detail(client, "MV-0003")["image_info"]]
    assert len(ids) == len(set(ids))
    # reorder, primary, edit text: one call
    rev = _detail(client, "MV-0003")["image_rev"]
    r = _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images",
            {"primary": third, "meta": {third: {"alt": "Terracotta swatch"}}, "expected_rev": rev})
    assert r.status_code == 200 and r.json()["image_info"][0]["id"] == third and r.json()["image_info"][0]["alt"] == "Terracotta swatch"
    row = _row(db, "MV-0003")
    assert row["thumb"] and row["images"][0] == r.json()["images"][0]                                 # the list thumbnail follows the primary
    order = [i["id"] for i in r.json()["image_info"]][::-1]
    r2 = _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"order": order})
    assert [i["id"] for i in r2.json()["image_info"]] == order
    assert next(i for i in r2.json()["image_info"] if i["id"] == third)["alt"] == "Terracotta swatch"      # the text travelled with its picture
    # delete: retry-safe, and the caption goes with the picture
    gone = _do(client, "curator", "DELETE", f"/api/studio/products/MV-0003/images/{third}")
    assert gone.status_code == 200 and gone.json()["removed"] is True and third not in [i["id"] for i in gone.json()["image_info"]]
    assert third not in (_row(db, "MV-0003").get("image_meta") or {})
    again = _do(client, "curator", "DELETE", f"/api/studio/products/MV-0003/images/{third}")
    assert again.status_code == 200 and again.json()["removed"] is False
    for pid in [i["id"] for i in again.json()["image_info"]]:
        _do(client, "curator", "DELETE", f"/api/studio/products/MV-0003/images/{pid}")
    empty = _detail(client, "MV-0003")
    assert empty["images"] == [] and empty["thumb"] == "" and _row(db, "MV-0003")["thumb"] == ""     # a product with no picture is fine


@pytest.mark.parametrize("name,content,ctype,why", [
    ("a.gif", raw_image("GIF"), "image/gif", "extension not allowed"),
    ("a.jpg", raw_image("PNG"), "image/png", "png bytes named jpg"),
    ("a.png", raw_image("PNG"), "image/jpeg", "declared type disagrees"),
    ("a.png", b"<html><script>alert(1)</script></html>", "image/png", "not a picture"),
    ("a.png", b"", "image/png", "empty"),
    ("a.png", b"\x89PNG\r\n\x1a\n" + b"broken", "image/png", "signature only, undecodable"),
    ("../../a.png", raw_image("PNG"), "image/png", "path in the name"),
    ("a.png.exe", raw_image("PNG"), "image/png", "double extension"),
    ("", raw_image("PNG"), "image/png", "no name"),
])
def test_picture_uploads_are_checked_by_extension_declared_type_and_real_content(cat, name, content, ctype, why):
    client, db = cat
    r = _img(client, "MV-0003", name=name, content=content, ctype=ctype)
    assert r.status_code in (400, 422), (why, r.status_code, r.text)
    assert _detail(client, "MV-0003")["image_rev"] == 0 and len(_detail(client, "MV-0003")["images"]) == 1


def test_picture_limits_size_pixels_and_count(cat):
    client, db = cat
    too_big = _img(client, "MV-0003", content=b"\x89PNG\r\n\x1a\n" + b"0" * (8 * 1024 * 1024 + 10))
    assert too_big.status_code == 400 and "too large" in too_big.text.lower()
    huge = raw_image("PNG", (8000, 8000))
    assert len(huge) < 8 * 1024 * 1024 and _img(client, "MV-0003", content=huge).status_code == 400            # a decompression bomb
    for n in range(sc.MAX_PRODUCT_IMAGES - 1):
        assert _img(client, "MV-0003", name=f"{n}.png", content=raw_image("PNG", (50 + n, 50), (n * 20, 5, 5))).status_code == 200
    full = _img(client, "MV-0003", name="x.png", content=raw_image("PNG", (300, 60), (1, 2, 3)))
    assert full.status_code == 400 and "up to" in full.json()["detail"]
    assert len(_detail(client, "MV-0003")["images"]) == sc.MAX_PRODUCT_IMAGES


def test_picture_changes_are_guarded_against_stale_and_unknown_state(cat):
    client, _ = cat
    d = _img(client, "MV-0003").json()
    ids = [i["id"] for i in d["image_info"]]
    stale = _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"primary": ids[1], "expected_rev": 0})
    assert stale.status_code == 409 and stale.json()["detail"]["image_rev"] == d["image_rev"]
    assert _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"order": ids[:1]}).status_code == 409        # a set that is not the current one
    assert _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"primary": "deadbeef0000"}).status_code == 400
    assert _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"meta": {"nope": {"alt": "x"}}}).status_code == 400
    assert _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"order": "abc"}).status_code == 400
    assert _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"expected_rev": "x"}).status_code == 400
    same = _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"order": ids, "expected_rev": d["image_rev"]})
    assert same.status_code == 200 and same.json()["image_rev"] == d["image_rev"]                                           # no change: no new revision
    long = _do(client, "curator", "PUT", "/api/studio/products/MV-0003/images", {"meta": {ids[0]: {"alt": "a" * 500, "caption": "c" * 500}}}).json()
    assert len(long["image_info"][0]["alt"]) == sc.ALT_MAX and len(long["image_info"][0]["caption"]) == sc.CAPTION_MAX


def test_two_people_changing_pictures_together_both_keep_their_change(cat, monkeypatch):
    client, db = cat
    real = type(db.virtual_items).update_one

    async def slow(self, *a, **k):
        await asyncio.sleep(0)
        return await real(self, *a, **k)

    monkeypatch.setattr(type(db.virtual_items), "update_one", slow)
    boss = {"id": "adm", "tenant_id": TENANT, "role": "admin", "name": "Boss"}
    cur = {"id": "cur", "tenant_id": TENANT, "role": "user", "role_id": "r-cur", "name": "Curator", "can_view_cost": True}

    class F:
        def __init__(self, name, data):
            self.filename, self.content_type, self._d = name, "image/png", data

        async def read(self, n=-1):
            return self._d

    async def both():
        return await asyncio.gather(
            server.studio_add_image("MV-0003", F("a.png", raw_image("PNG", (90, 60), (9, 9, 9))), "", "", user=boss),
            server.studio_add_image("MV-0003", F("b.png", raw_image("PNG", (80, 70), (99, 9, 9))), "", "", user=cur))

    asyncio.run(both())
    assert len(_row(db, "MV-0003")["images"]) == 3 and _row(db, "MV-0003")["image_rev"] == 2


def test_the_old_editor_and_the_new_routes_agree_on_the_same_pictures(cat):
    client, db = cat
    d = _img(client, "MV-0003", data={"alt": "kept"}).json()
    keep = d["images"]
    r = _do(client, "boss", "PUT", f"/api/virtual-items/{_row(db, 'MV-0003')['id']}", {"images": keep[:1]})
    assert r.status_code == 200
    after = _detail(client, "MV-0003")
    assert len(after["images"]) == 1 and after["image_rev"] == 2                    # the old route bumps the revision too
    assert not any(i["caption"] for i in after["image_info"])
    r = _do(client, "boss", "PUT", f"/api/virtual-items/{_row(db, 'MV-0003')['id']}", {"images": keep * 5})
    assert r.status_code == 400 and f"at most {sc.MAX_PRODUCT_IMAGES}" in r.text                     # the old editor now follows the product limit


# ── permissions and companies ─────────────────────────────────────────────────────────────────────────

def test_only_catalogue_managers_can_change_attributes_pictures_or_documents(cat):
    client, db = cat
    d = _img(client, "MV-0003").json()
    pid = d["image_info"][0]["id"]
    doc = _doc(client, "MV-0003").json()["datasheets"][0]["id"]
    before = _row(db, "MV-0003")
    for who in ("rep1", "mgr", "viewer", "leadsonly", "stockonly", "legacy"):
        expect = (403,)
        assert _attrs(client, "MV-0003", {"finish_type": "Hacked"}, who).status_code in expect, who
        assert _img(client, "MV-0003", who).status_code in expect, who
        assert _do(client, who, "PUT", "/api/studio/products/MV-0003/images", {"primary": pid}).status_code in expect, who
        assert _do(client, who, "DELETE", f"/api/studio/products/MV-0003/images/{pid}").status_code in expect, who
        assert _doc(client, "MV-0003", who).status_code in expect, who
        assert _send(client, who, "PUT", f"/api/studio/products/MV-0003/datasheets/{doc}", data={"title": "x"}).status_code in expect, who
        assert _do(client, who, "DELETE", f"/api/studio/products/MV-0003/datasheets/{doc}").status_code in expect, who
    assert _row(db, "MV-0003") == before
    # a landing-price holder without the Documents grant may manage pictures but not documents
    assert _img(client, "MV-0003", "nodocs", name="z.png", content=raw_image("PNG", (33, 44), (3, 4, 5))).status_code == 200
    assert _doc(client, "MV-0003", "nodocs").status_code == 403
    assert _do(client, "nodocs", "DELETE", f"/api/studio/products/MV-0003/datasheets/{doc}").status_code == 403
    cfg = lambda w: _do(client, w, "GET", "/api/studio/config").json()  # noqa: E731
    assert cfg("curator")["can_manage"] and cfg("curator")["can_manage_documents"] and cfg("nodocs")["can_manage"] and not cfg("nodocs")["can_manage_documents"]
    assert not cfg("rep1")["can_manage"] and not cfg("rep1")["can_manage_documents"]


def test_another_company_can_neither_see_nor_change_this_companys_catalogue(cat):
    client, db = cat
    d = _img(client, "MV-0003").json()
    pid = d["image_info"][0]["id"]
    doc = _doc(client, "MV-0003").json()["datasheets"][0]["id"]
    assert _do(client, "outsider", "GET", "/api/studio/products/MV-0003").status_code == 404
    assert _attrs(client, "MV-0003", {"finish_type": "Hacked"}, "outsider").status_code == 404
    assert _img(client, "MV-0003", "outsider").status_code == 404
    assert _do(client, "outsider", "DELETE", f"/api/studio/products/MV-0003/images/{pid}").status_code == 404
    assert _do(client, "outsider", "GET", f"/api/studio/products/MV-0003/datasheets/{doc}/file").status_code == 404
    assert _doc(client, "MV-0003", "outsider").status_code == 404
    # the same code in their own company is the only thing they reach
    r = _attrs(client, "MV-0001", {"room": "Their Room"}, "outsider")
    assert r.status_code == 200 and r.json()["name"] == "Other Co Table" and r.json()["attributes"]["room"] == "Their Room"
    assert _row(db, "MV-0001").get("attributes") in (None, {}) and _row(db, "MV-0001", OTHER)["attributes"]["room"] == "Their Room"
    assert _do(client, "outsider", "GET", "/api/studio/products?division=Furniture&room=Their%20Room").json()["total"] == 1
    assert _do(client, "rep1", "GET", "/api/studio/products?division=Furniture&room=Their%20Room").json()["total"] == 0


# ── datasheets ───────────────────────────────────────────────────────────────────────────────────────

def test_a_datasheet_is_internal_until_marked_for_architects_and_is_served_only_through_the_studio(cat):
    client, db = cat
    r = _doc(client, "MV-0001")
    assert r.status_code == 200, r.text
    ds = r.json()["datasheets"][0]
    assert ds["audience"] == "internal" and ds["file_version"] == 1 and ds["doc_type"] == "Datasheet" and ds["revision"] == "A"
    assert ds["url"] == f"/studio/products/MV-0001/datasheets/{ds['id']}/file" and ds["size_bytes"] == len(PDF)
    assert _detail(client, "MV-0001", "rep1")["datasheets"] == [] and len(_detail(client, "MV-0001", "curator")["datasheets"]) == 1
    f = lambda who: _do(client, who, "GET", ds["url"].replace("/studio", "/api/studio"))  # noqa: E731
    assert f("curator").status_code == 200 and f("curator").content == PDF
    assert f("rep1").status_code == 404 and f("leadsonly").status_code == 404                  # internal: invisible, not "forbidden"
    up = _send(client, "curator", "PUT", f"/api/studio/products/MV-0001/datasheets/{ds['id']}", data={"audience": "architect", "revision": "B"})
    assert up.status_code == 200 and up.json()["datasheets"][0]["revision"] == "B"
    got = f("rep1")
    assert got.status_code == 200 and got.content == PDF and got.headers["content-type"] == "application/pdf"
    assert got.headers["cache-control"] == "private, no-store" and got.headers["x-content-type-options"] == "nosniff"
    seen = _detail(client, "MV-0001", "rep1")["datasheets"][0]
    assert "audience" not in seen and "uploaded_by" not in seen and seen["title"] == "Spec sheet"
    assert f("leadsonly").status_code == 200 and f("stockonly").status_code == 200       # anyone who may see the catalogue
    assert _do(client, "legacy", "GET", ds["url"].replace("/studio", "/api/studio")).status_code == 403
    dl = _do(client, "rep1", "GET", ds["url"].replace("/studio", "/api/studio") + "?download=true")
    assert dl.headers["content-disposition"].startswith("attachment")
    # the generic Documents routes cannot be used around these rules
    pid = _row(db, "MV-0001")["id"]
    assert _do(client, "boss", "GET", f"/api/documents?entity_type=virtual_item&entity_id={pid}").json() == []
    docid = ds["id"]
    assert _do(client, "boss", "GET", f"/api/documents/{docid}/file").status_code == 404
    assert _do(client, "boss", "DELETE", f"/api/documents/{docid}").status_code == 404
    gen = _send(client, "boss", "POST", "/api/documents", files={"file": ("x.pdf", PDF, "application/pdf")}, data={"entity_type": "virtual_item", "entity_id": pid})
    assert gen.status_code in (400, 404) and asyncio.run(db.documents.count_documents({})) == 1


def test_replacing_and_deleting_a_datasheet_leaves_no_stale_file_or_row(cat):
    client, db = cat
    ds = _doc(client, "MV-0001", audience="architect").json()["datasheets"][0]
    first = asyncio.run(db.documents.find_one({"id": ds["id"]}))
    old_path = storage.UPLOAD_ROOT.parent / first["file_url"].lstrip("/")
    assert first["file_url"].startswith("/uploads/") and TENANT in first["file_url"] and old_path.exists() or (Path(storage.UPLOAD_ROOT) / TENANT).exists()
    pdf2 = PDF + b"\n% second revision"
    rep = _send(client, "curator", "PUT", f"/api/studio/products/MV-0001/datasheets/{ds['id']}", files={"file": ("spec2.pdf", pdf2, "application/pdf")},
                data={"revision": "C"})
    assert rep.status_code == 200
    new = rep.json()["datasheets"][0]
    assert new["id"] == ds["id"] and new["file_version"] == 2 and new["replaced_at"] and new["size_bytes"] == len(pdf2)
    assert _do(client, "rep1", "GET", f"/api/studio/products/MV-0001/datasheets/{ds['id']}/file").content == pdf2
    assert not (storage.UPLOAD_ROOT.parent / first["file_url"].lstrip("/")).exists()               # the old file is gone
    bad = _send(client, "curator", "PUT", f"/api/studio/products/MV-0001/datasheets/{ds['id']}", files={"file": ("x.pdf", b"<html>", "application/pdf")})
    assert bad.status_code == 400 and _do(client, "rep1", "GET", f"/api/studio/products/MV-0001/datasheets/{ds['id']}/file").content == pdf2
    gone = _do(client, "curator", "DELETE", f"/api/studio/products/MV-0001/datasheets/{ds['id']}")
    assert gone.status_code == 200 and gone.json()["datasheets"] == [] and asyncio.run(db.documents.count_documents({})) == 0
    assert list((storage.UPLOAD_ROOT / TENANT).rglob("*.pdf")) == []
    assert _do(client, "curator", "GET", f"/api/studio/products/MV-0001/datasheets/{ds['id']}/file").status_code == 404
    assert _do(client, "curator", "DELETE", f"/api/studio/products/MV-0001/datasheets/{ds['id']}").status_code == 404


@pytest.mark.parametrize("name,content,ctype,why", [
    ("spec.pdf", b"<html><script>alert(1)</script></html>", "application/pdf", "html named pdf"),
    ("spec.html", PDF, "text/html", "extension"),
    ("spec.exe", b"MZ\x90\x00", "application/octet-stream", "executable"),
    ("../../etc/passwd.pdf", PDF, "application/pdf", "traversal"),
    ("..\\..\\spec.pdf", PDF, "application/pdf", "windows traversal"),
    ("spec.pdf.php", PDF, "application/pdf", "double extension"),
    ("spec.png", PDF, "image/png", "pdf bytes named png"),
    ("spec.pdf", b"", "application/pdf", "empty"),
])
def test_datasheet_uploads_are_validated_by_name_and_contents(cat, name, content, ctype, why):
    client, db = cat
    r = _doc(client, "MV-0001", name=name, content=content, ctype=ctype)
    assert r.status_code in (400, 422), (why, r.status_code, r.text)
    assert asyncio.run(db.documents.count_documents({})) == 0
    assert not storage.UPLOAD_ROOT.exists() or not [p for p in storage.UPLOAD_ROOT.rglob("*") if p.is_file()]


def test_datasheet_metadata_size_and_count_limits(cat, monkeypatch):
    client, db = cat
    assert _doc(client, "MV-0001", doc_type="Secret plans").status_code == 400
    assert _doc(client, "MV-0001", audience="public").status_code == 400
    assert _doc(client, "MV-0001", title="   ").status_code == 400
    assert _doc(client, "MV-0001", name="Q3 sheet.pdf", title="").json()["datasheets"][0]["title"] == "Q3 sheet"      # the file name stands in for a missing title
    big = _doc(client, "MV-0001", content=PDF + b"0" * (server.MAX_DOCUMENT_BYTES + 5))
    assert big.status_code == 400 and "too large" in big.text.lower()
    monkeypatch.setattr(sc, "MAX_DOCS_PER_PRODUCT", 2)
    assert _doc(client, "MV-0001").status_code == 200
    assert _doc(client, "MV-0001").status_code == 400
    assert _do(client, "curator", "GET", "/api/studio/products/NOPE").status_code == 404
    assert _doc(client, "NOPE").status_code == 404


def test_a_tampered_file_reference_cannot_walk_out_of_the_upload_folder(cat):
    client, db = cat
    ds = _doc(client, "MV-0001", audience="architect").json()["datasheets"][0]
    for url in ("/uploads/../../../etc/passwd", "/uploads/../server.py", "sharepoint:../../x/y", "C:\\Windows\\win.ini"):
        asyncio.run(db.documents.update_one({"id": ds["id"]}, {"$set": {"file_url": url}}))
        r = _do(client, "curator", "GET", f"/api/studio/products/MV-0001/datasheets/{ds['id']}/file")
        assert r.status_code in (404, 502) and b"root:" not in r.content and b"app = FastAPI" not in r.content, url


# ── storage ──────────────────────────────────────────────────────────────────────────────────────────

def test_datasheets_are_refused_where_a_file_would_not_survive_a_restart(cat, monkeypatch):
    client, db = cat
    monkeypatch.setenv("RENDER", "true")                                     # Render's free plan: the disk is wiped on every deploy
    cfg = _do(client, "curator", "GET", "/api/studio/config").json()["storage"]
    assert cfg["datasheets_ready"] is False and "SharePoint" in cfg["problem"]
    r = _doc(client, "MV-0001")
    assert r.status_code == 503 and "SharePoint" in r.json()["detail"]
    assert asyncio.run(db.documents.count_documents({})) == 0 and not list(storage.UPLOAD_ROOT.rglob("*.pdf"))
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    assert _doc(client, "MV-0001").status_code == 503                        # a backend that cannot read a file back is refused too
    monkeypatch.setenv("STORAGE_BACKEND", "nonsense")
    assert _doc(client, "MV-0001").status_code == 503


def test_datasheets_use_the_configured_durable_store_and_keep_only_an_opaque_reference(cat, monkeypatch):
    client, db = cat
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("STORAGE_BACKEND", "sharepoint")
    saved, deleted = {}, []

    def fake_save(tenant_id, entity_type, filename, data):
        ref = f"sharepoint:drv1/item{len(saved) + 1}"
        saved[ref] = (tenant_id, entity_type, filename, data)
        return ref

    monkeypatch.setattr(storage, "sharepoint_save", fake_save)
    monkeypatch.setattr(storage, "sharepoint_read", lambda ref: saved[ref][3])
    monkeypatch.setattr(storage, "sharepoint_delete", lambda ref: deleted.append(ref))
    assert _do(client, "curator", "GET", "/api/studio/config").json()["storage"]["datasheets_ready"] is True
    ds = _doc(client, "MV-0001", audience="architect").json()["datasheets"][0]
    row = asyncio.run(db.documents.find_one({"id": ds["id"]}))
    assert row["file_url"].startswith("sharepoint:") and "http" not in row["file_url"]               # never a sharing link
    (tenant, folder, name, data), = saved.values()
    assert tenant == TENANT and folder == "product_documents" and "/" not in name and data == PDF
    assert _do(client, "rep1", "GET", f"/api/studio/products/MV-0001/datasheets/{ds['id']}/file").content == PDF
    assert "sharepoint" not in json.dumps(_detail(client, "MV-0001", "rep1"))                       # the reference is not exposed to readers
    _do(client, "curator", "DELETE", f"/api/studio/products/MV-0001/datasheets/{ds['id']}")
    assert deleted == [row["file_url"]]


# ── commercial safety and regressions ─────────────────────────────────────────────────────────────────

def test_attributes_pictures_and_datasheets_never_change_an_existing_quotation_and_leak_nothing(cat):
    client, db = cat
    b = _board(client, customer_id="c1", project_id="p1")
    _add(client, b["id"], "MV-0001")
    q = _do(client, "rep1", "POST", f"/api/moodboards/{b['id']}/request-quotation", {}).json()["quote"]
    asyncio.run(db.quotes.update_one({"id": q["id"]}, {"$set": {"approval": "approved", "approved_by": "Boss"}}))
    snap = lambda: (asyncio.run(db.quotes.find({}, {"_id": 0}).to_list(50)), asyncio.run(db.quote_lines.find({}, {"_id": 0}).to_list(50)))  # noqa: E731
    before = snap()
    _attrs(client, "MV-0001", {"room": "Dining", "material": ["Oak"], "width_mm": 1800})
    _img(client, "MV-0001", name="n.png", content=raw_image("PNG", (77, 55), (7, 77, 7)))
    _doc(client, "MV-0001", audience="architect")
    _do(client, "boss", "PUT", f"/api/virtual-items/{_row(db, 'MV-0001')['id']}", {"mrp": 99999})
    assert snap() == before                                                                          # an approved quote is untouched
    pdf = _do(client, "rep1", "GET", f"/api/moodboards/{b['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF") and SECRET_VENDOR.encode() not in pdf.content
    texts = [_do(client, w, "GET", u).text for w in ("rep1", "curator") for u in ("/api/studio/products/MV-0001", "/api/studio/products?division=Furniture", "/api/studio/config")]
    texts.append(_attrs(client, "MV-0001", {"style": "Classic"}).text)
    texts.append(_img(client, "MV-0001", name="m.png", content=raw_image("PNG", (66, 44), (1, 66, 6))).text)
    for t in texts:
        for needle in LEAKS:
            assert needle not in t, needle


def test_new_picklists_are_listed_for_master_data(cat):
    client, _ = cat
    lists = _do(client, "boss", "GET", "/api/picklists").json()
    for key in sc.NEW_PICKLISTS + ("dw_series", "map_finishes"):
        assert key in lists
    assert lists["studio_rooms"]["values"] == [] and lists["map_textures"]["values"] == []          # empty: anything accepted, nothing invented


def test_the_catalogue_inventory_tool_counts_without_writing_or_leaking(cat):
    client, db = cat
    _attrs(client, "MV-0001", {"room": "Dining"})
    asyncio.run(db.virtual_items.insert_many([
        {"id": "x1", "tenant_id": TENANT, "sku": "MV-0101", "name": "Dup", "division": "Furniture", "category": "Dining", "features": ["Material: Oak"], "images": ["http://x/y.jpg"], "cost": 5.5, "vendor": "SecretCo"},
        {"id": "x2", "tenant_id": TENANT, "sku": "MV-0102", "name": "dup", "division": "Furniture", "category": "dining ", "features": ["Finish: Matt"], "images": ["data:image/png;base64,AAAA"]}]))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
    import catalogue_inventory as ci
    snapshot = asyncio.run(db.virtual_items.find({}, {"_id": 0}).to_list(100))
    rep = asyncio.run(ci.inventory(db))[TENANT]
    assert asyncio.run(db.virtual_items.find({}, {"_id": 0}).to_list(100)) == snapshot             # read-only
    assert rep["virtual_items"] == 7 and rep["by_division"]["Furniture"] == 5 and rep["attributes_already_set"] == 1
    assert rep["pictures"]["remote_references"] == 2 and rep["pictures"]["undecodable_or_unknown_reference"] >= 1
    assert rep["inconsistencies"]["category_spellings_that_differ_only_by_case_or_spacing"] == [["Dining", "dining "]]
    assert rep["attribute_candidates_in_specification_lines"]["items_with_a_labelled_line"]["Furniture / material"] >= 1
    text = json.dumps(rep)
    assert "SecretCo" not in text and "5.5" not in text and SECRET_VENDOR not in text
