"""The promoters' weekly meeting (docs/PROMOTER_MEETINGS.md): only promoters (administrators and Partner analytics)
open it; points, topics, decisions and action items are added by anyone of them; agreeing is to one version, any change
clears the agreements; when everyone present has agreed the minutes lock and each action item becomes its owner's
task; reopening needs a reason and agreeing again updates the same tasks. Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import promoter_meetings as pm  # noqa: E402


# ---- pure rules (no database) ----

PEOPLE = {"u1": "Asha", "u2": "Ravi"}


def test_items_are_checked():
    assert pm.clean_item("note", {"text": "  Showroom   footfall up  "}, PEOPLE) == {"text": "Showroom footfall up"}
    assert pm.clean_item("topic", {"text": "Diwali offer"}, PEOPLE)["state"] == "open"
    assert pm.clean_item("topic", {"text": "Rent", "state": "Agreed", "outcome": "Renew 3 years"}, PEOPLE) == \
        {"text": "Rent", "state": "agreed", "outcome": "Renew 3 years"}
    act = pm.clean_item("action", {"text": "Call the landlord", "owner_id": "u2", "due_date": "2026-12-20"}, PEOPLE)
    assert act == {"text": "Call the landlord", "owner_id": "u2", "owner": "Ravi", "due_date": "2026-12-20"}
    for kind, body in [("note", {"text": "  "}), ("topic", {"text": "x", "state": "maybe"}),
                       ("action", {"text": "x"}), ("action", {"text": "x", "owner_id": "u9"}),
                       ("action", {"text": "x", "owner_id": "u1", "due_date": "2026-02-30"}), ("memo", {"text": "x"})]:
        with pytest.raises(ValueError):
            pm.clean_item(kind, body, PEOPLE)
    # editing changes only what was sent
    assert pm.clean_item("action", {"due_date": "2026-12-24"}, PEOPLE, existing=act)["owner"] == "Ravi"


def test_who_has_to_agree():
    m = {"attendees": [{"user_id": "u1", "present": True}, {"user_id": "u2", "present": True},
                       {"user_id": "u3", "present": False}],
         "signoffs": [{"user_id": "u1"}]}
    assert pm.present_ids(m) == ["u1", "u2"]
    assert pm.waiting_on(m) == ["u2"] and not pm.all_agreed(m)
    m["signoffs"].append({"user_id": "u2"})
    assert pm.all_agreed(m)                                      # the absent promoter isn't waited on
    assert not pm.all_agreed({"attendees": [], "signoffs": []})
    assert pm.default_title("2026-12-15") == "Promoters' weekly meeting, 15 Dec 2026"


# ---- through the API ----

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
NOW = "2026-12-01T00:00:00+00:00"
NONE = {"view": False, "create": False, "edit": False, "delete": False, "approve": False, "export": False}
ROLE = {"id": "r1", "tenant_id": T, "name": "Sales", "permissions": [{"module": "tasks", **NONE, "view": True, "scope": "own"}]}
PARTNERS = {"id": "p1", "tenant_id": T, "name": "Partner analytics", "kind": "permission_set", "permissions": [],
            "special": ["view_company_analytics"]}


def _user(uid, name, role="user", tenant=T, **extra):
    return {"id": uid, "tenant_id": tenant, "username": name.lower(), "name": name, "role": role, "pin_hash": "x",
            "icon": "XX", "color": "#333", "pages": None, "created_at": NOW, **extra}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["promoter_meetings"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.roles.insert_many([dict(ROLE), dict(PARTNERS)]))
    asyncio.run(db.users.insert_many([
        _user("j", "Jags", role="admin"),
        _user("r", "Raghu", role_id="r1", permission_set_ids=["p1"]),
        _user("n", "Naveen", role_id="r1", permission_set_ids=["p1"]),
        _user("k", "Kiran", role_id="r1", permission_set_ids=["p1"]),
        _user("s", "Staff", role_id="r1"),
        _user("sh", "Admin login", role="admin", shared_login=True),
        _user("o", "Outsider", role="admin", tenant="other-co"),
    ]))
    return TestClient(server.app), db


def call(client, uid, method, path, body=None):
    h = {"Authorization": "Bearer " + auth.create_token(uid, uid, "user")}
    return client.request(method, f"/api{path}", headers=h, **({"json": body} if body is not None else {}))


def test_only_promoters_open_it_and_the_people_are_the_four(world):
    client, _ = world
    assert call(client, "s", "GET", "/promoter-meetings").status_code == 403
    assert call(client, "s", "POST", "/promoter-meetings", {}).status_code == 403
    people = call(client, "r", "GET", "/promoter-meetings/people").json()
    assert [p["name"] for p in people] == ["Jags", "Kiran", "Naveen", "Raghu"]     # no staff, no shared login
    m = call(client, "j", "POST", "/promoter-meetings", {"date": "2026-12-15", "start_time": "10:00"}).json()
    assert m["title"] == "Promoters' weekly meeting, 15 Dec 2026" and m["status"] == "Draft" and m["needed"] == 4
    assert call(client, "o", "GET", f"/promoter-meetings/{m['id']}").status_code == 404   # other company
    assert call(client, "j", "POST", "/promoter-meetings", {"date": "15/12/2026"}).status_code == 400


def test_agree_lock_tasks_reopen(world):
    client, db = world
    m = call(client, "j", "POST", "/promoter-meetings", {"date": "2026-12-15"}).json()
    mid = m["id"]
    assert call(client, "j", "POST", f"/promoter-meetings/{mid}/agree", {"version": m["version"]}).status_code == 400  # empty
    call(client, "j", "POST", f"/promoter-meetings/{mid}/items", {"kind": "note", "text": "December sales reviewed"})
    call(client, "n", "POST", f"/promoter-meetings/{mid}/items", {"kind": "topic", "text": "Kondapur rent", "state": "agreed"})
    call(client, "k", "POST", f"/promoter-meetings/{mid}/items", {"kind": "decision", "text": "Open Sundays from January"})
    r = call(client, "r", "POST", f"/promoter-meetings/{mid}/items",
             {"kind": "action", "text": "Get two quotes for signage", "owner_id": "r", "due_date": "2026-12-22"})
    assert r.status_code == 200
    m = r.json()
    assert m["version"] == 5 and len(m["items"]) == 4
    assert call(client, "s", "POST", f"/promoter-meetings/{mid}/items", {"kind": "note", "text": "x"}).status_code == 403
    assert call(client, "j", "POST", f"/promoter-meetings/{mid}/items",
                {"kind": "action", "text": "x", "owner_id": "s"}).status_code == 400          # owner not a promoter

    # Jags agrees, then Naveen changes a point: Jags's agreement is cleared and his old version is refused
    assert call(client, "j", "POST", f"/promoter-meetings/{mid}/agree", {"version": 5}).json()["waiting_on"] == ["k", "n", "r"]
    note = next(i for i in m["items"] if i["kind"] == "note")
    m = call(client, "n", "PATCH", f"/promoter-meetings/{mid}/items/{note['id']}",
             {"text": "December sales reviewed: up 12%"}).json()
    assert m["signoffs"] == [] and m["version"] == 6
    assert any(h["what"] == "agreements cleared" for h in m["history"])
    assert call(client, "j", "POST", f"/promoter-meetings/{mid}/agree", {"version": 5}).status_code == 409

    # Kiran is away: marked absent, so three agreements lock it; an absent promoter can't agree
    m = call(client, "j", "PATCH", f"/promoter-meetings/{mid}", {"attendees": [{"user_id": "k", "present": False}]}).json()
    v = m["version"]
    assert call(client, "k", "POST", f"/promoter-meetings/{mid}/agree", {"version": v}).status_code == 403
    for uid in ("j", "n"):
        assert call(client, uid, "POST", f"/promoter-meetings/{mid}/agree", {"version": v}).json()["status"] == "Draft"
    m = call(client, "r", "POST", f"/promoter-meetings/{mid}/agree", {"version": v}).json()
    assert m["status"] == "Agreed"
    tasks = asyncio.run(db.tasks.find({}, {"_id": 0}).to_list(10))
    assert len(tasks) == 1
    t = tasks[0]
    assert (t["assigned_to"], t["title"], t["due_date"], t["category"], t["ref_type"], t["ref"], t["tenant_id"]) == \
        ("Raghu", "Get two quotes for signage", "2026-12-22", "Meeting", "promoter_meeting", mid, T)
    action = next(i for i in m["items"] if i["kind"] == "action")
    assert action["task_id"] == t["id"] and action["task_status"] == "Pending"

    # Locked: no changes until reopened with a reason
    assert call(client, "j", "POST", f"/promoter-meetings/{mid}/items", {"kind": "note", "text": "late"}).status_code == 409
    assert call(client, "j", "DELETE", f"/promoter-meetings/{mid}").status_code == 409
    assert call(client, "j", "POST", f"/promoter-meetings/{mid}/reopen", {"reason": ""}).status_code == 400
    m = call(client, "j", "POST", f"/promoter-meetings/{mid}/reopen", {"reason": "Move the signage date"}).json()
    assert m["status"] == "Draft" and m["signoffs"] == []
    m = call(client, "j", "PATCH", f"/promoter-meetings/{mid}/items/{action['id']}", {"due_date": "2026-12-29"}).json()
    v = m["version"]
    for uid in ("j", "n", "r"):
        m = call(client, uid, "POST", f"/promoter-meetings/{mid}/agree", {"version": v}).json()
    assert m["status"] == "Agreed"
    tasks = asyncio.run(db.tasks.find({}, {"_id": 0}).to_list(10))
    assert len(tasks) == 1 and tasks[0]["due_date"] == "2026-12-29"          # same task, updated

    # Next week's meeting lists Raghu's open action from this one
    nxt = call(client, "n", "POST", "/promoter-meetings", {"date": "2026-12-22"}).json()
    assert [a["text"] for a in nxt["earlier_open_actions"]] == ["Get two quotes for signage"]
    rows = call(client, "k", "GET", "/promoter-meetings").json()
    assert [r["date"] for r in rows] == ["2026-12-22", "2026-12-15"]
    assert rows[1]["status"] == "Agreed" and rows[1]["agreed"] == 3 and rows[1]["needed"] == 3

    # Raghu may not have the Tasks screen, so he closes his action from the meeting; only he (or an admin) can
    earlier = nxt["earlier_open_actions"][0]
    assert (earlier["meeting_id"], earlier["item_id"], earlier["owner_id"]) == (mid, action["id"], "r")
    assert call(client, "n", "POST", f"/promoter-meetings/{mid}/items/{action['id']}/done", {"done": True}).status_code == 403
    assert call(client, "r", "POST", f"/promoter-meetings/{nxt['id']}/items/{action['id']}/done", {}).status_code == 404
    m = call(client, "r", "POST", f"/promoter-meetings/{mid}/items/{action['id']}/done", {"done": True}).json()
    assert next(i for i in m["items"] if i["kind"] == "action")["task_status"] == "Completed"
    t = asyncio.run(db.tasks.find_one({}, {"_id": 0}))
    assert t["done"] is True and t["status"] == "Completed"
    assert call(client, "n", "GET", f"/promoter-meetings/{nxt['id']}").json()["earlier_open_actions"] == []
    m = call(client, "j", "POST", f"/promoter-meetings/{mid}/items/{action['id']}/done", {"done": False}).json()
    assert next(i for i in m["items"] if i["kind"] == "action")["task_status"] == "Pending"


def test_withdraw_and_delete_a_draft(world):
    client, _ = world
    m = call(client, "j", "POST", "/promoter-meetings", {}).json()
    mid = m["id"]
    m = call(client, "j", "POST", f"/promoter-meetings/{mid}/items", {"kind": "note", "text": "Point"}).json()
    call(client, "r", "POST", f"/promoter-meetings/{mid}/agree", {"version": m["version"]})
    assert call(client, "j", "DELETE", f"/promoter-meetings/{mid}").status_code == 409   # someone agreed
    m = call(client, "r", "POST", f"/promoter-meetings/{mid}/withdraw").json()
    assert m["signoffs"] == []
    assert call(client, "j", "DELETE", f"/promoter-meetings/{mid}").json() == {"deleted": True}
    assert call(client, "j", "GET", f"/promoter-meetings/{mid}").status_code == 404


def test_two_people_marked_away_at_once_both_stay_away(world, monkeypatch):
    """The roster is written over the version it was worked out from; a change read from an older copy is worked out
    again rather than undoing the other person's change."""
    client, _ = world
    mid = call(client, "j", "POST", "/promoter-meetings", {}).json()["id"]
    me = {"id": "j", "tenant_id": T, "role": "admin", "name": "Jags"}
    stale = asyncio.run(server._pm_get(mid, me))                       # what Raghu's screen had
    call(client, "j", "PATCH", f"/promoter-meetings/{mid}", {"attendees": [{"user_id": "n", "present": False}]})
    real, calls = server._pm_get, []

    async def first_stale(meeting_id, user):
        calls.append(meeting_id)
        return dict(stale) if len(calls) == 1 else await real(meeting_id, user)
    monkeypatch.setattr(server, "_pm_get", first_stale)
    m = call(client, "r", "PATCH", f"/promoter-meetings/{mid}", {"attendees": [{"user_id": "k", "present": False}]}).json()
    away = sorted(a["user_id"] for a in m["attendees"] if not a["present"])
    assert away == ["k", "n"]


def test_a_topic_keeps_what_came_of_it(world):
    client, _ = world
    mid = call(client, "j", "POST", "/promoter-meetings", {}).json()["id"]
    m = call(client, "j", "POST", f"/promoter-meetings/{mid}/items", {"kind": "topic", "text": "Kondapur rent"}).json()
    tid = m["items"][0]["id"]
    m = call(client, "n", "PATCH", f"/promoter-meetings/{mid}/items/{tid}",
             {"outcome": "Renew for two years at the same rent", "state": "agreed"}).json()
    assert (m["items"][0]["outcome"], m["items"][0]["state"]) == ("Renew for two years at the same rent", "agreed")
