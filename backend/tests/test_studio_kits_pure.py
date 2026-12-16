"""Studio kits, the pure rules (studio_kits.py): slots, swaps, the price and margin card, kit to quotation lines and
the kit PDF. No database or web server; tests/test_studio_kits.py covers the routes."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import studio_kits as sk  # noqa: E402

PRODUCTS = {
    "MV-1": {"sku": "MV-1", "name": "Oak Bed King", "mrp": 100000, "dimensions": "2100 x 1900", "unit": "Nos"},
    "MV-2": {"sku": "MV-2", "name": "Walnut Bed King", "mrp": 140000},
    "MV-3": {"sku": "MV-3", "name": "Sofa 3+2", "mrp": 150000},
    "MV-4": {"sku": "MV-4", "name": "Accent Chair", "mrp": 20000},
    "MV-5": {"sku": "MV-5", "name": "Mattress", "mrp": 30000},
    "MV-0": {"sku": "MV-0", "name": "Unpriced Rug", "mrp": 0},
}
COSTS = {"MV-1": 55000, "MV-2": 80000, "MV-3": 85000, "MV-4": 9000, "MV-5": 15000}


def _ids():
    n = iter(range(1, 100))
    return lambda: f"s{next(n)}"


def _kit(**kw):
    slots = sk.clean_slots([
        {"label": "Master bed", "room": "Master bedroom", "qty": 1, "default_sku": "MV-1", "options": ["MV-2", "MV-1"]},
        {"label": "Mattress", "room": "Master bedroom", "qty": 2, "default_sku": "MV-5"},
        {"label": "Sofa", "room": "Living room", "qty": 1, "default_sku": "MV-3"},
        {"label": "Accent chairs", "room": "Living room", "qty": 2, "default_sku": "MV-4", "optional": True},
    ], _ids())
    return {"code": "KIT-0001", "version": 1, "name": "2BHK Value", "flat_type": "2BHK", "range": "Value",
            "slots": slots, **kw}


def test_slots_are_cleaned_and_the_default_is_never_a_swap_choice():
    slots = _kit()["slots"]
    assert [s["id"] for s in slots] == ["s1", "s2", "s3", "s4"]
    assert slots[0]["options"] == ["MV-2"] and slots[1]["qty"] == 2 and slots[3]["optional"] is True
    assert sk.skus_of(slots) == ["MV-1", "MV-2", "MV-5", "MV-3", "MV-4"]
    assert sk.room_order(slots) == ["Living room", "Master bedroom"]


@pytest.mark.parametrize("row,msg", [
    ({"label": "Bed"}, "Choose a product"),
    ({"default_sku": "MV-1", "qty": 0}, "whole number"),
    ({"default_sku": "MV-1", "qty": 1.5}, "whole number"),
    ({"default_sku": "MV-1", "qty": 21}, "whole number"),
    ({"default_sku": "MV-1", "options": [f"MV-{i}" for i in range(10, 19)]}, "at most 8"),
])
def test_bad_slots_are_refused(row, msg):
    with pytest.raises(sk.KitError, match=msg):
        sk.clean_slots([row], _ids())


def test_too_many_slots_and_bad_fields_are_refused():
    with pytest.raises(sk.KitError, match="at most 30"):
        sk.clean_slots([{"default_sku": "MV-1"}] * 31, _ids())
    with pytest.raises(sk.KitError, match="Flat type"):
        sk.clean_fields({"name": "K", "flat_type": "6BHK"}, partial=False)
    with pytest.raises(sk.KitError, match="name"):
        sk.clean_fields({"name": "  "}, partial=False)
    with pytest.raises(sk.KitError, match="discount"):
        sk.clean_fields({"discount_pct": 75}, partial=True)
    assert sk.clean_fields({"name": "K"}, partial=False)["range"] == "Value"
    assert sk.clean_fields({"description": "x"}, partial=True) == {"description": "x"}


def test_settings_default_to_the_five_to_seven_lakh_band_and_no_floor():
    s = sk.clean_settings({})
    assert s == {"margin_floor_pct": None, "oc_pct": 0.0, "delivery_pct": 0.0, "band_min": 500000.0, "band_max": 700000.0}
    with pytest.raises(sk.KitError, match="lower figure"):
        sk.clean_settings({"band_min": 9, "band_max": 1})


def test_choices_swap_and_leave_out_only_what_is_allowed():
    slots = _kit()["slots"]
    chosen = sk.choose(slots, {"s1": "MV-2"}, ["s4"])
    assert [(s["id"], sku) for s, sku in chosen] == [("s1", "MV-2"), ("s2", "MV-5"), ("s3", "MV-3")]
    with pytest.raises(sk.KitError, match="can't be swapped"):
        sk.choose(slots, {"s1": "MV-3"})
    with pytest.raises(sk.KitError, match="part of every kit"):
        sk.choose(slots, {}, ["s1"])
    with pytest.raises(sk.KitError, match="slot this kit"):
        sk.choose(slots, {"nope": "MV-1"})


def test_price_card_without_costs_carries_no_cost_or_margin():
    kit = _kit(discount_pct=10)
    card = sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, sk.clean_settings({}))
    # 100000 + 2x30000 + 150000 + 2x20000 = 350000, less 10% = 315000
    assert card["list_total"] == 350000 and card["price"] == 315000 and card["discount"] == 35000
    assert card["pieces"] == 6 and card["band"]["status"] == "below"
    assert "margin" not in card and all("unit_cost" not in r for r in card["rows"])


def test_price_card_margin_floor_and_band_for_cost_holders():
    kit = _kit(discount_pct=0)
    settings = sk.clean_settings({"margin_floor_pct": 25, "oc_pct": 5, "delivery_pct": 3, "band_min": 300000})
    card = sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, settings, COSTS)
    m = card["margin"]
    # cost 55000 + 30000 + 85000 + 18000 = 188000; price 350000; gross 162000; oc 17500; delivery 10500; net 134000
    assert m["cost"] == 188000 and m["gross"] == 162000 and m["oc"] == 17500 and m["delivery"] == 10500
    assert m["net"] == 134000 and m["net_pct"] == 38.29 and m["status"] == "ok"
    assert card["band"] == {"min": 300000.0, "max": 700000.0, "status": "within"}
    strict = sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, {**settings, "margin_floor_pct": 40}, COSTS)
    assert strict["margin"]["status"] == "below"
    unset = sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, {**settings, "margin_floor_pct": None}, COSTS)
    assert unset["margin"]["status"] == "not_set"
    gap = sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, settings, {**COSTS, "MV-4": 0})
    assert gap["margin"]["status"] == "incomplete" and gap["margin"]["no_cost"] == ["MV-4"]
    clean = sk.strip_cost(card)
    assert "margin" not in clean and all("unit_cost" not in r and "cost_amount" not in r for r in clean["rows"])


def test_a_kit_price_becomes_a_discount_that_moves_with_swaps():
    kit = _kit(kit_price=280000)               # default kit lists at 350000 -> 20% off
    assert sk.effective_discount(kit, PRODUCTS) == pytest.approx(20.0)
    default = sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, sk.clean_settings({}))
    assert default["price"] == 280000 and default["discount_pct"] == 20.0
    odd = _kit(kit_price=300001)
    assert sk.price_card(odd, sk.choose(odd["slots"]), PRODUCTS, {})["price"] == 300001
    swapped = sk.price_card(kit, sk.choose(kit["slots"], {"s1": "MV-2"}), PRODUCTS, sk.clean_settings({}))
    assert swapped["list_total"] == 390000 and swapped["price"] == 312000
    assert sk.effective_discount(_kit(kit_price=900000), PRODUCTS) == 0.0
    assert sk.effective_discount(_kit(kit_price=1), PRODUCTS) == sk.MAX_DISCOUNT_PCT


def test_unpriced_and_missing_products_are_named():
    kit = _kit()
    kit["slots"].append({"id": "x", "label": "Rug", "room": "Living room", "qty": 1, "optional": False,
                         "default_sku": "MV-0", "options": [], "note": ""})
    kit["slots"].append({"id": "y", "label": "Lamp", "room": "Study", "qty": 1, "optional": False,
                         "default_sku": "MV-404", "options": [], "note": ""})
    card = sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, sk.clean_settings({}))
    assert card["unpriced"] == ["MV-0"] and card["missing"] == ["MV-404"]
    problems = sk.publish_problems(kit, PRODUCTS, lambda p: "Furniture")
    assert any("MV-404" in p for p in problems) and any("MV-0" in p and "no MADIO price" in p for p in problems)
    assert sk.publish_problems(_kit(), PRODUCTS, lambda p: "Furniture") == []
    assert any("D&W" in p for p in sk.publish_problems(_kit(), PRODUCTS, lambda p: "D&W"))
    assert sk.publish_problems({"slots": []}, PRODUCTS, lambda p: "Furniture") == ["Add at least one slot"]


def test_quote_plan_groups_by_room_with_real_quantities():
    kit = _kit()
    plan = sk.quote_plan(kit, sk.choose(kit["slots"], {"s1": "MV-2"}), PRODUCTS, 0)
    assert [ln["group"] for ln in plan["lines"]] == ["Living room", "Living room", "Master bedroom", "Master bedroom"]
    accent = plan["lines"][1]
    assert accent["qty"] == 2 and accent["price_auto"] is True and accent["mrp"] == 20000
    assert plan["lines"][2]["description"].startswith("Master bed: Walnut Bed King")
    discounted = sk.quote_plan(kit, sk.choose(kit["slots"]), PRODUCTS, 12.5)
    assert all(ln["discount_pct"] == 12.5 and "price_auto" not in ln for ln in discounted["lines"])
    assert "Size: 2100 x 1900" in discounted["lines"][2]["description"]
    assert not plan["needs_pricing"] and not plan["reasons"]


def test_codes_count_up():
    assert sk.next_code([]) == "KIT-0001"
    assert sk.next_code(["KIT-0007", "KIT-0002", "SET-0099", None]) == "KIT-0008"


def test_kit_pdf_renders_and_refuses_cost():
    pytest.importorskip("reportlab")
    kit = _kit(discount_pct=10, description="Everything for a two-bedroom flat.")
    card = sk.strip_cost(sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, sk.clean_settings({}), COSTS))
    for prices in (True, False):
        pdf = sk.render_pdf(kit=kit, card=card, pictures={}, sizes={"MV-1": "2100 x 1900"},
                            options={"s1": ["Walnut Bed King"]}, preset={"name": "MADIO"}, tenant_id="t1",
                            include_prices=prices, generated_on="15 Dec 2026")
        assert pdf.startswith(b"%PDF") and len(pdf) > 1500
    with pytest.raises(ValueError):
        sk.render_pdf(kit=kit, card=sk.price_card(kit, sk.choose(kit["slots"]), PRODUCTS, {}, COSTS), pictures={},
                      sizes={}, options={}, preset={}, tenant_id="t1")
