"""Flow additions: Decision (if / else) branches, Move to a stage, Update a related record, round-robin owner,
and the chain-depth guard. Made-up leads and people only."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import flows as fl  # noqa: E402
import server  # noqa: E402
from models import LeadCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["flow_branch_test"])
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


def _lead(**kw):
    base = dict(date="2026-10-01", name="Ravi", phone="9876543210", source="Walk-in", reference="Showroom",
                stage="New", value=600000, assigned_to="Priya", division="Furniture")
    base.update(kw)
    return LeadCreate(**base)


async def _tasks(**q):
    return await server.db.tasks.find({"tenant_id": "acme", **q}, {"_id": 0}).to_list(100)


DECISION = {
    "type": "decision", "name": "By size",
    "branches": [
        {"name": "Big", "conditions": [{"field": "value", "op": "gte", "value": "500000"}],
         "steps": [{"type": "create_task", "title": "Director call for {name}"},
                   {"type": "set_field", "field": "remarks", "value": "big"}]},
        {"name": "Medium", "conditions": [{"field": "value", "op": "gte", "value": "100000"}],
         "steps": [{"type": "create_task", "title": "Manager call for {name}"}]},
    ],
    "else_steps": [{"type": "create_task", "title": "Email {name}"}],
}


# ── validation ──────────────────────────────────────────────────────────────
def _val(step):
    return fl.validate_flow({"name": "f", "entity": "lead", "trigger": {"type": "created"}, "steps": [step]},
                            [{"key": "qualified", "label": "Qualified"}], approval_ids={"p1"})["steps"][0]


def test_decision_validation():
    ok = _val(DECISION)
    assert [b["name"] for b in ok["branches"]] == ["Big", "Medium"] and len(ok["else_steps"]) == 1
    with pytest.raises(ValueError, match="at least one branch"):
        _val({"type": "decision", "branches": []})
    with pytest.raises(ValueError, match="add a condition"):
        _val({"type": "decision", "branches": [{"name": "x", "conditions": [], "steps": []}]})
    one = {"name": "b", "conditions": [{"field": "value", "op": "gt", "value": "1"}]}
    with pytest.raises(ValueError, match="can't be used here"):          # no wait inside a branch
        _val({"type": "decision", "branches": [{**one, "steps": [{"type": "wait", "days": 1}]}]})
    with pytest.raises(ValueError, match="can't be used here"):          # and no Decision inside a Decision
        _val({"type": "decision", "branches": [{**one, "steps": [DECISION]}]})
    with pytest.raises(ValueError, match="at most 5 branches"):
        _val({"type": "decision", "branches": [{**one, "steps": []}] * 6})
    with pytest.raises(ValueError, match="at most 5 steps"):
        _val({"type": "decision", "branches": [{**one, "steps": [{"type": "create_task", "title": "t"}] * 6}]})
    with pytest.raises(ValueError, match="Unknown field"):
        _val({"type": "decision", "branches": [{"name": "b", "steps": [],
                                                "conditions": [{"field": "zzz", "op": "equals", "value": "1"}]}]})


def test_new_step_validation():
    assert _val({"type": "set_stage", "stage": "Qualified"}) == {"type": "set_stage", "stage": "qualified"}
    with pytest.raises(ValueError, match="pick the stage"):
        _val({"type": "set_stage", "stage": "nowhere"})
    rel = _val({"type": "update_related", "related": "customer", "field": "remarks", "value": "VIP"})
    assert rel["related"] == "customer"
    with pytest.raises(ValueError, match="which related record"):
        _val({"type": "update_related", "related": "sale", "field": "remarks", "value": "x"})
    with pytest.raises(ValueError, match="can't be set"):
        _val({"type": "update_related", "related": "customer", "field": "grand_total", "value": "1"})
    assert fl.related_options("lead") == ["customer", "project"] and fl.related_options("customer") == ["lead"]
    rr = _val({"type": "assign_owner", "mode": "round_robin", "users": ["A", "B", "A"]})
    assert rr["users"] == ["A", "B"]
    with pytest.raises(ValueError, match="at least two"):
        _val({"type": "assign_owner", "mode": "round_robin", "users": ["A"]})
    assert _val({"type": "assign_owner", "user": "A"}) == {"type": "assign_owner", "mode": "user", "user": "A"}
    assert _val({"type": "submit_for_approval", "process_id": "p1"})["process_id"] == "p1"
    with pytest.raises(ValueError, match="doesn't exist"):
        _val({"type": "submit_for_approval", "process_id": "zzz"})


def test_old_flows_still_validate_and_round_robin_helper():
    old = fl.validate_flow({"name": "f", "entity": "lead", "trigger": {"type": "created"},
                            "steps": [{"type": "assign_owner", "user": "X"}, {"type": "wait", "days": 1},
                                      {"type": "create_task", "title": "t"}]}, [])
    assert old["steps"][0] == {"type": "assign_owner", "mode": "user", "user": "X"}
    assert [fl.round_robin_pick(["a", "b", "c"], n) for n in (1, 2, 3, 4)] == ["a", "b", "c", "a"]
    assert fl.round_robin_pick([], 1) == ""


# ── running ─────────────────────────────────────────────────────────────────
def test_decision_takes_the_first_matching_branch_else_the_otherwise_path():
    async def go():
        await server.flow_create({"name": "Size", "entity": "lead", "trigger": {"type": "created"},
                                  "steps": [DECISION, {"type": "create_task", "title": "After for {name}"}]}, user=ADMIN)
        big = await create_lead(_lead(name="Big", phone="9000000001", value=900000), user=ADMIN)
        await create_lead(_lead(name="Mid", phone="9000000002", value=200000), user=ADMIN)
        await create_lead(_lead(name="Tiny", phone="9000000003", value=10), user=ADMIN)
        titles = sorted(t["title"] for t in await _tasks())
        assert titles == ["After for Big", "After for Mid", "After for Tiny", "Director call for Big",
                          "Email Tiny", "Manager call for Mid"]
        assert (await server.db.leads.find_one({"id": big["id"]}))["remarks"] == "big"
        runs = {r["record_title"]: r for r in await server.flow_runs_list(user=ADMIN)}
        log = [(l["step"], l["result"]) for l in runs["Big"]["log"]]
        assert log[0] == ("Decision (if / else) (By size)", "took 'Big'")
        assert log[1][0] == "Big › Create a task" and log[-1][0] == "Create a task"
        assert all(r["status"] == "completed" for r in runs.values())
    run(go())


def test_a_wait_after_a_decision_still_resumes():
    async def go():
        await server.flow_create({"name": "W", "entity": "lead", "trigger": {"type": "created"},
                                  "steps": [DECISION, {"type": "wait", "days": 2},
                                            {"type": "create_task", "title": "Later for {name}"}]}, user=ADMIN)
        await create_lead(_lead(), user=ADMIN)
        assert not [t for t in await _tasks() if t["title"].startswith("Later")]
        await server.run_scheduled_flows(today=date(2026, 10, 3))
        assert [t["title"] for t in await _tasks() if t["title"].startswith("Later")] == ["Later for Ravi"]
    run(go())


def test_a_failing_step_in_a_branch_is_logged_and_the_rest_run():
    async def go():
        bad = {"type": "decision", "branches": [{"name": "Always", "conditions": [{"field": "value", "op": "gte", "value": "0"}],
               "steps": [{"type": "update_related", "related": "customer", "field": "remarks", "value": "x"},
                         {"type": "create_task", "title": "still runs"}]}]}
        await server.flow_create({"name": "B", "entity": "lead", "trigger": {"type": "created"}, "steps": [bad]}, user=ADMIN)
        lead = await create_lead(_lead(), user=ADMIN)
        # a lead whose customer link is cleared: the related update is skipped, not fatal
        await server.db.leads.update_one({"id": lead["id"]}, {"$set": {"customer_id": ""}})
        await create_lead(_lead(name="Two", phone="9000000009", customer_id=""), user=ADMIN)
        assert len([t for t in await _tasks() if t["title"] == "still runs"]) == 2
    run(go())


def test_move_to_a_stage_goes_through_the_stage_rules_and_history():
    async def go():
        await server.flow_create({"name": "Qualify", "entity": "lead", "trigger": {"type": "created"},
                                  "steps": [{"type": "set_stage", "stage": "qualified"},
                                            {"type": "set_stage", "stage": "qualified"}]}, user=ADMIN)
        lead = await create_lead(_lead(), user=ADMIN)
        row = await server.db.leads.find_one({"id": lead["id"]})
        assert row["stage"] == "Qualified" and row["stage_history"][-1]["to"] == "Qualified"
        run_ = (await server.flow_runs_list(user=ADMIN))[0]
        assert [l["result"] for l in run_["log"]] == ["moved to Qualified", "already at Qualified"]
    run(go())


def test_move_to_a_stage_is_refused_when_the_company_rules_say_no():
    async def go():
        # Enforced workflow: New may only go to Contacted.
        stages = [{"key": "new", "label": "New", "next": ["contacted"]}, {"key": "contacted", "label": "Contacted"},
                  {"key": "qualified", "label": "Qualified"}]
        await server.db.workflows.insert_one({"tenant_id": "acme", "entity": "lead", "enforced": True,
                                              "stages": __import__("tenancy").validate_stages(stages, "lead"), "rules": []})
        await server.flow_create({"name": "Skip", "entity": "lead", "trigger": {"type": "created"},
                                  "steps": [{"type": "set_stage", "stage": "qualified"}]}, user=ADMIN)
        lead = await create_lead(_lead(), user=ADMIN)
        assert (await server.db.leads.find_one({"id": lead["id"]}))["stage"] == "New"
        res = (await server.flow_runs_list(user=ADMIN))[0]["log"][0]["result"]
        assert res.startswith("skipped:") and res and (await server.flow_runs_list(user=ADMIN))[0]["status"] == "completed"
    run(go())


def test_update_related_sets_the_linked_customer_and_stays_in_the_company():
    async def go():
        await server.flow_create({"name": "VIP", "entity": "lead", "trigger": {"type": "created"},
                                  "conditions": [{"field": "value", "op": "gte", "value": "500000"}],
                                  "steps": [{"type": "update_related", "related": "customer", "field": "remarks",
                                             "value": "Big-ticket buyer"}]}, user=ADMIN)
        lead = await create_lead(_lead(), user=ADMIN)
        cust = await server.db.customers.find_one({"id": lead["customer_id"]})
        assert cust["remarks"] == "Big-ticket buyer" and cust["tenant_id"] == "acme"
        # a customer of another company with a colliding id is never touched
        await server.db.customers.insert_one({"id": "same", "tenant_id": "globex", "name": "G", "remarks": "keep"})
        await server.db.leads.update_one({"id": lead["id"]}, {"$set": {"customer_id": "same"}})
        flow = (await server.flows_list(user=ADMIN))[0]
        await server._start_flow(flow, await server.db.leads.find_one({"id": lead["id"]}, {"_id": 0}), ADMIN, reason="t")
        assert (await server.db.customers.find_one({"id": "same"}))["remarks"] == "keep"
        last = (await server.flow_runs_list(user=ADMIN))[0]["log"][0]["result"]
        assert last.startswith("skipped: the linked customer was not found")
    run(go())


def test_round_robin_takes_turns_and_skips_switched_off_people():
    async def go():
        await server.db.users.insert_many([
            {"id": "a", "tenant_id": "acme", "name": "Asha", "active": True},
            {"id": "b", "tenant_id": "acme", "name": "Bala", "active": True},
            {"id": "c", "tenant_id": "acme", "name": "Chitra", "active": False},
            {"id": "x", "tenant_id": "globex", "name": "Asha", "active": True}])
        await server.flow_create({"name": "Spread", "entity": "lead", "trigger": {"type": "created"},
                                  "steps": [{"type": "assign_owner", "mode": "round_robin",
                                             "users": ["Asha", "Bala", "Chitra"]}]}, user=ADMIN)
        owners = []
        for i in range(5):
            lead = await create_lead(_lead(name=f"L{i}", phone=f"900000000{i}"), user=ADMIN)
            owners.append((await server.db.leads.find_one({"id": lead["id"]}))["assigned_to"])
        assert owners == ["Asha", "Bala", "Asha", "Bala", "Asha"]        # Chitra is off, so she is passed over
        # another company's rotation is its own counter
        assert await server.db.rr_cursors.count_documents({"tenant_id": "acme"}) == 1
        assert await server.db.rr_cursors.count_documents({"tenant_id": "globex"}) == 0
    run(go())


def test_flows_that_move_stages_back_and_forth_stop():
    async def go():
        await server.flow_create({"name": "A", "entity": "lead", "trigger": {"type": "stage_enter", "stage": "contacted"},
                                  "steps": [{"type": "set_stage", "stage": "qualified"}]}, user=ADMIN)
        await server.flow_create({"name": "B", "entity": "lead", "trigger": {"type": "stage_enter", "stage": "qualified"},
                                  "steps": [{"type": "set_stage", "stage": "contacted"}]}, user=ADMIN)
        lead = await create_lead(_lead(), user=ADMIN)
        await update_lead(lead["id"], {"stage": "Contacted"}, user=ADMIN)
        runs = await server.flow_runs_list(user=ADMIN)
        assert 2 <= len(runs) <= server.flowlib.MAX_CHAIN_DEPTH + 2      # it ended; it did not run forever
    run(go())


def test_dry_run_names_the_branch_that_would_be_taken():
    async def go():
        flow = await server.flow_create({"name": "Size", "entity": "lead", "trigger": {"type": "created"},
                                         "steps": [DECISION]}, user=ADMIN)
        lead = await create_lead(_lead(name="Mid", phone="9000000002", value=200000), user=ADMIN)
        out = await server.flow_test(flow["id"], {"record_id": lead["id"]}, user=ADMIN)
        assert out["steps"] == ["Decision (if / else) → 'Medium': Create a task"]
    run(go())


def test_builder_meta_lists_the_new_steps_and_related_fields():
    meta = fl.builder_meta()
    keys = [s["key"] for s in meta["steps"]]
    assert {"decision", "set_stage", "update_related", "submit_for_approval"} <= set(keys)
    assert "wait" not in meta["branch_steps"] and "decision" not in meta["branch_steps"]
    lead = fl.entity_meta("lead", [])
    assert [r["key"] for r in lead["related"]] == ["customer", "project"]
    assert all(f["settable"] for r in lead["related"] for f in r["fields"])
