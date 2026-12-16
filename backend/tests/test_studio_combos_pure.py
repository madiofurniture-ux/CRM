"""Flat combos (studio_combos.py): reading what a product is, filling a 2BHK / 3BHK template from one collection so
the combo lands in its band, swap choices from the same collection, and what each swap does to the price."""
import itertools
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import studio_combos as sc  # noqa: E402
import studio_kits as skits  # noqa: E402


def P(sku, name, mrp, category="", subtitle=""):
    return {"sku": sku, "name": name, "mrp": mrp, "category": category, "subtitle": subtitle}


@pytest.mark.parametrize("name,category,kind,extra", [
    ("Milano 3 Seater Sofa", "Sofas", "sofa", {"seats": 3, "recliner": False}),
    ("Oslo 2 Str Fabric Sofa", "", "sofa", {"seats": 2}),
    ("Lazio 3 Seater Recliner", "Recliners", "sofa", {"seats": 3, "recliner": True}),
    ("Roma 1 Seater Recliner", "Recliners", "accent_chair", {"recliner": True}),
    ("Verona 3+2 Sofa Set", "Living", "sofa", {"set": True}),
    ("Aspen King Size Bed with storage", "Beds", "bed", {"size": "king"}),
    ("Aspen Queen Bed", "Bedroom", "bed", {"size": "queen"}),
    ("Nordic Cot", "Bedroom", "bed", {"size": ""}),
    ("Siena 6 Seater Dining Set", "Dining", "dining", {"seats": 6}),
    ("Wing Chair Velvet", "Seating", "accent_chair", {}),
    ("Lounge Chair Teak", "", "accent_chair", {}),
])
def test_what_a_product_is(name, category, kind, extra):
    c = sc.classify(P("X", name, 1, category))
    assert c and c["kind"] == kind, (name, c)
    for k, v in extra.items():
        assert c[k] == v, (name, k, c)


@pytest.mark.parametrize("name,category", [
    ("Walnut Bedside Table", "Bedroom"), ("Dining Chair Oak", "Dining"), ("Sofa cum Bed", "Living"),
    ("Office Chair Mesh", "Seating"), ("Coffee Table", "Living"), ("Bar Stool", "Dining"), ("Wardrobe 3 door", "Bedroom"),
])
def test_pieces_a_combo_does_not_take(name, category):
    c = sc.classify(P("X", name, 1, category))
    assert c is None or c["kind"] not in ("bed", "dining") or name == "Sofa cum Bed", (name, c)
    if name == "Sofa cum Bed":
        assert c is None or c["kind"] == "sofa"
    if name in ("Dining Chair Oak", "Bar Stool", "Office Chair Mesh"):
        assert c is None


def collection():
    out = []
    for n, price in enumerate((60000, 80000, 95000, 120000)):
        out.append(P(f"S3-{n}", f"Model {n} 3 Seater Sofa", price, "Sofas"))
        out.append(P(f"S2-{n}", f"Model {n} 2 Seater Sofa", price * 0.7, "Sofas"))
        out.append(P(f"R3-{n}", f"Model {n} 3 Seater Recliner", price * 1.4, "Recliners"))
        out.append(P(f"R2-{n}", f"Model {n} 2 Seater Recliner", price, "Recliners"))
    for n, price in enumerate((70000, 90000, 110000, 140000)):
        out.append(P(f"BK-{n}", f"Bed {n} King Size", price, "Beds"))
        out.append(P(f"BQ-{n}", f"Bed {n} Queen Size", price * 0.85, "Beds"))
        out.append(P(f"DN-{n}", f"Dining {n} 6 Seater Set", price, "Dining"))
    out += [P("AC-1", "Wing Chair", 18000, "Seating"), P("AC-2", "Accent Chair Boucle", 26000), P("AC-3", "Lounge Chair", 40000)]
    out += [P("CT-1", "Coffee Table", 20000, "Living"), P("ZZ-0", "3 Seater Sofa no price", 0)]
    return out


ids = itertools.count(1)


def _ids():
    return f"s{next(ids)}"


@pytest.mark.parametrize("tpl,style", [("2BHK", "static"), ("3BHK", "static"), ("2BHK", "recliner"), ("3BHK", "recliner")])
def test_a_template_lands_in_its_band_from_one_collection(tpl, style):
    out = sc.fill(tpl, collection(), style=style, make_id=_ids)
    assert out["band"] == {"min": 500000.0, "max": 600000.0, "status": "within"}, out["total"]
    assert 500000 <= out["total"] <= 600000 and not out["gaps"]
    labels = [s["label"] for s in out["slots"]]
    beds = 3 if tpl == "3BHK" else 2
    assert sum("bed" in x.lower() for x in labels) == beds
    assert "3-seater sofa" in labels and "2-seater sofa" in labels and "Dining set" in labels
    chair = next(s for s in out["slots"] if s["label"].startswith("Accent"))
    assert chair["optional"] and chair["qty"] == (2 if tpl == "3BHK" else 1)
    sofa = next(s for s in out["slots"] if s["label"] == "3-seater sofa")
    assert sofa["default_sku"].startswith("R3" if style == "recliner" else "S3")
    swaps = set(sofa["options"])
    assert any(x.startswith("R") for x in swaps) and any(x.startswith("S") for x in swaps)     # static and recliner both offered
    assert all(len(s["options"]) <= 8 and s["default_sku"] not in s["options"] for s in out["slots"])
    assert "CT-1" not in str(out["slots"]) and "ZZ-0" not in str(out["slots"])                   # no coffee table, nothing unpriced
    king = next(s for s in out["slots"] if s["label"] == "King bed")
    assert king["default_sku"].startswith("BK") and all(o.startswith("B") for o in king["options"])
    # the slots are a valid kit as they stand, and the kit's own price card agrees
    clean = skits.clean_slots(out["slots"], _ids)
    prods = {p["sku"]: p for p in collection()}
    kit = {**out["fields"], "slots": clean}
    card = skits.price_card(kit, [(s, s["default_sku"]) for s in clean if not s["optional"]], prods, {})
    assert card["price"] == out["total"] and card["band"]["status"] == "within"
    assert out["fields"]["flat_type"] == tpl and out["fields"]["range"] == ("Premium" if style == "recliner" else "Value")


