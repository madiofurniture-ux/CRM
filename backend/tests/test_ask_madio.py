"""Ask MADIO (ask_madio.py, docs/ASK_MADIO.md): the assistant reads only through the app's own API as the person,
keeps landing / cost / margin / cash away from everyone but the admin and promoters, never saves without a confirm,
never deletes, and logs every question and save. The AI is a scripted fake: no key, no network. Synthetic data only."""
import asyncio
import json
from datetime import date
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import ask_madio as am
import auth as auth_mod
import po_reader
import server

T = "zzask"
TODAY = date(2026, 12, 18)
ALL = {"view": True, "create": True, "edit": True, "delete": True, "approve": False, "export": False}


def run(c):
    return asyncio.run(c)


# ── pure parts ──────────────────────────────────────────────────────────────
def test_redaction_keeps_landing_cost_and_cash_from_staff_only():
    row = {"id": "1", "name": "ZZ Sofa", "mrp": 90000, "cost": 50000, "landing_price": 41000, "margin": 30,
           "other": 20000, "bank": 70000, "mode": "Split", "cash_part": 5,
           "notes": "landing 41k, keep margin", "remarks": "Customer liked the grey one",
           "line_items": [{"name": "Arm chair", "cost_rate": 9000, "rate": 15000}]}
    staff = am.redact(row, full=False)
    assert staff["mrp"] == 90000 and staff["remarks"] == "Customer liked the grey one"
    for k in ("cost", "landing_price", "margin", "other", "bank", "mode", "cash_part"):
        assert k not in staff
    assert staff["notes"] == am.HIDDEN_NOTE
    assert staff["line_items"] == [{"name": "Arm chair", "rate": 15000}]
    assert am.redact("नकद 20000", full=False) == am.HIDDEN_NOTE and am.redact("నగదు ఇచ్చారు", full=False) == am.HIDDEN_NOTE
    assert am.redact(row, full=True)["landing_price"] == 41000


def test_actions_are_create_or_update_only_with_allowed_fields():
    with pytest.raises(ValueError):
        am.clean_action({"entity": "lead", "op": "delete", "id": "L1", "fields": {"name": "x"}}, True)
    with pytest.raises(ValueError):
        am.clean_action({"entity": "quote", "op": "create", "fields": {"customer": "x"}}, True)
    with pytest.raises(ValueError):
        am.clean_action({"entity": "lead", "op": "update", "fields": {"stage": "Won"}}, True)  # no id
    a = am.clean_action({"entity": "stock_item", "op": "create",
                         "fields": {"sku": "ZZ-1", "name": "ZZ Chair", "qty": "4", "cost": 900, "tenant_id": "evil"}}, False)
    assert a["fields"] == {"sku": "ZZ-1", "name": "ZZ Chair", "qty": 4}
    b = am.clean_action({"entity": "task", "op": "create", "fields": {"title": "Call ZZ", "due_date": "19/12/2026"}}, False)
    assert b["fields"]["due_date"] == "2026-12-19"


def test_screen_defaults_on_a_new_lead_and_task():
    me = {"id": "s1", "name": "ZZ Staff"}
    lead = am.body_for({"entity": "lead", "op": "create", "fields": {"name": "ZZ Ravi", "phone": "9876543210",
                                                                    "division": "Furniture"}}, me, TODAY)
    assert lead["stage"] == "New" and lead["date"] == "2026-12-18" and lead["assigned_to"] == "ZZ Staff"
    assert lead["assigned_to_id"] == "s1" and lead["divisions"] == ["Furniture"]
    task = am.body_for({"entity": "task", "op": "create", "fields": {"title": "Call ZZ"}}, me, TODAY)
    assert task["assigned_to"] == "ZZ Staff" and task["status"] == "Pending"


def test_page_context_and_history():
    assert am.page_context("/leads/abc123def") == ("lead", "abc123def")
    assert am.page_context("/leads/assistant") is None and am.page_context("/inventory") is None
    msgs = am.history_messages([{"from": "bot", "text": "Hi"}, {"from": "user", "text": "find ZZ"},
                                {"from": "bot", "text": "Found one"}], "and his phone?", "INTRO")
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"] and msgs[0]["content"].startswith("INTRO")


# ── the tool loop, against a scripted AI ────────────────────────────────────
class FakeAI:
    """Answers with the scripted turns in order and keeps every request it was sent."""

    def __init__(self, turns):
        self.turns, self.sent = list(turns), []
        self.beta = NS(messages=NS(create=self._create))

    async def _create(self, **kw):
        self.kw = kw
        self.sent.append(json.loads(json.dumps(kw["messages"], default=lambda o: getattr(o, "__dict__", str(o)))))
        stop, blocks = self.turns.pop(0)
        return NS(stop_reason=stop, content=blocks, usage=NS(input_tokens=1000, output_tokens=100,
                                                             cache_read_input_tokens=0, cache_creation_input_tokens=0))


def tool(name, **inp):
    return NS(type="tool_use", id=f"t-{name}", name=name, input=inp)


