"""Stock pictures (docs/STOCK_PICTURES.md): every picture is cleaned up the same way, an item keeps up to 8 with the
first as its main one, many files can be matched to items by name, the Stock list carries thumbnails instead of
pictures, and "Reload sharper" replaces only old low-resolution copies. Over HTTP, in-memory database."""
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
import pictures  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


def jpeg(w=1600, h=1200, colour=(150, 90, 40), border=0, fmt="JPEG"):
    """A product of `colour` on a white sheet with a `border`-pixel white margin."""
    img = Image.new("RGB", (w + 2 * border, h + 2 * border), (255, 255, 255))
    img.paste(Image.new("RGB", (w, h), colour), (border, border))
    buf = io.BytesIO()
    img.save(buf, fmt)
    return buf.getvalue()


def as_url(raw):
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode()


def size(url):
    return Image.open(io.BytesIO(pictures.data_url_bytes(url))).size


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["stock_pictures"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"})
        await db.inventory.insert_many([
            {"id": "i1", "tenant_id": T, "sku": "SOFA-12", "name": "Sofa", "model_no": "LX-1", "qty": 1,
             "image_url": as_url(jpeg(300, 200)), "created_at": "2026-10-01"},
            {"id": "i2", "tenant_id": T, "sku": "TBL-7", "name": "Table", "model_no": "DT-9", "qty": 1, "created_at": "2026-10-01"},
            {"id": "i3", "tenant_id": "othercorp", "sku": "OTHER-1", "name": "Elsewhere", "qty": 1}])
    asyncio.run(seed())
    return TestClient(server.app), db


# ── clean-up ──────────────────────────────────────────────────────────────
def test_prepare_trims_the_white_border_and_caps_the_size():
    out = pictures.prepare(jpeg(1200, 800, border=400))
    w, h = size(out["url"])
    assert max(w, h) <= 1000 and w / h == pytest.approx(1.5, rel=0.08)      # the white margin is gone
    assert out["small"] is False


def test_prepare_never_enlarges_and_flags_small_pictures():
    out = pictures.prepare(jpeg(200, 150))
    assert size(out["url"]) == (200, 150) and out["small"] is True


def test_prepare_turns_a_camera_photo_upright_and_flattens_transparency():
    img = Image.new("RGB", (400, 200), (10, 120, 200))
    exif = Image.Exif()
    exif[0x0112] = 6                                     # "rotate 90°" as a phone writes it
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif.tobytes())
    w, h = size(pictures.prepare(buf.getvalue(), clean=False)["url"])
    assert (w, h) == (200, 400)
    png = io.BytesIO()
    Image.new("RGBA", (500, 500), (0, 0, 0, 0)).save(png, "PNG")
    assert pictures.prepare(png.getvalue())["url"].startswith("data:image/jpeg")


def test_prepare_refuses_what_is_not_a_picture():
    with pytest.raises(pictures.PictureError):
        pictures.prepare(b"%PDF-1.4 not a picture")
    with pytest.raises(pictures.PictureError):
        pictures.prepare(b"")


# ── matching file names to items ──────────────────────────────────────────
def test_file_names_match_by_sku_then_model_number():
    items = [{"id": "1", "sku": "SOFA-12", "model_no": "LX-1"}, {"id": "2", "sku": "TBL-7", "model_no": "DT-9"},
             {"id": "3", "sku": "X", "model_no": "DUP"}, {"id": "4", "sku": "Y", "model_no": "DUP"}]
    got = {r["file"]: (r["item"] or {}).get("id") for r in pictures.match_files(
        ["sofa-12.jpg", "SOFA 12 (2).JPG", "SOFA-12_3.png", "dt9.webp", "dup.jpg", "nothing.jpg", "TBL-7-b.jpg"], items)}
    assert got == {"sofa-12.jpg": "1", "SOFA 12 (2).JPG": "1", "SOFA-12_3.png": "1", "dt9.webp": "2",
                   "dup.jpg": None, "nothing.jpg": None, "TBL-7-b.jpg": "2"}


def test_match_route_reads_only_this_company(api):
    client, _ = api
    r = client.post("/api/inventory-pictures/match", json={"names": ["SOFA-12.jpg", "OTHER-1.jpg"]}, headers=ADMIN)
    assert r.status_code == 200
    rows = {x["file"]: x["item"] for x in r.json()}
    assert rows["SOFA-12.jpg"]["id"] == "i1" and rows["OTHER-1.jpg"] is None


