"""The whole sales flow in each division, as staff use it: walk-in → lead → quotation (with a priced line) → Convert to
Sale → money received, plus the referring architect's / interior designer's share (docs/REFERRAL_SHARE.md).
HTTP-level, real app, in-memory database, synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import referral_share as rshare  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
NOW = "2026-12-16T00:00:00+00:00"
DIVISIONS = ("Furniture", "D&W", "MAP")
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
REP_ROLE = {"id": "role-rep", "tenant_id": T, "name": "Sales", "kind": "role", "permissions": [
    {"module": m, **{a: a in ("view", "create", "edit") for a in ACTIONS}, "scope": "all"}
    for m in ("visitors", "leads", "quotes", "sales", "customers", "architects")]}


def _user(uid, username, role="user", **kw):
    return {"id": uid, "tenant_id": T, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "created_at": NOW, **kw}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["sales_flow"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.roles.insert_one(dict(REP_ROLE))
        await db.users.insert_many([_user("adm", "boss", "admin"), _user("rep", "ravi", role_id="role-rep")])
        await server.ensure_integrity_indexes()
    asyncio.run(seed())
    return TestClient(server.app), db


H = {"boss": {"Authorization": "Bearer " + auth.create_token("adm", "boss", "admin")},
     "ravi": {"Authorization": "Bearer " + auth.create_token("rep", "ravi", "user")}}


def ok(r, code=200):
    assert r.status_code == code, f"{r.request.method} {r.request.url.path} -> {r.status_code}: {r.text[:600]}"
    return r.json()


def _one(db, coll, **q):
    return asyncio.run(db[coll].find_one(q, {"_id": 0}))


def _flow(c, db, division, n, who="boss", architect=None):
    """Walk-in → lead → quotation with one priced line → order. Returns (visitor, lead, quote, sale)."""
    h = H[who]
    visitor = ok(c.post("/api/visitors", headers=h, json={
        "date": "2026-12-16", "name": f"Flow Buyer {n}", "first_name": "Flow", "surname": f"Buyer {n}",
        "phone": f"90000001{n:02d}", "location": "Kondapur", "division": division, "divisions": [division],
        "requirement": "Living room"}))
    lead = ok(c.post(f"/api/convert/visitor-to-lead/{visitor['id']}", headers=h))
    assert lead["visitor_id"] == visitor["id"] and division in (lead.get("divisions") or [lead.get("division")])
    quote = ok(c.post(f"/api/convert/lead-to-quote/{lead['id']}", headers=h))
    assert quote["division"] == division and quote["lead_id"] == lead["id"]
    if architect:
        ok(c.put(f"/api/quotes/{quote['id']}", headers=h, json={
            "reference": architect["name"], "reference_type": "architect", "reference_id": architect["id"]}))
    ok(c.post("/api/quote-lines", headers=h, json={
        "quote_id": quote["id"], "description": f"{division} item", "qty": 2, "rate": 50000, "unit": "Nos"}))
    quote = ok(c.post(f"/api/quotes/{quote['id']}/save-total", headers=h, json={}))
    assert quote.get("grand_total", 0) > 0, quote
    if division == "MAP":
        _approve_finish(c, quote, h)
    return visitor, lead, quote


def _approve_finish(c, quote, h):
    """A Madio Architectural Plasters order needs the customer's approved finish on every line. A walk-in's quotation
    has no project yet, so the finish is chosen on the quotation itself."""
    sel = ok(c.post("/api/finish-selections", headers=h, json={
        "quote_id": quote["id"], "shade": "Venetian Ivory", "code": "MAP-VI-02", "texture": "Marmorino", "area_name": "Living"}))
    assert sel["status"] == "Proposed" and sel["project_id"] == ""
    ok(c.post(f"/api/finish-selections/{sel['id']}/approve", headers=h, json={"approved_by_customer": "Flow Buyer"}))
    applied = ok(c.post(f"/api/quotes/{quote['id']}/finishes/apply", headers=h, json={"finish_selection_id": sel["id"]}))
    assert applied["updated"] == applied["lines"] >= 1
    assert [x["id"] for x in ok(c.get(f"/api/finish-selections?quote_id={quote['id']}", headers=h))] == [sel["id"]]
    return sel


@pytest.mark.parametrize("division", DIVISIONS)
def test_walk_in_to_collection_in_every_division(world, division):
    c, db = world
    n = DIVISIONS.index(division) + 1
    visitor, lead, quote = _flow(c, db, division, n)
    sale = ok(c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"]))
    assert sale["division"] == division and sale["quote_id"] == quote["id"] and sale["lead_id"] == lead["id"]
    assert sale["value"] == quote["grand_total"] and sale["balance"] == sale["value"]
    assert sale.get("line_items"), "the order carries the quotation's lines"
    project = _one(db, "projects", sale_id=sale["id"])
    assert project and project["division"] == division and project.get("milestones")
    assert _one(db, "quotes", id=quote["id"])["status"] == "Won"
    assert _one(db, "visitors", id=visitor["id"])["converted_lead_id"] == lead["id"]

    half = round(sale["value"] / 2, 2)
    ok(c.post("/api/payments", headers=H["boss"], json={
        "date": "2026-12-16", "amount": half, "mode": "Bank Transfer", "against_sale_id": sale["id"],
        "direction": "In", "division": division}))
    s = _one(db, "sales", id=sale["id"])
    assert s["paid"] == half and abs(s["balance"] - (sale["value"] - half)) < 0.01
    ok(c.post("/api/payments", headers=H["boss"], json={
        "date": "2026-12-16", "amount": round(sale["value"] - half, 2), "mode": "UPI", "against_sale_id": sale["id"],
        "direction": "In", "division": division}))
    s = _one(db, "sales", id=sale["id"])
    assert abs(s["balance"]) < 0.01 and s["paid"] == sale["value"]

    page = ok(c.get(f"/api/sales/{sale['id']}/context", headers=H["boss"]))
    assert page


@pytest.mark.parametrize("division", DIVISIONS)
def test_a_sales_rep_runs_the_flow_up_to_the_order(world, division):
    """A rep with the usual sales grants logs the walk-in, makes the lead and the quotation; converting stays a manager's."""
    c, db = world
    n = 10 + DIVISIONS.index(division)
    _, _, quote = _flow(c, db, division, n, who="ravi")
    assert c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["ravi"]).status_code == 403
    ok(c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"]))


def test_referral_share_is_ten_percent_of_the_value_before_gst_and_due_as_money_comes_in(world):
    c, db = world
    arch = ok(c.post("/api/architects", headers=H["boss"], json={
        "name": "Ar. Meera Rao", "type": "Designer", "phone": "9876500011", "firm": "Studio M"}))
    _, _, quote = _flow(c, db, "Furniture", 21, architect=arch)
    view = ok(c.get(f"/api/quotes/{quote['id']}/referral", headers=H["boss"]))
    assert view["architect_id"] == arch["id"] and view["pct"] is None
    view = ok(c.put(f"/api/quotes/{quote['id']}/referral", headers=H["boss"], json={"pct": 10}))
    before_gst = rshare.base_of(quote["grand_total"], quote.get("tax_total"))
    assert view["pct"] == 10 and view["share"] == round(before_gst * 0.10, 2)

    sale = ok(c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"]))
    payouts = asyncio.run(db.commission_payouts.find({"payee_type": "architect"}, {"_id": 0}).to_list(10))
    assert len(payouts) == 1, payouts
    p = payouts[0]
    assert p["rate_pct"] == 10 and p["commission_amount"] == round(before_gst * 0.10, 2)
    assert p["payee_id"] == arch["id"] and p["sale_id"] == sale["id"] and p["status"] == "Earned"

    ok(c.post("/api/payments", headers=H["boss"], json={
        "date": "2026-12-16", "amount": round(sale["value"] / 2, 2), "mode": "Bank Transfer",
        "against_sale_id": sale["id"], "direction": "In"}))
    view = ok(c.get(f"/api/sales/{sale['id']}/referral", headers=H["boss"]))
    assert view["pct"] == 10 and abs(view["due_so_far"] - view["share"] / 2) < 0.02
    assert view["architect_type"] == "Designer"

    # Changed on the order while Earned: the payout follows. Approved: refused.
    view = ok(c.put(f"/api/sales/{sale['id']}/referral", headers=H["boss"], json={"pct": 8}))
    assert view["share"] == round(before_gst * 0.08, 2)
    assert _one(db, "commission_payouts", id=p["id"])["commission_amount"] == view["share"]
    ok(c.patch(f"/api/commission-payouts/{p['id']}/approve", headers=H["boss"]))
    assert c.put(f"/api/sales/{sale['id']}/referral", headers=H["boss"], json={"pct": 12}).status_code == 409

    listing = ok(c.get("/api/referral-payouts", headers=H["boss"]))
    assert listing["count"] == 1 and listing["rows"][0]["sale_no"] == sale["sale_no"]
    assert listing["rows"][0]["customer"] and listing["totals"]["pending"] == view["share"]


def test_referral_share_on_a_typed_architect_after_the_sale_and_zero_means_none(world):
    c, db = world
    arch = ok(c.post("/api/architects", headers=H["boss"], json={"name": "Ar. Kiran Das", "type": "Architect",
                                                                    "phone": "9876500012"}))
    _, _, quote = _flow(c, db, "D&W", 22)
    sale = ok(c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"]))
    assert c.put(f"/api/sales/{sale['id']}/referral", headers=H["boss"], json={"pct": 10}).status_code == 400
    view = ok(c.put(f"/api/sales/{sale['id']}/referral", headers=H["boss"], json={"pct": 10, "architect_id": arch["id"]}))
    assert view["architect_id"] == arch["id"] and view["share"] > 0
    assert _one(db, "sales", id=sale["id"])["architect_id"] == arch["id"]
    assert _one(db, "projects", sale_id=sale["id"])["architect_id"] == arch["id"]
    ok(c.put(f"/api/sales/{sale['id']}/referral", headers=H["boss"], json={"pct": 0}))
    assert asyncio.run(db.commission_payouts.count_documents({"payee_type": "architect"})) == 0
    assert c.put(f"/api/sales/{sale['id']}/referral", headers=H["boss"], json={"pct": 45}).status_code == 422


def test_the_referral_share_is_kept_from_people_without_incentives_access(world):
    c, db = world
    _, _, quote = _flow(c, db, "MAP", 23, who="ravi")
    assert c.get(f"/api/quotes/{quote['id']}/referral", headers=H["ravi"]).status_code == 403
    assert c.put(f"/api/quotes/{quote['id']}/referral", headers=H["ravi"], json={"pct": 10}).status_code == 403
    assert c.get("/api/referral-payouts", headers=H["ravi"]).status_code == 403
    q = ok(c.get(f"/api/quotes/{quote['id']}", headers=H["ravi"]))
    assert "referral_pct" not in q and "pct" not in q


def test_a_walk_in_plaster_quotation_needs_the_customers_finish_before_it_becomes_an_order(world):
    """The break this fixes: a walk-in's Madio Architectural Plasters quotation has no project, and finishes could only
    be chosen on a project, so it could never be converted. Now the finish is chosen and approved on the quotation."""
    c, db = world
    visitor = ok(c.post("/api/visitors", headers=H["boss"], json={
        "date": "2026-12-16", "name": "Plaster Buyer", "phone": "9000000299", "division": "MAP", "divisions": ["MAP"]}))
    lead = ok(c.post(f"/api/convert/visitor-to-lead/{visitor['id']}", headers=H["boss"]))
    quote = ok(c.post(f"/api/convert/lead-to-quote/{lead['id']}", headers=H["boss"]))
    ok(c.post("/api/quote-lines", headers=H["boss"], json={"quote_id": quote["id"], "description": "Wall A", "qty": 300,
                                                           "rate": 180, "unit": "Sqft"}))
    quote = ok(c.post(f"/api/quotes/{quote['id']}/save-total", headers=H["boss"], json={}))
    r = c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"])
    assert r.status_code == 409 and "no finish chosen" in r.json()["detail"]
    sel = _approve_finish(c, quote, H["ravi"])           # a rep with the quotation grant can do it, no projects grant
    sale = ok(c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"]))
    project = _one(db, "projects", sale_id=sale["id"])
    assert _one(db, "finish_selections", id=sel["id"])["project_id"] == project["id"]
    assert sale["line_items"][0]["finish_selection_id"] == sel["id"]
    assert c.post(f"/api/quotes/{quote['id']}/finishes/apply", headers=H["boss"],
                  json={"finish_selection_id": sel["id"]}).status_code == 409


def test_finishes_on_a_furniture_quotation_are_refused(world):
    c, db = world
    _, _, quote = _flow(c, db, "Furniture", 31)
    assert c.post("/api/finish-selections", headers=H["boss"], json={"quote_id": quote["id"], "shade": "x"}).status_code == 400


def test_a_second_order_on_the_same_project_leaves_the_first_orders_payout_alone(world):
    """An older architect payout names only the project. An additional order on that project must not take it over."""
    c, db = world
    arch = ok(c.post("/api/architects", headers=H["boss"], json={"name": "Ar. Nisha Pai", "type": "Architect",
                                                                    "phone": "9876500013"}))
    _, _, quote = _flow(c, db, "Furniture", 24, architect=arch)
    first = ok(c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"]))
    payout = _one(db, "commission_payouts", payee_type="architect")
    assert payout and payout["sale_id"] == first["id"]
    asyncio.run(db.commission_payouts.update_one({"id": payout["id"]}, {"$set": {"sale_id": ""}}))  # an older row
    assert ok(c.get(f"/api/sales/{first['id']}/referral", headers=H["boss"]))["payout"]["id"] == payout["id"]

    second = {**_one(db, "sales", id=first["id"]), "id": "sale-extra", "sale_no": "SO-EXTRA", "quote_id": ""}
    asyncio.run(db.sales.insert_one(dict(second)))
    view = ok(c.get("/api/sales/sale-extra/referral", headers=H["boss"]))
    assert view["payout"] is None
    ok(c.put("/api/sales/sale-extra/referral", headers=H["boss"], json={"pct": 0}))
    assert _one(db, "commission_payouts", id=payout["id"]), "the first order's payout stays"


def test_a_portal_lead_carries_the_architects_agreed_share_onto_its_quotation_and_order(world):
    """A lead made from an architect's portal link names the architect and the share MADIO agreed with them."""
    c, db = world
    arch = ok(c.post("/api/architects", headers=H["boss"], json={"name": "Ar. Asha Rao", "type": "Designer",
                                                                    "phone": "9876500014"}))
    lead = ok(c.post("/api/leads", headers=H["boss"], json={
        "date": "2026-12-16", "source": "Architect", "name": "Portal Buyer", "phone": "9000000250", "division": "Furniture", "reference": arch["name"],
        "reference_type": "architect", "reference_id": arch["id"]}))
    asyncio.run(db.leads.update_one({"id": lead["id"]}, {"$set": {"studio_referral_pct": 10}}))
    quote = ok(c.post(f"/api/convert/lead-to-quote/{lead['id']}", headers=H["boss"]))
    view = ok(c.get(f"/api/quotes/{quote['id']}/referral", headers=H["boss"]))
    assert view["architect_id"] == arch["id"] and view["pct"] == 10

    ok(c.post("/api/quote-lines", headers=H["boss"], json={
        "quote_id": quote["id"], "description": "Kit", "qty": 1, "rate": 500000, "unit": "Set"}))
    quote = ok(c.post(f"/api/quotes/{quote['id']}/save-total", headers=H["boss"], json={}))
    sale = ok(c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"]))
    p = _one(db, "commission_payouts", payee_type="architect")
    assert p["rate_pct"] == 10 and p["sale_id"] == sale["id"]
    assert p["commission_amount"] == round(rshare.base_of(quote["grand_total"], quote.get("tax_total")) * 0.10, 2)


def test_the_referral_share_shows_on_the_architects_own_page_with_what_is_due(world):
    """The architect's page (their account) lists each OC payment with its order, what the customer has paid, the
    share due on that money and what is payable now; people without Incentives access don't see it."""
    c, db = world
    arch = ok(c.post("/api/architects", headers=H["boss"], json={"name": "Ar. Vikram Shah", "type": "Architect",
                                                                    "phone": "9876500015"}))
    _, _, quote = _flow(c, db, "D&W", 25, architect=arch)
    ok(c.put(f"/api/quotes/{quote['id']}/referral", headers=H["boss"], json={"pct": 10}))
    sale = ok(c.post(f"/api/convert/quote-to-sale/{quote['id']}", headers=H["boss"]))
    ok(c.post("/api/payments", headers=H["boss"], json={
        "date": "2026-12-18", "amount": round(sale["value"] / 2, 2), "mode": "Bank Transfer",
        "against_sale_id": sale["id"], "direction": "In"}))

    page = ok(c.get(f"/api/architects/{arch['id']}/context", headers=H["boss"]))
    assert page["can_see_payouts"] and page["can_approve_payouts"]
    [oc] = page["payouts"]
    share = round(rshare.base_of(quote["grand_total"], quote.get("tax_total")) * 0.10, 2)
    assert oc["sale_no"] == sale["sale_no"] and oc["customer"] == sale["customer"] and oc["commission_amount"] == share
    assert abs(oc["due_so_far"] - share / 2) < 0.02 and oc["payable_now"] == oc["due_so_far"]
    assert page["totals"]["oc_earned"] == share and page["totals"]["oc_payable_now"] == oc["payable_now"]

    ok(c.patch(f"/api/commission-payouts/{oc['id']}/approve", headers=H["boss"]))
    ok(c.patch(f"/api/commission-payouts/{oc['id']}/approve", headers=H["boss"]))
    page = ok(c.get(f"/api/architects/{arch['id']}/context", headers=H["boss"]))
    assert page["payouts"][0]["status"] == "Paid" and page["totals"]["oc_payable_now"] == 0

    asyncio.run(db.roles.update_one({"id": "role-rep"}, {"$push": {"permissions": {
        "module": "architects", "view": True, "scope": "all"}}}))
    rep = ok(c.get(f"/api/architects/{arch['id']}/context", headers=H["ravi"]))
    assert rep["payouts"] is None and not rep["can_approve_payouts"] and "oc_payable_now" not in rep["totals"]