def text(t):
    return NS(type="text", text=t)


def test_a_proposed_record_is_never_saved_by_the_ai():
    calls = []

    async def caller(method, path, params, body):
        calls.append((method, path))
        return 200, []
    ai = FakeAI([("tool_use", [tool("propose_create", entity="visitor", summary="Walk-in ZZ Priya",
                                    fields={"name": "ZZ Priya", "phone": "9000000001", "requirement": "Sofa"})]),
                 ("end_turn", [text("I've put ZZ Priya on the card.")])])
    out = run(am.ask("Add walk-in ZZ Priya 9000000001 wants a sofa", [], {"name": "ZZ Staff"}, caller, False, TODAY,
                     client=ai))
    assert out["reply"] == "I've put ZZ Priya on the card."
    assert len(out["actions"]) == 1 and out["actions"][0]["fields"]["name"] == "ZZ Priya"
    assert all(m == "GET" for m, _ in calls)          # nothing written


def test_cheapest_model_by_default_and_no_fallback_on_haiku(monkeypatch):
    monkeypatch.delenv("ASSISTANT_AI_MODEL", raising=False)
    monkeypatch.delenv("ASSISTANT_LOCAL_URL", raising=False)
    assert am.model() == "claude-haiku-5-5"
    ai = FakeAI([("end_turn", [text("Nothing due today.")])])

    async def caller(method, path, params, body):
        return 200, []
    out = run(am.ask("My follow-ups today", [], {"name": "ZZ Staff"}, caller, False, TODAY, client=ai))
    assert out["model"] == "claude-haiku-5-5" and "fallbacks" not in ai.kw and "betas" not in ai.kw
    assert am.cost_inr("claude-haiku-5-5", 20000, 1000) < 0.5 < am.cost_inr("claude-opus-5-5", 20000, 1000)
    monkeypatch.setenv("ASSISTANT_AI_MODEL", "claude-opus-5-5")
    ai = FakeAI([("end_turn", [text("ok")])])
    run(am.ask("hi", [], {"name": "ZZ Staff"}, caller, False, TODAY, client=ai))
    assert ai.kw["fallbacks"] == "default"


def test_a_local_model_runs_the_same_tools_for_free(monkeypatch):
    monkeypatch.setenv("ASSISTANT_LOCAL_URL", "http://127.0.0.1:11434")
    assert am.model() == "local:qwen2.5:3b" and am.available()
    turns = [{"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {
                 "name": "propose_create", "arguments": {"entity": "task", "summary": "Call ZZ Ravi",
                                                         "fields": {"title": "Call ZZ Ravi"}}}}]},
              "prompt_eval_count": 3000, "eval_count": 40},
             {"message": {"role": "assistant", "content": "The task is on the card."}, "prompt_eval_count": 3100,
              "eval_count": 10}]
    sent = []

    async def post(body):
        sent.append(body)
        return turns.pop(0)
    calls = []

    async def caller(method, path, params, body):
        calls.append(method)
        return 200, []
    out = run(am.ask_local("Remind me to call ZZ Ravi", [], {"name": "ZZ Staff"}, caller, False, TODAY, post=post))
    assert out["reply"] == "The task is on the card." and out["actions"][0]["fields"]["title"] == "Call ZZ Ravi"
    assert out["model"] == "local:qwen2.5:3b" and am.cost_inr(out["model"], 6100, 50) == 0.0
    assert sent[0]["messages"][0]["role"] == "system" and sent[1]["messages"][-1]["role"] == "tool"
    assert "POST" not in calls and "PUT" not in calls       # still only a proposal


# ── end to end through the API, as a staff member and as the admin ──────────
def tok(uid, username, role):
    return {"Authorization": "Bearer " + auth_mod.create_token(uid, username, role)}


ADMIN, STAFF = tok("a1", "zzboss", "admin"), tok("s1", "zzstaff", "user")


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["ask_madio"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")
    monkeypatch.setattr(po_reader, "ai_available", lambda: True)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "zzstaff", "name": "ZZ Staff", "role": "user", "role_id": "r1"}])
        await db.roles.insert_one({"id": "r1", "tenant_id": T, "name": "ZZ Sales", "active": True, "permissions": [
            {"module": m, **ALL, "scope": "all"} for m in ("leads", "inventory", "tasks", "visitors")]})
        await db.inventory.insert_one({"id": "i1", "tenant_id": T, "sku": "ZZ-SOFA", "name": "ZZ Grey Sofa", "qty": 3,
                                       "mrp": 90000, "cost": 51234, "margin": 43, "status": "In Stock",
                                       "remarks": "landing 47777 from vendor"})
        await db.go_live_picture_runs.insert_many([{"tenant_id": T, "run_key": k}
                                                  for k in (server.PARTNER_SET_RUN, server.GUARDED_SET_RUN)])
    run(seed())
    with TestClient(server.app) as client:
        yield client, db


def _script(monkeypatch, turns):
    ai = FakeAI(turns)
    monkeypatch.setattr(am, "make_client", lambda: ai)
    return ai


