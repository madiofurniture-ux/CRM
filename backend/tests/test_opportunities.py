"""Opportunities: one deal per lead and division (docs/DATA_MODEL_FIXES.md "Opportunities"). The opportunity owns the
deal's stage, value, owner and close date; every quotation save keeps it in step; the pipelines read it; the admin
backfill makes them for quotations saved before. Synthetic data only (ZZ names, 90000000xx phones)."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pymongo.errors import DuplicateKeyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import opportunities as opps  # noqa: E402
import sales_dashboard  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
CLERK = {"Authorization": "Bearer " + auth.create_token("u1", "clerk", "user")}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["opportunities"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "o1", "tenant_id": "zz-other-co", "username": "other", "name": "Other Boss", "role": "admin"},
        {"id": "u1", "tenant_id": T, "username": "clerk", "name": "Clerk", "role": "user"},
    ]))
    run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _lead(c, phone="9000000071", headers=ADMIN):
    r = c.post("/api/leads", headers=headers, json={"date": "2026-12-07", "name": "ZZ Deal", "phone": phone,
                                                    "division": "Furniture", "stage": "New",
                                                    "source": "Walk-in", "reference": "Walk-in"})
    assert r.status_code == 200, r.text
    return r.json()


def _quote(c, lead, division, value=0, headers=ADMIN, **extra):
    body = {"date": "2026-12-07", "customer": "ZZ Deal", "phone": lead["phone"], "division": division,
            "stage": "Quoted", "lead_id": lead["id"], "value": value, **extra}
    r = c.post("/api/quotes", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _opps(db, lead_id):
    return sorted(run(db.opportunities.find({"lead_id": lead_id}, {"_id": 0}).to_list(50)),
                  key=lambda o: o["division_key"])


# ── The rules (pure) ───────────────────────────────────────────────────────────────────────────────────────────
def test_plan_makes_one_deal_per_division_with_its_primary():
    lead = {"id": "L1", "name": "ZZ Deal", "stage": "Quoted", "assigned_to": "Asha"}
    quotes = [
        {"id": "f1", "lead_id": "L1", "division": "Furniture", "stage": "Quoted", "status": "Sent", "value": 100,
         "date": "2026-12-01", "by_user": "Ravi", "valid_until": "2026-12-31"},
        {"id": "f2", "lead_id": "L1", "division": "furniture ", "stage": "Negotiation", "status": "Sent", "value": 150,
         "date": "2026-12-03", "is_primary": True, "by_user": "Ravi", "valid_until": "2027-01-02"},
        {"id": "d1", "lead_id": "L1", "division": "D&W", "stage": "Quoted", "status": "Sent", "value": 900,
         "date": "2026-12-02", "by_user": "Kiran"},
        {"id": "x9", "lead_id": "OTHER", "division": "MAP", "value": 5},      # another lead's: ignored
    ]
    plans = {p["division_key"]: p for p in opps.plan_lead(lead, quotes)}
    assert set(plans) == {"furniture", "d&w"}
    f = plans["furniture"]
    assert f["primary_quote_id"] == "f2" and f["value"] == 150 and f["stage"] == "Negotiation"
    assert f["owner"] == "Ravi" and f["expected_close"] == "2027-01-02" and f["status"] == "Open"
    assert f["closed_at"] == "" and f["won_quote_id"] == "" and f["primary_quote_no"] == ""
    assert f["quote_ids"] == ["f1", "f2"] and f["deal_key"] == "L1|furniture" == lc.deal_key(quotes[0])
    assert plans["d&w"]["value"] == 900 and plans["d&w"]["owner"] == "Kiran"


def test_won_in_one_division_leaves_the_other_open_and_a_lost_lead_closes_all():
    quotes = [{"id": "f1", "lead_id": "L1", "division": "Furniture", "status": "Won", "stage": "Adv Received",
               "value": 300, "date": "2026-12-01", "stage_entered_at": "2026-12-05T10:00:00"},
              {"id": "d1", "lead_id": "L1", "division": "D&W", "status": "Sent", "stage": "Quoted", "value": 80,
               "date": "2026-12-02"}]
    plans = {p["division_key"]: p for p in opps.plan_lead({"id": "L1", "stage": "Quoted"}, quotes)}
    assert plans["furniture"]["status"] == "Won" and plans["furniture"]["closed_at"] == "2026-12-05"
    assert plans["furniture"]["won_quote_id"] == "f1"
    assert plans["d&w"]["status"] == "Open"
    lost = opps.plan_lead({"id": "L1", "stage": "Lost", "lost_reason": "Price", "lost_at": "2026-12-09T01:00:00"},
                          [quotes[1]])
    assert lost[0]["status"] == "Lost" and lost[0]["lost_reason"] == "Price" and lost[0]["closed_at"] == "2026-12-09"
    # A company workflow decides first: a terminal, not-won lead stage called "Parked" closes the deals as lost.
    stages = [{"key": "parked", "label": "Parked", "terminal": True, "won": False}]
    assert opps.plan_lead({"id": "L1", "stage": "Parked"}, [quotes[1]], lead_stages=stages)[0]["status"] == "Lost"


def test_pipeline_reads_the_opportunity_and_falls_back_without_one():
    a = {"id": "a", "lead_id": "L1", "division": "Furniture", "date": "2026-12-01"}
    b = {"id": "b", "lead_id": "L1", "division": "Furniture", "date": "2026-12-02"}    # newer: the legacy pick
    c = {"id": "c", "lead_id": "L2", "division": "MAP", "date": "2026-12-02"}
    assert [q["id"] for q in lc.one_per_lead([a, b, c])] == ["b", "c"]
    deals = [{"deal_key": "L1|furniture", "status": "Open", "primary_quote_id": "a"},
             {"deal_key": "L2|map", "status": "Lost", "primary_quote_id": "c"}]
    assert [q["id"] for q in lc.one_per_lead([a, b, c], (), deals)] == ["a"]
    # A primary outside what the caller sees doesn't hide the deal: the old rule picks among what's given.
    assert [q["id"] for q in lc.one_per_lead([b], (), [{"deal_key": "L1|furniture", "status": "Open",
                                                        "primary_quote_id": "zz"}])] == ["b"]


def test_sales_dashboard_counts_a_deal_once():
    quotes = [{"id": "a", "lead_id": "L1", "division": "Furniture", "date": "2026-12-01", "stage": "Quoted",
               "value": 100, "by_user": "Boss"},
              {"id": "b", "lead_id": "L1", "division": "Furniture", "date": "2026-12-02", "stage": "Quoted",
               "value": 400, "by_user": "Boss"}]
    deals = [{"deal_key": "L1|furniture", "status": "Open", "primary_quote_id": "a"}]
    out = sales_dashboard.build(visitors=[], leads=[], quotes=quotes, sales=[], today=date(2026, 12, 10),
                                opportunities=deals)
    assert (out["quotes"]["open"], out["quotes"]["open_value"], out["quotes"]["open_alternatives"]) == (1, 100, 1)


# ── Kept in step by every save ─────────────────────────────────────────────────────────────────────────────────
def test_quotation_saves_keep_one_opportunity_per_division(ctx):
    c, db = ctx
    lead = _lead(c)
    f1 = _quote(c, lead, "Furniture", 1000)
    d1 = _quote(c, lead, "D&W", 5000)
    f2 = _quote(c, lead, "Furniture", 1800)
    rows = _opps(db, lead["id"])
    assert [(o["division"], o["status"], o["primary_quote_id"], o["value"]) for o in rows] == [
        ("D&W", "Open", d1["id"], 5000), ("Furniture", "Open", f1["id"], 1000)]
    assert all(o["tenant_id"] == T and o["division"] for o in rows)
    by_div = {o["division"]: o["id"] for o in rows}
    linked = {q["id"]: q.get("opportunity_id") for q in run(db.quotes.find({}, {"_id": 0}).to_list(10))}
    assert linked == {f1["id"]: by_div["Furniture"], f2["id"]: by_div["Furniture"], d1["id"]: by_div["D&W"]}

    # Make primary: the deal now shows the other option's value; D&W is untouched.
    assert c.post(f"/api/quotes/{f2['id']}/make-primary", headers=ADMIN).status_code == 200
    furn = [o for o in _opps(db, lead["id"]) if o["division"] == "Furniture"][0]
    assert furn["primary_quote_id"] == f2["id"] and furn["value"] == 1800 and furn["id"] == by_div["Furniture"]

    # An edit of the primary's value follows.
    r = c.put(f"/api/quotes/{f2['id']}", headers=ADMIN, json={**{k: f2[k] for k in (
        "date", "customer", "phone", "division", "stage", "lead_id")}, "value": 2100})
    assert r.status_code == 200, r.text
    assert [o["value"] for o in _opps(db, lead["id"]) if o["division"] == "Furniture"] == [2100]

    # The quotation API never lets a client set opportunity_id.
    r = c.put(f"/api/quotes/{f1['id']}", headers=ADMIN, json={**{k: f1[k] for k in (
        "date", "customer", "phone", "division", "stage", "lead_id")}, "opportunity_id": "forged"})
    assert r.status_code == 200
    assert run(db.quotes.find_one({"id": f1["id"]}))["opportunity_id"] == by_div["Furniture"]


def test_conversion_wins_only_that_divisions_deal(ctx):
    c, db = ctx
    lead = _lead(c, "9000000072")
    f1 = _quote(c, lead, "Furniture", 2500)
    _quote(c, lead, "D&W", 900)
    r = c.post(f"/api/convert/quote-to-sale/{f1['id']}", headers=ADMIN)
    assert r.status_code == 200, r.text
    status = {o["division"]: o["status"] for o in _opps(db, lead["id"])}
    assert status == {"Furniture": "Won", "D&W": "Open"}
    won = [o for o in _opps(db, lead["id"]) if o["status"] == "Won"][0]
    assert won["closed_at"] and won["value"] == 2500 and won["won_quote_id"] == f1["id"]
    assert won["primary_quote_no"] == f1["quote_no"]


def test_a_lost_lead_closes_its_deals(ctx):
    c, db = ctx
    lead = _lead(c, "9000000073")
    _quote(c, lead, "MAP", 700)
    body = {k: lead[k] for k in ("date", "name", "phone", "division", "source", "reference")}
    r = c.put(f"/api/leads/{lead['id']}", headers=ADMIN, json={**body, "stage": "Lost", "lost_reason": "Price too high"})
    assert r.status_code == 200, r.text
    assert [o["status"] for o in _opps(db, lead["id"])] == ["Lost"]


def test_moving_or_deleting_the_last_quotation_removes_the_empty_deal(ctx):
    c, db = ctx
    a, b = _lead(c, "9000000074"), _lead(c, "9000000075")
    q = _quote(c, a, "Furniture", 400)
    assert len(_opps(db, a["id"])) == 1
    r = c.put(f"/api/quotes/{q['id']}", headers=ADMIN, json={**{k: q[k] for k in (
        "date", "customer", "phone", "division", "stage")}, "lead_id": b["id"]})
    assert r.status_code == 200, r.text
    assert _opps(db, a["id"]) == [] and len(_opps(db, b["id"])) == 1
    assert run(db.quotes.find_one({"id": q["id"]}))["opportunity_id"] == _opps(db, b["id"])[0]["id"]
    assert c.delete(f"/api/quotes/{q['id']}", headers=ADMIN).status_code == 200
    assert _opps(db, b["id"]) == []
    # Put back from the Recycle Bin: the deal comes back with it.
    bin_id = run(db.recycle_bin.find_one({"record_id": q["id"]}))["id"]
    assert c.post(f"/api/recycle-bin/{bin_id}/restore", headers=ADMIN).status_code == 200
    back = _opps(db, b["id"])
    assert len(back) == 1 and run(db.quotes.find_one({"id": q["id"]}))["opportunity_id"] == back[0]["id"]


def test_unique_per_lead_and_division(ctx):
    _c, db = ctx
    run(db.opportunities.insert_one({"id": "o1", "tenant_id": T, "lead_id": "L9", "division_key": "map"}))
    with pytest.raises(DuplicateKeyError):
        run(db.opportunities.insert_one({"id": "o2", "tenant_id": T, "lead_id": "L9", "division_key": "map"}))
    run(db.opportunities.insert_one({"id": "o3", "tenant_id": T, "lead_id": "L9", "division_key": "d&w"}))
    run(db.opportunities.insert_one({"id": "o4", "tenant_id": "zz-other-co", "lead_id": "L9", "division_key": "map"}))


# ── Read routes, scope and companies ───────────────────────────────────────────────────────────────────────────
def test_list_and_record_are_scoped_to_the_company(ctx):
    c, db = ctx
    lead = _lead(c, "9000000076")
    q = _quote(c, lead, "D&W", 1200)
    rows = c.get("/api/opportunities", headers=ADMIN).json()
    assert [(o["division"], o["value"]) for o in rows] == [("D&W", 1200)]
    one = c.get(f"/api/opportunities/{rows[0]['id']}", headers=ADMIN).json()
    assert [x["id"] for x in one["quotes"]] == [q["id"]]
    assert c.get("/api/opportunities?status=Won", headers=ADMIN).json() == []
    # Another company sees nothing and can't open it.
    assert c.get("/api/opportunities", headers=OTHER).json() == []
    assert c.get(f"/api/opportunities/{rows[0]['id']}", headers=OTHER).status_code == 404


def test_lead_with_a_deal_is_not_deleted(ctx):
    c, _db = ctx
    lead = _lead(c, "9000000077")
    _quote(c, lead, "Furniture", 10)
    r = c.delete(f"/api/leads/{lead['id']}", headers=ADMIN)
    assert r.status_code == 409 and "opportunit" in r.json()["detail"]


# ── Admin backfill ─────────────────────────────────────────────────────────────────────────────────────────────
def _old_quotes(db, tenant=T):
    """Quotations saved before opportunities existed: written straight to the database."""
    run(db.leads.insert_many([
        {"id": "OL1", "tenant_id": tenant, "name": "ZZ Old One", "stage": "Quoted", "division": "Furniture"},
        {"id": "OL2", "tenant_id": tenant, "name": "ZZ Old Two", "stage": "Lost", "division": "MAP"}]))
    run(db.quotes.insert_many([
        {"id": "oq1", "tenant_id": tenant, "lead_id": "OL1", "division": "Furniture", "stage": "Quoted",
         "status": "Sent", "value": 100, "date": "2026-11-01", "by_user": "Boss"},
        {"id": "oq2", "tenant_id": tenant, "lead_id": "OL1", "division": "D&W", "stage": "Quoted", "status": "Sent",
         "value": 200, "date": "2026-11-02", "by_user": "Boss"},
        {"id": "oq3", "tenant_id": tenant, "lead_id": "OL2", "division": "MAP", "stage": "Quoted", "status": "Sent",
         "value": 300, "date": "2026-11-03", "by_user": "Boss"},
        {"id": "oq4", "tenant_id": tenant, "lead_id": "", "division": "MAP", "stage": "Quoted", "value": 50,
         "date": "2026-11-04"}]))


def test_backfill_dry_run_writes_nothing_then_apply_is_idempotent(ctx):
    c, db = ctx
    _old_quotes(db)
    _old_quotes(db, "zz-other-co")          # another company's: never touched by this company's run
    preview = c.get("/api/admin/opportunities/backfill", headers=ADMIN)
    assert preview.status_code == 200, preview.text
    p = preview.json()
    assert (p["leads"], p["deals"], p["create"], p["quotes_to_link"], p["quotes_without_lead"]) == (2, 3, 3, 3, 1)
    assert p["by_status"] == {"Open": 2, "Won": 0, "Lost": 1}
    assert run(db.opportunities.count_documents({})) == 0

    done = c.post("/api/admin/opportunities/backfill", headers=ADMIN).json()
    assert (done["created"], done["linked"], done["removed"]) == (3, 3, 0)
    mine = run(db.opportunities.find({"tenant_id": T}, {"_id": 0}).to_list(10))
    assert len(mine) == 3 and run(db.opportunities.count_documents({"tenant_id": "zz-other-co"})) == 0
    assert run(db.quotes.find_one({"id": "oq4"})).get("opportunity_id") is None
    assert run(db.quotes.find_one({"id": "oq1", "tenant_id": "zz-other-co"})).get("opportunity_id") is None

    again = c.post("/api/admin/opportunities/backfill", headers=ADMIN).json()
    assert (again["created"], again["updated"], again["linked"], again["removed"]) == (0, 0, 0, 0)
    assert c.get("/api/admin/opportunities/backfill", headers=ADMIN).json()["unchanged"] == 3


def test_backfill_is_admin_only(ctx):
    c, _db = ctx
    assert c.get("/api/admin/opportunities/backfill", headers=CLERK).status_code == 403
    assert c.post("/api/admin/opportunities/backfill", headers=CLERK).status_code == 403