def test_gaps_and_near_fits_are_named_not_invented():
    pool = [P("S3", "Classic 3 Seater Sofa", 150000), P("S2", "Classic 2 Seater Sofa", 110000), P("B", "Teak Cot", 90000)]
    out = sc.fill("2BHK", pool, style="recliner", make_id=_ids)
    assert any("Dining set" in g for g in out["gaps"]) and any("Accent chair" in g for g in out["gaps"])
    assert any("no recliner" in n for n in out["notes"]) and any("check the size" in n for n in out["notes"])
    assert [s["label"] for s in out["slots"]] == ["3-seater sofa", "2-seater sofa", "King bed", "Queen bed"]
    assert out["band"]["status"] == "below"


def test_a_sofa_set_takes_the_two_seaters_place():
    pool = [P("SET", "Verona 3+2 Sofa Set", 200000), P("BK", "King Bed", 150000), P("BQ", "Queen Bed", 120000),
            P("DN", "6 Seater Dining Set", 80000)]
    out = sc.fill("2BHK", pool, make_id=_ids)
    labels = [s["label"] for s in out["slots"]]
    assert "2-seater sofa" not in labels and any("sofa set" in n for n in out["notes"])
    assert out["total"] == 550000.0 and out["band"]["status"] == "within"



def test_a_sofa_set_swaps_only_for_another_set_and_a_single_sofa_never_for_a_set():
    """A set takes the 2-seater's place too, so swapping it for a single 3-seater (or a single one for a set) would
    leave the kit a sofa short or a sofa over."""
    sets = [P("SET1", "Verona 3+2 Sofa Set", 200000), P("SET2", "Milan 3+2 Sofa Set", 210000)]
    singles = [P("S3", "Oslo 3 Seater Sofa", 190000), P("S2", "Oslo 2 Seater Sofa", 90000)]
    rest = [P("BK", "King Bed", 150000), P("BQ", "Queen Bed", 120000), P("DN", "6 Seater Dining Set", 80000)]
    out = sc.fill("2BHK", sets + singles + rest, make_id=_ids)
    sofa = next(s for s in out["slots"] if s["label"] == "3-seater sofa")
    picked_set = sofa["default_sku"].startswith("SET")
    for o in sofa["options"]:
        assert o.startswith("SET") == picked_set, (sofa["default_sku"], sofa["options"])
    out = sc.fill("2BHK", sets[:1] + [P("S3", "Oslo 3 Seater Sofa", 60000), P("S2", "Oslo 2 Seater Sofa", 50000)] + rest,
                  make_id=_ids)
    sofa = next(s for s in out["slots"] if s["label"] == "3-seater sofa")
    assert all(o.startswith("SET") == sofa["default_sku"].startswith("SET") for o in sofa["options"])

def test_bad_requests():
    with pytest.raises(sc.ComboError):
        sc.fill("4BHK", collection())
    with pytest.raises(sc.ComboError):
        sc.fill("2BHK", collection(), style="bean bag")
    with pytest.raises(sc.ComboError):
        sc.fill("2BHK", [P("CT", "Coffee Table", 1000)])
    with pytest.raises(sc.ComboError):
        sc.fill("2BHK", collection(), band=(600000, 500000))


def test_what_each_swap_does_to_the_price_and_band():
    out = sc.fill("2BHK", collection(), make_id=_ids)
    slots = skits.clean_slots(out["slots"], _ids)
    prods = {p["sku"]: p for p in collection()}
    kit = {**out["fields"], "slots": slots, "discount_pct": 10}
    chosen = skits.choose(slots)
    card = skits.price_card(kit, chosen, prods, {})
    eff = sc.swap_effects(card, slots, prods)
    sofa = next(s for s in slots if s["label"] == "3-seater sofa")
    rows = {r["slot_id"]: r for r in card["rows"]}
    for e in eff[sofa["id"]]:
        expect = round((prods[e["sku"]]["mrp"] - rows[sofa["id"]]["unit_price"]) * 0.9, 2)
        assert e["delta"] == expect and e["price"] == round(card["price"] + expect, 2)
        assert e["band"] in ("within", "below", "above")
        # the same configuration priced for real agrees
        real = skits.price_card(kit, skits.choose(slots, {sofa["id"]: e["sku"]}), prods, {})
        assert abs(real["price"] - e["price"]) < 0.05
    assert "cost" not in str(eff)
