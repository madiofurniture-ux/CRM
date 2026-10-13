"""Production-verification audit of commit 8cd9dcb: follow-up buckets and scheduling, the lead timeline, projects under a published
form, form-builder payload handling, and the Calls callback date. HTTP-level, in-memory database, synthetic data only."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import forms  # noqa: E402
import lifecycle as lc  # noqa: E402
import operations as ops  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
TENANT = server.DEFAULT_TENANT
OTHER = "other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _user(uid, username, role="user", tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": [], "created_at": NOW, **extra}


WHO = {"boss": ("adm", "admin"), "rep": ("rep", "user"), "other": ("oth", "user"), "viewer": ("vw", "user"),
       "noproj": ("npj", "user"), "outsider": ("out", "admin")}


async def _seed(db):
    await db.users.insert_many([
        _user("adm", "boss", "admin", pages=None),
        _user("rep", "rep", role_id="r-own"), _user("oth", "other", role_id="r-own"),
        _user("vw", "viewer", role_id="r-view"), _user("npj", "noproj", role_id="r-noproj"),
        _user("out", "outsider", "admin", tenant=OTHER, pages=None),
    ])
    own = [grant("leads", "view", "create", "edit", scope="own"), grant("calls", "view", "create", "edit", scope="own"),
           grant("projects", "view", "create", "edit")]
    await db.roles.insert_many([
        {"id": "r-own", "tenant_id": TENANT, "name": "Own", "permissions": own},
        {"id": "r-view", "tenant_id": TENANT, "name": "View", "permissions": [grant("leads", "view")]},
        {"id": "r-noproj", "tenant_id": TENANT, "name": "No financials", "permissions": [grant("projects", "view", "create", "edit")]},
    ])


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["audit"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _do(client, who, method, path, body=None):
    uid, role = WHO[who]
    headers = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, path, headers=headers, **({"json": body} if body is not None else {}))


def lead(**extra):
    return {"date": "2026-10-01", "name": "Test Lead", "phone": "9000000001", "source": "Walk-in", "reference": "x",
            "division": "Furniture", "assigned_to": "Rep", **extra}


def new_lead(client, who="rep", **extra):
    r = _do(client, who, "POST", "/api/leads", lead(**extra))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def iso(offset):
    return (date.today() + timedelta(days=offset)).isoformat()


# ── A. bucket boundaries (pure) ───────────────────────────────────────────────────────────────────

TODAY = date(2026, 12, 28)


def _bucket(fu, today=TODAY):
    b = ops.followup_buckets([{"id": "x", "stage": "New", "follow_up_date": fu, "updated_at": "2026-12-28"}], today=today)
    return [k for k in ("overdue", "today", "upcoming", "later", "no_follow_up") if b[k]]


@pytest.mark.parametrize("fu,expected", [
    ("2026-12-27", "overdue"), ("2026-12-28", "today"), ("2026-12-29", "upcoming"), ("2027-01-04", "upcoming"),   # +7 days, across the year end
    ("2027-01-05", "later"), ("2027-06-01", "later"), ("", "no_follow_up"), (None, "no_follow_up"),
    ("2026-02-30", "no_follow_up"), ("garbage", "no_follow_up"),                                              # malformed: never lost, never crashes
])
def test_each_follow_up_lands_in_exactly_one_bucket(fu, expected):
    assert _bucket(fu) == [expected]


def test_the_seven_day_window_includes_day_seven_and_excludes_day_eight_across_a_month_end():
    today = date(2026, 1, 28)
    assert _bucket("2026-02-04", today) == ["upcoming"] and _bucket("2026-02-05", today) == ["later"]


def test_closed_leads_are_in_no_bucket_and_every_open_lead_is_in_exactly_one():
    rows = [{"id": str(i), "stage": s, "follow_up_date": f} for i, (s, f) in enumerate(
        [("New", "2026-12-20"), ("New", "2026-12-28"), ("Qualified", "2026-12-30"), ("New", "2027-03-01"), ("New", ""), ("Won", "2026-12-28")])]
    b = ops.followup_buckets(rows, today=TODAY)
    placed = [r["id"] for k in ("overdue", "today", "upcoming", "later", "no_follow_up") for r in b[k]]
    assert sorted(placed) == ["0", "1", "2", "3", "4"]


def test_the_server_clock_is_india_time():
    from datetime import datetime, timezone
    ist = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()
    assert date.today() == ist and lc.today_iso() == ist.isoformat()


# ── B/C/D. timeline scheduling over HTTP ──────────────────────────────────────────────────────────

def _tasks(db, lid):
    return asyncio.run(db.tasks.find({"ref": lid, "ref_type": "lead"}, {"_id": 0}).to_list(10))


def test_scheduling_from_the_timeline_persists_and_is_what_the_screen_shows(world):
    client, db = world
    lid = new_lead(client, follow_up_date="")
    day = iso(3)
    assert _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "Call back", "next_follow_up": day}).status_code == 200
    got = {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}[lid]
    assert got["follow_up_date"] == day and len(got["log"]) == 1                                  # reload shows the same day
    assert [l["id"] for l in _do(client, "rep", "GET", "/api/followups/summary").json()["upcoming"]] == [lid]
    t = _tasks(db, lid)
    assert len(t) == 1 and t[0]["due_date"] == day and t[0]["done"] is False


def test_a_note_without_a_date_never_reschedules_and_a_second_date_updates_the_one_task(world):
    client, db = world
    lid = new_lead(client, follow_up_date="")
    _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "a", "next_follow_up": iso(2)})
    _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "just a note"})
    assert {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}[lid]["follow_up_date"] == iso(2)
    _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "moved", "next_follow_up": iso(9)})
    t = _tasks(db, lid)
    assert len(t) == 1 and t[0]["due_date"] == iso(9)           # one follow-up per lead by design: the date moves, the task follows


def test_retrying_the_same_submission_does_not_double_the_entry_or_the_task(world):
    client, db = world
    lid = new_lead(client, follow_up_date="")
    body = {"text": "Call back", "next_follow_up": iso(4), "request_id": "retry-1"}
    assert _do(client, "rep", "POST", f"/api/log/lead/{lid}", body).status_code == 200
    assert _do(client, "rep", "POST", f"/api/log/lead/{lid}", body).status_code == 200      # network retry
    got = {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}[lid]
    assert len(got["log"]) == 1 and len(_tasks(db, lid)) == 1


def test_concurrent_syncs_leave_one_follow_up_task(world):
    client, db = world
    lid = new_lead(client, follow_up_date="")
    rec = {"id": lid, "name": "Test Lead", "follow_up_date": iso(5), "stage": "New", "assigned_to": "Rep"}
    user = asyncio.run(db.users.find_one({"id": "rep"}, {"_id": 0}))

    async def both():
        await asyncio.gather(server._sync_lead_followup_task(dict(rec), user), server._sync_lead_followup_task(dict(rec), user))
    asyncio.run(both())
    assert len(_tasks(db, lid)) == 1


def test_clearing_the_date_on_the_lead_removes_the_task_and_the_lead_drops_to_no_follow_up(world):
    client, db = world
    lid = new_lead(client, follow_up_date=iso(2))
    assert len(_tasks(db, lid)) == 1
    assert _do(client, "rep", "PUT", f"/api/leads/{lid}", {"follow_up_date": ""}).status_code == 200
    assert _tasks(db, lid) == []
    assert [l["id"] for l in _do(client, "rep", "GET", "/api/followups/summary").json()["no_follow_up"]] == [lid]


def test_lead_and_task_agree_after_every_path(world):
    client, db = world
    lid = new_lead(client, follow_up_date=iso(1))
    _do(client, "rep", "PUT", f"/api/leads/{lid}", {"follow_up_date": iso(6)})
    _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "x", "next_follow_up": iso(12)})
    lead_row = {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}[lid]
    assert [t["due_date"] for t in _tasks(db, lid)] == [lead_row["follow_up_date"]] == [iso(12)]


def test_scheduling_needs_edit_rights_and_respects_ownership_and_company(world):
    client, db = world
    mine = new_lead(client, "rep")
    before = {x["id"]: x for x in _do(client, "boss", "GET", "/api/leads").json()}[mine]["follow_up_date"]
    assert _do(client, "viewer", "POST", f"/api/log/lead/{mine}", {"text": "x", "next_follow_up": iso(2)}).status_code == 403   # view-only
    assert _do(client, "other", "POST", f"/api/log/lead/{mine}", {"text": "x", "next_follow_up": iso(2)}).status_code == 404    # another rep's lead
    assert _do(client, "outsider", "POST", f"/api/log/lead/{mine}", {"text": "x", "next_follow_up": iso(2)}).status_code == 404  # other company
    assert {x["id"]: x for x in _do(client, "boss", "GET", "/api/leads").json()}[mine]["follow_up_date"] == before


def test_an_invalid_date_is_refused_without_a_log_entry(world):
    client, _ = world
    lid = new_lead(client, follow_up_date="")
    assert _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "x", "next_follow_up": "2026-02-30"}).status_code == 400
    assert {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}[lid]["log"] == []


# ── Calls: a callback date means something only for a Callback ────────────────────────────────────

def test_a_call_that_is_not_a_callback_keeps_no_callback_date(world):
    client, _ = world
    base = {"phone": "9000000050", "name": "Cold", "division": "Furniture", "call_type": "Cold call"}
    r = _do(client, "rep", "POST", "/api/calls", {**base, "outcome": "Not interested", "callback_date": iso(0)})
    assert r.status_code == 200 and r.json()["callback_date"] == ""
    r = _do(client, "rep", "POST", "/api/calls", {**base, "phone": "9000000051", "outcome": "", "callback_date": iso(0)})
    assert r.json()["callback_date"] == ""
    r = _do(client, "rep", "POST", "/api/calls", {**base, "phone": "9000000052", "outcome": "Callback", "callback_date": iso(2)})
    assert r.json()["callback_date"] == iso(2)


# ── Projects ──────────────────────────────────────────────────────────────────────────────────────

def pbody(**extra):
    return {"project_no": "PRJ-A1", "customer": "Test Customer", "division": "Furniture", **extra}


def test_project_creation_rules(world):
    client, _ = world
    assert _do(client, "boss", "POST", "/api/projects", pbody(customer="")).status_code == 400
    assert _do(client, "boss", "POST", "/api/projects", {"project_no": "PRJ-X"}).status_code == 422                 # customer missing
    assert _do(client, "boss", "POST", "/api/projects", pbody(start_date="2026-02-30")).status_code == 400
    day_first = _do(client, "boss", "POST", "/api/projects", pbody(project_no="PRJ-D1", start_date="31-12-2026"))
    assert day_first.status_code == 200 and day_first.json()["start_date"] == "2026-12-31"       # stored in one form
    assert _do(client, "boss", "POST", "/api/projects", pbody(start_date="2026-12-10", target_date="2026-12-01")).status_code == 400
    assert _do(client, "boss", "POST", "/api/projects", pbody(start_date="2026-12-10", completion_date="2026-12-01")).status_code == 400
    ok = _do(client, "boss", "POST", "/api/projects", pbody(start_date="2026-12-01", target_date="2026-12-01"))
    assert ok.status_code == 200 and ok.json()["milestones"]


def test_project_name_is_optional_unless_the_published_form_requires_it(world):
    client, _ = world
    assert _do(client, "boss", "POST", "/api/projects", pbody(project_no="PRJ-N1")).status_code == 200
    c = forms.default_config("project")
    next(f for f in c["fields"] if f["key"] == "project_name")["required"] = True
    assert _do(client, "boss", "PUT", "/api/forms/project/draft", {"config": c}).status_code == 200
    assert _do(client, "boss", "POST", "/api/forms/project/publish").status_code == 200
    assert _do(client, "boss", "POST", "/api/projects", pbody(project_no="PRJ-N2")).status_code == 422
    assert _do(client, "boss", "POST", "/api/projects", pbody(project_no="PRJ-N3", project_name="Villa")).status_code == 200


def test_a_second_submit_of_the_same_project_does_not_create_two(world):
    client, db = world
    assert _do(client, "boss", "POST", "/api/projects", pbody()).status_code == 200
    second = _do(client, "boss", "POST", "/api/projects", pbody())
    assert second.status_code in (400, 409) or asyncio.run(db.projects.count_documents({"project_no": "PRJ-A1"})) == 1


def test_hiding_a_field_keeps_its_value_and_other_edits_do_not_clear_it(world):
    client, db = world
    pid = _do(client, "boss", "POST", "/api/projects", pbody(site_address="Plot 5", remarks="r")).json()["id"]
    c = forms.default_config("project")
    next(f for f in c["fields"] if f["key"] == "site_address")["enabled"] = False
    _do(client, "boss", "PUT", "/api/forms/project/draft", {"config": c})
    _do(client, "boss", "POST", "/api/forms/project/publish")
    d = {f["key"] for f in _do(client, "boss", "GET", "/api/forms/project/config?mode=detail").json()["fields"]}
    assert "site_address" not in d
    assert _do(client, "boss", "PUT", f"/api/projects/{pid}", {"remarks": "changed"}).status_code == 200
    row = asyncio.run(db.projects.find_one({"id": pid}))
    assert row["site_address"] == "Plot 5" and row["remarks"] == "changed"


def test_a_project_saved_before_any_form_existed_edits_normally(world):
    client, db = world
    asyncio.run(db.projects.insert_one({"id": "old", "tenant_id": TENANT, "project_no": "P-0", "customer": "Legacy", "division": "MAP",
                                        "created_at": NOW, "stage": "Survey"}))
    assert _do(client, "boss", "PUT", "/api/projects/old", {"remarks": "ok"}).status_code == 200


def test_a_form_cannot_make_a_protected_project_field_editable_and_the_config_is_refused(world):
    client, _ = world
    c = forms.default_config("project")
    for bad in ("project_no", "customer", "division", "value", "paid", "partner_name", "milestones", "assigned_engineer", "stage"):
        body = {"config": {**c, "fields": c["fields"] + [{**c["fields"][0], "key": bad}]}}
        assert _do(client, "boss", "PUT", "/api/forms/project/draft", body).status_code == 422, bad


@pytest.mark.parametrize("payload", [
    {"config": "nope"}, {"config": {}}, {"config": {"fields": "x"}}, {"config": {"fields": []}},
    {"config": {"sections": [], "fields": [{"key": "remarks", "show_if": {"field": "remarks", "op": "eq", "value": "x"}}]}},   # self-reference
    {"config": {"sections": [], "fields": [{"key": "remarks", "show_if": {"field": "ghost", "op": "eq"}}]}},
    {"config": {"sections": [], "fields": [{"key": "remarks", "show_if": {"field": "project_name", "op": "regex", "value": "x"}}]}},
    {"config": {"sections": [], "fields": [{"key": "remarks"}, {"key": "remarks"}]}},                                          # duplicate key
    {"config": {"sections": [], "fields": [{"key": "remarks", "default": "@evil"}]}},
    {"config": {"sections": [], "fields": [{"key": "start_date", "options": ["a"]}]}},                                       # a date has no choices
    {"config": {"sections": [], "fields": [{"key": f"custom:k{i}"} for i in range(80)]}},
    {},
])
def test_invalid_form_payloads_are_refused_not_stored(world, payload):
    client, db = world
    r = _do(client, "boss", "PUT", "/api/forms/project/draft", payload)
    assert r.status_code in (422,), r.text
    assert asyncio.run(db.form_configs.count_documents({})) == 0


def test_only_an_administrator_configures_or_publishes_and_a_viewer_only_reads(world):
    client, _ = world
    c = forms.default_config("project")
    for who in ("rep", "viewer", "noproj"):
        assert _do(client, who, "PUT", "/api/forms/project/draft", {"config": c}).status_code == 403
        assert _do(client, who, "POST", "/api/forms/project/publish").status_code == 403
        assert _do(client, who, "POST", "/api/forms/project/restore?version=1").status_code == 403
        assert _do(client, who, "DELETE", "/api/forms/project/draft").status_code == 403


def test_a_user_without_projects_access_cannot_read_the_project_form(world):
    client, _ = world
    assert _do(client, "viewer", "GET", "/api/forms/project/config?mode=detail").status_code == 403


def test_day_first_dates_are_stored_in_one_form(world):
    client, _ = world
    lid = new_lead(client, follow_up_date="31-12-2026")
    assert {x["id"]: x for x in _do(client, "rep", "GET", "/api/leads").json()}[lid]["follow_up_date"] == "2026-12-31"
    assert _do(client, "rep", "POST", f"/api/log/lead/{lid}", {"text": "x", "next_follow_up": "05/01/2027"}).json()["follow_up_date"] == "2027-01-05"