def test_clean_up_keeps_the_products_colour_and_lifts_a_washed_out_photo():
    def centre(raw):
        img = Image.open(io.BytesIO(pictures.data_url_bytes(pictures.prepare(raw)["url"])))
        return img.getpixel((img.width // 2, img.height // 2))
    for colour in ((150, 90, 40), (40, 90, 150), (210, 190, 160)):          # walnut, blue fabric, beige
        assert all(abs(a - b) <= 25 for a, b in zip(centre(jpeg(colour=colour, border=200)), colour)), colour
    hazy = Image.new("RGB", (1200, 900), (40, 40, 40))                        # blacks lifted to 40, whites at 215
    hazy.paste(Image.new("RGB", (600, 900), (215, 215, 215)), (600, 0))
    out = pictures.enhance(hazy)
    assert out.getpixel((100, 450))[0] <= 25 and out.getpixel((1100, 450))[0] >= 230         # more contrast
    flat = Image.new("RGB", (1200, 900), (120, 120, 120))                    # a flat grey product isn't stretched
    flat.paste(Image.new("RGB", (600, 900), (140, 140, 140)), (600, 0))
    out = pictures.enhance(flat)
    assert abs(out.getpixel((100, 450))[0] - 120) <= 5 and abs(out.getpixel((1100, 450))[0] - 140) <= 5


# ── gallery ───────────────────────────────────────────────────────────────
def test_gallery_add_order_delete_keeps_main_picture_and_thumbnail(api):
    client, db = api
    files = [("files", ("a.jpg", jpeg(1400, 1000, (200, 40, 40)), "image/jpeg")),
             ("files", ("b.jpg", jpeg(1400, 1000, (40, 200, 40)), "image/jpeg"))]
    r = client.post("/api/inventory/i2/pictures", files=files, headers=ADMIN)
    assert r.status_code == 200, r.text
    assert r.json()["added"] == 2 and r.json()["picture_count"] == 2
    row = asyncio.run(db.inventory.find_one({"id": "i2"}))
    assert row["image_url"] == row["images"][0] and row["thumb"].startswith("data:image/jpeg")
    assert max(size(row["images"][0])) == 1000
    r = client.put("/api/inventory/i2/pictures", json={"order": [1, 0]}, headers=ADMIN)
    assert r.json()["image_url"] == row["images"][1]                 # the second is now the main picture
    assert client.put("/api/inventory/i2/pictures", json={"order": [0]}, headers=ADMIN).status_code == 409
    r = client.delete("/api/inventory/i2/pictures/0", headers=ADMIN)
    assert r.json()["picture_count"] == 1 and r.json()["image_url"] == row["images"][0]
    got = client.get("/api/inventory/i2/pictures", headers=ADMIN).json()
    assert len(got["images"]) == 1 and got["max"] == 8
    again = client.post("/api/inventory/i2/pictures", files=files[:1], headers=ADMIN).json()    # already there
    assert again["added"] == 0 and again["duplicates"] == 1 and again["picture_count"] == 1


def test_gallery_limits_and_bad_files(api):
    client, _ = api
    bad = client.post("/api/inventory/i2/pictures", files=[("files", ("x.jpg", b"not a picture", "image/jpeg"))],
                      headers=ADMIN)
    assert bad.status_code == 400 and "x.jpg" in bad.json()["detail"]
    nine = [("files", (f"{n}.jpg", jpeg(500, 400, (40 + n * 20, 50, 90)), "image/jpeg")) for n in range(9)]
    r = client.post("/api/inventory/i2/pictures", files=nine, headers=ADMIN)
    assert r.json()["picture_count"] == 8 and r.json()["skipped"] == 1
    assert client.post("/api/inventory/i2/pictures", files=nine[:1], headers=ADMIN).status_code == 400
    assert client.post("/api/inventory/i3/pictures", files=nine[:1], headers=ADMIN).status_code == 404   # other company


def test_the_stock_list_sends_thumbnails_not_pictures(api):
    client, _ = api
    client.post("/api/inventory/i2/pictures", files=[("files", ("a.jpg", jpeg(), "image/jpeg"))], headers=ADMIN)
    rows = {r["id"]: r for r in client.get("/api/inventory", headers=ADMIN).json()}
    assert "image_url" not in rows["i2"] and "images" not in rows["i2"]
    assert rows["i2"]["has_picture"] is True and rows["i2"]["picture_count"] == 1


def test_an_edit_without_a_picture_keeps_the_pictures(api):
    client, db = api
    client.post("/api/inventory/i2/pictures", files=[("files", ("a.jpg", jpeg(), "image/jpeg"))], headers=ADMIN)
    before = asyncio.run(db.inventory.find_one({"id": "i2"}))
    r = client.put("/api/inventory/i2", json={"name": "Table, oak", "image_url": "", "images": []}, headers=ADMIN)
    assert r.status_code == 200
    after = asyncio.run(db.inventory.find_one({"id": "i2"}))
    assert after["images"] == before["images"] and after["name"] == "Table, oak"


def test_a_new_picture_from_the_form_is_cleaned_and_becomes_main(api):
    client, db = api
    r = client.put("/api/inventory/i1", json={"image_url": as_url(jpeg(1800, 1200, border=300))}, headers=ADMIN)
    assert r.status_code == 200
    row = asyncio.run(db.inventory.find_one({"id": "i1"}))
    assert max(size(row["image_url"])) == 1000 and row["images"][0] == row["image_url"]


def test_a_new_picture_reaches_the_gallery_on_an_item_that_has_a_vendor(api):
    # The form model checks the whole item; once it passes (a vendor set), the picture list that
    # normalize_inventory writes must still be saved (make_crud server_fields).
    client, db = api
    asyncio.run(db.inventory.update_one({"id": "i1"}, {"$set": {"vendor_code": "V-1"}}))
    r = client.put("/api/inventory/i1", json={"image_url": as_url(jpeg(1800, 1200, border=300))}, headers=ADMIN)
    assert r.status_code == 200
    row = asyncio.run(db.inventory.find_one({"id": "i1"}))
    assert row["images"] and row["images"][0] == row["image_url"]


# ── reload sharper from the go-live Stock list ────────────────────────────
def test_reload_sharper_replaces_only_small_main_pictures(api, monkeypatch):
    client, db = api
    sharp = pictures.prepare(jpeg(1500, 1000, (90, 90, 160)))["url"]
    asyncio.run(db.inventory.update_one({"id": "i2"}, {"$set": {"images": [as_url(jpeg(900, 700)), as_url(jpeg(800, 600))],
                                                                "image_url": as_url(jpeg(900, 700))}}))
    sheet = {"records": {"inventory": [{"sku": "SOFA-12", "name": "Sofa", "image_url": sharp},
                                       {"sku": "TBL-7", "name": "Table", "image_url": sharp}]}}
    monkeypatch.setattr(server.gl, "load_workbooks", lambda files: {})
    monkeypatch.setattr(server.gl, "build", lambda sheets: sheet)
    out = asyncio.run(server._go_live_pictures([], {"tenant_id": T, "role": "admin", "name": "Boss", "id": "a1"},
                                               sharpen=True))
    assert out["sharpened"] == 1 and out["kept"] == 1
    sofa = asyncio.run(db.inventory.find_one({"id": "i1"}))
    table = asyncio.run(db.inventory.find_one({"id": "i2"}))
    assert sofa["image_url"] == sharp and sofa["thumb"]                  # 300 px copy replaced
    assert max(size(table["image_url"])) == 900 and len(table["images"]) == 2   # a good picture stays


# ── Memory (docs/PERFORMANCE.md "Memory") ────────────────────────────────────────────────────────────────────────
def test_a_large_phone_photo_is_decoded_small_and_still_comes_out_at_the_stored_size():
    """A 4000 × 3000 JPEG is read at a reduced scale (draft) and shrunk before cleaning: same 1000 px result."""
    import io as _io
    from PIL import Image as _Image
    buf = _io.BytesIO()
    big = _Image.new("RGB", (4000, 3000), (200, 30, 30))
    big.save(buf, format="JPEG", quality=90)
    img = pictures._open(buf.getvalue(), target=1000)
    assert max(img.size) <= 2000                            # never held at full size
    out = pictures.prepare(buf.getvalue())
    assert (out["width"], out["height"]) == (1000, 750) and out["small"] is False
    small = _io.BytesIO()
    _Image.new("RGB", (300, 200), (10, 10, 10)).save(small, format="JPEG")
    assert pictures.prepare(small.getvalue())["small"] is True    # a small picture is never enlarged or decoded down


def test_pictures_are_prepared_one_at_a_time_and_memory_is_released():
    import asyncio as _asyncio
    import server as _server
    calls, active, peak = [], [0], [0]
    real = pictures.prepare

    def slow(raw, **kw):
        active[0] += 1
        peak[0] = max(peak[0], active[0])
        import time
        time.sleep(0.05)
        active[0] -= 1
        calls.append(1)
        return {"url": "data:image/jpeg;base64,AA", "width": 1, "height": 1, "small": True}

    released = []
    orig_release = _server._release_memory
    _server.picmod.prepare = slow
    _server._release_memory = lambda: released.append(1)
    try:
        async def go():
            await _asyncio.gather(*[_server._prepare_picture(b"x") for _ in range(4)])
        _asyncio.run(go())
    finally:
        _server.picmod.prepare = real
        _server._release_memory = orig_release
    assert len(calls) == 4 and peak[0] == 1 and len(released) == 4
