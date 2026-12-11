"""Schema validators (docs/DATA_MODEL_FIXES.md "Schema validators"): one rule list gives the $jsonSchema, the query
for stored rows that would fail, and the Python check; a collection whose rows fail is held back, not forced."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import validators as V  # noqa: E402

T = server.DEFAULT_TENANT
OTHER_T = "zz-other-co"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
CLERK = {"Authorization": "Bearer " + auth.create_token("u1", "clerk", "user")}


def run(coro):
    return asyncio.run(coro)


def test_schema_builder():
    s = V.schema("opportunities")
    assert s["required"] == ["tenant_id", "division", "lead_id"]
    assert s["properties"]["tenant_id"] == {"bsonType": "string", "minLength": 1}
    assert s["properties"]["division"] == {"bsonType": "string"}
    q = V.schema("quotes")
    assert q["required"] == ["tenant_id"]                     # older rows: division and parents only typed
    assert q["properties"]["lead_id"] == {"bsonType": ["string", "null"]}
    cmd = V.command("assets")
    assert cmd["collMod"] == "assets" and cmd["validationLevel"] == "moderate" and cmd["validationAction"] == "error"
    assert cmd["validator"] == {"$jsonSchema": V.schema("assets")}
    assert set(V.collections()) == {"customers", "leads", "quotes", "sales", "projects", "payments", "invoices",
                                    "warranties", "opportunities", "payment_allocations", "assets", "site_visits"}
    assert all(kind in V.KINDS for rules in V.RULES.values() for kind in rules.values())


def test_python_check_and_query_agree():
    """Every doc the Python check refuses, the stored-row query finds, and no other."""
    docs = [
        {"id": "ok", "tenant_id": T, "division": "MAP", "lead_id": "L1"},
        {"id": "ok-none", "tenant_id": T, "division": "", "lead_id": "L1", "customer_id": None},
        {"id": "no-tenant", "division": "MAP", "lead_id": "L1"},
        {"id": "blank-tenant", "tenant_id": "", "division": "MAP", "lead_id": "L1"},
        {"id": "no-division", "tenant_id": T, "lead_id": "L1"},
        {"id": "num-division", "tenant_id": T, "division": 3, "lead_id": "L1"},
        {"id": "no-lead", "tenant_id": T, "division": "MAP"},
        {"id": "blank-lead", "tenant_id": T, "division": "MAP", "lead_id": ""},
    ]
    db = AsyncMongoMockClient()["validators_q"]
    run(db.opportunities.insert_many([dict(d) for d in docs]))
    found = {d["id"] for d in run(db.opportunities.find(V.failing_filter("opportunities")).to_list(50))}
    assert found == {d["id"] for d in docs if V.problems("opportunities", d)}
    assert found == {"no-tenant", "blank-tenant", "no-division", "num-division", "no-lead", "blank-lead"}
    assert V.problems("opportunities", docs[3]) == ["tenant_id is blank"]
    # Optional parents: absent, null or text pass; anything else fails.
    run(db.quotes.insert_many([{"id": "q1", "tenant_id": T}, {"id": "q2", "tenant_id": T, "lead_id": None},
                               {"id": "q3", "tenant_id": T, "lead_id": 7}]))
    assert [d["id"] for d in run(db.quotes.find(V.failing_filter("quotes")).to_list(10))] == ["q3"]


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["validators_api"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "o1", "tenant_id": OTHER_T, "username": "other", "name": "Other Boss", "role": "admin"},
        {"id": "u1", "tenant_id": T, "username": "clerk", "name": "Clerk", "role": "user"},
    ]))
    applied = []

    async def fake_command(cmd, *a, **k):          # mongomock has no collMod: record what would be sent
        applied.append(cmd)
        return {"ok": 1}
    monkeypatch.setattr(db, "command", fake_command)
    server._VALIDATOR_STATUS.clear()
    return TestClient(server.app), db, applied


def test_held_back_where_rows_fail_and_reported_per_company(ctx):
    c, db, applied = ctx
    run(db.assets.insert_many([
        {"id": "A-ok", "tenant_id": T, "division": "Furniture", "project_id": "P1"},
        {"id": "A-bad", "tenant_id": T, "division": "Furniture"},                     # no project
        {"id": "A-theirs", "tenant_id": OTHER_T, "division": "Furniture", "project_id": 9},
    ]))
    result = run(server.ensure_validators())
    assert result["assets"]["state"] == "skipped" and result["assets"]["failing"] == 2
    assert result["opportunities"]["state"] == "applied"
    sent = {cmd["collMod"] for cmd in applied}
    assert "assets" not in sent and "opportunities" in sent and len(sent) == len(V.collections()) - 1

    mine = {r["collection"]: r for r in c.get("/api/admin/validators", headers=ADMIN).json()["collections"]}
    assert mine["assets"]["failing_here"] == 1 and mine["assets"]["failing_all"] == 2
    assert mine["assets"]["examples"] == [{"id": "A-bad", "problems": ["project_id missing"]}]
    theirs = {r["collection"]: r for r in c.get("/api/admin/validators", headers=OTHER).json()["collections"]}
    assert theirs["assets"]["failing_here"] == 1 and "failing_all" not in theirs["assets"]
    assert [e["id"] for e in theirs["assets"]["examples"]] == ["A-theirs"]          # never another company's ids
    assert c.get("/api/admin/validators", headers=CLERK).status_code == 403

    # Fixed by hand, Check again puts it on.
    run(db.assets.update_one({"id": "A-bad"}, {"$set": {"project_id": "P1"}}))
    run(db.assets.update_one({"id": "A-theirs"}, {"$set": {"project_id": "P2"}}))
    after = {r["collection"]: r for r in c.post("/api/admin/validators/check", headers=ADMIN).json()["collections"]}
    assert after["assets"]["state"] == "applied" and after["assets"]["failing_here"] == 0
    assert run(db.audit_log.count_documents({"action": "validators.checked"})) == 1


def test_missing_collection_is_created_with_the_validator(ctx, monkeypatch):
    _c, db, _applied = ctx
    made = []

    async def no_such(cmd, *a, **k):
        err = Exception("ns not found")
        err.code = 26
        raise err

    async def create(name, **opts):
        made.append((name, opts))
    monkeypatch.setattr(db, "command", no_such)
    monkeypatch.setattr(db, "create_collection", create)
    run(server._apply_validator("site_visits"))
    assert made == [("site_visits", {"validator": {"$jsonSchema": V.schema("site_visits")},
                                     "validationLevel": "moderate", "validationAction": "error"})]


def test_a_database_that_refuses_never_stops_start_up(ctx, monkeypatch):
    _c, db, _applied = ctx

    async def refuse(cmd, *a, **k):
        raise RuntimeError("not allowed")
    monkeypatch.setattr(db, "command", refuse)
    result = run(server.ensure_validators())
    assert {v["state"] for v in result.values()} == {"error"}
