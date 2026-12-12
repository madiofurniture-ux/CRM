"""The Stock list is read without its pictures (the database drops them, and works out the picture count and flag) and
still gives exactly what it gave when the full rows were read and shaped afterwards (redact_inventory)."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import pictures as picmod  # noqa: E402
import server  # noqa: E402

T = "zzco"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
IMG = "data:image/jpeg;base64," + "A" * 4000


def item(sku, **kw):
    return {"id": f"id-{sku}", "tenant_id": T, "sku": sku, "name": f"ZZ {sku}", "qty": 3, "mrp": 100, "cost": 50, "location": "Warehouse",
            "created_at": "2026-11-01T00:00:00Z", **kw}


ITEMS = [
    item("GALLERY", images=[IMG, IMG, IMG], image_url=IMG, thumb="t1"),                 # several pictures, the main one mirrored
    item("LEGACY", image_url=IMG),                                                      # from before galleries: image_url only
    item("LINK", image_url="https://example.com/chair.png"),                            # a plain web address stays as it is
    item("NONE"),                                                                       # no picture at all
    item("EMPTYGAL", images=[], image_url=""),                                          # a gallery with nothing in it
    item("MIXED", images=[IMG, "https://example.com/x.png", IMG], image_url=IMG),       # only real pictures count
    item("MANY", images=[IMG] * 11, image_url=IMG),                                     # more than the 8 a gallery holds
    item("ODD", image_url="data:application/pdf;base64,AAAA"),                          # data, but not a picture
]


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["lean_stock"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([{"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
                                      {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}]))
    asyncio.run(db.inventory.insert_many([dict(i) for i in ITEMS]))
    asyncio.run(db.inventory.insert_one(item("OTHERCO", tenant_id="othercorp", images=[IMG], image_url=IMG)))
    with TestClient(server.app) as client:
        yield client, db


def old_way(doc, user):
    """What the list gave before: the full row, shaped by redact_inventory."""
    return server.redact_inventory({k: v for k, v in doc.items() if k != "_id"}, user)


def test_the_lean_list_gives_exactly_what_the_full_rows_gave(api, monkeypatch):
    client, db = api
    full_reads = []
    original = type(db.inventory).find
    monkeypatch.setattr(type(db.inventory), "find", lambda self, *a, **k: (full_reads.append(a) if self.name == "inventory" else None, original(self, *a, **k))[1])
    full_reads.clear()                                                                  # (a start-up job reads stock too)
    rows = {r["sku"]: r for r in client.get("/api/inventory", headers=ADMIN).json()}
    assert set(rows) == {i["sku"] for i in ITEMS}                                       # another company's item is not here
    for doc in ITEMS:
        want = old_way(doc, {"role": "admin", "tenant_id": T})
        got = rows[doc["sku"]]
        assert "images" not in got and not str(got.get("image_url") or "").startswith("data:"), doc["sku"]
        assert got.get("picture_count") == want.get("picture_count"), doc["sku"]
        assert got.get("has_picture") == want.get("has_picture"), doc["sku"]
        assert (got.get("image_url") or "") == (want.get("image_url") or ""), doc["sku"]
        for k in ("id", "sku", "name", "qty", "mrp", "cost", "location", "thumb"):
            assert got.get(k) == want.get(k), (doc["sku"], k)
        assert not any(k.startswith("_") for k in got)                                  # none of the working fields leak out
    assert full_reads == []                                                             # the fast read ran: no full rows were fetched
    assert rows["GALLERY"]["picture_count"] == 3 and rows["MANY"]["picture_count"] == picmod.MAX_PICTURES
    assert rows["MIXED"]["picture_count"] == 2 and rows["LEGACY"]["picture_count"] == 1
    assert rows["LINK"]["image_url"] == "https://example.com/chair.png" and "picture_count" not in rows["LINK"]
    assert "picture_count" not in rows["NONE"] and "has_picture" not in rows["NONE"]


def test_the_list_keeps_its_order_limits_and_other_rules(api):
    client, db = api
    import lifecycle as lc
    want = [d["sku"] for d in asyncio.run(db.inventory.find({"tenant_id": T}).sort(lc.list_order("inventory")).to_list(100))]
    assert [r["sku"] for r in client.get("/api/inventory", headers=ADMIN).json()] == want       # the same order as the full read
    assert [r["sku"] for r in client.get("/api/inventory", headers=OTHER).json()] == ["OTHERCO"]  # each company reads its own


def test_the_other_stock_reads_that_never_use_pictures_skip_them(api):
    client, db = api
    out = client.get("/api/analytics/inventory", headers=ADMIN)
    assert out.status_code == 200 and out.json()
    full = asyncio.run(db.inventory.find({"sku": "GALLERY"}, server.NO_PICTURES).to_list(1))[0]
    assert "images" not in full and "image_url" not in full and full["thumb"] == "t1"


def test_if_the_database_rejects_the_lean_read_the_list_still_opens(api, monkeypatch):
    client, db = api
    from pymongo.errors import OperationFailure

    def refuse(self, *a, **k):
        raise OperationFailure("Unrecognized expression")
    monkeypatch.setattr(type(db.inventory), "aggregate", refuse)
    rows = client.get("/api/inventory", headers=ADMIN).json()
    assert {r["sku"] for r in rows} == {i["sku"] for i in ITEMS}
    assert next(r for r in rows if r["sku"] == "GALLERY")["picture_count"] == 3          # the same shape from the full read


def test_the_database_sorts_only_the_id_and_the_sort_fields(api, monkeypatch):
    # Mongo sorts in at most 32 MB: sorting the lean rows (each with its thumbnail) failed once the stock list grew,
    # and the fallback then read every full-size picture into the 512 MB server, which ran out of memory.
    client, db = api
    import lifecycle as lc
    pipelines = []
    original = type(db.inventory).aggregate

    def spy(self, pipeline, *a, **k):
        if self.name == "inventory":
            pipelines.append(pipeline)
        return original(self, pipeline, *a, **k)
    monkeypatch.setattr(type(db.inventory), "aggregate", spy)
    rows = client.get("/api/inventory", headers=ADMIN).json()
    assert len(rows) == len(ITEMS)
    sorting = [p for p in pipelines if any("$sort" in st for st in p)]
    assert sorting, "the list is sorted by the database"
    for p in sorting:
        at = next(i for i, st in enumerate(p) if "$sort" in st)
        projected = [st["$project"] for st in p[:at] if "$project" in st]
        assert projected and set(projected[-1]) == {"_id", *(f for f, _ in lc.list_order("inventory"))}
    assert not any(any("$sort" in st for st in p) and any("$addFields" in st for st in p) for p in pipelines)
