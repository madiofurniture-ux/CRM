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
