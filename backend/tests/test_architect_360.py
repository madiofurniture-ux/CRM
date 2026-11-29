"""Architect 360: an architect's walk-ins, referred customers, leads, quotations, sales and OC payments on their
record page (docs/ARCHITECT_360.md)."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import architect_360 as a360  # noqa: E402
import permissions as perm  # noqa: E402
import server  # noqa: E402
from fastapi import HTTPException  # noqa: E402

T = "madio"
ADMIN = {"id": "a", "tenant_id": T, "name": "Admin", "role": "admin", "username": "admin"}
REP = {"id": "r", "tenant_id": T, "name": "Rep", "role": "user", "role_id": "r-rep"}
ELSEWHERE = {"id": "x", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}
_ALL = {a: True for a in perm.ACTIONS}
# A sales rep: architects, walk-ins, leads and quotations; no orders, customers or commissions.
_REP_GRANTS = [{"module": m, **_ALL, "scope": "all"} for m in ("architects", "visitors", "leads", "quotes")]


def run(c):
    return asyncio.run(c)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


context = _route("/api/architects/{architect_id}/context")


def test_walkin_type():
    assert a360.walkin_type({"visit_kind": "architect"}) == a360.WALKIN_OWN
    assert a360.walkin_type({"reference_id": "ar1", "architect_came": True}) == a360.WALKIN_WITH
    assert a360.walkin_type({"reference_id": "ar1"}) == a360.WALKIN_REFERRED
    # the walk-in's own type (visit_types) wins
    assert a360.walkin_type({"visit_type": "with_architect"}) == a360.WALKIN_WITH
    assert a360.walkin_type({"visit_type": "architect", "architect_came": True}) == a360.WALKIN_OWN


def test_summarize_counts_money_and_conversion():
    records = {
        "visitors": [{"id": "v1", "visit_kind": "architect", "date": "2026-11-01"},
                     {"id": "v2", "architect_came": True, "converted_lead_id": "l1", "customer_id": "c1", "date": "2026-11-02",
                      "division": "Furniture"},
                     {"id": "v3", "customer_id": "c2", "date": "2026-11-03", "division": "MAP"}],
        "leads": [{"id": "l1", "stage": "Won", "value": 100, "customer_id": "c1", "division": "Furniture"},
                  {"id": "l2", "stage": "Lost", "customer_id": "c2", "division": "MAP"},
                  {"id": "l3", "stage": "New", "division": "MAP"}],
        "quotes": [{"id": "q1", "stage": "Won", "grand_total": 50000, "lead_id": "l1", "customer_id": "c1", "division": "Furniture"},
                   {"id": "q2", "stage": "Quoted", "value": 20000, "customer_id": "c2", "division": "MAP"}],
        "sales": [{"id": "s1", "value": 50000, "paid": 30000, "lead_id": "l1", "customer_id": "c1", "division": "Furniture"},
                  {"id": "s2", "value": 9999, "stage": "Cancelled"}],
    }
    payouts = [{"commission_amount": 2500, "status": "Paid"}, {"commission_amount": 1000, "status": "Earned"}]
    customers = a360.referred_customers(records, {"c1": {"id": "c1", "name": "Ravi", "code": "C-1"}})
    out = a360.summarize(records, lead_stages=[], quote_stages=[], payouts=payouts, customers=customers)
    t = out["totals"]
    assert t["walkins"] == 3 and t["own_visits"] == 1 and t["customer_walkins"] == 2 and t["walkins_to_lead"] == 1
    assert {x["type"]: x["count"] for x in t["walkins_by_type"]} == {
        a360.WALKIN_REFERRED: 1, a360.WALKIN_WITH: 1, a360.WALKIN_OWN: 1}
    assert (t["leads"], t["leads_won"], t["leads_lost"], t["leads_open"]) == (3, 1, 1, 1)
    assert t["quotes"] == 2 and t["quoted_value"] == 70000 and t["quotes_won"] == 1 and t["quotes_open_value"] == 20000
    assert t["orders"] == 1 and t["sales_value"] == 50000 and t["received"] == 30000 and t["balance"] == 20000
    assert (t["oc_earned"], t["oc_paid"], t["oc_pending"]) == (3500, 2500, 1000)
    assert t["lead_to_order_pct"] == 33.3 and t["walkin_to_lead_pct"] == 50.0
    assert t["referred_customers"] == 2 and t["first_business"] == "2026-11-01"
    # c2 is not a customer the person may open: listed by name, never linked
    assert [c["id"] for c in customers] == ["", "c1"]
    ravi = next(c for c in customers if c["id"] == "c1")
    assert ravi["sales_value"] == 50000 and ravi["quotes"] == 1 and ravi["walkins"] == 1 and ravi["code"] == "C-1"
    assert out["by_division"][0]["division"] == "Furniture" and out["by_division"][0]["sales_value"] == 50000
    # no OC numbers for someone who can't see them
    assert "oc_paid" not in a360.summarize(records, lead_stages=[], quote_stages=[], payouts=None, customers=[])["totals"]


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["architect_360"])
    run(_seed())


async def _seed():
    db = server.db
    await db.roles.insert_one({"id": "r-rep", "tenant_id": T, "name": "Rep", "active": True, "permissions": _REP_GRANTS})
    await db.architects.insert_many([
        {"id": "ar1", "tenant_id": T, "name": "Ar. Sameera", "firm": "Studio S", "phone": "9000000100"},
        {"id": "ar2", "tenant_id": T, "name": "Ar. Other"},
        {"id": "arx", "tenant_id": "studio", "name": "Ar. Sameera"}])
    await db.customers.insert_many([
        {"id": "c1", "tenant_id": T, "name": "Ravi", "phone": "9000000001", "code": "C-1"}])
    await db.visitors.insert_many([
        {"id": "v1", "tenant_id": T, "date": "2026-11-01", "name": "Ar. Sameera", "visit_kind": "architect", "reference_id": "ar1"},
        {"id": "v2", "tenant_id": T, "date": "2026-11-02", "name": "Ravi", "reference_id": "ar1", "architect_came": True,
         "customer_id": "c1", "converted_lead_id": "l1"},
        {"id": "v3", "tenant_id": T, "date": "2026-11-03", "name": "Other's", "reference_id": "ar2"},
        {"id": "vx", "tenant_id": "studio", "date": "2026-11-03", "name": "Elsewhere", "reference_id": "ar1"}])
    await db.leads.insert_many([
        {"id": "l1", "tenant_id": T, "name": "Ravi", "date": "2026-11-02", "stage": "New", "architect_id": "ar1",
         "customer_id": "c1", "assigned_to": "Rep"},
        {"id": "l2", "tenant_id": T, "name": "Referred", "date": "2026-11-04", "stage": "New",
         "reference_type": "architect", "reference_id": "ar1", "assigned_to": "Rep"},
        {"id": "l3", "tenant_id": T, "name": "Not theirs", "date": "2026-11-04", "stage": "New", "architect_id": "ar2"}])
    await db.quotes.insert_many([
        # made from the architect's lead, no architect on it
        {"id": "q1", "tenant_id": T, "quote_no": "AF-1", "date": "2026-11-05", "stage": "Quoted", "lead_id": "l1",
         "grand_total": 80000, "customer": "Ravi", "customer_id": "c1", "version": 1}])
    await db.sales.insert_many([
        {"id": "s1", "tenant_id": T, "sale_no": "SO-1", "date": "2026-11-06", "quote_id": "q1", "value": 80000,
         "paid": 50000, "customer": "Ravi", "customer_id": "c1"}])
    await db.projects.insert_many([
        {"id": "p1", "tenant_id": T, "project_no": "PM-1", "sale_id": "s1", "created_at": "2026-11-06"}])
    await db.payments.insert_many([
        {"id": "pay1", "tenant_id": T, "against_sale_id": "s1", "amount": 50000, "date": "2026-11-06"}])
    await db.commission_payouts.insert_many([
        {"id": "oc1", "tenant_id": T, "payee": "Ar. Sameera", "payee_type": "architect", "commission_amount": 4000,
         "status": "Earned", "project_id": "p1", "created_at": "2026-11-06"},
        {"id": "oc2", "tenant_id": T, "payee": "ar. sameera", "payee_type": "architect", "commission_amount": 1000,
         "status": "Paid", "created_at": "2026-10-01"},
        {"id": "oc3", "tenant_id": T, "payee": "Ar. Sameera", "payee_type": "user", "commission_amount": 99,
         "status": "Paid", "created_at": "2026-10-01"},
        {"id": "ocx", "tenant_id": "studio", "payee": "Ar. Sameera", "payee_type": "architect", "commission_amount": 7,
         "status": "Paid", "created_at": "2026-10-01"}])


def test_admin_sees_the_whole_360():
    out = run(context("ar1", user=ADMIN))
    r = out["records"]
    assert out["architect"]["name"] == "Ar. Sameera"
    assert sorted(v["id"] for v in r["visitors"]) == ["v1", "v2"]
    assert {v["id"]: v["walkin_type"] for v in r["visitors"]} == {"v1": a360.WALKIN_OWN, "v2": a360.WALKIN_WITH}
    assert sorted(l["id"] for l in r["leads"]) == ["l1", "l2"]
    assert [q["id"] for q in r["quotes"]] == ["q1"] and [s["id"] for s in r["sales"]] == ["s1"]
    assert [p["id"] for p in r["projects"]] == ["p1"] and [p["id"] for p in r["payments"]] == ["pay1"]
    assert sorted(p["id"] for p in out["payouts"]) == ["oc1", "oc2"]
    t = out["totals"]
    assert t["walkins"] == 2 and t["leads"] == 2 and t["leads_won"] == 1 and t["quoted_value"] == 80000
    assert t["sales_value"] == 80000 and t["received"] == 50000 and t["oc_paid"] == 1000 and t["oc_pending"] == 4000
    assert "c1" in [c["id"] for c in out["customers"]]


def test_a_rep_sees_only_what_their_role_opens():
    out = run(context("ar1", user=REP))
    r = out["records"]
    assert "sales" not in r and "payments" not in r and "projects" not in r
    assert out["payouts"] is None and out["can_see_payouts"] is False and "oc_paid" not in out["totals"]
    assert out["totals"]["leads"] == 2 and out["totals"]["orders"] == 0
    # no customers grant: Ravi is listed by name but not linked
    assert all(c["id"] == "" for c in out["customers"]) and "Ravi" in [c["name"] for c in out["customers"]]


def test_no_architects_grant_or_other_company_is_refused():
    with pytest.raises(HTTPException) as e:
        run(context("ar1", user=ELSEWHERE))
    assert e.value.status_code == 404
    other = run(context("arx", user=ELSEWHERE))
    assert other["records"].get("visitors") == [] and other["totals"]["leads"] == 0
    assert [p["id"] for p in other["payouts"]] == ["ocx"]          # only their own company's rows
    nobody = {"id": "n", "tenant_id": T, "name": "N", "role": "user", "role_id": "r-none"}
    run(server.db.roles.insert_one({"id": "r-none", "tenant_id": T, "name": "None", "active": True,
                                    "permissions": [{"module": "leads", **_ALL, "scope": "all"}]}))
    with pytest.raises(HTTPException) as e:
        run(context("ar1", user=nobody))
    assert e.value.status_code == 403


def test_projects_follow_project_scope_and_hide_money():
    db = server.db
    run(db.projects.update_one({"id": "p1"}, {"$set": {"assigned_engineer": "Someone", "costing": {"x": 1},
                                                       "incentive_total": 4000}}))
    run(db.projects.insert_one({"id": "p2", "tenant_id": T, "project_no": "PM-2", "architect_id": "ar1",
                                "assigned_engineer": "Rep", "costing": {"x": 2}, "created_at": "2026-11-07"}))
    own = [{"module": m, **_ALL, "scope": "all"} for m in ("architects", "visitors", "leads", "quotes")] + \
        [{"module": "projects", **_ALL, "scope": "own"}]
    run(db.roles.insert_one({"id": "r-own", "tenant_id": T, "name": "Own projects", "active": True, "permissions": own}))
    me = {"id": "r2", "tenant_id": T, "name": "Rep", "role": "user", "role_id": "r-own"}
    rows = run(context("ar1", user=me))["records"]["projects"]
    assert [p["id"] for p in rows] == ["p2"]                       # p1 is someone else's project
    assert "costing" not in rows[0]                                # no project-money grant
    full = run(context("ar1", user=ADMIN))["records"]["projects"]
    assert sorted(p["id"] for p in full) == ["p1", "p2"] and all("costing" in p for p in full)


def test_a_namesake_architect_does_not_get_another_architects_project_payout():
    run(server.db.architects.insert_one({"id": "ar3", "tenant_id": T, "name": "Ar. Sameera"}))
    out = run(context("ar3", user=ADMIN))
    assert [p["id"] for p in out["payouts"]] == ["oc2"]            # oc1 is filed against ar1's project
