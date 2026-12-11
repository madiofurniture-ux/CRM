"""One timeline store (docs/DATA_MODEL_FIXES.md "Timeline events"): rows written from their sources, read back in the
Activity timeline's own shape. Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pymongo.errors import DuplicateKeyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import activity  # noqa: E402
import auth  # noqa: E402
import server  # noqa: E402
import timeline as tl  # noqa: E402

T = server.DEFAULT_TENANT
OTHER_T = "zz-other-co"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
CLERK = {"Authorization": "Bearer " + auth.create_token("u1", "clerk", "user")}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["timeline_events"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "o1", "tenant_id": OTHER_T, "username": "other", "name": "Other Boss", "role": "admin"},
        {"id": "u1", "tenant_id": T, "username": "clerk", "name": "Clerk", "role": "user"},
    ]))
    run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _lead(c, phone="9000000061"):
    r = c.post("/api/leads", headers=ADMIN, json={"date": "2026-12-07", "name": "ZZ Timeline", "phone": phone,
                                                  "division": "Furniture", "stage": "New", "source": "Walk-in",
                                                  "reference": "Walk-in"})
    assert r.status_code == 200, r.text
    return r.json()


def test_stored_rows_give_the_same_timeline():
    rec = {"id": "L1", "log": [{"rid": "r1", "at": "2026-12-01T10:00:00", "by": "A", "by_id": "u9", "text": "hi"}],
           "remarks_history": [{"id": "m1", "text": "rem", "created_at": "2026-12-02T10:00:00", "author_name": "B"}],
           "stage_history": [{"from": "New", "to": "Quoted", "at": "2026-12-03T10:00:00", "by": "C"}]}
    calls = [{"id": "c1", "created_at": "2026-12-04T10:00:00", "by_user": "D", "outcome": "Busy"}]
    tasks = [{"id": "t1", "title": "Open", "due_date": "2026-12-20"},
             {"id": "t2", "title": "Done", "done": True, "completed_at": "2026-12-06T09:00:00"}]
    wa = [{"id": "w1", "direction": "inbound", "text": "hello", "created_at": "2026-12-07T10:00:00"}]
    events = [tl.to_event("lead", rec, it) for it in tl.derive(rec, calls=calls, tasks=tasks, whatsapp=wa)]
    assert tl.assemble([tl.to_item(e) for e in events]) == activity.build(rec, calls=calls, tasks=tasks, whatsapp=wa)
    by_key = {e["source_key"]: e for e in events}
    assert by_key["log-r1"]["by_user_id"] == "u9" and by_key["call-c1"]["ref_id"] == "c1"
    assert by_key["wa-w1"]["ref_id"] == "w1" and {e["kind"] for e in events} <= set(tl.KINDS)


def test_notes_and_calls_write_through_and_the_route_reads_the_store(ctx):
    c, db = ctx
    lead = _lead(c)
    assert c.post(f"/api/log/lead/{lead['id']}", headers=ADMIN, json={"text": "ZZ called back"}).status_code == 200
    note = run(db.timeline_events.find_one({"entity_id": lead["id"], "kind": "note"}))
    assert note and note["tenant_id"] == T and note["by_user_id"] == "a1" and note["text"] == "ZZ called back"
    r = c.post("/api/calls", headers=ADMIN, json={"phone": lead["phone"], "name": "ZZ Timeline", "lead_id": lead["id"],
                                                  "call_type": "Follow-up", "outcome": "Interested",
                                                  "notes": "ZZ wants a visit"})
    assert r.status_code == 200, r.text
    call_ev = run(db.timeline_events.find_one({"entity_id": lead["id"], "kind": "call"}))
    assert call_ev and call_ev["ref_id"] == r.json()["id"]                       # written before anyone opened it
    out = c.get(f"/api/activity/lead/{lead['id']}", headers=ADMIN).json()
    assert set(out) == {"items", "upcoming", "counts"}
    assert out["counts"]["note"] == 1 and out["counts"]["call"] == 1
    assert [i["type"] for i in out["items"]][:2] in (["call", "note"], ["note", "call"])
    # The source goes, the row goes when the timeline is next opened.
    assert c.delete(f"/api/calls/{r.json()['id']}", headers=ADMIN).status_code == 200
    out = c.get(f"/api/activity/lead/{lead['id']}", headers=ADMIN).json()
    assert out["counts"]["call"] == 0
    assert run(db.timeline_events.count_documents({"entity_id": lead["id"], "kind": "call"})) == 0


def test_tasks_show_upcoming_from_the_store(ctx):
    c, db = ctx
    lead = _lead(c, "9000000062")
    r = c.post("/api/tasks", headers=ADMIN, json={"title": "ZZ Send samples", "ref": lead["id"], "ref_type": "lead",
                                                  "due_date": "2026-12-20", "assigned_to": "Boss"})
    assert r.status_code == 200, r.text
    assert run(db.timeline_events.count_documents({"entity_id": lead["id"], "kind": "task"})) == 1
    out = c.get(f"/api/activity/lead/{lead['id']}", headers=ADMIN).json()
    assert [u["title"] for u in out["upcoming"]] == ["ZZ Send samples"]


def test_another_company_reads_nothing(ctx):
    c, db = ctx
    lead = _lead(c, "9000000063")
    c.post(f"/api/log/lead/{lead['id']}", headers=ADMIN, json={"text": "ZZ private"})
    assert c.get(f"/api/activity/lead/{lead['id']}", headers=OTHER).status_code == 404
    assert run(db.timeline_events.count_documents({"tenant_id": OTHER_T})) == 0


def test_unique_row_per_source(ctx):
    _c, db = ctx
    row = {"tenant_id": T, "entity": "lead", "entity_id": "L1", "source_key": "log-r1"}
    run(db.timeline_events.insert_one({"id": "e1", **row}))
    with pytest.raises(DuplicateKeyError):
        run(db.timeline_events.insert_one({"id": "e2", **row}))
    run(db.timeline_events.insert_one({"id": "e3", **row, "entity": "quote"}))
    run(db.timeline_events.insert_one({"id": "e4", **row, "tenant_id": OTHER_T}))


def test_backfill(ctx):
    c, db = ctx
    run(db.leads.insert_one({"id": "OLD1", "tenant_id": T, "name": "ZZ Old", "phone": "9000000064", "stage": "New",
                             "log": [{"rid": "x", "at": "2026-11-01T10:00:00", "by": "Boss", "text": "ZZ old note"}],
                             "stage_history": [{"from": "", "to": "New", "at": "2026-11-01T09:00:00", "by": "Boss"}]}))
    run(db.leads.insert_one({"id": "OLD9", "tenant_id": OTHER_T, "name": "ZZ Theirs",
                             "log": [{"rid": "y", "at": "2026-11-01", "text": "x"}]}))
    p = c.get("/api/admin/timeline-events/backfill", headers=ADMIN).json()
    assert p["entities"]["lead"] == {"records": 1, "with_rows": 0} and p["stored_rows"] == 0
    done = c.post("/api/admin/timeline-events/backfill", headers=ADMIN).json()
    assert (done["records"], done["written"]) == (1, 2)
    assert run(db.timeline_events.count_documents({"tenant_id": OTHER_T})) == 0
    assert c.post("/api/admin/timeline-events/backfill", headers=ADMIN).json()["written"] == 0
    assert c.get("/api/admin/timeline-events/backfill", headers=CLERK).status_code == 403
