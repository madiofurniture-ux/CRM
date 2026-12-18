"""Clearance combos over HTTP (docs/CLEARANCE_COMBOS.md): the list built from today's stock, who sees prices and who
sees cost and margin, hide / price override kept through rebuilds, a combo going Sold out when an order takes its
pieces, the offer sheet, the draft quotation at the offer price, and other companies."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
from test_architect_studio import NOW, TENANT, _do, world  # noqa: E402,F401

STRICT_ROLES = True

STOCK = [
    {"sku": "T1", "name": "Walnut dining table 6 seater", "mrp": 60000.0, "cost": 30111.0, "qty": 1, "date_added": "2025-01-01"},
    {"sku": "C1", "name": "Walnut dining chair", "mrp": 9000.0, "cost": 4011.0, "qty": 6, "date_added": "2025-03-01"},
    {"sku": "B1", "name": "King bed Aria", "mrp": 70000.0, "cost": 38123.0, "qty": 1},
    {"sku": "M1", "name": "King mattress ortho", "mrp": 30000.0, "cost": 15037.0, "qty": 1},
    {"sku": "R1", "name": "Leather recliner 2 seater", "mrp": 70000.0, "qty": 1},           # no landing price
    {"sku": "CT1", "name": "Marble centre table", "mrp": 20000.0, "cost": 9013.0, "qty": 1},
]


@pytest.fixture()
def shop(world):
    client, db = world
    asyncio.run(db.inventory.insert_many([{"id": "inv-" + s["sku"], "tenant_id": TENANT, "division": "Furniture",
                                           "status": "In Stock", "created_at": NOW, **s} for s in STOCK]))
    return client, db


def _list(client, who="boss", qs=""):
    r = _do(client, who, "GET", "/api/clearance/combos" + qs)
    assert r.status_code == 200, r.text
    return r.json()


def test_combos_are_built_from_stock_with_margin_for_the_admin(shop):
    client, _ = shop
    d = _list(client)
    titles = {c["title"]: c for c in d["rows"]}
    dining = titles["Walnut dining table 6 seater + 6 chairs"]
    assert dining["code"].startswith("CLR-") and dining["price"] == 95999 and dining["band_label"] == "Under ₹1 lakh"
    assert dining["list_total"] == 114000 and dining["sets_free"] == 1 and dining["margin"]["status"] == "ok"
    assert d["rows"][0]["recipe"] == "dining"                         # oldest stock first
    assert "King bed Aria + mattress" in titles and d["can_manage"] is True
    assert "margin_floor_pct" in d["settings"] and d["settings"]["discount_pct"] == 15
    assert set(d["recipes"]) == {"dining", "bed", "sofa"}


def test_recliner_with_centre_table_priced_from_mrp_without_a_landing_price(shop):
    client, _ = shop
    rows = {c["title"]: c for c in _list(client)["rows"]}
    sofa = rows["Leather recliner 2 seater + centre table"]
    assert sofa["recipe"] == "sofa" and sofa["list_total"] == 90000 and sofa["price"] == 75999   # 15% off MRP
    assert sofa["margin"]["status"] == "unknown" and sofa["margin"]["net_pct"] is None


@pytest.mark.parametrize("who", ["rep1", "viewer", "stockonly"])
def test_sales_and_stock_people_see_prices_never_cost(shop, who):
    client, _ = shop
    d = _do(client, who, "GET", "/api/clearance/combos").json()
    assert d["rows"] and d["can_manage"] is False
    # Walk the answer rather than search its text: random ids and timestamps can hold "30111" or "4011" by chance.
    keys, numbers = set(), set()

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                keys.add(k)
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            numbers.add(float(v))

    walk(d)
    for key in ("margin", "cost", "margin_floor_pct", "target_margin_pct", "target_margin", "net_margin_pct",
                "discount_pct", "max_discount_pct"):
        assert key not in keys, key
    costs = {30111.0, 4011.0, 38123.0, 15037.0, 9013.0, 30111.0 + 6 * 4011.0, 38123.0 + 15037.0}   # pieces and combos
    assert not (numbers & costs), numbers & costs
    assert _do(client, who, "POST", "/api/clearance/combos/rebuild").status_code == 403
    assert _do(client, who, "PUT", f"/api/clearance/combos/{d['rows'][0]['id']}", {"status": "Hidden"}).status_code == 403
    assert _do(client, who, "GET", "/api/clearance/settings").status_code == 403


@pytest.mark.parametrize("who", ["leadsonly", "legacy"])
def test_others_get_nothing(shop, who):
    client, _ = shop
    assert _do(client, who, "GET", "/api/clearance/combos").status_code == 403


def test_another_company_sees_none(shop):
    client, _ = shop
    _list(client)
    assert _list(client, "outsider")["rows"] == []


def test_hide_and_typed_price_survive_a_rebuild(shop):
    client, _ = shop
    rows = _list(client)["rows"]
    dining = next(c for c in rows if c["recipe"] == "dining")
    bed = next(c for c in rows if c["recipe"] == "bed")
    r = _do(client, "boss", "PUT", f"/api/clearance/combos/{dining['id']}", {"price": 95000})
    assert r.status_code == 200, r.text
    assert r.json()["price"] == 95000 and r.json()["price_override"] is True
    assert _do(client, "boss", "PUT", f"/api/clearance/combos/{dining['id']}", {"price": 999999}).status_code == 400
    assert _do(client, "boss", "PUT", f"/api/clearance/combos/{bed['id']}", {"status": "Hidden"}).status_code == 200
    assert _do(client, "boss", "POST", "/api/clearance/combos/rebuild").status_code == 200
    after = {c["id"]: c for c in _list(client, qs="?status=All")["rows"]}
    assert after[dining["id"]]["price"] == 95000 and after[bed["id"]]["status"] == "Hidden"
    assert _do(client, "boss", "PUT", f"/api/clearance/combos/{bed['id']}", {"status": "Active"}).status_code == 200


def test_a_combo_goes_sold_out_when_its_pieces_are_held(shop):
    client, db = shop
    dining = next(c for c in _list(client)["rows"] if c["recipe"] == "dining")
    asyncio.run(db.stock_movements.insert_one({"id": "mv1", "tenant_id": TENANT, "type": "Reservation", "product_id": "C1",
                                               "qty": 3, "created_at": NOW}))
    assert _do(client, "boss", "POST", "/api/clearance/combos/rebuild").status_code == 200
    rows = {c["id"]: c for c in _list(client, qs="?status=All")["rows"]}
    assert rows[dining["id"]]["status"] == "Sold out"
    assert dining["id"] not in {c["id"] for c in _list(client)["rows"]}


def test_settings_are_for_the_admin_and_rebuild_the_list(shop):
    client, _ = shop
    _list(client)
    r = _do(client, "boss", "PUT", "/api/clearance/settings", {"recipes": ["bed"]})
    assert r.status_code == 200, r.text
    active = _list(client)["rows"]
    assert {c["recipe"] for c in active} == {"bed"}
    assert _do(client, "boss", "PUT", "/api/clearance/settings", {"discount_pct": "x"}).status_code == 400
    assert _do(client, "boss", "PUT", "/api/clearance/settings", {"discount_pct": 30, "max_discount_pct": 20}).status_code == 400


def test_offer_sheet_and_share_text_carry_no_cost(shop):
    client, _ = shop
    c = _list(client, "rep1")["rows"][0]
    pdf = _do(client, "rep1", "GET", f"/api/clearance/combos/{c['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    text = _do(client, "rep1", "GET", f"/api/clearance/combos/{c['id']}/share-text").json()["text"]
    assert "+ GST" in text and "30,111" not in text and "30111" not in text


def test_a_combo_becomes_a_draft_quote_at_the_offer_price(shop):
    client, db = shop
    c = next(c for c in _list(client, "rep1")["rows"] if c["recipe"] == "dining")
    body = {"customer_id": "c1", "client_request_id": "abc"}
    r = _do(client, "rep1", "POST", f"/api/clearance/combos/{c['id']}/request-quotation", body)
    assert r.status_code == 200, r.text
    q = r.json()
    again = _do(client, "rep1", "POST", f"/api/clearance/combos/{c['id']}/request-quotation", body).json()
    qid = q.get("id") or q.get("quote", {}).get("id")
    assert qid and (again.get("id") or again.get("quote", {}).get("id")) == qid
    quote = asyncio.run(db.quotes.find_one({"id": qid}))
    lines = asyncio.run(db.quote_lines.find({"quote_id": qid}).to_list(10))
    assert quote["status"] == "Draft" and quote["clearance_code"] == c["code"] and len(lines) == 2
    assert {ln["sku"]: ln["qty"] for ln in lines} == {"T1": 1, "C1": 6}
    assert _do(client, "viewer", "POST", f"/api/clearance/combos/{c['id']}/request-quotation", body).status_code == 403
    assert _do(client, "rep1", "POST", f"/api/clearance/combos/{c['id']}/request-quotation", {}).status_code == 400


def test_the_background_sweep_rebuilds_each_company(shop):
    client, db = shop
    _list(client)
    asyncio.run(db.inventory.update_one({"sku": "M1"}, {"$set": {"qty": 0}}))
    out = asyncio.run(server.run_clearance_rebuilds())
    assert out["companies"] >= 1
    bed = asyncio.run(db.clearance_combos.find_one({"recipe": "bed"}))
    assert bed["status"] == "Sold out"
