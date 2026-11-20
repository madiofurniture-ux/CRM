"""GET /activity/{entity}/{id}: one timeline per lead / quote / project (docs/ACTIVITY_TIMELINE.md).

It merges the record's own log, remarks and stage history with its calls, tasks and WhatsApp messages, and every
source keeps its own rights: the record its view right and scope, calls the calls grant, WhatsApp the Inbox grant.
Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import activity  # noqa: E402
import auth  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
T = server.DEFAULT_TENANT
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _u(uid, name, role="user", tenant=T, **x):
    return {"id": uid, "tenant_id": tenant, "username": name, "name": name.title(), "role": role, "pin_hash": "x",
            "pages": [], "created_at": "2026-10-01", **x}


WHO = {"boss": ("adm", "admin"), "rep": ("rep", "user"), "plain": ("pln", "user"), "other": ("oth", "user"),
       "outsider": ("out", "admin")}


@pytest.fixture()
def client(monkeypatch):
    db = AsyncMongoMockClient()["activity"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([_u("adm", "boss", "admin"), _u("rep", "rep", role_id="r-full"),
                                    _u("pln", "plain", role_id="r-leads"), _u("oth", "other", role_id="r-own"),
                                    _u("out", "outsider", "admin", tenant="other-co")])
        await db.roles.insert_many([
            {"id": "r-full", "tenant_id": T, "name": "Full", "permissions": [
                grant("leads", "view", "edit"), grant("calls", "view", "create"), grant("tasks", "view", "create"),
                grant("whatsapp", "view"), grant("projects", "view")]},
            {"id": "r-leads", "tenant_id": T, "name": "Leads only", "permissions": [grant("leads", "view")]},
            {"id": "r-own", "tenant_id": T, "name": "Own leads", "permissions": [grant("leads", "view", scope="own")]},
        ])
        await db.leads.insert_one({
            "id": "L1", "tenant_id": T, "name": "ZZ Test", "phone": "9000000011", "assigned_to": "Rep",
            "stage": "Contacted", "created_at": "2026-11-01T09:00:00",
            "log": [{"at": "2026-11-02T10:00:00", "by": "Rep", "text": "Sent price list", "kind": "Email"}],
            "remarks_history": [{"id": "r1", "text": "Wants teak", "created_at": "2026-11-01T09:30:00", "author_name": "Rep"}],
            "stage_history": [{"from": "", "to": "New", "at": "2026-11-01T09:00:00", "by": "Rep"},
                              {"from": "New", "to": "Contacted", "at": "2026-11-03T11:00:00", "by": "Rep"}]})
        await db.calls.insert_many([
            {"id": "c1", "tenant_id": T, "phone": "9000000011", "by_user": "Rep", "call_type": "Follow-up",
             "outcome": "Callback", "notes": "Call back Monday", "date": "2026-11-04", "created_at": "2026-11-04T12:00:00"},
            {"id": "c2", "tenant_id": T, "phone": "9000000099", "by_user": "Rep", "outcome": "Busy",
             "date": "2026-11-04", "created_at": "2026-11-04T12:00:00"},
            {"id": "c3", "tenant_id": "other-co", "phone": "9000000011", "by_user": "Rep", "outcome": "Busy",
             "date": "2026-11-04", "created_at": "2026-11-04T12:00:00"},
            {"id": "c4", "tenant_id": T, "phone": "9000000011", "project_id": "P2", "by_user": "Rep",
             "outcome": "Interested", "date": "2026-11-05", "created_at": "2026-11-05T12:00:00"},
        ])
        await db.tasks.insert_many([
            {"id": "t1", "tenant_id": T, "title": "Send drawings", "ref": "L1", "ref_type": "lead", "assigned_to": "Rep",
             "done": False, "due_date": "2026-11-10", "created_at": "2026-11-04T08:00:00"},
            {"id": "t2", "tenant_id": T, "title": "Confirm visit", "ref": "L1", "ref_type": "lead", "assigned_to": "Rep",
             "done": True, "status": "Completed", "completed_at": "2026-11-05T08:00:00", "created_at": "2026-11-04T08:00:00"},
            {"id": "t3", "tenant_id": T, "title": "Unrelated", "ref": "L9", "assigned_to": "Rep", "created_at": "2026-11-04"},
        ])
        await db.whatsapp_conversations.insert_one({"id": "w1", "tenant_id": T, "phone": "919000000011", "lead_id": "L1"})
        await db.whatsapp_messages.insert_many([
            {"id": "m1", "tenant_id": T, "conversation_id": "w1", "phone": "919000000011", "direction": "inbound",
             "text": "Is the sofa in stock?", "created_at": "2026-11-06T09:00:00"},
            {"id": "m2", "tenant_id": T, "conversation_id": "w1", "phone": "919000000011", "direction": "outbound",
             "text": "", "media_type": "document", "media_file_name": "quote.pdf", "media_file_url": "secret/path",
             "by_user": "Rep", "created_at": "2026-11-06T09:05:00"},
        ])
        await db.projects.insert_one({"id": "P1", "tenant_id": T, "project_no": "P-1", "customer": "ZZ Test",
                                      "phone": "9000000011", "created_at": "2026-11-01", "log": []})
    asyncio.run(seed())
    return TestClient(server.app), db


def get(c, who, path):
    uid, role = WHO[who]
    return c.get(path, headers={"Authorization": "Bearer " + auth.create_token(uid, who, role)})


def test_lead_timeline_merges_every_source_newest_first(client):
    c, _ = client
    r = get(c, "rep", "/api/activity/lead/L1")
    assert r.status_code == 200, r.text
    body = r.json()
    ids = [i["id"] for i in body["items"]]
    assert ids[0] == "wa-m2" and ids[1] == "wa-m1"                   # newest first
    assert {"log-0", "remark-r1", "stage-0", "stage-1", "call-c1", "task-t2"} <= set(ids)
    assert "call-c2" not in ids and "call-c3" not in ids           # another number / another company
    assert [t["id"] for t in body["upcoming"]] == ["task-t1"]       # still to do, kept apart
    assert "task-t3" not in ids
    wa = next(i for i in body["items"] if i["id"] == "wa-m2")
    assert wa["text"] == "[quote.pdf]" and "media_file_url" not in str(body)
    stage = next(i for i in body["items"] if i["id"] == "stage-1")
    assert stage["title"] == "Stage: New → Contacted"
    assert body["counts"]["task"] == 2 and body["counts"]["whatsapp"] == 2


def test_sources_follow_the_callers_grants(client):
    c, _ = client
    body = get(c, "plain", "/api/activity/lead/L1").json()            # leads only: no calls, tasks or WhatsApp
    types = {i["type"] for i in body["items"]}
    assert types == {"note", "remark", "stage"} and body["upcoming"] == []


def test_record_scope_and_company_apply(client):
    c, _ = client
    assert get(c, "other", "/api/activity/lead/L1").status_code == 404     # another rep's lead
    assert get(c, "outsider", "/api/activity/lead/L1").status_code == 404  # another company
    assert get(c, "rep", "/api/activity/visitor/L1").status_code == 404    # not a timeline entity


def test_project_timeline_leaves_out_calls_filed_on_another_project(client):
    c, _ = client
    ids = [i["id"] for i in get(c, "boss", "/api/activity/project/P1").json()["items"]]
    assert "call-c1" in ids and "call-c4" not in ids


def test_build_handles_old_records_without_any_history():
    out = activity.build({"id": "x"})
    assert out["items"] == [] and out["upcoming"] == [] and out["counts"]["note"] == 0


def test_quote_timeline_finds_calls_through_its_lead_and_number(client):
    c, db = client
    asyncio.run(db.quotes.insert_one({"id": "Q1", "tenant_id": T, "quote_no": "Q-1", "by_user": "Rep", "lead_id": "L1",
                                      "phone": "9000000011", "stage": "Draft", "created_at": "2026-11-01"}))
    asyncio.run(db.quotes.insert_one({"id": "Q2", "tenant_id": T, "quote_no": "Q-2", "by_user": "Rep", "created_at": "2026-11-01"}))
    ids = [i["id"] for i in get(c, "boss", "/api/activity/quote/Q1").json()["items"]]
    assert "call-c1" in ids and "call-c2" not in ids
    assert get(c, "boss", "/api/activity/quote/Q2").json()["items"] == []     # no number, no lead: only its own history


def test_older_lead_with_only_a_flat_remark_still_shows_it(client):
    c, db = client
    asyncio.run(db.leads.insert_one({"id": "L2", "tenant_id": T, "name": "ZZ Old", "assigned_to": "Rep",
                                     "remarks": "Liked the recliner", "created_at": "2026-10-01T09:00:00"}))
    items = get(c, "boss", "/api/activity/lead/L2").json()["items"]
    assert [(i["type"], i["text"]) for i in items] == [("remark", "Liked the recliner")]
