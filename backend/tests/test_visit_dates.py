"""The date of a visit can be set when it is entered later (docs/VISITOR_TO_LEAD.md "Visit date",
docs/DATA_MODEL_FIXES.md "Site visits"): a walk-in's `date` and a Done site visit's `visited_on` are the day it
happened; `created_at` (and a site visit's check-in / check-out times) stay as they were recorded. Synthetic data."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import site_visits as sv  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
TODAY = date(2026, 12, 11)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["visit_dates"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(server, "_ist_today", lambda: TODAY)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "f1", "tenant_id": T, "username": "fitter", "name": "ZZ Fitter", "role": "user"},
    ]))
    run(db.projects.insert_one({"id": "P1", "tenant_id": T, "project_no": "PRJ-P1", "division": "Furniture",
                                "customer": "ZZ Owner", "customer_id": "C1", "status": "Active"}))
    run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _walk_in(c, **body):
    r = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-12-11", "name": "ZZ Ravi Kumar",
                                                     "phone": "9876500101", **body})
    assert r.status_code == 200, r.text
    return r.json()


# ── Walk-ins (store visits) ──

def test_a_walk_in_logged_later_keeps_the_day_of_the_visit(ctx):
    c, db = ctx
    v = _walk_in(c, date="2026-12-09")
    assert v["date"] == "2026-12-09" and v["created_at"].startswith("20")
    assert _walk_in(c, date="09-12-2026", phone="9876500102")["date"] == "2026-12-09"   # stored as YYYY-MM-DD
    assert _walk_in(c, date="", phone="9876500103")["date"] == "2026-12-11"             # blank: today in India


def test_the_date_can_be_changed_but_not_when_it_was_entered(ctx):
    c, db = ctx
    v = _walk_in(c)
    r = c.put(f"/api/visitors/{v['id']}", headers=ADMIN, json={"date": "2026-12-08", "created_at": "2020-01-01T00:00:00"})
    assert r.status_code == 200, r.text
    saved = run(db.visitors.find_one({"id": v["id"]}))
    assert saved["date"] == "2026-12-08" and saved["created_at"] == v["created_at"]
    # Other edits leave it alone.
    assert c.put(f"/api/visitors/{v['id']}", headers=ADMIN, json={"requirement": "ZZ Sofa"}).status_code == 200
    assert run(db.visitors.find_one({"id": v["id"]}))["date"] == "2026-12-08"


@pytest.mark.parametrize("bad, msg", [("2026-12-12", "after today"), ("", "Pick the date"), ("31/31/2026", "valid date")])
def test_a_bad_visit_date_is_refused(ctx, bad, msg):
    c, _db = ctx
    v = _walk_in(c)
    r = c.put(f"/api/visitors/{v['id']}", headers=ADMIN, json={"date": bad})
    assert r.status_code == 400 and msg in r.json()["detail"]
    if bad:
        r = c.post("/api/visitors", headers=ADMIN, json={"date": bad, "name": "ZZ Later", "phone": "9876500109"})
        assert r.status_code == 400 and msg in r.json()["detail"]


def test_an_old_row_with_a_day_first_date_still_edits(ctx):
    c, db = ctx
    run(db.visitors.insert_one({"id": "old1", "tenant_id": T, "date": "05-11-2026", "name": "ZZ Old",
                                "phone": "9876500110", "created_at": "2026-11-05T05:00:00+00:00"}))
    r = c.put("/api/visitors/old1", headers=ADMIN, json={"date": "05-11-2026", "requirement": "ZZ Bed"})
    assert r.status_code == 200, r.text
    assert run(db.visitors.find_one({"id": "old1"}))["date"] == "05-11-2026"


# ── Site visits ──

def _visit(c, **body):
    r = c.post("/api/site-visits", headers=ADMIN, json={"project_id": "P1", "type": "survey",
                                                        "scheduled_at": "2026-12-08T10:30", "crew": ["f1"], **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_rules():
    assert sv.ist_day("2026-12-10T20:00:00+00:00") == "2026-12-11"       # after 18:30 UTC is the next day in India
    assert sv.ist_day("") == ""
    assert sv.clean_visited_on("2026-12-10", "2026-12-11") == "2026-12-10"
    for bad in ("", "soon", "2026-12-12"):
        with pytest.raises(ValueError):
            sv.clean_visited_on(bad, "2026-12-11")
    assert sv.default_visited_on({"scheduled_at": "2026-12-08T10:00"}, "2026-12-11") == "2026-12-08"
    assert sv.default_visited_on({"scheduled_at": "2026-12-20T10:00"}, "2026-12-11") == "2026-12-11"
    assert sv.default_visited_on({"scheduled_at": "2026-12-20T10:00", "check_in_at": "2026-12-09T05:00:00+00:00"},
                                 "2026-12-11") == "2026-12-09"
    # A Done visit without visited_on (before this change) reads its check-in day, else check-out, else the plan.
    assert sv.visit_day({"status": "Done", "scheduled_at": "2026-12-01", "check_in_at": "2026-12-03T05:00:00+00:00"}) \
        == "2026-12-03"
    assert sv.visit_day({"status": "Done", "scheduled_at": "2026-12-01", "check_in_at": "", "check_out_at": ""}) \
        == "2026-12-01"
    assert sv.visit_day({"status": "Planned", "scheduled_at": "2026-12-20T09:00", "visited_on": "2026-12-01"}) \
        == "2026-12-20"


def test_marking_done_later_records_the_day_it_happened(ctx):
    c, db = ctx
    v = _visit(c)
    out = c.post(f"/api/site-visits/{v['id']}/check-out", headers=ADMIN, json={"visited_on": "2026-12-09"}).json()
    assert out["status"] == "Done" and out["visited_on"] == "2026-12-09" and out["visit_day"] == "2026-12-09"
    assert out["check_out_at"] and out["created_at"] == v["created_at"]
    # Nobody picked a day: the planned day once it has come.
    w = _visit(c)
    assert c.post(f"/api/site-visits/{w['id']}/check-out", headers=ADMIN).json()["visited_on"] == "2026-12-08"
    # Listed, filtered and sorted on that day.
    rows = c.get("/api/site-visits?date_from=2026-12-09&date_to=2026-12-09", headers=ADMIN).json()
    assert [r["id"] for r in rows] == [v["id"]] and rows[0]["visit_day"] == "2026-12-09"
    # A day after today is refused.
    x = _visit(c)
    r = c.post(f"/api/site-visits/{x['id']}/check-out", headers=ADMIN, json={"visited_on": "2026-12-12"})
    assert r.status_code == 400 and run(db.site_visits.find_one({"id": x["id"]}))["status"] == "Planned"


def test_the_day_of_a_done_visit_can_be_changed(ctx):
    c, db = ctx
    v = _visit(c)
    r = c.put(f"/api/site-visits/{v['id']}", headers=ADMIN, json={"visited_on": "2026-12-07"})
    assert r.status_code == 400 and "done" in r.json()["detail"]
    c.post(f"/api/site-visits/{v['id']}/check-out", headers=ADMIN)
    saved = run(db.site_visits.find_one({"id": v["id"]}))
    r = c.put(f"/api/site-visits/{v['id']}", headers=ADMIN, json={"visited_on": "2026-12-07"})
    assert r.status_code == 200 and r.json()["visit_day"] == "2026-12-07"
    after = run(db.site_visits.find_one({"id": v["id"]}))
    assert after["visited_on"] == "2026-12-07"
    assert (after["check_in_at"], after["check_out_at"], after["created_at"]) == \
        (saved["check_in_at"], saved["check_out_at"], saved["created_at"])
    assert c.put(f"/api/site-visits/{v['id']}", headers=ADMIN, json={"visited_on": "2026-12-25"}).status_code == 400
    # Done straight from the edit: the default day, or the one sent with it.
    w = _visit(c)
    r = c.put(f"/api/site-visits/{w['id']}", headers=ADMIN, json={"status": "Done", "visited_on": "2026-12-06"})
    assert r.status_code == 200 and r.json()["visited_on"] == "2026-12-06"
    y = _visit(c)
    assert c.put(f"/api/site-visits/{y['id']}", headers=ADMIN, json={"status": "Done"}).json()["visited_on"] == "2026-12-08"
    assert c.get(f"/api/site-visits/{y['id']}", headers=ADMIN).json()["visit_day"] == "2026-12-08"
