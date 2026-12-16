"""Studio kits over HTTP (docs/STUDIO_KITS.md): build, price, publish, version, quote and print a furniture kit.

Real app, in-memory database, the synthetic products and people of the Architect Studio suite. Covers who may build
and who may only read kits, the margin card for landing-price holders only (never a cost in anyone else's response,
in a quotation or in the PDF), publish checks, locked published versions, swaps and optional pieces, the draft
quotation grouped by room with real quantities and the kit discount, repeats, and other companies."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
from test_architect_studio import NOW, SECRET_COST, SECRET_VENDOR, TENANT, _do, world  # noqa: E402,F401

STRICT_ROLES = True    # the production default: an account with no Role gets nothing (tests/conftest.py)

LEAKS = (SECRET_VENDOR, "VEN-9", "SUP-77", "12345", "1500.0", "match_key")


def _cost_rep(client, method, path, body=None):
    """A sales person who may see landing prices (the "Landing prices and cash" set), but is not an administrator."""
    headers = {"Authorization": "Bearer " + auth.create_token("cr", "costrep", "user")}
    return client.request(method, path, headers=headers, **({"json": body} if body is not None else {}))


@pytest.fixture()
def kits(world):
    client, db = world
    asyncio.run(db.roles.insert_one({"id": "set-cash", "tenant_id": TENANT, "name": "Landing prices and cash",
                                     "kind": "permission_set", "permissions": [],
                                     "special": ["split_payments", "view_cash", "view_cost"]}))
    asyncio.run(db.users.insert_one({"id": "cr", "tenant_id": TENANT, "username": "costrep", "name": "Cost Rep", "role": "user",
                                     "role_id": "r-own", "permission_set_ids": ["set-cash"], "pin_hash": "x", "icon": "CR",
                                     "color": "#333333", "pages": [], "created_at": NOW}))
    return client, db


SLOTS = [
    {"label": "Dining table", "room": "Dining", "qty": 1, "default_sku": "MV-0001"},
    {"label": "Bar stools", "room": "Dining", "qty": 4, "default_sku": "ST-1", "optional": True},
    {"label": "Sofa", "room": "Living room", "qty": 1, "default_sku": "MV-0005", "options": ["MV-0001"]},
]


def _make(client, who="boss", **extra):
    body = {"name": "2BHK Value", "flat_type": "2BHK", "range": "Value", "slots": SLOTS, **extra}
    r = _do(client, who, "POST", "/api/studio/kits", body)
    assert r.status_code == 200, r.text
    return r.json()


def _publish(client, kid, who="boss"):
    r = _do(client, who, "POST", f"/api/studio/kits/{kid}/publish")
    assert r.status_code == 200, r.text
    return r.json()


def test_a_cost_holder_builds_a_kit_and_sees_its_margin(kits):
    client, _ = kits
    k = _make(client, discount_pct=10)
    assert k["code"] == "KIT-0001" and k["version"] == 1 and k["status"] == "Draft" and k["revision"] == 1
    assert [s["qty"] for s in k["slots"]] == [1, 4, 1] and k["rooms"] == ["Living room", "Dining"]
    card = k["card"]
    # 31200 + 4 x 4000 + 55000 = 102200 at list, less 10% = 91980
    assert card["list_total"] == 102200 and card["price"] == 91980 and card["pieces"] == 6
    assert card["margin"]["cost"] == SECRET_COST * 2 + 1500 * 4
    assert card["margin"]["status"] == "not_set"                 # the lowest margin is not decided yet
    assert card["band"]["status"] == "below"                     # well under 5 lakh
    second = _cost_rep(client, "POST", "/api/studio/kits", {"name": "3BHK Premium", "range": "Premium", "slots": SLOTS[:1]})
    assert second.status_code == 200, second.text
    assert second.json()["code"] == "KIT-0002" and second.json()["card"]["margin"]["cost"] == SECRET_COST


@pytest.mark.parametrize("who", ["rep1", "mgr", "viewer", "leadsonly", "legacy"])
def test_only_landing_price_holders_build_kits(kits, who):
    client, _ = kits
    r = _do(client, who, "POST", "/api/studio/kits", {"name": "Nope", "slots": SLOTS})
    assert r.status_code == 403
    kid = _make(client)["id"]
    assert _do(client, who, "PUT", f"/api/studio/kits/{kid}", {"name": "X", "expected_revision": 1}).status_code in (403, 404)
    assert _do(client, who, "GET", f"/api/studio/kits/{kid}").status_code in (403, 404)     # a draft is not shown
    assert _do(client, who, "GET", "/api/studio/kits/settings").status_code == 403


def test_bad_kits_are_refused(kits):
    client, _ = kits
    assert _do(client, "boss", "POST", "/api/studio/kits", {"name": "", "slots": SLOTS}).status_code == 400
    bad_qty = [{**SLOTS[0], "qty": 0}]
    assert _do(client, "boss", "POST", "/api/studio/kits", {"name": "K", "slots": bad_qty}).status_code == 400
    assert _do(client, "boss", "POST", "/api/studio/kits", {"name": "K", "flat_type": "9BHK"}).status_code == 400
    assert _do(client, "boss", "POST", "/api/studio/kits", {"name": "K", "discount_pct": 90}).status_code == 400


def test_drafts_are_saved_with_a_revision_guard(kits):
    client, _ = kits
    k = _make(client)
    r = _do(client, "boss", "PUT", f"/api/studio/kits/{k['id']}", {"name": "2BHK Value v1", "kit_price": 90000, "expected_revision": 1})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "2BHK Value v1" and r.json()["revision"] == 2
    assert r.json()["card"]["price"] == 90000 and r.json()["card"]["discount_pct"] == pytest.approx(11.94, abs=0.01)
    stale = _do(client, "boss", "PUT", f"/api/studio/kits/{k['id']}", {"name": "Other", "expected_revision": 1})
    assert stale.status_code == 409
    assert _do(client, "boss", "PUT", f"/api/studio/kits/{k['id']}", {"name": "Other"}).status_code == 400
    kept = r.json()["slots"]
    r = _do(client, "boss", "PUT", f"/api/studio/kits/{k['id']}", {"slots": kept[:2], "expected_revision": 2})
    assert [s["id"] for s in r.json()["slots"]] == [s["id"] for s in kept[:2]]      # slot ids survive a save


def test_publish_checks_products_and_locks_the_version(kits):
    client, _ = kits
    window = _make(client, slots=[*SLOTS, {"label": "Window", "room": "Living room", "default_sku": "MV-0002"}])
    r = _do(client, "boss", "POST", f"/api/studio/kits/{window['id']}/publish")
    assert r.status_code == 400 and "D&W" in r.text
    archived = _make(client, slots=[{"label": "Chair", "room": "Dining", "default_sku": "MV-0004"}])
    assert _do(client, "boss", "POST", f"/api/studio/kits/{archived['id']}/publish").status_code == 400
    empty = _make(client, slots=[])
    assert _do(client, "boss", "POST", f"/api/studio/kits/{empty['id']}/publish").status_code == 400

    k = _publish(client, _make(client)["id"])
    assert k["status"] == "Published"
    assert _do(client, "boss", "PUT", f"/api/studio/kits/{k['id']}", {"name": "X", "expected_revision": k["revision"]}).status_code == 409
    assert _do(client, "boss", "DELETE", f"/api/studio/kits/{k['id']}").status_code == 409
    v2 = _do(client, "boss", "POST", f"/api/studio/kits/{k['id']}/new-version").json()
    assert v2["version"] == 2 and v2["status"] == "Draft" and v2["code"] == k["code"] and v2["based_on"] == k["id"]
    assert _do(client, "boss", "POST", f"/api/studio/kits/{k['id']}/new-version").status_code == 409   # one draft at a time
    _publish(client, v2["id"])
    assert _do(client, "boss", "GET", f"/api/studio/kits/{k['id']}").json()["status"] == "Retired"
    listed = _do(client, "rep1", "GET", "/api/studio/kits").json()["kits"]
    assert [(x["code"], x["version"]) for x in listed] == [(k["code"], 2)]           # only the published version is offered
    assert listed[0]["slots"] == 3 and listed[0]["pieces"] == 6
    retired = _do(client, "boss", "POST", f"/api/studio/kits/{v2['id']}/retire").json()
    assert retired["status"] == "Retired" and _do(client, "rep1", "GET", "/api/studio/kits").json()["kits"] == []


def test_a_draft_can_be_deleted(kits):
    client, _ = kits
    k = _make(client)
    assert _do(client, "boss", "DELETE", f"/api/studio/kits/{k['id']}").json() == {"deleted": True}
    assert _do(client, "boss", "GET", f"/api/studio/kits/{k['id']}").status_code == 404


def test_sales_see_prices_but_never_cost_and_others_see_no_money(kits):
    client, _ = kits
    k = _publish(client, _make(client, discount_pct=10)["id"])
    r = _do(client, "rep1", "GET", f"/api/studio/kits/{k['id']}")
    assert r.status_code == 200 and r.json()["card"]["price"] == 91980 and "margin" not in r.json()["card"]
    assert r.json()["products"]["MV-0001"]["mrp"] == 31200 and r.json()["can_quote"] is True and r.json()["can_manage"] is False
    assert not any(x in r.text for x in LEAKS)
    priced = _do(client, "rep1", "POST", f"/api/studio/kits/{k['id']}/price", {"selections": {}, "exclude": []})
    assert priced.status_code == 200 and not any(x in priced.text for x in LEAKS)
    stock = _do(client, "stockonly", "GET", f"/api/studio/kits/{k['id']}")
    assert stock.status_code == 200 and stock.json()["card"] is None and "mrp" not in stock.json()["products"]["MV-0001"]
    assert "discount_pct" not in stock.json() and not any(x in stock.text for x in LEAKS)
    assert _do(client, "stockonly", "POST", f"/api/studio/kits/{k['id']}/price", {}).status_code == 403
    assert _do(client, "legacy", "GET", f"/api/studio/kits/{k['id']}").status_code == 403
    assert _do(client, "outsider", "GET", f"/api/studio/kits/{k['id']}").status_code == 404       # another company
    assert _do(client, "outsider", "GET", "/api/studio/kits").json()["kits"] == []


def test_swaps_and_optional_pieces_move_the_price(kits):
    client, _ = kits
    k = _publish(client, _make(client)["id"])
    sofa, stools = k["slots"][2]["id"], k["slots"][1]["id"]
    r = _do(client, "rep1", "POST", f"/api/studio/kits/{k['id']}/price", {"selections": {sofa: "MV-0001"}, "exclude": [stools]})
    assert r.status_code == 200, r.text
    assert r.json()["list_total"] == 31200 * 2 and r.json()["pieces"] == 2
    assert _do(client, "rep1", "POST", f"/api/studio/kits/{k['id']}/price", {"selections": {sofa: "MV-0002"}}).status_code == 400
    assert _do(client, "rep1", "POST", f"/api/studio/kits/{k['id']}/price", {"exclude": [sofa]}).status_code == 400


def test_the_margin_floor_is_an_admin_setting(kits):
    client, _ = kits
    assert _do(client, "boss", "GET", "/api/studio/kits/settings").json()["margin_floor_pct"] is None
    assert _cost_rep(client, "PUT", "/api/studio/kits/settings", {"margin_floor_pct": 30}).status_code == 403
    r = _do(client, "boss", "PUT", "/api/studio/kits/settings", {"margin_floor_pct": 30, "oc_pct": 5, "delivery_pct": 3})
    assert r.status_code == 200 and r.json()["band_min"] == 500000
    assert _do(client, "boss", "PUT", "/api/studio/kits/settings", {"margin_floor_pct": 200}).status_code == 400
    card = _make(client)["card"]
    # price 102200, cost 30690, gross 71510, OC 5110, delivery 3066 -> net 63334 = 61.97% of the price
    assert card["margin"]["net"] == 63334 and card["margin"]["status"] == "ok"
    _do(client, "boss", "PUT", "/api/studio/kits/settings", {"margin_floor_pct": 70})
    assert _make(client)["card"]["margin"]["status"] == "below"


def _quote_rows(db):
    return asyncio.run(db.quotes.find({}, {"_id": 0}).to_list(100))


def _line_rows(db, qid):
    return asyncio.run(db.quote_lines.find({"quote_id": qid}, {"_id": 0}).to_list(100))


def test_a_kit_becomes_a_draft_quotation_grouped_by_room(kits):
    client, db = kits
    k = _publish(client, _make(client, discount_pct=10)["id"])
    assert _do(client, "boss", "POST", f"/api/studio/kits/{_make(client)['id']}/request-quotation",
               {"customer_id": "c1"}).status_code == 409                           # drafts are not quoted
    sofa = k["slots"][2]["id"]
    body = {"customer_id": "c1", "project_id": "p1", "selections": {sofa: "MV-0001"}, "client_request_id": "req-1"}
    r = _do(client, "rep1", "POST", f"/api/studio/kits/{k['id']}/request-quotation", body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["created"] is True and out["quote"]["status"] == "Draft" and out["quote"]["quote_no"]
    [q] = _quote_rows(db)
    assert q["customer_id"] == "c1" and q["project_id"] == "p1" and q["division"] == "Furniture"
    assert q["kit_id"] == k["id"] and q["kit_code"] == "KIT-0001" and q["kit_version"] == 1
    assert q["kit_selection"] == {"selections": {sofa: "MV-0001"}, "exclude": []}
    assert not any(x in str(q) for x in LEAKS)
    lines = sorted(_line_rows(db, q["id"]), key=lambda ln: (ln["group"], ln["sku"]))
    assert [(ln["group"], ln["sku"], ln["qty"]) for ln in lines] == [
        ("Dining", "MV-0001", 1), ("Dining", "ST-1", 4), ("Living room", "MV-0001", 1)]
    assert all(ln["discount_pct"] == 10 for ln in lines)
    assert {ln["sku"]: ln["rate"] for ln in lines} == {"MV-0001": 28080.0, "ST-1": 3600.0}
    assert lines[2]["description"].startswith("Sofa: Oak Dining Table")

    again = _do(client, "rep1", "POST", f"/api/studio/kits/{k['id']}/request-quotation", body)
    assert again.status_code == 200 and again.json()["created"] is False and again.json()["quote"]["id"] == q["id"]
    assert len(_quote_rows(db)) == 1
    assert _do(client, "boss", "DELETE", f"/api/studio/kits/{k['id']}").status_code == 409


def test_a_name_only_customer_and_the_checks_before_quoting(kits):
    client, db = kits
    k = _publish(client, _make(client)["id"])
    path = f"/api/studio/kits/{k['id']}/request-quotation"
    assert _do(client, "rep1", "POST", path, {}).status_code == 400
    assert _do(client, "rep1", "POST", path, {"customer_id": "nope"}).status_code == 404
    assert _do(client, "viewer", "POST", path, {"customer_id": "c1"}).status_code == 403
    assert _do(client, "stockonly", "POST", path, {"customer_id": "c1"}).status_code == 403
    stools = k["slots"][1]["id"]
    r = _do(client, "rep1", "POST", path, {"customer_name": "Asha Rao", "exclude": [stools]})
    assert r.status_code == 200, r.text
    [q] = _quote_rows(db)
    assert q["customer"] == "Asha Rao" and q["customer_id"] == ""
    lines = _line_rows(db, q["id"])
    assert sorted(ln["sku"] for ln in lines) == ["MV-0001", "MV-0005"]
    assert all(ln.get("price_auto") for ln in lines)                 # no kit discount: the engine prices each line
    assert {ln["sku"]: ln["rate"] for ln in lines} == {"MV-0001": 31200.0, "MV-0005": 55000.0}


def test_the_kit_pdf_prints_prices_only_for_sales(kits):
    client, _ = kits
    k = _publish(client, _make(client, discount_pct=10)["id"])
    for who in ("rep1", "boss", "stockonly"):
        r = _do(client, who, "GET", f"/api/studio/kits/{k['id']}/pdf?prices=true")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    sofa = k["slots"][2]["id"]
    swapped = _do(client, "rep1", "GET", f"/api/studio/kits/{k['id']}/pdf?selections=%7B%22{sofa}%22%3A%22MV-0001%22%7D")
    assert swapped.status_code == 200
    assert _do(client, "rep1", "GET", f"/api/studio/kits/{k['id']}/pdf?selections=nope").status_code == 400
    assert _do(client, "outsider", "GET", f"/api/studio/kits/{k['id']}/pdf").status_code == 404


def test_the_kit_product_search_finds_catalogue_and_stock_furniture(kits):
    client, _ = kits
    r = _do(client, "boss", "GET", "/api/studio/kits/products?q=st")
    assert r.status_code == 200, r.text
    found = {p["sku"]: p for p in r.json()["items"]}
    assert found["ST-1"]["stock"] is True and found["ST-1"]["price"] == 4000      # a stock item can go in a kit
    assert "MV-0003" not in found and "MV-0004" not in found                       # not MAP, not archived
    assert not any(x in r.text for x in LEAKS)
    assert _do(client, "boss", "GET", "/api/studio/kits/products?q=oak").json()["items"][0]["stock"] is False
    assert _do(client, "rep1", "GET", "/api/studio/kits/products?q=st").status_code == 403
    assert _do(client, "boss", "GET", "/api/studio/kits").json()["can_set_rules"] is True
    assert _cost_rep(client, "GET", "/api/studio/kits").json()["can_set_rules"] is False
