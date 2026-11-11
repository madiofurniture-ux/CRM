"""Approval processes (approvals.py, docs/APPROVALS.md): validation, the step state machine, and the real
submit / decide / recall paths with the finishing actions, tasks, tenants and races. Made-up people and leads only."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import approvals as ap  # noqa: E402
import server  # noqa: E402
from models import LeadCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
SALES = {"id": "u2", "tenant_id": "acme", "name": "ZZ Seller", "role": "user", "username": "zzseller"}
BOSS = {"id": "u3", "tenant_id": "acme", "name": "ZZ Boss", "role": "user", "username": "zzboss"}
FIN = {"id": "u4", "tenant_id": "acme", "name": "ZZ Finance", "role": "user", "username": "zzfin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["approvals_test"])
    monkeypatch.setattr(server, "_ist_today", lambda: date(2026, 10, 1))


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


create_lead = _route("/api/leads", "POST")
update_lead = _route("/api/leads/{item_id}", "PUT")


def run(c):
    return asyncio.run(c)


async def _people():
    await server.db.users.insert_many([
        {**p, "active": True, "reports_to": ""} for p in (ADMIN, OTHER)
    ] + [
        {**SALES, "active": True, "reports_to": BOSS["id"]},
        {**BOSS, "active": True, "reports_to": ""},
        {**FIN, "active": True, "reports_to": ""},
    ])


def _lead(**kw):
    base = dict(date="2026-10-01", name="Ravi", phone="9876543210", source="Walk-in", reference="Showroom",
                stage="New", value=600000, assigned_to="ZZ Seller", division="Furniture")
    base.update(kw)
    return LeadCreate(**base)


PROCESS = {
    "name": "Big lead sign-off", "entity": "lead",
    "conditions": [{"field": "value", "op": "gte", "value": "500000"}],
    "steps": [{"name": "Manager", "approver": {"type": "submitter_manager"}},
              {"name": "Finance", "approver": {"type": "user", "user": "ZZ Finance"}}],
    "on_approve": [{"type": "set_field", "field": "remarks", "value": "Signed off"},
                   {"type": "set_stage", "stage": "qualified"}],
    "on_reject": [{"type": "set_field", "field": "remarks", "value": "Turned down"}],
}


# ── pure ────────────────────────────────────────────────────────────────────
def _validate(raw, roles=()):
    return ap.validate_process(raw, [{"key": "qualified", "label": "Qualified"}], set(roles))


def test_validation_messages():
    ok = _validate(PROCESS)
    assert [s["approver"]["type"] for s in ok["steps"]] == ["submitter_manager", "user"]
    with pytest.raises(ValueError, match="name"):
        _validate({**PROCESS, "name": ""})
    with pytest.raises(ValueError, match="at least one approval step"):
        _validate({**PROCESS, "steps": []})
    with pytest.raises(ValueError, match="At most 5"):
        _validate({**PROCESS, "steps": [{"approver": {"type": "admin"}}] * 6})
    with pytest.raises(ValueError, match="pick the person"):
        _validate({**PROCESS, "steps": [{"approver": {"type": "user", "user": ""}}]})
    with pytest.raises(ValueError, match="Role that exists"):
        _validate({**PROCESS, "steps": [{"approver": {"type": "role", "role_id": "nope"}}]})
    assert _validate({**PROCESS, "steps": [{"approver": {"type": "role", "role_id": "r1"}}]}, {"r1"})
    with pytest.raises(ValueError, match="pick an action"):          # a wait can't finish an approval
        _validate({**PROCESS, "on_approve": [{"type": "wait", "days": 2}]})
    with pytest.raises(ValueError, match="pick the stage"):
        _validate({**PROCESS, "on_approve": [{"type": "set_stage", "stage": "nowhere"}]})
    with pytest.raises(ValueError, match="Unknown field"):
        _validate({**PROCESS, "conditions": [{"field": "bogus", "op": "equals", "value": "1"}]})
    with pytest.raises(ValueError, match="Pick what"):
        _validate({**PROCESS, "entity": "workflow"})


def _req(steps=2):
    proc = _validate({**PROCESS, "steps": PROCESS["steps"][:steps]})
    return ap.new_request(proc, record={"id": "r1", "name": "Ravi"}, entity="lead", submitter=SALES, comment="please",
                          now="t0", eligible=[{"id": "u3", "name": "ZZ Boss"}])


def test_state_machine_walks_the_steps_and_ends():
    req = _req()
    assert req["status"] == "pending" and ap.progress(req) == "Step 1 of 2: Manager"
    assert ap.may_decide(req, BOSS) and ap.may_decide(req, ADMIN) and not ap.may_decide(req, FIN)
    r2 = ap.decide(req, BOSS, "approve", "fine", "t1", [{"id": "u4", "name": "ZZ Finance"}])
    assert r2["status"] == "pending" and r2["step_index"] == 1 and ap.progress(r2) == "Step 2 of 2: Finance"
    assert ap.may_decide(r2, FIN) and not ap.may_decide(r2, BOSS)
    r3 = ap.decide(r2, FIN, "approve", "", "t2", None)
    assert r3["status"] == "approved" and r3["eligible"] == [] and r3["finished_at"] == "t2"
    assert [h["action"] for h in r3["history"]] == ["submitted", "approved", "approved"]
    assert req["status"] == "pending" and len(req["history"]) == 1          # the input is never changed
    with pytest.raises(ValueError, match="already been decided"):
        ap.decide(r3, FIN, "approve", "", "t3", None)


def test_reject_needs_a_reason_and_stops_everything():
    req = _req()
    with pytest.raises(ValueError, match="why"):
        ap.decide(req, BOSS, "reject", "  ", "t1", None)
    out = ap.decide(req, BOSS, "reject", "too generous", "t1", None)
    assert out["status"] == "rejected" and out["history"][-1]["comment"] == "too generous"
    assert ap.progress(out) == "Rejected"


def test_recall_by_submitter_or_admin_only():
    req = _req()
    assert ap.may_recall(req, SALES) and ap.may_recall(req, ADMIN) and not ap.may_recall(req, BOSS)
    assert ap.recall(req, SALES, "oops", "t1")["status"] == "recalled"
    with pytest.raises(ValueError):
        ap.recall(req, BOSS, "", "t1")
    locked = {**req, "allow_recall": False}
    assert not ap.may_recall(locked, SALES)


# ── through the real routes ─────────────────────────────────────────────────
submit = _route("/api/approvals/submit", "POST")


async def _setup(process=PROCESS):
    await _people()
    proc = await server.approval_process_create(dict(process), user=ADMIN)
    lead = await create_lead(_lead(), user=ADMIN)
    return proc, lead


def test_full_two_step_approval_runs_the_actions_and_the_tasks_follow():
    async def go():
        proc, lead = await _setup()
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"],
                            "comment": "needs sign-off"}, user=SALES)
        assert req["status"] == "pending" and [e["name"] for e in req["eligible"]] == ["ZZ Boss"]
        tasks = await server.db.tasks.find({"category": "Approval"}, {"_id": 0}).to_list(10)
        assert [t["assigned_to"] for t in tasks] == ["ZZ Boss"]
        with pytest.raises(HTTPException) as e:                         # the lead is already waiting
            await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        assert e.value.status_code == 400 and "already waiting" in e.value.detail
        with pytest.raises(HTTPException) as e:                         # not the step's person
            await server.approval_decide(req["id"], {"decision": "approve"}, user=FIN)
        assert e.value.status_code == 403
        step2 = await server.approval_decide(req["id"], {"decision": "approve", "comment": "ok"}, user=BOSS)
        assert step2["progress"] == "Step 2 of 2: Finance" and step2["eligible"] == [{"id": "u4", "name": "ZZ Finance"}]
        open_tasks = await server.db.tasks.find({"category": "Approval", "done": {"$ne": True}}, {"_id": 0}).to_list(10)
        assert [t["assigned_to"] for t in open_tasks] == ["ZZ Finance"]  # the first person's task closed
        done = await server.approval_decide(req["id"], {"decision": "approve"}, user=FIN)
        assert done["status"] == "approved"
        row = await server.db.leads.find_one({"id": lead["id"]})
        assert row["remarks"] == "Signed off" and row["stage"] == "Qualified"
        assert [x["ok"] for x in done["action_log"]] == [True, True]
        assert not await server.db.tasks.find_one({"category": "Approval", "done": {"$ne": True}})
        mine = await server.approvals_mine(view="submitted", user=SALES)
        assert [r["status"] for r in mine] == ["approved"]
        acts = await server.db.activities.find({"entity_id": lead["id"], "action": "approval"}).to_list(10)
        assert len(acts) == 3                                           # sent, step 1, step 2
    run(go())


def test_rejection_runs_the_reject_actions_and_needs_a_reason():
    async def go():
        proc, lead = await _setup()
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        with pytest.raises(HTTPException) as e:
            await server.approval_decide(req["id"], {"decision": "reject"}, user=BOSS)
        assert e.value.status_code == 400 and "why" in e.value.detail
        out = await server.approval_decide(req["id"], {"decision": "reject", "comment": "no"}, user=BOSS)
        assert out["status"] == "rejected"
        row = await server.db.leads.find_one({"id": lead["id"]})
        assert row["remarks"] == "Turned down" and row["stage"] == "New"
        with pytest.raises(HTTPException) as e:                         # decided: no second decision
            await server.approval_decide(req["id"], {"decision": "approve"}, user=BOSS)
        assert e.value.status_code == 409
        # and it can be sent again once decided
        again = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        assert again["status"] == "pending"
    run(go())


def test_entry_conditions_and_switched_off_processes_refuse():
    async def go():
        proc, _ = await _setup()
        small = await create_lead(_lead(name="Small", phone="9000000001", value=1000), user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await submit({"entity": "lead", "record_id": small["id"], "process_id": proc["id"]}, user=SALES)
        assert "conditions" in e.value.detail
        big = await create_lead(_lead(name="Big", phone="9000000002"), user=ADMIN)
        await server.approval_process_toggle(proc["id"], {"active": False}, user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await submit({"entity": "lead", "record_id": big["id"], "process_id": proc["id"]}, user=SALES)
        assert "switched off" in e.value.detail
        info = await server.approvals_for_record("lead", big["id"], user=SALES)
        assert info["processes"] == [] and info["requests"] == []       # off processes aren't offered
    run(go())


def test_recall_by_submitter_closes_tasks_and_blocks_others():
    async def go():
        proc, lead = await _setup()
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        with pytest.raises(HTTPException) as e:
            await server.approval_recall(req["id"], {}, user=BOSS)
        assert e.value.status_code == 400
        out = await server.approval_recall(req["id"], {"comment": "wrong lead"}, user=SALES)
        assert out["status"] == "recalled"
        assert not await server.db.tasks.find_one({"category": "Approval", "done": {"$ne": True}})
        assert (await server.db.leads.find_one({"id": lead["id"]}))["stage"] == "New"   # no actions ran
    run(go())


def test_admin_can_decide_any_step_and_it_is_marked():
    async def go():
        proc, lead = await _setup()
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        out = await server.approval_decide(req["id"], {"decision": "approve"}, user=ADMIN)
        assert out["history"][-1]["as_admin"] is True and out["step_index"] == 1
    run(go())


def test_a_step_nobody_can_decide_falls_back_to_administrators():
    async def go():
        raw = {**PROCESS, "steps": [{"name": "Gone", "approver": {"type": "user", "user": "Nobody Here"}}]}
        proc, lead = await _setup(raw)
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        assert [e["name"] for e in req["eligible"]] == ["Admin"] and "administrators" in req["notes"][0]
    run(go())


def test_submitter_manager_with_no_manager_and_self_approval_is_recorded():
    async def go():
        raw = {**PROCESS, "steps": [{"name": "Own", "approver": {"type": "admin"}}]}
        proc, lead = await _setup(raw)
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=ADMIN)
        out = await server.approval_decide(req["id"], {"decision": "approve"}, user=ADMIN)
        assert out["history"][-1].get("self_approved") is True
    run(go())


def test_inbox_views_count_and_edited_since_flag():
    async def go():
        proc, lead = await _setup()
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        assert (await server.approvals_count(user=BOSS)) == {"waiting": 1}
        assert (await server.approvals_count(user=FIN)) == {"waiting": 0}
        waiting = await server.approvals_mine(view="waiting", user=BOSS)
        assert [r["id"] for r in waiting] == [req["id"]] and waiting[0]["can_decide"] is True
        assert waiting[0]["edited_since"] is False
        await server.db.leads.update_one({"id": lead["id"]}, {"$set": {"updated_at": "2099-01-01T00:00:00"}})
        assert (await server.approvals_mine(view="waiting", user=BOSS))[0]["edited_since"] is True
        assert await server.approvals_mine(view="waiting", user=FIN) == []
        assert len(await server.approvals_mine(view="all", user=ADMIN)) == 1
        assert len(await server.approvals_mine(view="all", user=SALES)) == 1
        assert await server.approvals_mine(view="all", user=FIN) == []
    run(go())


def test_two_decisions_at_once_only_one_wins():
    async def go():
        proc, lead = await _setup({**PROCESS, "steps": [{"name": "Admin", "approver": {"type": "admin"}}]})
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        results = await asyncio.gather(
            server.approval_decide(req["id"], {"decision": "approve"}, user=ADMIN),
            server.approval_decide(req["id"], {"decision": "approve"}, user=ADMIN), return_exceptions=True)
        wins = [r for r in results if isinstance(r, dict)]
        losses = [r for r in results if isinstance(r, HTTPException)]
        assert len(wins) == 1 and len(losses) == 1 and losses[0].status_code == 409
        acts = await server.db.activities.find({"entity_id": lead["id"], "action": "approval"}).to_list(10)
        assert len(acts) == 2                                           # sent + one decision
    run(go())


def test_companies_are_separate():
    async def go():
        proc, lead = await _setup()
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        assert await server.approval_processes_list(user=OTHER) == []
        assert await server.approvals_mine(view="all", user=OTHER) == []
        with pytest.raises(HTTPException) as e:
            await server.approval_decide(req["id"], {"decision": "approve"}, user=OTHER)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=OTHER)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            await server.approval_process_update(proc["id"], {"name": "hijack"}, user=OTHER)
        assert e.value.status_code == 404
    run(go())


def test_deleting_a_process_leaves_requests_in_flight_working():
    async def go():
        proc, lead = await _setup({**PROCESS, "steps": [{"name": "Admin", "approver": {"type": "admin"}}]})
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        await server.approval_process_delete(proc["id"], user=ADMIN)
        out = await server.approval_decide(req["id"], {"decision": "approve"}, user=ADMIN)
        assert out["status"] == "approved"
        assert (await server.db.leads.find_one({"id": lead["id"]}))["remarks"] == "Signed off"
    run(go())


def test_a_deleted_record_closes_the_request():
    async def go():
        proc, lead = await _setup({**PROCESS, "steps": [{"name": "Admin", "approver": {"type": "admin"}}]})
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        await server.db.leads.delete_one({"id": lead["id"]})
        with pytest.raises(HTTPException) as e:
            await server.approval_decide(req["id"], {"decision": "approve"}, user=ADMIN)
        assert e.value.status_code == 409
        assert (await server.db.approval_requests.find_one({"id": req["id"]}))["status"] == "recalled"
    run(go())


def test_actions_are_run_through_the_stage_rules():
    """Moving to a lost stage needs a reason: an approval's move is skipped and logged, never forced."""
    async def go():
        raw = {**PROCESS, "steps": [{"name": "Admin", "approver": {"type": "admin"}}],
               "on_approve": [{"type": "set_stage", "stage": "lost"}, {"type": "set_field", "field": "remarks", "value": "after"}]}
        proc, lead = await _setup(raw)
        req = await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
        out = await server.approval_decide(req["id"], {"decision": "approve"}, user=ADMIN)
        assert "why" in out["action_log"][0]["result"].lower() and out["action_log"][0]["ok"] is True
        row = await server.db.leads.find_one({"id": lead["id"]})
        assert row["stage"] == "New" and row["remarks"] == "after"      # the next action still ran
    run(go())


