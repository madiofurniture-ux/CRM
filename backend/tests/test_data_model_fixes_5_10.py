"""Go-live data model fixes 5-10 (docs/DATA_MODEL_FIXES.md): one primary quotation per lead AND division, delete
guards that keep children linked, a D&W survey quoted once with its openings carried on, foreign-key indexes, stored
warranties, and the retired canonical /api/v1 CRM. Synthetic data only."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import fulfilment as ffl  # noqa: E402
import lifecycle as lc  # noqa: E402
import operations as ops  # noqa: E402
import sales_dashboard  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["data_model_5_10"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    asyncio.run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def run(coro):
    return asyncio.run(coro)


# ── Fix 5: one primary quotation per lead and division ─────────────────────────────────────────────────────────
def _lead(c, phone="9000000051"):
    r = c.post("/api/leads", headers=ADMIN, json={"date": "2026-12-07", "name": "ZZ Cross Sell", "phone": phone,
                                                  "division": "Furniture", "stage": "New",
                                                  "source": "Walk-in", "reference": "Walk-in"})
    assert r.status_code == 200, r.text
    return r.json()


def _quote(c, lead, division):
    r = c.post("/api/quotes", headers=ADMIN, json={"date": "2026-12-07", "customer": "ZZ Cross Sell",
                                                   "phone": lead["phone"], "division": division, "stage": "Quoted",
                                                   "lead_id": lead["id"]})
    assert r.status_code == 200, r.text
    return r.json()


def _primaries(db, lead_id):
    rows = run(db.quotes.find({"lead_id": lead_id, "is_primary": True}, {"_id": 0}).to_list(20))
    return sorted((q["division"], q["id"]) for q in rows)


def test_each_division_of_a_lead_has_its_own_primary(ctx):
    c, db = ctx
    lead = _lead(c)
    f1, d1, f2 = _quote(c, lead, "Furniture"), _quote(c, lead, "D&W"), _quote(c, lead, "Furniture")
    assert _primaries(db, lead["id"]) == sorted([("Furniture", f1["id"]), ("D&W", d1["id"])])
    # Make primary moves it within its own division only.
    assert c.post(f"/api/quotes/{f2['id']}/make-primary", headers=ADMIN).status_code == 200
    assert _primaries(db, lead["id"]) == sorted([("Furniture", f2["id"]), ("D&W", d1["id"])])
    ctx_d = c.get(f"/api/quotes/{d1['id']}/context", headers=ADMIN).json()["primary"]
    assert ctx_d["is_primary"] is True and ctx_d["open_on_lead"] == 3 and ctx_d["open_in_division"] == 1


def test_unique_index_allows_one_primary_per_division():
    db = AsyncMongoMockClient()["primary_div_index"]
    from pymongo.errors import DuplicateKeyError

    async def go(monkey_db):
        server_db, server.db = server.db, monkey_db
        try:
            await server.ensure_integrity_indexes()
            base = {"tenant_id": T, "lead_id": "L", "primary_lead_id": "L"}
            await monkey_db.quotes.insert_one({**base, "id": "f", "primary_division": "furniture"})
            await monkey_db.quotes.insert_one({**base, "id": "d", "primary_division": "d&w"})
            with pytest.raises(DuplicateKeyError):
                await monkey_db.quotes.insert_one({**base, "id": "f2", "primary_division": "furniture"})
        finally:
            server.db = server_db
    run(go(db))


def test_old_single_key_index_is_replaced():
    db = AsyncMongoMockClient()["primary_old_index"]

    async def go():
        server_db, server.db = server.db, db
        try:
            await db.quotes.create_index([("tenant_id", 1), ("primary_lead_id", 1)], unique=True,
                                         name="uniq_tenant_primary_lead_id")
            out = await server.ensure_integrity_indexes()
            assert out["quotes.primary_lead_id"] == "ok"
            ix = {i["name"]: dict(i["key"]) for i in await db.quotes.list_indexes().to_list(50)}
            assert ix["uniq_tenant_primary_lead_id"] == {"tenant_id": 1, "primary_lead_id": 1, "primary_division": 1}
        finally:
            server.db = server_db
    run(go())


def test_won_in_one_division_keeps_the_other_in_the_pipeline():
    quotes = [
        {"id": "F", "lead_id": "L1", "division": "Furniture", "stage": "Won", "value": 100000},
        {"id": "D", "lead_id": "L1", "division": "D&W", "stage": "Quoted", "value": 80000, "date": "2026-12-03"},
        {"id": "M", "lead_id": "L2", "division": "MAP", "stage": "Quoted", "value": 9000, "date": "2026-12-03"},
    ]
    leads = [{"id": "L1", "stage": "won"}, {"id": "L2", "stage": "lost"}]
    closed = lc.closed_deals(leads, [quotes[0]], sales_dashboard.WON, sales_dashboard.LOST)
    assert set(closed) == {"L1|furniture", "L2"}
    assert [q["id"] for q in lc.one_per_lead(quotes[1:], closed)] == ["D"]
    # A won lead with no won quotation closes the whole lead (as before).
    assert lc.closed_deals([{"id": "L1", "stage": "won"}], [], sales_dashboard.WON, sales_dashboard.LOST) == ["L1"]
    out = sales_dashboard.build(visitors=[], leads=[{"id": "L1", "stage": "Won", "date": "2026-12-01"}],
                                quotes=quotes, sales=[], period="month", today=date(2026, 12, 7))
    assert out["quotes"]["open_value"] == 89000.0


# ── Fix 6: deletes that would orphan children are refused; the rest go to the recycle bin ──────────────────────
def _project(db, pid="P1", **extra):
    doc = {"id": pid, "tenant_id": T, "project_no": f"PRJ-{pid}", "customer": "ZZ Site", "customer_id": "C1",
           "division": "Furniture", "milestones": ops.division_milestones("Furniture"), "stage": "Survey",
           "lead_id": "", "sale_id": "", **extra}
    run(db.projects.insert_one(dict(doc)))
    return doc


def test_customer_with_children_is_not_deleted(ctx):
    c, db = ctx
    run(db.customers.insert_one({"id": "C1", "tenant_id": T, "name": "ZZ Builder", "phone": "9000000061"}))
    run(db.invoices.insert_one({"id": "I1", "tenant_id": T, "customer_id": "C1", "invoice_no": "INV/1"}))
    r = c.delete("/api/customers/C1", headers=ADMIN)
    assert r.status_code == 409 and "invoices" in r.json()["detail"]
    run(db.invoices.delete_one({"id": "I1"}))
    assert c.delete("/api/customers/C1", headers=ADMIN).status_code == 200


def test_project_delete_counts_every_child_and_uses_the_recycle_bin(ctx):
    c, db = ctx
    _project(db, "P1", lead_id="L9")
    run(db.leads.insert_one({"id": "L9", "tenant_id": T, "name": "ZZ", "project_id": "P1"}))
    run(db.payments.insert_one({"id": "pay1", "tenant_id": T, "project_id": "P1", "amount": 10}))
    r = c.delete("/api/projects/P1", headers=ADMIN)
    assert r.status_code == 409 and "payments" in r.json()["detail"]
    run(db.payments.delete_one({"id": "pay1"}))
    assert c.delete("/api/projects/P1", headers=ADMIN).status_code == 200
    assert run(db.leads.find_one({"id": "L9"}))["project_id"] == ""
    row = run(db.recycle_bin.find_one({"collection": "projects", "record_id": "P1"}))
    assert row
    assert c.post(f"/api/recycle-bin/{row['id']}/restore", headers=ADMIN).status_code == 200
    assert run(db.projects.find_one({"id": "P1"}))
    assert run(db.leads.find_one({"id": "L9"}))["project_id"] == "P1"


# ── Fix 7: a D&W survey is quoted once; each line keeps its opening ──────────────────────────────────────────────
def _survey(db):
    run(db.dw_surveys.insert_one({"id": "S1", "tenant_id": T, "survey_id": "DW-2612-001", "customer": "ZZ DW",
                                  "phone": "9000000071", "status": "Draft", "customer_id": "", "project_id": ""}))
    for i, room in enumerate(("Hall", "Bed 1")):
        run(db.dw_openings.insert_one({"id": f"O{i}", "tenant_id": T, "survey_id": "S1", "type": "Window",
                                       "room": room, "w": 48, "h": 60, "qty": 1}))


def test_survey_to_quote_runs_once_and_stamps_openings(ctx):
    c, db = ctx
    _survey(db)
    first = c.post("/api/convert/survey-to-quote/S1", headers=ADMIN)
    assert first.status_code == 200, first.text
    q = first.json()
    assert q["survey_id"] == "S1" and not q.get("already_quoted")
    again = c.post("/api/convert/survey-to-quote/S1", headers=ADMIN).json()
    assert again["id"] == q["id"] and again["already_quoted"] is True
    assert run(db.quotes.count_documents({"survey_id": "S1"})) == 1
    lines = run(db.quote_lines.find({"quote_id": q["id"]}, {"_id": 0}).to_list(10))
    assert sorted(ln["opening_id"] for ln in lines) == ["O0", "O1"]
    survey = run(db.dw_surveys.find_one({"id": "S1"}))
    assert survey["quote_id"] == q["id"] and survey["status"] == "Quoted"
    trail = c.get("/api/dw-surveys/S1/trail", headers=ADMIN).json()
    assert trail["quote_id"] == q["id"] and all(o["quote_line_id"] for o in trail["openings"])
    # The quoted survey can't be deleted: its openings are priced.
    assert c.delete("/api/dw-surveys/S1", headers=ADMIN).status_code == 409


def test_unquoted_survey_delete_goes_to_the_bin_with_openings(ctx):
    c, db = ctx
    _survey(db)
    assert c.delete("/api/dw-surveys/S1", headers=ADMIN).status_code == 200
    assert run(db.dw_openings.count_documents({"survey_id": "S1"})) == 0
    row = run(db.recycle_bin.find_one({"collection": "dw_surveys"}))
    assert c.post(f"/api/recycle-bin/{row['id']}/restore", headers=ADMIN).status_code == 200
    assert run(db.dw_openings.count_documents({"survey_id": "S1"})) == 2


def test_po_line_carries_the_opening():
    line = ffl.po_line({"id": "soi1", "line_id": "ql1", "description": "Window", "qty": 1, "unit_cost": 100,
                        "opening_id": "O1"}, 18)
    assert line["opening_id"] == "O1" and line["sales_order_item_id"] == "soi1"


# ── Fix 8: foreign-key indexes ──────────────────────────────────────────────────────────────────────────────────
def test_foreign_key_indexes_are_planned():
    plan = {(c, tuple(k for k, _ in keys)) for c, keys in server.index_plan()}
    for coll, field in (("quotes", "customer_id"), ("quotes", "lead_id"), ("projects", "customer_id"),
                        ("sales", "project_id"), ("payments", "against_sale_id"), ("invoices", "sale_id"),
                        ("leads", "customer_id"), ("warranties", "project_id")):
        assert (coll, ("tenant_id", field)) in plan, (coll, field)


# ── Fix 9: warranties are records ───────────────────────────────────────────────────────────────────────────────
def test_completion_writes_one_warranty_that_unticking_does_not_change(ctx):
    c, db = ctx
    _project(db, "P2")
    r = c.post("/api/projects/P2/milestones", headers=ADMIN, json={"name": ops.COMPLETION_STAGE, "done": True})
    assert r.status_code == 200, r.text
    w = c.get("/api/projects/P2/warranty", headers=ADMIN).json()
    assert w["under_warranty"] is True and w["warranty"]["months"] == 12
    start = date.fromisoformat(w["warranty"]["start_date"])
    assert w["warranty"]["end_date"] == ops.add_months(start, 12).isoformat()
    c.post("/api/projects/P2/milestones", headers=ADMIN, json={"name": ops.COMPLETION_STAGE, "done": False})
    c.post("/api/projects/P2/milestones", headers=ADMIN, json={"name": ops.COMPLETION_STAGE, "done": True})
    assert run(db.warranties.count_documents({"project_id": "P2"})) == 1
    assert c.get("/api/projects/P2/warranty", headers=ADMIN).json()["under_warranty"] is True
    # Void needs a reason, then the project is out of warranty.
    wid = w["warranty"]["id"]
    assert c.put(f"/api/warranties/{wid}", headers=ADMIN, json={"status": "Void"}).status_code == 400
    assert c.put(f"/api/warranties/{wid}", headers=ADMIN,
                 json={"status": "Void", "reason": "Handed over by mistake"}).json()["status"] == "Void"
    assert c.get("/api/projects/P2/warranty", headers=ADMIN).json()["under_warranty"] is False


def test_division_terms_and_backfill(ctx):
    c, db = ctx
    r = c.put("/api/settings/warranty-terms", headers=ADMIN, json={"MAP": {"months": 24, "terms": "Two years."}})
    assert r.status_code == 200 and r.json()["MAP"]["months"] == 24
    assert c.put("/api/settings/warranty-terms", headers=ADMIN, json={"MAP": {"months": 999}}).status_code == 400
    _project(db, "P3", division="MAP", completion_date="2026-06-15")
    assert [m["project_id"] for m in c.get("/api/admin/warranties/backfill", headers=ADMIN).json()["missing"]] == ["P3"]
    assert c.post("/api/admin/warranties/backfill", headers=ADMIN).json()["written"] == 1
    w = run(db.warranties.find_one({"project_id": "P3"}))
    assert (w["start_date"], w["end_date"], w["terms"]) == ("2026-06-15", "2028-06-15", "Two years.")


def test_ticket_carries_the_warranty(ctx):
    c, db = ctx
    _project(db, "P4")
    c.post("/api/projects/P4/milestones", headers=ADMIN, json={"name": ops.COMPLETION_STAGE, "done": True})
    r = c.post("/api/service-tickets", headers=ADMIN, json={"project_id": "P4", "complaint": "Drawer stuck"})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["under_warranty"] is True and t["warranty_id"] == run(db.warranties.find_one({"project_id": "P4"}))["id"]
    assert t["ticket_type"] == "Warranty"


# ── Fix 10: the second CRM model is not mounted ─────────────────────────────────────────────────────────────────
def test_canonical_crm_api_is_not_mounted(ctx):
    c, _db = ctx
    assert server.CANONICAL_CRM_API is False
    paths = {getattr(r, "path", "") for r in server.app.routes}
    assert "/api/v1/opportunities" not in paths and "/api/v1/accounts" not in paths
    assert "/api/v1/payroll" in paths                     # HR stays
