"""Flat combos over HTTP (docs/STUDIO_KITS.md "Flat combos"): a 2BHK / 3BHK template filled from one supplier's
collection into a Draft kit inside the ₹5-6 lakh band; collections named by vendor code unless the person may see
supplier names; the kit list showing each combo's price and band to people who see prices; every swap's effect on the
price; never a landing cost or vendor for sales."""
import re
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402,F401
from test_architect_studio import TENANT, _do, world  # noqa: E402,F401
from test_studio_kits import LEAKS, _cost_rep, kits  # noqa: E402,F401

STRICT_ROLES = True

SECRET = {"cost": 12345.0, "vendor": "Secret Supplier Pvt Ltd", "vendor_item_code": "SUP-77", "match_key": "k", "markup": 2.0}


def _leaks(text: str) -> list:
    """LEAKS found in a reply, as whole values (a selling price such as 581500.0 holds "1500.0" without leaking it)."""
    return [x for x in LEAKS if re.search(r"(?<![\w.])" + re.escape(x) + r"(?![\w])", text)]


def _items(vendor_id, prefix):
    rows = []
    for n, price in enumerate((60000, 80000, 95000, 120000)):
        rows += [(f"{prefix}S3{n}", f"Model {n} 3 Seater Sofa", price, "Sofas"),
                 (f"{prefix}S2{n}", f"Model {n} 2 Seater Sofa", price * 0.7, "Sofas"),
                 (f"{prefix}R3{n}", f"Model {n} 3 Seater Recliner", price * 1.4, "Recliners"),
                 (f"{prefix}R2{n}", f"Model {n} 2 Seater Recliner", price, "Recliners")]
    for n, price in enumerate((70000, 90000, 110000, 140000)):
        rows += [(f"{prefix}BK{n}", f"Bed {n} King Size", price, "Beds"), (f"{prefix}BQ{n}", f"Bed {n} Queen Size", price * 0.85, "Beds"),
                 (f"{prefix}DN{n}", f"Dining {n} 6 Seater Set", price, "Dining")]
    rows += [(f"{prefix}AC1", "Wing Chair", 18000, "Seating"), (f"{prefix}AC2", "Accent Chair Boucle", 26000, "Seating")]
    return [{"id": f"vi-{sku}", "tenant_id": TENANT, "sku": sku, "name": name, "mrp": float(mrp), "category": cat,
             "division": "Furniture", "status": "Active", "images": [], "thumb": "", "vendor_id": vendor_id,
             "vendor_code": "VEN-LC" if vendor_id == "v-lc" else "VEN-TZ", **SECRET} for sku, name, mrp, cat in rows]


@pytest.fixture()
def combos(kits):
    client, db = kits
    asyncio.run(db.vendors.insert_many([
        {"id": "v-lc", "tenant_id": TENANT, "code": "VEN-LC", "name": "Living Concepts", "vendor_type": "Supplier"},
        {"id": "v-tz", "tenant_id": TENANT, "code": "VEN-TZ", "name": "Trezure", "vendor_type": "Supplier"},
    ]))
    asyncio.run(db.virtual_items.insert_many(_items("v-lc", "LC") + _items("v-tz", "TZ")[:6]))
    return client, db


