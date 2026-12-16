"""Combos that build themselves (docs/STUDIO_KITS.md): four Draft combos kept in step with the catalogue, Living
Concepts (registered as Kraft International VE36) taken first and the rest of the furniture for what it lacks; a combo
someone has edited or published left alone; sales people never trigger a build or see a draft."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402,F401
import studio_combos as scombos  # noqa: E402
from test_architect_studio import TENANT, _do, world  # noqa: E402,F401
from test_studio_kits import _cost_rep, kits  # noqa: E402,F401
from test_studio_combos import _items, _leaks  # noqa: E402

STRICT_ROLES = True


def _seed(db):
    lc = [{"id": f"vi-K{n}", "tenant_id": TENANT, "sku": f"KR{n}", "name": name, "mrp": float(mrp), "category": cat,
           "division": "Furniture", "status": "Active", "images": [], "thumb": "", "vendor_id": "v-kraft",
           "vendor_code": "VE36", "cost": 1.0, "vendor": "Kraft International"}
          for n, (name, mrp, cat) in enumerate([("Siena 3 Seater Sofa", 90000, "Sofas"), ("Siena 2 Seater Sofa", 65000, "Sofas"),
                                                ("Milo 3 Seater Recliner", 140000, "Recliners"),
                                                ("Milo 2 Seater Recliner", 100000, "Recliners"),
                                                ("Luna Accent Chair", 30000, "Seating")])]
    asyncio.run(db.vendors.insert_many([
        {"id": "v-kraft", "tenant_id": TENANT, "code": "VE36", "name": "Kraft International", "vendor_type": "Supplier"},
        {"id": "v-tz", "tenant_id": TENANT, "code": "VEN-TZ", "name": "Trezure", "vendor_type": "Supplier"}]))
    asyncio.run(db.virtual_items.insert_many(lc + _items("v-tz", "TZ")))


def _auto(db):
    return asyncio.run(db.studio_kits.find({"combo.auto": True}, {"_id": 0}).to_list(50))


def test_opening_the_kit_list_builds_four_combos_with_living_concepts_sofas_first(kits):
    client, db = kits
    _seed(db)
    r = _do(client, "boss", "GET", "/api/studio/kits")
    assert r.status_code == 200, r.text
    auto = _auto(db)
    assert sorted(k["combo"]["plan"] for k in auto) == sorted(p for p, _, _ in scombos.AUTO_PLANS)
    assert all(k["status"] == "Draft" for k in auto)
    for k in auto:
        sofas = [s for s in k["slots"] if "sofa" in s["label"].lower() or "chair" in s["label"].lower()]
        beds = [s for s in k["slots"] if "bed" in s["label"].lower()]
        assert sofas and all(s["default_sku"].startswith("KR") for s in sofas), k["slots"]
        assert beds and all(s["default_sku"].startswith("TZ") for s in beds)
        assert any("no close fit in VE36" in n for n in k["combo"]["notes"])
    rec = next(k for k in auto if k["combo"]["plan"] == "2BHK-recliner")
    assert next(s for s in rec["slots"] if s["label"] == "3-seater sofa")["default_sku"] == "KR2"
    # a second look neither rebuilds nor doubles them
    _do(client, "boss", "GET", "/api/studio/kits")
    assert len(_auto(db)) == 4


def test_a_price_change_updates_untouched_drafts_and_leaves_edited_and_published_ones(kits):
    client, db = kits
    _seed(db)
    _do(client, "boss", "GET", "/api/studio/kits")
    auto = {k["combo"]["plan"]: k for k in _auto(db)}
    edited = auto["2BHK-static"]
    r = _do(client, "boss", "PUT", f"/api/studio/kits/{edited['id']}", {"name": "My own 2BHK", "expected_revision": edited["revision"]})
    assert r.status_code == 200, r.text
    asyncio.run(db.studio_kits.update_one({"id": auto["3BHK-static"]["id"]}, {"$set": {"status": "Published"}}))
    asyncio.run(db.virtual_items.update_one({"sku": "KR2"}, {"$set": {"mrp": 150000.0}}))
    r = _do(client, "boss", "POST", "/api/studio/kits/auto-combos", {})
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["kept"] == 2 and r.json()["counts"]["updated"] == 2
    after = {k["combo"]["plan"]: k for k in _auto(db)}
    assert after["2BHK-static"]["name"] == "My own 2BHK"
    assert after["3BHK-static"]["status"] == "Published"
    assert after["2BHK-recliner"]["revision"] == auto["2BHK-recliner"]["revision"] + 1
    assert len(after) == 4


def test_a_new_version_of_a_combo_is_never_rebuilt(kits):
    client, db = kits
    _seed(db)
    _do(client, "boss", "GET", "/api/studio/kits")
    k = next(k for k in _auto(db) if k["combo"]["plan"] == "3BHK-recliner")
    asyncio.run(db.studio_kits.update_one({"id": k["id"]}, {"$set": {"status": "Published"}}))
    r = _do(client, "boss", "POST", f"/api/studio/kits/{k['id']}/new-version")
    assert r.status_code == 200, r.text
    copy = asyncio.run(db.studio_kits.find_one({"id": r.json()["id"]}, {"_id": 0}))
    assert copy["combo"]["auto"] is False


def test_an_admin_can_choose_all_furniture_and_a_new_catalogue_marks_the_build_stale(kits):
    client, db = kits
    _seed(db)
    r = _do(client, "boss", "POST", "/api/studio/kits/auto-combos", {"collection": "none"})
    assert r.status_code == 200, r.text
    assert r.json()["collection_code"] == "" and r.json()["preferred"] == 0
    meta = _do(client, "boss", "GET", "/api/studio/kits/templates").json()["auto"]
    assert meta["chosen"] == "none" and meta["collection"] == ""
    assert _cost_rep(client, "POST", "/api/studio/kits/auto-combos", {"collection": "v-tz"}).status_code == 403
    r = _do(client, "boss", "POST", "/api/studio/kits/auto-combos", {"collection": "v-nope"})
    assert r.status_code == 400
    r = _do(client, "boss", "POST", "/api/studio/kits/auto-combos", {"collection": ""})
    assert r.json()["collection_code"] == "VE36" and r.json()["preferred"] == 5


def test_sales_people_never_build_combos_or_see_drafts_or_costs(kits):
    client, db = kits
    _seed(db)
    r = _do(client, "rep1", "GET", "/api/studio/kits")
    assert r.status_code == 200, r.text
    assert _auto(db) == [] and r.json()["kits"] == []
    _do(client, "boss", "GET", "/api/studio/kits")
    r = _do(client, "rep1", "GET", "/api/studio/kits")
    assert r.json()["kits"] == [] and not _leaks(r.text)
    assert _do(client, "rep1", "POST", "/api/studio/kits/auto-combos", {}).status_code == 403


def test_match_collection_and_prefer_rules():
    vendors = [{"id": "a", "code": "VEN-1", "name": "Trezure"}, {"id": "b", "code": "VE36", "name": "Kraft international"},
               {"id": "c", "code": "X", "name": "Kraft Paper Co"}]
    assert scombos.match_collection(vendors)["id"] == "b"
    assert scombos.match_collection([{"id": "c", "code": "X", "name": "Kraft international VE36"}])["id"] == "c"
    assert scombos.match_collection([{"id": "a", "code": "VEN-1", "name": "Trezure"}]) is None
    pool = [{"sku": "P3", "name": "A 3 Seater Sofa", "mrp": 90000}, {"sku": "O3", "name": "B 3 Seater Sofa", "mrp": 90000},
            {"sku": "O2", "name": "B 2 Seater Sofa", "mrp": 60000}, {"sku": "OK", "name": "Bed King Size", "mrp": 120000},
            {"sku": "OQ", "name": "Bed Queen Size", "mrp": 100000}, {"sku": "OD", "name": "Dining 6 Seater Set", "mrp": 110000}]
    out = scombos.fill("2BHK", pool, prefer={"P3"}, prefer_label="VE36")
    by = {s["label"]: s for s in out["slots"]}
    assert by["3-seater sofa"]["default_sku"] == "P3"
    assert by["2-seater sofa"]["default_sku"] == "O2"
    assert any("2-seater sofa" in n and "no close fit in VE36" in n for n in out["notes"])
    assert scombos.fingerprint(pool) != scombos.fingerprint([{**pool[0], "mrp": 1}] + pool[1:])
    assert scombos.fingerprint(pool, {"P3"}) != scombos.fingerprint(pool)