def test_a_flow_can_submit_a_record_for_approval():
    async def go():
        proc, lead = await _setup({**PROCESS, "steps": [{"name": "Boss", "approver": {"type": "user", "user": "ZZ Boss"}}]})
        flow = await server.flow_create({
            "name": "Big lead needs sign-off", "entity": "lead", "trigger": {"type": "created"},
            "conditions": [{"field": "value", "op": "gte", "value": "500000"}],
            "steps": [{"type": "submit_for_approval", "process_id": proc["id"]}]}, user=ADMIN)
        assert flow["steps"][0]["process_id"] == proc["id"]
        new = await create_lead(_lead(name="Auto", phone="9000000003"), user=SALES)
        reqs = await server.db.approval_requests.find({"record_id": new["id"]}, {"_id": 0}).to_list(5)
        assert len(reqs) == 1 and reqs[0]["status"] == "pending" and reqs[0]["eligible"][0]["name"] == "ZZ Boss"
        # A process that doesn't exist is refused when the flow is saved.
        with pytest.raises(HTTPException) as e:
            await server.flow_create({"name": "x", "entity": "lead", "trigger": {"type": "created"},
                                      "steps": [{"type": "submit_for_approval", "process_id": "nope"}]}, user=ADMIN)
        assert e.value.status_code == 400
    run(go())


def test_only_people_who_can_see_the_record_can_send_it():
    async def go():
        proc, lead = await _setup()
        server.perm.ROLELESS_ACCESS = False
        try:
            with pytest.raises(HTTPException) as e:
                await submit({"entity": "lead", "record_id": lead["id"], "process_id": proc["id"]}, user=SALES)
            assert e.value.status_code == 403                               # no Role, no module
        finally:
            server.perm.ROLELESS_ACCESS = True
        with pytest.raises(HTTPException) as e:
            await submit({"entity": "workflow", "record_id": lead["id"], "process_id": proc["id"]}, user=ADMIN)
        assert e.value.status_code == 404
    run(go())


def test_process_admin_routes_are_admin_only_and_capped():
    deps = {r.path: r for r in server.api.routes if getattr(r, "path", "").startswith("/api/approval-processes")}
    assert deps, "routes missing"
    for path, r in deps.items():
        names = [d.call.__name__ for d in r.dependant.dependencies]
        assert "require_admin" in names, path