def _combo(client, who="boss", **body):
    r = _do(client, who, "POST", "/api/studio/kits/from-template", {"template": "2BHK", "collection": "v-lc", **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_templates_and_collections_for_builders_only(combos):
    client, _ = combos
    r = _do(client, "boss", "GET", "/api/studio/kits/templates")
    assert r.status_code == 200, r.text
    d = r.json()
    assert [t["key"] for t in d["templates"]] == ["2BHK", "3BHK"] and d["band"] == {"min": 500000.0, "max": 600000.0}
    cols = {c["id"]: c for c in d["collections"]}
    assert cols["v-lc"]["label"] == "Living Concepts" and cols["v-lc"]["products"] == 30 and cols["v-tz"]["products"] == 6
    # a landing-price holder who may not see supplier names gets the vendor code
    rep = _cost_rep(client, "GET", "/api/studio/kits/templates")
    assert rep.status_code == 200 and "Living Concepts" not in rep.text
    assert {c["label"] for c in rep.json()["collections"]} >= {"VEN-LC", "VEN-TZ"}
    for who in ("rep1", "viewer", "leadsonly", "legacy"):
        assert _do(client, who, "GET", "/api/studio/kits/templates").status_code == 403, who
        assert _do(client, who, "POST", "/api/studio/kits/from-template", {"template": "2BHK"}).status_code == 403, who


@pytest.mark.parametrize("tpl,style,beds", [("2BHK", "static", 2), ("3BHK", "recliner", 3)])
def test_a_combo_is_filled_from_one_collection_inside_the_band(combos, tpl, style, beds):
    client, _ = combos
    k = _combo(client, template=tpl, sofa_style=style)
    assert k["status"] == "Draft" and k["flat_type"] == tpl and k["combo"] == {"template": tpl, "sofa_style": style, "collection": "v-lc", "gaps": [], "notes": []}
    assert k["band_min"] == 500000 and k["band_max"] == 600000
    assert k["fill"]["band"]["status"] == "within" and not k["fill"]["gaps"]
    assert k["card"]["band"] == {"min": 500000.0, "max": 600000.0, "status": "within"}
    assert 500000 <= k["card"]["price"] <= 600000 and "margin" in k["card"]          # the builder sees the margin
    skus = [s["default_sku"] for s in k["slots"]] + [o for s in k["slots"] for o in s["options"]]
    assert all(s.startswith("LC") for s in skus)                                       # one collection only
    assert sum(s["label"].endswith("bed") for s in k["slots"]) == beds
    sofa = next(s for s in k["slots"] if s["label"] == "3-seater sofa")
    assert sofa["default_sku"].startswith("LCR3" if style == "recliner" else "LCS3")
    assert sofa["id"] in k["card"]["swaps"]


def test_bad_combo_requests(combos):
    client, _ = combos
    assert _do(client, "boss", "POST", "/api/studio/kits/from-template", {"template": "9BHK"}).status_code == 400
    assert _do(client, "boss", "POST", "/api/studio/kits/from-template", {"template": "2BHK", "collection": "v-nope"}).status_code == 400
    assert _do(client, "boss", "POST", "/api/studio/kits/from-template", {"template": "2BHK", "sofa_style": "futon"}).status_code == 400
    small = _combo(client, collection="v-tz")                                          # six sofas only: the rest are gaps
    assert any("Dining set" in g for g in small["fill"]["gaps"]) and any("bed" in g for g in small["fill"]["gaps"])


def test_partners_see_the_combo_price_and_swaps_but_never_cost(combos):
    client, _ = combos
    k = _combo(client)
    r = _do(client, "boss", "POST", f"/api/studio/kits/{k['id']}/publish")
    assert r.status_code == 200, r.text
    lst = _do(client, "rep1", "GET", "/api/studio/kits")
    row = next(x for x in lst.json()["kits"] if x["id"] == k["id"])
    assert row["price"] == k["card"]["price"] and row["band"]["status"] == "within"
    assert not _leaks(lst.text) and "discount_pct" not in row
    view = _do(client, "rep1", "GET", f"/api/studio/kits/{k['id']}")
    assert view.status_code == 200 and "margin" not in view.json()["card"]
    assert not _leaks(view.text) and "v-lc" not in view.text and "Living Concepts" not in view.text
    swaps = view.json()["card"]["swaps"]
    sofa = next(s for s in view.json()["slots"] if s["label"] == "3-seater sofa")
    first = swaps[sofa["id"]][0]
    priced = _do(client, "rep1", "POST", f"/api/studio/kits/{k['id']}/price", {"selections": {sofa["id"]: first["sku"]}})
    assert priced.status_code == 200 and priced.json()["price"] == pytest.approx(first["price"], abs=0.05)
    assert not _leaks(priced.text)
    # people who see no prices get neither the price nor the band in the list
    lo = _do(client, "stockonly", "GET", "/api/studio/kits").json()["kits"]
    assert all("price" not in x and "band" not in x for x in lo)



def test_the_kit_list_price_follows_a_target_kit_price_and_the_draft_keeps_its_warnings(combos):
    client, _ = combos
    small = _combo(client, collection="v-tz")
    got = _do(client, "boss", "GET", f"/api/studio/kits/{small['id']}").json()
    assert got["combo"]["gaps"] and got["combo"]["gaps"] == small["fill"]["gaps"]       # still there on reopening
    assert "combo" not in _do(client, "rep1", "GET", f"/api/studio/kits/{small['id']}").text
    k = _combo(client)
    r = _do(client, "boss", "PUT", f"/api/studio/kits/{k['id']}", {"kit_price": 550000, "expected_revision": k["revision"]})
    assert r.status_code == 200, r.text
    detail = r.json()["card"]["price"]
    row = next(x for x in _do(client, "boss", "GET", "/api/studio/kits").json()["kits"] if x["id"] == k["id"])
    assert detail == 550000 and row["price"] == detail
