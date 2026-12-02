"""Sales dashboards: leads, walk-ins and quotations by division, person and status, with the drill-down
(docs/SALES_DASHBOARDS.md). Synthetic data."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import dashboard_charts as dc  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
T = server.DEFAULT_TENANT
TODAY = date.today()
D = lambda n: (TODAY + timedelta(days=n)).isoformat()   # noqa: E731
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
RAVI = {"Authorization": "Bearer " + auth.create_token("s1", "ravi", "user")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def chart(obj, group):
    return next(c for c in obj["charts"] if c["group"] == group)


def by_label(c):
    return {s["label"]: s for s in c["slices"]}


def test_build_groups_by_division_person_and_status():
    leads = [{"id": "l1", "date": D(0), "division": "Furniture", "assigned_to": "Ravi", "stage": "New", "value": 100},
             {"id": "l2", "date": D(0), "division": "MAP", "assigned_to": "Ravi", "stage": "Won", "value": 50},
             {"id": "l3", "date": D(0), "division": "", "assigned_to": "", "stage": "Lost"},
             {"id": "l4", "date": D(-800), "division": "MAP", "assigned_to": "Old", "stage": "New"}]
    visitors = [{"id": "v1", "date": D(0), "division": "D&W", "attend_person": "Sita", "visit_type": "navaki"},
                {"id": "v2", "date": D(0), "division": "D&W", "attend_person": "Sita", "phone": "9000000001"}]
    quotes = [{"id": "q1", "date": D(0), "division": "MAP", "by_user": "Ravi", "stage": "Sent", "value": 1000},
              {"id": "q2", "date": D(0), "division": "MAP", "by_user": "Ravi", "stage": "Quoted", "status": "Won",
               "value": 1000, "grand_total": 1180}]
    out = dc.build(rows={"leads": leads, "visitors": visitors, "quotes": quotes}, today=TODAY, period="month",
                   navaki_phones={"9000000001"})
    L = out["objects"]["leads"]
    assert L["count"] == 3 and L["value"] == 150 and L["states"] == {"open": 1, "won": 1, "lost": 1}
    assert {k: v["count"] for k, v in by_label(chart(L, "division")).items()} == {"Furniture": 1, "MAP": 1, "No division": 1}
    assert by_label(chart(L, "owner"))["Ravi"]["value"] == 150 and "Unassigned" in by_label(chart(L, "owner"))
    assert by_label(chart(L, "stage"))["Won"]["state"] == "won"
    V = out["objects"]["visitors"]
    assert by_label(chart(V, "type"))["Referred by Navaki"]["count"] == 2      # picked, or phone on a Navaki lead
    Q = out["objects"]["quotes"]
    assert Q["value"] == 2180                                               # GST-inclusive total where stored
    assert Q["states"] == {"open": 1, "won": 1, "lost": 0}                 # converted: Won though its stage says Quoted
    assert by_label(chart(Q, "stage"))["Quoted"]["count"] == 1
    # Filters: all time brings back the old lead; open only; one division.
    assert dc.build(rows={"leads": leads}, today=TODAY, period="all")["objects"]["leads"]["count"] == 4
    assert dc.build(rows={"leads": leads}, today=TODAY, period="all", state="open")["objects"]["leads"]["count"] == 2
    assert dc.build(rows={"leads": leads}, today=TODAY, period="all", division="map")["objects"]["leads"]["count"] == 2
    custom = dc.build(rows={"leads": leads}, today=TODAY, period="custom", date_from=D(-900), date_to=D(-700))
    assert custom["objects"]["leads"]["count"] == 1


def test_many_people_fold_into_others_and_drill_down_follows():
    leads = [{"id": f"l{i}", "date": D(0), "assigned_to": f"P{i:02d}", "stage": "New"} for i in range(12)]
    out = dc.build(rows={"leads": leads}, today=TODAY, period="month")
    owners = chart(out["objects"]["leads"], "owner")["slices"]
    assert len(owners) == dc.MAX_SLICES + 1 and owners[-1]["label"] == "Others" and owners[-1]["count"] == 4
    rec = dc.records(obj="leads", group="owner", value="Others", rows=leads, today=TODAY, period="month")
    assert rec["count"] == 4
    one = dc.records(obj="leads", group="owner", value="P03", rows=leads, today=TODAY, period="month")
    assert [r["id"] for r in one["rows"]] == ["l3"]


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["dash_charts"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "ZZ Ravi", "role": "user", "role_id": "r-own"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC Person", "role": "admin"}])
        await db.roles.insert_one({"id": "r-own", "tenant_id": T, "name": "Sales", "permissions": [
            grant("leads", "view", scope="own"), grant("visitors", "view")]})
        await db.leads.insert_many([
            {"id": "l1", "tenant_id": T, "name": "ZZ Mine", "date": D(0), "stage": "New", "assigned_to": "ZZ Ravi",
             "division": "Furniture"},
            {"id": "l2", "tenant_id": T, "name": "ZZ Theirs", "date": D(0), "stage": "New", "assigned_to": "Someone",
             "division": "MAP"},
            {"id": "x1", "tenant_id": "othercorp", "name": "OC lead", "date": D(0), "stage": "New",
             "assigned_to": "ZZ Ravi", "division": "MAP"}])
        await db.visitors.insert_one({"id": "v1", "tenant_id": T, "name": "ZZ Walk", "date": D(0),
                                      "attend_person": "Someone", "division": "MAP"})
        await db.quotes.insert_one({"id": "q1", "tenant_id": T, "quote_no": "Q1", "customer": "ZZ", "date": D(0),
                                    "stage": "Sent", "by_user": "Someone", "value": 5000, "division": "MAP"})
    asyncio.run(seed())
    with TestClient(server.app) as client:
        yield client


def test_admin_sees_the_company_and_can_drill_down(api):
    r = api.get("/api/dashboard/charts?period=month", headers=ADMIN)
    assert r.status_code == 200, r.text
    d = r.json()
    assert set(d["objects"]) == {"leads", "visitors", "quotes"} and d["objects"]["leads"]["count"] == 2
    assert d["can_pick"] and "ZZ Ravi" in d["people"] and "OC Person" not in d["people"]
    assert "MAP" in d["divisions"]
    rec = api.get("/api/dashboard/charts/records?object=leads&group=division&value=MAP&period=month", headers=ADMIN).json()
    assert [x["id"] for x in rec["rows"]] == ["l2"]
    picked = api.get("/api/dashboard/charts?period=month&who=ZZ%20Ravi", headers=ADMIN).json()
    assert picked["objects"]["leads"]["count"] == 1
    theirs = api.get("/api/dashboard/charts?period=month", headers=OTHER).json()
    assert theirs["objects"]["leads"]["count"] == 1 and theirs["objects"]["quotes"]["count"] == 0


def test_a_rep_sees_only_what_their_role_opens(api):
    d = api.get("/api/dashboard/charts?period=month&who=Someone", headers=RAVI).json()
    assert "quotes" not in d["objects"]                                    # no quotations grant
    assert d["objects"]["leads"]["count"] == 1 and not d["can_pick"]       # own leads only; a name needs a wide Role
    assert d["who"] == "all" and d["objects"]["visitors"]["count"] == 1
    rec = api.get("/api/dashboard/charts/records?object=leads&group=division&value=MAP&period=month", headers=RAVI)
    assert rec.json()["count"] == 0
    assert api.get("/api/dashboard/charts/records?object=quotes&group=stage&value=Sent", headers=RAVI).status_code == 403


# ── Scorecard: metrics, funnel, trend, per person, visitor-type lineage (dashboard_scorecard.py) ──
import dashboard_scorecard as ds  # noqa: E402


def _score_rows():
    visitors = [{"id": "v1", "date": D(0), "attend_person": "Sita", "converted_lead_id": "l1", "division": "MAP",
                 "visit_type": "navaki"},
                {"id": "v2", "date": D(0), "attend_person": "Sita", "division": "MAP"},
                {"id": "v3", "date": D(0), "attend_person": "", "visit_kind": "architect", "division": "MAP"},
                {"id": "v4", "date": D(-800), "attend_person": "Sita", "lead_id": "l9"}]
    leads = [{"id": "l1", "date": D(0), "assigned_to": "Sita", "stage": "Won", "value": 500, "division": "MAP"},
             {"id": "l2", "date": D(0), "assigned_to": "Ravi", "stage": "New", "follow_up_date": D(-2)},
             {"id": "l3", "date": D(-400), "assigned_to": "Ravi", "stage": "New", "follow_up_date": D(0)}]
    quotes = [{"id": "q1", "date": D(0), "by_user": "Sita", "lead_id": "l1", "stage": "Won", "value": 1000,
               "division": "MAP"},
              {"id": "q2", "date": D(0), "by_user": "Ravi", "lead_id": "l2", "stage": "Sent", "value": 300,
               "next_follow_up": D(-1)}]
    return {"visitors": visitors, "leads": leads, "quotes": quotes}


def test_scorecard_metrics_funnel_and_people():
    out = ds.build(rows=_score_rows(), today=TODAY, period="month")
    m = {x["key"]: x for x in out["metrics"]}
    assert m["walkins"]["count"] == 3 and m["walkins_converted"]["count"] == 1
    assert m["walkins_converted"]["rate"] == 50.0                      # the architect on their own is not in the base
    assert m["leads"]["count"] == 2 and m["leads_won"]["count"] == 1
    assert m["quotes"]["value"] == 1300 and m["quotes_won"]["value"] == 1000
    assert m["followups_overdue"]["count"] == 2 and m["followups_today"]["count"] == 1   # right now, any date
    assert m["walkins"]["before"] is not None and not m["followups_overdue"]["dated"]
    assert [(s["key"], s["count"]) for s in out["funnel"]] == [
        ("walkins_customers", 2), ("walkins_converted", 1), ("walkins_quoted", 1), ("walkins_won", 1)]
    assert out["funnel"][1]["rate"] == 50.0 and out["funnel"][3]["rate"] == 100.0
    assert "walkins_quoted" not in m                                    # funnel steps, not tiles
    assert out["trend"]["series"] == ["visitors", "leads", "quotes"] and sum(p["visitors"] for p in out["trend"]["points"]) == 3
    sita = next(p for p in out["people"] if p["name"] == "Sita")
    assert (sita["walkins"], sita["converted"], sita["rate"], sita["won_value"]) == (2, 1, 50.0, 1000)
    ravi = next(p for p in out["people"] if p["name"] == "Ravi")
    assert ravi["overdue"] == 2 and out["people"][-1]["name"] == "Unassigned"
    # A module the Role keeps closed is left out entirely.
    assert {x["key"] for x in ds.build(rows={"leads": _score_rows()["leads"]}, today=TODAY)["metrics"]} == {
        "leads", "leads_won", "followups_overdue", "followups_today"}


def test_scorecard_drill_down_by_metric_person_and_bar():
    rows = _score_rows()
    rec = ds.metric_records(metric="walkins", rows=rows, today=TODAY, period="month", person="Sita")
    assert {r["id"] for r in rec["rows"]} == {"v1", "v2"} and rec["rows"][0]["kind"] == "visitor"
    assert ds.metric_records(metric="walkins", rows=rows, today=TODAY, period="month", person="Unassigned")["count"] == 1
    fu = ds.metric_records(metric="followups_overdue", rows=rows, today=TODAY)
    assert [r["id"] for r in fu["rows"]] == ["l2", "q2"]                 # oldest due first, leads and quotes
    bar = ds.metric_records(metric="leads", rows=rows, today=TODAY, period="all", day_from=D(-401), day_to=D(-399))
    assert [r["id"] for r in bar["rows"]] == ["l3"]
    won = ds.metric_records(metric="walkins_won", rows=rows, today=TODAY, period="month")
    assert [r["id"] for r in won["rows"]] == ["v1"]                     # the walk-in, whose lead won a quotation
    with pytest.raises(ValueError):
        ds.metric_records(metric="nope", rows=rows, today=TODAY)


def test_visitor_type_follows_the_lineage():
    narrowed = ds.narrow_by_visit_type(_score_rows(), "navaki")
    assert [v["id"] for v in narrowed["visitors"]] == ["v1"]
    assert [l["id"] for l in narrowed["leads"]] == ["l1"] and [q["id"] for q in narrowed["quotes"]] == ["q1"]
    assert ds.narrow_by_visit_type(_score_rows(), "") == _score_rows()
    # A lead that names its walk-in (`visitor_id`) follows too, with its quotations.
    rows = _score_rows()
    rows["visitors"][1]["visit_type"] = "customer_referral"
    rows["leads"][1]["visitor_id"] = "v2"
    picked = ds.narrow_by_visit_type(rows, "customer_referral")
    assert [l["id"] for l in picked["leads"]] == ["l2"] and [q["id"] for q in picked["quotes"]] == ["q2"]


def test_scorecard_routes_follow_the_role(api):
    d = api.get("/api/dashboard/charts?period=month", headers=ADMIN).json()
    keys = {m["key"] for m in d["scorecard"]["metrics"]}
    assert {"walkins", "leads", "quotes", "followups_overdue"} <= keys and d["visit_types"]
    rec = api.get("/api/dashboard/charts/metric?metric=quotes&period=month&person=Someone", headers=ADMIN).json()
    assert [r["id"] for r in rec["rows"]] == ["q1"]
    mine = api.get("/api/dashboard/charts?period=month", headers=RAVI).json()
    assert "quotes" not in {m["object"] for m in mine["scorecard"]["metrics"]}
    assert [p["name"] for p in mine["scorecard"]["people"] if p["leads"]] == ["ZZ Ravi"]    # own leads only
    assert api.get("/api/dashboard/charts/metric?metric=quotes", headers=RAVI).status_code == 403
    assert api.get("/api/dashboard/charts/metric?metric=nope", headers=ADMIN).status_code == 400
    assert api.get("/api/dashboard/charts?visit_type=bogus", headers=ADMIN).status_code == 400
    navaki = api.get("/api/dashboard/charts?period=month&visit_type=navaki", headers=ADMIN).json()
    assert navaki["objects"]["visitors"]["count"] == 0 and navaki["objects"]["leads"]["count"] == 0


# ── Partner analytics (view_company_analytics): company-wide, with sales and collections ──
PARTNER = {"Authorization": "Bearer " + auth.create_token("p1", "kiran", "user")}


def test_partner_rows_add_sales_divisions_and_balance():
    rows = _score_rows()
    rows["sales"] = [{"id": "s1", "date": D(0), "by_user": "Sita", "division": "MAP", "value": 1180, "paid": 500,
                      "balance": 680, "lead_id": "l1"},
                     {"id": "s2", "date": D(-400), "by_user": "Ravi", "division": "MAP", "value": 300, "paid": 100},
                     {"id": "s3", "date": D(0), "by_user": "Ravi", "stage": "Cancelled", "value": 9999}]
    out = ds.build(rows=rows, today=TODAY, period="month")
    m = {x["key"]: x for x in out["metrics"]}
    assert (m["sales"]["count"], m["sales"]["value"], m["sales"]["collected"]) == (1, 1180, 500)   # cancelled left out
    assert (m["sales_balance"]["count"], m["sales_balance"]["value"]) == (2, 880)                  # every open order today
    mapd = next(x for x in out["divisions"] if x["division"] == "MAP")
    assert (mapd["walkins"], mapd["sales_value"], mapd["collected"], mapd["balance"]) == (3, 1180, 500, 880)
    assert next(p for p in out["people"] if p["name"] == "Sita")["sales_value"] == 1180
    bal = ds.metric_records(metric="sales_balance", rows=rows, today=TODAY)
    assert {r["id"]: r["value"] for r in bal["rows"]} == {"s1": 680, "s2": 200} and bal["rows"][0]["kind"] == "sale"
    assert [s["id"] for s in ds.narrow_by_visit_type(rows, "navaki")["sales"]] == ["s1"]   # lineage reaches the order
    assert "divisions" not in ds.build(rows=_score_rows(), today=TODAY)                    # not a partner: no money view


def test_partner_analytics_reads_the_whole_company_read_only(api):
    async def seed():
        db = server.db
        await db.users.insert_one({"id": "p1", "tenant_id": T, "username": "kiran", "name": "Kiran", "role": "user",
                                   "role_id": "r-own", "permission_set_ids": ["ps-partner"]})
        await db.roles.insert_one({"id": "ps-partner", "tenant_id": T, "name": "Partner analytics",
                                   "kind": "permission_set", "permissions": [], "special": ["view_company_analytics"]})
        await db.sales.insert_one({"id": "s1", "tenant_id": T, "sale_no": "SO-1", "customer": "ZZ", "date": D(0),
                                   "by_user": "Someone", "value": 9000, "paid": 4000, "division": "MAP"})
        await db.sales.insert_one({"id": "sx", "tenant_id": "othercorp", "date": D(0), "by_user": "X", "value": 1})
    asyncio.run(seed())
    d = api.get("/api/dashboard/charts?period=month", headers=PARTNER).json()
    assert d["partner"] and d["can_pick"]
    assert d["objects"]["leads"]["count"] == 2 and d["objects"]["quotes"]["count"] == 1   # beyond their own-leads Role
    m = {x["key"]: x for x in d["scorecard"]["metrics"]}
    assert m["sales"]["value"] == 9000 and m["sales_balance"]["value"] == 5000              # their tenant only
    assert d["scorecard"]["divisions"][0]["division"] == "MAP"
    rec = api.get("/api/dashboard/charts/metric?metric=sales&period=month", headers=PARTNER).json()
    assert [r["number"] for r in rec["rows"]] == ["SO-1"]
    # The same Role without the set: no sales, own leads only, no picking.
    rep = api.get("/api/dashboard/charts?period=month", headers=RAVI).json()
    assert not rep["partner"] and "sales" not in {x["key"] for x in rep["scorecard"]["metrics"]}
    assert api.get("/api/dashboard/charts/metric?metric=sales", headers=RAVI).status_code == 403
    # Read-only: the set opens no module, so the leads list stays as the Role has it.
    assert api.get("/api/leads", headers=PARTNER).status_code in (200, 403)
    mine = api.get("/api/leads", headers=PARTNER).json()
    assert isinstance(mine, list) and {x["id"] for x in mine} <= {"l1"}


def test_start_up_makes_the_partner_analytics_set_once(api):
    asyncio.run(server.seed_partner_analytics_set())
    sets = asyncio.run(server.db.roles.find({"tenant_id": T, "name": "Partner analytics"}, {"_id": 0}).to_list(5))
    assert len(sets) == 1 and sets[0]["kind"] == "permission_set" and sets[0]["special"] == ["view_company_analytics"]
    asyncio.run(server.db.roles.delete_many({"tenant_id": T, "name": "Partner analytics"}))
    asyncio.run(server.seed_partner_analytics_set())                        # deleted by an admin: stays deleted
    assert not asyncio.run(server.db.roles.find_one({"tenant_id": T, "name": "Partner analytics"}))
