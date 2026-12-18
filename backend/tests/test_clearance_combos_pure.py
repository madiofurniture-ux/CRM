"""Clearance combos, the pure rules (clearance_combos.py, docs/CLEARANCE_COMBOS.md): what a piece is, which pieces go
together, the offer price against the bands and the margin rules, and how a rebuild treats saved combos."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import clearance_combos as clr  # noqa: E402

S = clr.clean_settings({})


def item(sku, name, mrp, qty=1, **extra):
    return {"id": "i-" + sku, "sku": sku, "name": name, "mrp": mrp, "qty": qty, "division": "Furniture", "status": "In Stock", **extra}


def test_settings_defaults_and_checks():
    assert S["bands"] == [100000.0, 150000.0, 200000.0] and S["discount_pct"] == 15 and S["max_discount_pct"] == 25
    assert S["margin_floor_pct"] == 10 and S["recipes"] == ["dining", "bed", "sofa"]
    assert clr.clean_settings({"margin_floor_pct": "", "bands": [200000, 100000]})["bands"] == [100000, 200000]
    with pytest.raises(clr.ComboError):
        clr.clean_settings({"discount_pct": 30, "max_discount_pct": 20})
    with pytest.raises(clr.ComboError):
        clr.clean_settings({"discount_pct": "lots"})
    assert clr.clean_settings({"discount_pct": 35})["max_discount_pct"] == 35      # most off follows a bigger discount
    # Saved settings from before the MRP revamp: the old bedroom kind and target margin are dropped quietly.
    old = clr.clean_settings({"recipes": ["dining", "bedroom", "nope"], "target_margin_pct": 18})
    assert old["recipes"] == ["dining"] and "target_margin_pct" not in old


def test_roles_sets_seats_and_sizes():
    assert clr.role_of({"name": "DINING CHAIR CH763"}) == "Dining Chairs"
    assert clr.role_of({"name": "Oak dining table 6 seater"}) == "Dining Tables"
    assert clr.role_of({"name": "King size hydraulic bed"}) == "Beds"
    assert clr.role_of({"name": "Bedside table"}) == "Side Tables"
    assert clr.role_of({"name": "Ortho mattress queen"}) == "Mattresses"
    assert clr.role_of({"name": "Leather recliner 1 seater"}) == "Recliners"
    assert clr.role_of({"name": "Marble centre table"}) == "Coffee Tables"
    assert clr.is_whole_set({"name": "Dining set 6 seater"}) and not clr.is_whole_set({"name": "Dining table 6 seater"})
    assert clr.seats_of({"name": "Marble dining table 4 seater"}, 6) == 4 and clr.seats_of({"name": "Round table"}, 6) == 6
    assert clr.size_of({"name": "Queen bed walnut"}) == "queen" and clr.size_of({"name": "Bed"}) == ""


def test_offer_price_comes_from_mrp():
    # MRP 1,14,000 less 15% = 96,900 -> ₹95,999 under 1 lakh, whatever the landing cost
    for cost in (0, 30000):
        o = clr.offer_price(114000, cost, S)
        assert o["price"] == 95999 and o["band"] == 100000 and o["band_label"] == "Under ₹1 lakh" and not o["stretched"]
    # MRP 1,25,000: 15% off is 1,05,999, just over 1 lakh; 99,999 is 20% off, within the most off (25%) -> stretched
    o = clr.offer_price(125000, 0, S)
    assert o["price"] == 99999 and o["stretched"] and o["saving_pct"] == 20.0
    # MRP 1,30,000: 99,999 would be 23% off but 1,09,999 is more than 8% over the band -> stays under 1.5 lakh
    o = clr.offer_price(130000, 0, S)
    assert o["price"] == 109999 and o["band"] == 150000 and not o["stretched"]
    # MRP 2,40,000: 2,03,999 pulled to 1,99,999 under 2 lakh
    assert clr.offer_price(240000, 0, S)["price"] == 199999
    assert clr.offer_price(400000, 0, S) is None                       # above the top band


def test_offer_price_keeps_the_lowest_margin_when_costs_are_known():
    # cost 1,05,000: the 10% floor is 1,16,667, above 15% off MRP (1,09,999) -> lifted to 1,16,999, 10% saving
    o = clr.offer_price(130000, 105000, S)
    assert o["price"] == 116999 and o["price"] >= clr.price_at_margin(105000, 10, S) and o["saving_pct"] == 10.0
    # cost 92,000 on MRP 1,25,000: 99,999 breaks the floor (1,02,223), so no pull under 1 lakh
    o = clr.offer_price(125000, 92000, S)
    assert o["band"] == 150000 and o["price"] >= clr.price_at_margin(92000, 10, S)
    assert clr.offer_price(50000, 48000, S) is None                    # the floor is above MRP: no offer


def test_margin_card():
    card = clr.margin_card(84999, 70000, S)
    assert card["status"] == "ok" and 17 < card["net_pct"] < 18 and card["discount_pct"] == 15
    assert clr.margin_card(80000, 75000, S)["status"] == "below"
    unknown = clr.margin_card(84999, 0, S)
    assert unknown["status"] == "unknown" and unknown["net_pct"] is None and unknown["cost"] is None


def _stock():
    items = [item("T1", "Walnut dining table 6 seater", 60000, date_added="2025-01-01"),
             item("C1", "Walnut dining chair", 9000, qty=8),
             item("C2", "Plain dining chair", 7000, qty=6),
             item("C3", "Tiny dining chair", 7000, qty=3),                     # not enough for six
             item("B1", "King bed Aria", 70000), item("M1", "King mattress ortho", 30000),
             item("M2", "Queen mattress", 25000), item("X1", "Dining set 4 seater", 50000),
             item("S1", "Bedside table Aria", 8000, qty=2), item("NOC", "Dining table no cost", 40000),
             item("SF1", "Grey 3 seater sofa", 60000), item("R1", "Leather recliner 1 seater", 45000),
             item("CT1", "Marble centre table", 20000)]
    positions = {i["sku"]: {"available": i["qty"]} for i in items}
    positions["C2"] = {"available": 2}                                         # four of six held by an order
    costs = {"T1": 30000, "C1": 4000, "C2": 3500, "C3": 3000, "B1": 38000, "M1": 15000, "M2": 12000, "X1": 30000, "S1": 4000,
             "SF1": 30000, "CT1": 9000}
    ages = {"T1": 400, "C1": 200, "B1": 30, "M1": 30, "S1": 30, "R1": 500}
    return clr.pieces(items, positions, S, ages), costs


def test_build_pairs_pieces_and_skips_what_does_not_fit():
    stock, costs = _stock()
    combos = clr.build(stock, costs, S)
    titles = [c["title"] for c in combos]
    dining = [c for c in combos if c["recipe"] == "dining"]
    assert [c["parts"][1]["sku"] for c in dining] == ["C1", "C1"]            # C2 has only two free, C3 three
    d = dining[0]
    assert d["title"] == "Walnut dining table 6 seater + 6 chairs" and d["pieces"] == 7 and d["list_total"] == 114000
    assert d["price"] == 95999 and d["sets_free"] == 1 and d["age_days"] == 400   # 15% off MRP, rounded down
    assert combos[0]["title"] == "Leather recliner 1 seater + centre table"   # oldest stock first: the recliner
    bed = next(c for c in combos if c["recipe"] == "bed")
    assert [p["sku"] for p in bed["parts"]] == ["B1", "M1"]                  # the queen mattress never goes on a king bed
    assert not any("X1" in c["key"] for c in combos)                         # a whole set
    # A piece without a landing price still makes a combo; its margin is not known.
    noc = next(c for c in combos if "NOC" in c["key"])
    assert noc["margin_status"] == "unknown" and noc["net_margin_pct"] is None and noc["cost"] == 0
    sofas = [c for c in combos if c["recipe"] == "sofa"]
    assert {c["parts"][0]["sku"] for c in sofas} == {"SF1", "R1"} and all(c["parts"][1]["sku"] == "CT1" for c in sofas)
    assert {c["name"] for c in combos} == {"Dining set", "Bed + mattress", "Sofa or recliner + centre table"}
    assert all(c["margin_status"] in ("ok", "unknown") for c in combos)
    assert "cost" not in clr.strip_cost(combos[0]) and len(titles) == len(set(c["key"] for c in combos))


def test_min_age_keeps_only_old_stock():
    stock, costs = _stock()
    combos = clr.build(stock, costs, clr.clean_settings({"min_age_days": 100}))
    assert {c["recipe"] for c in combos} == {"dining", "sofa"}


def test_reconcile_inserts_updates_and_retires():
    stock, costs = _stock()
    fresh = [clr.strip_cost(c) for c in clr.build(stock, costs, S)]
    plan = clr.reconcile([], fresh, {}, "now")
    assert plan["counts"]["new"] == len(fresh) and not plan["update"]
    saved = [{"id": f"s{n}", **d} for n, d in enumerate(plan["insert"])]
    saved[0]["status"] = "Hidden"
    saved[1]["price_override"], saved[1]["price"] = True, 1000.0
    gone = {"id": "old", "key": "dining|T9x1|C9x6", "status": "Active", "parts": [{"sku": "T9", "qty": 1}]}
    later = clr.reconcile(saved + [gone], fresh, {"T9": 0}, "later")
    upd = dict(later["update"])
    assert upd["s0"]["status"] == "Hidden" and upd["s1"]["price"] == 1000.0 and upd["old"]["status"] == "Sold out"
    assert later["counts"]["new"] == 0 and later["counts"]["sold_out"] == 1


def test_share_text_has_no_cost():
    stock, costs = _stock()
    c = clr.strip_cost(clr.build(stock, costs, S)[0])
    text = clr.share_text(c, "MADIO")
    assert "Under ₹1 lakh" in text and "+ GST" in text and "30000" not in text and "30,000" not in text


def test_a_typed_price_is_cleared_when_it_is_no_longer_a_saving_and_visible_changes_are_counted():
    saved = [{"id": "a", "key": "k", "name": "T", "price": 95000, "price_override": True, "status": "Active", "list_total": 114000,
              "title": "T", "parts": [{"sku": "T1", "name": "Table", "qty": 1, "unit_price": 60000, "age_days": 10}]}]
    fresh = [{"key": "k", "recipe": "dining", "name": "T", "title": "T", "pieces": 1, "list_total": 90000, "price": 79999,
              "band": 100000, "band_label": "Under ₹1 lakh", "saving_pct": 11.1, "sets_free": 1, "age_days": 11,
              "stretched": False,
              "parts": [{"sku": "T1", "name": "Table", "qty": 1, "unit_price": 60000, "age_days": 11}]}]
    plan = clr.reconcile(saved, fresh, {"T1": 1}, "now", (100000, 150000))
    _, fields = plan["update"][0]
    assert fields["price"] == 79999 and fields["price_override"] is False and plan["counts"]["changed"] == 1
    # Only the age moved: nothing the offer pages print changed.
    same = [{**fresh[0], "list_total": 114000, "price": 95000, "saving_pct": 16.7}]
    kept = [{**saved[0], "band": 100000, "saving_pct": 16.7}]
    plan = clr.reconcile(kept, same, {"T1": 1}, "now", (100000, 150000))
    assert plan["update"][0][1]["price"] == 95000 and plan["counts"]["changed"] == 0