def test_staff_never_see_cost_or_landing_through_the_assistant(api, monkeypatch):
    client, db = api
    ai = _script(monkeypatch, [("tool_use", [tool("find_records", entity="stock_item", text="sofa")]),
                               ("tool_use", [tool("get_record", entity="stock_item", id="i1")]),
                               ("end_turn", [text("ZZ Grey Sofa: 3 in stock at ₹90,000.")])])
    r = client.post("/api/assistant/ask", json={"message": "grey sofa stock and landing price?"}, headers=STAFF)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reply"].startswith("ZZ Grey Sofa") and body["cards"][0]["link"] == "/inventory/i1"
    seen = json.dumps(ai.sent[-1])
    assert "90000" in seen and "51234" not in seen and "47777" not in seen and '"margin"' not in seen
    log = run(db.assistant_log.find({}, {"_id": 0}).to_list(10))
    assert len(log) == 1 and log[0]["user_id"] == "s1" and log[0]["tenant_id"] == T and log[0]["tools"] == [
        "find_records", "get_record"]
    assert log[0]["cost_inr"] > 0


def test_the_admin_sees_cost(api, monkeypatch):
    client, _ = api
    ai = _script(monkeypatch, [("tool_use", [tool("get_record", entity="stock_item", id="i1")]),
                               ("end_turn", [text("Cost ₹51,234.")])])
    assert client.post("/api/assistant/ask", json={"message": "cost of ZZ-SOFA"}, headers=ADMIN).status_code == 200
    assert "51234" in json.dumps(ai.sent[-1])


def test_a_confirmed_card_saves_through_the_screens_own_rules(api):
    client, db = api
    action = {"entity": "lead", "op": "create", "fields": {"name": "ZZ Ravi", "phone": "9876500001",
                                                             "source": "Walk-in", "reference": "ZZ Ref"}}
    r = client.post("/api/assistant/apply", json={"action": action}, headers=STAFF)
    assert r.status_code == 200 and r.json()["ok"], r.text
    lead = run(db.leads.find_one({"name": "ZZ Ravi"}, {"_id": 0}))
    assert lead["tenant_id"] == T and lead["assigned_to"] == "ZZ Staff" and lead["stage"] == "New"
    assert r.json()["card"]["link"] == f"/leads/{lead['id']}"
    upd = {"entity": "lead", "op": "update", "id": lead["id"], "fields": {"stage": "Contacted"}}
    assert client.post("/api/assistant/apply", json={"action": upd}, headers=STAFF).json()["ok"]
    assert run(db.leads.find_one({"id": lead["id"]}))["name"] == "ZZ Ravi"     # a partial change keeps the rest
    bad = {"entity": "lead", "op": "delete", "id": lead["id"], "fields": {"name": "x"}}
    assert client.post("/api/assistant/apply", json={"action": bad}, headers=STAFF).status_code == 400
    assert run(db.leads.count_documents({})) == 1
    kinds = run(db.assistant_log.find({}, {"_id": 0, "kind": 1, "op": 1, "ok": 1}).to_list(10))
    assert [k["op"] for k in kinds] == ["create", "update"] and all(k["ok"] for k in kinds)


def test_a_role_without_the_screen_cannot_save_through_the_assistant(api):
    client, db = api
    run(db.roles.update_one({"id": "r1"}, {"$set": {"permissions": [{"module": "leads", **ALL, "create": False,
                                                                      "scope": "all"}]}}))
    out = client.post("/api/assistant/apply", json={"action": {"entity": "lead", "op": "create", "fields": {
        "name": "ZZ No", "phone": "9876500002", "source": "Walk-in", "reference": "ZZ"}}}, headers=STAFF).json()
    assert out["ok"] is False and run(db.leads.count_documents({})) == 0


def test_the_log_is_for_the_admin(api):
    client, _ = api
    assert client.get("/api/assistant/log", headers=STAFF).status_code == 403
    assert client.get("/api/assistant/log", headers=ADMIN).json()["rows"] == []
    st = client.get("/api/assistant/ask/status", headers=STAFF).json()
    assert st["ai"] is True and st["used_today"] == 0


def test_an_unexpected_failure_answers_plainly_not_500(api, monkeypatch):
    client, db = api

    async def boom(*a, **k):
        raise ModuleNotFoundError("No module named 'httpx'")
    monkeypatch.setattr(am, "ask", boom)
    r = client.post("/api/assistant/ask", json={"message": "find Madan"}, headers=STAFF)
    assert r.status_code == 200, r.text
    assert "hit a problem on our server" in r.json()["reply"]
    log = run(db.assistant_log.find({}, {"_id": 0}).to_list(10))
    assert log[0]["ok"] is False and "ModuleNotFoundError" in log[0]["error"]


def test_production_installs_what_the_assistant_imports():
    import pathlib
    req = (pathlib.Path(__file__).resolve().parents[1] / "requirements-prod.txt").read_text().lower()
    assert any(line.split("#")[0].strip().startswith("httpx") for line in req.splitlines())
