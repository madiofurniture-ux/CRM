"""Site visits (work orders) with measurements (docs/DATA_MODEL_FIXES.md "Site visits"). Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pymongo.errors import DuplicateKeyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import site_visits as sv  # noqa: E402

T = server.DEFAULT_TENANT
OTHER_T = "zz-other-co"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
CLERK = {"Authorization": "Bearer " + auth.create_token("u1", "clerk", "user")}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["site_visits"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "f1", "tenant_id": T, "username": "fitter", "name": "ZZ Fitter", "role": "user"},
        {"id": "o1", "tenant_id": OTHER_T, "username": "other", "name": "Other Boss", "role": "admin"},
        {"id": "u1", "tenant_id": T, "username": "clerk", "name": "Clerk", "role": "user"},
    ]))
    for pid, div in (("P1", "D&W"), ("P2", "MAP")):
        run(db.projects.insert_one({"id": pid, "tenant_id": T, "project_no": f"PRJ-{pid}", "division": div,
                                    "customer": "ZZ Owner", "customer_id": "C1", "status": "Active"}))
    run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _visit(c, **body):
    r = c.post("/api/site-visits", headers=ADMIN, json={"project_id": "P1", "type": "measurement",
                                                        "scheduled_at": "2026-12-15T10:30", "crew": ["f1"], **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_rules():
    assert sv.clean_when("2026-12-15 10:30") == "2026-12-15T10:30"
    for bad in ("", "15/12/2026", "2026-13-40"):
        with pytest.raises(ValueError):
            sv.clean_when(bad)
    with pytest.raises(ValueError):
        sv.check_move(sv.DONE, sv.IN_PROGRESS)
    assert sv.next_no(["VIS-2611-007", "X"], "2026-12-11") == "VIS-2612-008"
    m = sv.measurement({"opening_id": "op1", "w": 1200, "h": 1500})
    assert m["sqft"] == round(1200 * 1500 / 92903.04, 2)
    with pytest.raises(ValueError):
        sv.measurement({"w": 1})


def test_plan_check_in_measure_and_finish(ctx):
    c, db = ctx
    v = _visit(c)
    assert v["visit_no"].startswith("VIS-") and v["status"] == "Planned" and v["crew_names"] == ["ZZ Fitter"]
    assert v["tenant_id"] == T and v["division"] == "D&W" and v["customer_id"] == "C1"
    assert c.post(f"/api/site-visits/{v['id']}/check-in", headers=ADMIN).json()["status"] == "In progress"
    run(db.dw_surveys.insert_one({"id": "SV1", "tenant_id": T, "project_id": "P1", "survey_id": "DWS-1"}))
    run(db.dw_openings.insert_one({"id": "op1", "tenant_id": T, "survey_id": "SV1", "room": "Hall"}))
    r = c.post(f"/api/site-visits/{v['id']}/measurements", headers=ADMIN, json={"opening_id": "op1", "w": 1000, "h": 929.0304})
    assert r.status_code == 200 and r.json()["sqft"] == 10.0
    assert c.post(f"/api/site-visits/{v['id']}/measurements", headers=ADMIN,
                  json={"area_name": "ZZ Feature wall", "sqft": 120}).status_code == 200
    assert c.post(f"/api/site-visits/{v['id']}/link-survey", headers=ADMIN,
                  json={"kind": "dw", "survey_id": "SV1"}).status_code == 200
    out = c.post(f"/api/site-visits/{v['id']}/check-out", headers=ADMIN, json={"notes": "ZZ all measured"}).json()
    assert out["status"] == "Done" and out["check_out_at"] and out["notes"] == "ZZ all measured"
    one = c.get(f"/api/site-visits/{v['id']}", headers=ADMIN).json()
    assert len(one["measurements"]) == 2 and one["surveys"][0]["kind"] == "dw"
    assert c.put(f"/api/site-visits/{v['id']}", headers=ADMIN, json={"status": "Planned"}).status_code == 400
    # Another project's opening is refused.
    other = _visit(c, project_id="P2", type="application")
    assert c.post(f"/api/site-visits/{other['id']}/measurements", headers=ADMIN,
                  json={"opening_id": "op1", "w": 1, "h": 1}).status_code == 400


def test_calendar_by_crew_and_date_and_ticket_service_visit(ctx):
    c, db = ctx
    _visit(c, scheduled_at="2026-12-15T09:00")
    _visit(c, scheduled_at="2026-12-20T09:00", crew=[])
    rows = c.get("/api/site-visits?crew=f1&date_from=2026-12-14&date_to=2026-12-16", headers=ADMIN).json()
    assert len(rows) == 1
    assert len(c.get("/api/site-visits?project_id=P1", headers=ADMIN).json()) == 2
    t = c.post("/api/service-tickets", headers=ADMIN, json={"project_id": "P1", "complaint": "ZZ handle loose"}).json()
    r = c.post(f"/api/service-tickets/{t['id']}/visits", headers=ADMIN, json={"scheduled_at": "2026-12-18T11:00",
                                                                              "crew": ["f1"]})
    assert r.status_code == 200, r.text
    assert r.json()["type"] == "service" and r.json()["service_ticket_id"] == t["id"]
    assert run(db.service_tickets.find_one({"id": t["id"]}))["visit_date"] == "2026-12-18"
    # Crew from another company, or a bad time, is refused.
    assert c.post("/api/site-visits", headers=ADMIN, json={"project_id": "P1", "scheduled_at": "2026-12-15",
                                                           "crew": ["o1"]}).status_code == 400
    assert c.post("/api/site-visits", headers=ADMIN, json={"project_id": "P1", "scheduled_at": "soon"}).status_code == 400


def test_guards_and_other_company(ctx):
    c, db = ctx
    v = _visit(c)
    assert c.post(f"/api/site-visits/{v['id']}/measurements", headers=ADMIN, json={"area_name": "ZZ Room"}).status_code == 200
    r = c.delete(f"/api/site-visits/{v['id']}", headers=ADMIN)
    assert r.status_code == 409 and "measurements" in r.json()["detail"]
    r = c.delete("/api/projects/P1", headers=ADMIN)
    assert r.status_code == 409 and "site visits" in r.json()["detail"]
    empty = _visit(c)
    assert c.delete(f"/api/site-visits/{empty['id']}", headers=ADMIN).status_code == 200
    assert run(db.recycle_bin.count_documents({"collection": "site_visits"})) == 1
    assert c.get(f"/api/site-visits/{v['id']}", headers=OTHER).status_code == 404
    assert c.get("/api/site-visits", headers=OTHER).json() == []
    assert c.post(f"/api/site-visits/{v['id']}/check-in", headers=OTHER).status_code == 404


def test_unique_visit_number(ctx):
    _c, db = ctx
    run(db.site_visits.insert_one({"id": "x", "tenant_id": T, "visit_no": "VIS-2612-001"}))
    with pytest.raises(DuplicateKeyError):
        run(db.site_visits.insert_one({"id": "y", "tenant_id": T, "visit_no": "VIS-2612-001"}))
    run(db.site_visits.insert_one({"id": "z", "tenant_id": OTHER_T, "visit_no": "VIS-2612-001"}))


def test_backfill_links_existing_surveys_and_undoes(ctx):
    c, db = ctx
    run(db.site_surveys.insert_one({"id": "SS1", "tenant_id": T, "project_id": "P2", "survey_no": "SS-1",
                                    "survey_date": "2026-11-02", "surveyor": "ZZ Ravi", "division": "MAP"}))
    run(db.dw_surveys.insert_one({"id": "DW1", "tenant_id": T, "project_id": "P1", "survey_id": "DWS-9",
                                  "date": "2026-11-05"}))
    run(db.dw_surveys.insert_one({"id": "DW9", "tenant_id": OTHER_T, "project_id": "PX", "date": "2026-11-05"}))
    p = c.get("/api/admin/site-visits/backfill", headers=ADMIN).json()
    assert (p["site_surveys"], p["dw_surveys"]) == (1, 1) and run(db.site_visits.count_documents({})) == 0
    out = c.post("/api/admin/site-visits/backfill", headers=ADMIN).json()
    assert out["visits"] == 2
    visits = {v["project_id"]: v for v in run(db.site_visits.find({}, {"_id": 0}).to_list(10))}
    assert visits["P1"]["type"] == "measurement" and visits["P1"]["status"] == "Done"
    assert visits["P2"]["scheduled_at"] == "2026-11-02" and visits["P2"]["crew_names"] == ["ZZ Ravi"]
    assert run(db.dw_surveys.find_one({"id": "DW1"}))["visit_id"] == visits["P1"]["id"]
    assert run(db.dw_surveys.find_one({"id": "DW9"})).get("visit_id") is None
    assert c.post("/api/admin/site-visits/backfill", headers=ADMIN).json()["visits"] == 0
    undone = c.post("/api/admin/site-visits/backfill/undo", headers=ADMIN, json={"run_id": out["run_id"]}).json()
    assert undone == {"removed": 2, "kept": 0}
    assert run(db.dw_surveys.find_one({"id": "DW1"}))["visit_id"] == ""
    assert c.get("/api/admin/site-visits/backfill", headers=CLERK).status_code == 403
