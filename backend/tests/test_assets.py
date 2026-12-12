"""Assets: what was installed (docs/DATA_MODEL_FIXES.md "Assets"). Written from the order lines when Installation
(Application for Madio Architectural Plasters) is ticked; tickets point at one. Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pymongo.errors import DuplicateKeyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import assets as assetlib  # noqa: E402
import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
OTHER_T = "zz-other-co"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
CLERK = {"Authorization": "Bearer " + auth.create_token("u1", "clerk", "user")}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["assets"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "o1", "tenant_id": OTHER_T, "username": "other", "name": "Other Boss", "role": "admin"},
        {"id": "u1", "tenant_id": T, "username": "clerk", "name": "Clerk", "role": "user"},
    ]))
    run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _project(db, pid="P1", division="D&W", lines=None, milestones=None):
    run(db.projects.insert_one({"id": pid, "tenant_id": T, "project_no": f"PRJ-{pid}", "division": division,
                                "customer": "ZZ Owner", "customer_id": "C1", "sale_id": f"S-{pid}",
                                "milestones": milestones or [], "status": "Active"}))
    run(db.sales.insert_one({"id": f"S-{pid}", "tenant_id": T, "sale_no": f"SO-{pid}", "project_id": pid,
                             "division": division, "customer_id": "C1", "customer": "ZZ Owner", "date": "2026-12-01",
                             "value": 100000, "line_items": lines or []}))


def _tick(c, pid, name, done=True):
    r = c.post(f"/api/projects/{pid}/milestones", headers=ADMIN, json={"name": name, "done": done})
    assert r.status_code == 200, r.text


def _assets(db, pid):
    return sorted(run(db.assets.find({"project_id": pid}, {"_id": 0}).to_list(100)),
                  key=lambda a: (a["description"], a["unit_no"]))


# ── The rules (pure) ───────────────────────────────────────────────────────────────────────────────────────────
def test_one_per_unit_where_units_are_told_apart():
    assert assetlib.per_unit("D&W", 3) == 3 and assetlib.per_unit("Furniture", 1) == 1
    assert assetlib.per_unit("MAP", 4) == 1                     # a finished area is one asset
    assert assetlib.per_unit("Furniture", 12.5) == 1 and assetlib.per_unit("Furniture", 500) == 1
    items = [{"id": "i1", "sale_id": "S", "qty": 2, "description": "Window", "opening_id": "op1", "position": 0},
             {"id": "i2", "sale_id": "S", "qty": 1, "description": "Gone", "status": "Cancelled", "position": 1}]
    rows = assetlib.plan({"id": "P", "division": "D&W"}, items, {"op1": {"room": "Bedroom 2"}},
                         existing=[{"order_line_id": "i1", "unit_no": 1}], installed_on="2026-12-10")
    assert [(r["order_line_id"], r["unit_no"], r["location"]) for r in rows] == [("i1", 2, "Bedroom 2")]
    assert assetlib.label({**rows[0], "serial_no": "AB12"}) == "Window #2 (Bedroom 2) S/N AB12"


# ── Through the API ────────────────────────────────────────────────────────────────────────────────────────────
def test_installation_writes_assets_once_and_completion_gives_them_the_warranty(ctx):
    c, db = ctx
    run(db.dw_openings.insert_one({"id": "op1", "tenant_id": T, "survey_id": "SV1", "room": "Living"}))
    _project(db, lines=[{"description": "ZZ Sliding window", "qty": 2, "rate": 30000, "opening_id": "op1"},
                        {"description": "ZZ Main door", "qty": 1, "rate": 40000}])
    _tick(c, "P1", "Installation")
    got = _assets(db, "P1")
    assert [(a["description"], a["unit_no"], a["location"]) for a in got] == [
        ("ZZ Main door", 1, ""), ("ZZ Sliding window", 1, "Living"), ("ZZ Sliding window", 2, "Living")]
    assert all(a["tenant_id"] == T and a["division"] == "D&W" and a["sale_id"] == "S-P1" and a["order_line_id"]
               and a["installed_on"] == lc.today_iso() and a["warranty_id"] == "" for a in got)
    _tick(c, "P1", "Installation", done=False)                 # unticking never deletes
    _tick(c, "P1", "Installation")                             # ticking again doesn't double
    assert len(_assets(db, "P1")) == 3
    _tick(c, "P1", "Completion")
    w = run(db.warranties.find_one({"project_id": "P1"}))
    assert w and {a["warranty_id"] for a in _assets(db, "P1")} == {w["id"]}
    listed = c.get("/api/projects/P1/assets", headers=ADMIN).json()
    assert len(listed) == 3 and listed[0]["label"]


def test_madio_architectural_plasters_application_is_one_asset_per_area(ctx):
    c, db = ctx
    _project(db, "P2", "MAP", lines=[{"description": "ZZ Living wall finish", "qty": 420, "unit": "sqft", "rate": 90},
                                     {"description": "ZZ Bedroom finish", "qty": 2, "rate": 50000}])
    _tick(c, "P2", "Application")
    assert [(a["description"], a["units"]) for a in _assets(db, "P2")] == [
        ("ZZ Bedroom finish", 1), ("ZZ Living wall finish", 1)]


def test_ticket_points_at_its_own_projects_asset_and_guards_it(ctx):
    c, db = ctx
    _project(db, lines=[{"description": "ZZ Sofa", "qty": 1, "rate": 50000}], division="Furniture")
    _project(db, "P9", lines=[{"description": "ZZ Other door", "qty": 1, "rate": 1}])
    _tick(c, "P1", "Installation")
    _tick(c, "P9", "Installation")
    mine, theirs = _assets(db, "P1")[0], _assets(db, "P9")[0]
    r = c.post("/api/service-tickets", headers=ADMIN, json={"project_id": "P1", "complaint": "ZZ squeak",
                                                            "asset_id": theirs["id"]})
    assert r.status_code == 400
    r = c.post("/api/service-tickets", headers=ADMIN, json={"project_id": "P1", "complaint": "ZZ squeak",
                                                            "asset_id": mine["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["asset_id"] == mine["id"]
    assert c.get("/api/projects/P1/assets", headers=ADMIN).json()[0]["tickets"] == 1
    r = c.put(f"/api/assets/{mine['id']}", headers=ADMIN, json={"serial_no": "SN-1", "order_line_id": "forged"})
    assert r.status_code == 200 and r.json()["serial_no"] == "SN-1"
    assert run(db.assets.find_one({"id": mine["id"]}))["order_line_id"] == mine["order_line_id"]
    r = c.delete(f"/api/assets/{mine['id']}", headers=ADMIN)
    assert r.status_code == 409 and "service tickets" in r.json()["detail"]
    assert c.delete(f"/api/assets/{theirs['id']}", headers=CLERK).status_code == 403
    assert c.delete(f"/api/assets/{theirs['id']}", headers=ADMIN).status_code == 200
    assert run(db.recycle_bin.count_documents({"collection": "assets"})) == 1
    r = c.delete("/api/projects/P1", headers=ADMIN)
    assert r.status_code == 409 and "installed items" in r.json()["detail"]


def test_another_company_sees_no_assets(ctx):
    c, db = ctx
    _project(db, lines=[{"description": "ZZ Bed", "qty": 1, "rate": 1}], division="Furniture")
    _tick(c, "P1", "Installation")
    aid = _assets(db, "P1")[0]["id"]
    assert c.get("/api/projects/P1/assets", headers=OTHER).status_code == 404
    assert c.put(f"/api/assets/{aid}", headers=OTHER, json={"serial_no": "x"}).status_code == 404


def test_unique_unit_per_order_line(ctx):
    _c, db = ctx
    run(db.assets.insert_one({"id": "a", "tenant_id": T, "order_line_id": "L1", "unit_no": 1}))
    with pytest.raises(DuplicateKeyError):
        run(db.assets.insert_one({"id": "b", "tenant_id": T, "order_line_id": "L1", "unit_no": 1}))
    run(db.assets.insert_one({"id": "c", "tenant_id": T, "order_line_id": "L1", "unit_no": 2}))
    run(db.assets.insert_one({"id": "d", "tenant_id": OTHER_T, "order_line_id": "L1", "unit_no": 1}))


# ── Admin backfill ─────────────────────────────────────────────────────────────────────────────────────────────
def test_backfill_for_projects_installed_before(ctx):
    c, db = ctx
    done = [{"name": "Installation", "status": "Done", "completed_at": "2026-11-20T10:00:00"}]
    _project(db, lines=[{"description": "ZZ Window", "qty": 2, "rate": 1}], milestones=done)
    _project(db, "P3", lines=[{"description": "ZZ Not yet", "qty": 1, "rate": 1}])
    preview = c.get("/api/admin/assets/backfill", headers=ADMIN)
    assert preview.status_code == 200, preview.text
    assert (preview.json()["projects"], preview.json()["assets"]) == (1, 2)
    assert run(db.assets.count_documents({})) == 0 and run(db.sales_order_items.count_documents({})) == 0
    out = c.post("/api/admin/assets/backfill", headers=ADMIN).json()
    assert out == {"projects": 1, "assets": 2}
    assert {a["installed_on"] for a in _assets(db, "P1")} == {"2026-11-20"}
    assert c.post("/api/admin/assets/backfill", headers=ADMIN).json() == {"projects": 0, "assets": 0}
    assert c.get("/api/admin/assets/backfill", headers=CLERK).status_code == 403
