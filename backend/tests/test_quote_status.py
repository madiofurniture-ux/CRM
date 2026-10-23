"""One rule for whether a quotation is open, won or lost (lifecycle.quote_status), used by the Sales Tracker, Going Cold,
the quotation workspace and the record chain. A quotation moved to the workflow's Won stage, or loaded by the go-live
import at "Won", has no stored status: it used to read as "Sent" and was counted as open pipeline. Synthetic data."""
import asyncio
import copy
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analytics as an  # noqa: E402
import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import operations as ops  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

TODAY = date(2026, 10, 23)
PAST, FUTURE = (TODAY - timedelta(days=5)).isoformat(), (TODAY + timedelta(days=5)).isoformat()
DEFAULT_QUOTE_FLOW = tenancy.default_workflow("quote")


def test_a_quotation_at_the_won_stage_without_a_stored_status_is_won():
    for stage in ("Won", "won", " Won "):
        q = {"stage": stage}
        assert lc.quote_status(q) == "Won" and lc.quote_is_open(q) is False
    assert lc.quote_status({"stage": "Won"}, DEFAULT_QUOTE_FLOW) == "Won"


def test_stored_statuses_and_stage_moves_agree():
    assert lc.quote_status({"status": "Won", "stage": "Quoted"}) == "Won"          # converted to an order: stays won
    assert lc.quote_status({"status": "Won"}) == "Won"
    # A revision stores "Sent" and reopens the quote without touching its stage ...
    assert lc.quote_status({"status": "Sent", "stage": "Lost", "revised_at": "2026-10-20T10:00:00+00:00",
                            "stage_entered_at": "2026-10-01T10:00:00+00:00"}) == "Sent"
    # ... and a move to Won / Lost after that revision closes it again.
    assert lc.quote_status({"status": "Sent", "stage": "Won", "revised_at": "2026-10-01T10:00:00+00:00",
                            "stage_entered_at": "2026-10-20T10:00:00+00:00"}) == "Won"
    assert lc.quote_status({"status": "Negotiation", "stage": "Lost", "revised_at": "2026-10-01T10:00:00+00:00",
                            "stage_entered_at": "2026-10-02T10:00:00+00:00"}) == "Lost"
    # Without both times (revised before revised_at was kept) the stored status stands, as it always did.
    assert lc.quote_status({"status": "Sent", "stage": "Won"}) == "Sent"
    assert lc.quote_status({"status": "Sent", "stage": "Won", "stage_entered_at": "2026-10-20T10:00:00+00:00"}) == "Sent"
    # A stored closing status is never overruled by the stage (no silent reclassification of history).
    assert lc.quote_status({"status": "Expired", "stage": "Won"}) == "Expired"
    assert lc.quote_status({"status": "Lost", "stage": "Won"}) == "Lost"


def test_open_stages_stay_open_and_closed_ones_stay_closed():
    for stage in ("New", "Qualified", "Quoted", "Negotiation", "", None):
        assert lc.quote_is_open({"stage": stage}), stage
    for stage in ("Lost", "Cancelled", "cancelled"):
        assert lc.quote_status({"stage": stage}) == "Lost", stage
    for stage in ("Adv Received", "Design & Lock", "Delivered"):                 # the older order stages
        assert lc.quote_status({"stage": stage}) == "Won", stage


def test_expiry_is_neither_a_win_nor_a_loss():
    lapsed = {"stage": "Quoted", "valid_until": PAST}
    assert lc.quote_expired(lapsed, TODAY) is True and lc.quote_status(lapsed) == "Sent"
    assert lc.quote_expired({"stage": "Won", "valid_until": PAST}, TODAY) is False     # a won deal never "expires"
    assert lc.quote_expired({"stage": "Lost", "valid_until": PAST}, TODAY) is False
    stored = {"status": "Expired", "stage": "Quoted"}
    assert lc.quote_is_open(stored) is False and lc.quote_status(stored) == "Expired"


def test_legacy_and_odd_records_read_safely_and_are_never_changed():
    for q in ({}, {"stage": None, "status": None}, {"stage": 3}, {"status": "", "stage": ""}, {"stage": ["x"]}):
        before = copy.deepcopy(q)
        assert lc.quote_status(q) in ("Sent", "Won", "Lost")
        assert q == before                                                    # reading never writes
    q = {"stage": "Won", "valid_until": PAST, "log": [{"at": "x"}]}
    before = copy.deepcopy(q)
    lc.enrich_quote(q), lc.quote_status(q, DEFAULT_QUOTE_FLOW), lc.quote_expired(q, TODAY)
    assert q == before


def test_a_company_workflow_decides_what_its_stage_names_mean():
    flow = [tenancy.make_stage("Enquiry"), tenancy.make_stage("Order Confirmed", terminal=True, won=True),
            tenancy.make_stage("Dropped", terminal=True), tenancy.make_stage("Delivered")]   # an OPEN stage here
    assert lc.quote_status({"stage": "Order Confirmed"}, flow) == "Won"
    assert lc.quote_status({"stage": "order_confirmed"}, flow) == "Won"                       # by key too
    assert lc.quote_status({"stage": "Dropped"}, flow) == "Lost"
    assert lc.quote_status({"stage": "Delivered"}, flow) == "Sent"                            # the company's own meaning
    assert lc.quote_status({"stage": "Won"}, flow) == "Won"           # not in this workflow: the built-in names still apply
    assert lc.quote_status({"stage": "Enquiry"}, flow) == "Sent"


def test_the_sales_tracker_counts_a_won_stage_quotation_as_won_not_pipeline():
    d = "2026-06-10"
    quotes = [{"id": "won", "date": d, "stage": "Won", "grand_total": 500000, "division": "D&W"},
              {"id": "open", "date": d, "stage": "Quoted", "grand_total": 100000, "division": "D&W"},
              {"id": "lost", "date": d, "stage": "Lost", "grand_total": 70000, "division": "D&W"}]
    out = an.division_tracker(quotes, [], [], [], {}, date(2026, 4, 1), date(2026, 9, 30), division="D&W",
                              today=date(2026, 10, 1))
    cats = {c["category"]: (c["count"], c["value"]) for c in out["tables"]["breakdown"]}
    assert cats["Won"] == (1, 500000) and cats["Lost"] == (1, 70000)
    assert cats["Pending"][1] + cats["Active"][1] == 100000
    assert next(k["value"] for k in out["kpis"] if k["key"] == "pipeline") == 100000           # won money not in pipeline
    assert {r["id"] for r in out["tables"]["top_prospects"]} == {"open"}
    # With a company workflow that names its win differently.
    flow = [tenancy.make_stage("Quoted"), tenancy.make_stage("Order Confirmed", terminal=True, won=True)]
    renamed = [{**quotes[0], "stage": "Order Confirmed"}, quotes[1]]
    out = an.division_tracker(renamed, [], [], [], {}, date(2026, 4, 1), date(2026, 9, 30), division="D&W",
                              today=date(2026, 10, 1), quote_stages=flow)
    assert next(k["value"] for k in out["kpis"] if k["key"] == "pipeline") == 100000


def test_going_cold_leaves_out_won_quotations_however_the_stage_is_named():
    def q(qid, stage):
        return {"id": qid, "quote_no": qid, "customer": qid, "stage": stage, "by_user": "Ravi",
                "date": (TODAY - timedelta(days=20)).isoformat()}
    out = ops.going_cold([], [q("won", "Won"), q("old-won", "Adv Received"), q("open", "Quoted")], [], today=TODAY)
    assert [r["id"] for r in out["rows"]] == ["open"]
    flow = [tenancy.make_stage("Quoted"), tenancy.make_stage("Order Confirmed", terminal=True, won=True)]
    out = ops.going_cold([], [q("renamed", "Order Confirmed"), q("open", "Quoted")], [], today=TODAY, quote_stages=flow)
    assert [r["id"] for r in out["rows"]] == ["open"]


# ---------------------------------------------------------------- the API
T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
RAVI = {"Authorization": "Bearer " + auth.create_token("s1", "ravi", "user")}


def _role(rid, scope):
    return {"id": rid, "tenant_id": T, "name": rid, "permissions": [
        {"module": m, "view": True, "create": True, "edit": True, "delete": False, "approve": False, "export": False,
         "scope": scope} for m in ("quotes", "leads", "analytics")]}


def _world(monkeypatch):
    db = AsyncMongoMockClient()["quote_status"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    today = date.fromisoformat(lc.today_iso())
    d = (today - timedelta(days=20)).isoformat()

    def quote(qid, tenant, stage, value, by="Boss", **kw):
        return {"id": qid, "tenant_id": tenant, "quote_no": f"QT-{qid}", "date": d, "customer": f"ZZ {qid}",
                "division": "D&W", "stage": stage, "grand_total": value, "by_user": by,
                "created_at": d + "T10:00:00+00:00", **kw}

    async def seed():
        await db.roles.insert_one(_role("sales", "own"))
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user", "role_id": "sales"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.quotes.insert_many([
            quote("won", T, "Won", 500000),                          # moved to Won by hand: no status stored
            quote("revised-won", T, "Won", 300000, status="Sent",     # revised earlier (status Sent), then won
                  revised_at=d + "T10:00:00+00:00", stage_entered_at=d + "T12:00:00+00:00"),
            quote("lost", T, "Lost", 25000, stage_entered_at=d + "T10:00:00+00:00"),   # revised below: reopened
            quote("open", T, "Quoted", 100000),
            quote("ravi-open", T, "Quoted", 40000, by="Ravi"),
            quote("ravi-won", T, "Won", 60000, by="Ravi"),
            quote("x-open", "othercorp", "Quoted", 999000)])
    asyncio.run(seed())
    return TestClient(server.app), db, today


def test_tracker_and_going_cold_over_the_api(monkeypatch):
    c, db, today = _world(monkeypatch)
    snapshot = lambda: asyncio.run(db.quotes.find({}, {"_id": 0}).sort("id", 1).to_list(50))  # noqa: E731
    before = snapshot()
    start = (today - timedelta(days=60)).isoformat()

    def pipeline(headers):
        r = c.get(f"/api/analytics/tracker?division=D%26W&start={start}&end={today.isoformat()}", headers=headers)
        assert r.status_code == 200, r.text
        body = r.json()
        cats = {x["category"]: (x["count"], x["value"]) for x in body["tables"]["breakdown"]}
        return next(k["value"] for k in body["kpis"] if k["key"] == "pipeline"), cats

    value, cats = pipeline(ADMIN)
    assert value == 140000 and cats["Won"] == (3, 860000)               # only the two open ones are pipeline
    assert pipeline(OTHER)[0] == 999000                                 # the other company sees only its own
    ravi_value, ravi_cats = pipeline(RAVI)                              # own scope: Ravi's quotes only
    assert ravi_value == 40000 and ravi_cats["Won"] == (1, 60000)

    cold = c.get("/api/followups/going-cold", headers=ADMIN).json()
    assert {r["id"] for r in cold["rows"]} == {"open", "ravi-open"}
    ws = c.get("/api/quotes/won/workspace", headers=ADMIN).json()["quote"]
    assert ws["derived_status"] == "Won" and ws["expired"] is False
    assert c.get("/api/quotes/x-open/workspace", headers=ADMIN).status_code == 404     # another company's quote

    # Revising a lost quotation reopens it as Sent (its stage stays Lost), as the revise route promises.
    assert c.post("/api/quotes/lost/revise", headers=ADMIN).status_code == 200
    assert c.get("/api/quotes/lost/workspace", headers=ADMIN).json()["quote"]["derived_status"] == "Sent"
    assert pipeline(ADMIN)[0] == 165000
    before = snapshot()

    for _ in range(2):                                                  # reading twice changes nothing stored
        c.get("/api/quotes", headers=ADMIN)
        pipeline(ADMIN)
    assert snapshot() == before


def test_a_customised_quote_workflow_is_followed(monkeypatch):
    c, db, today = _world(monkeypatch)
    flow = [tenancy.make_stage("Quoted"), tenancy.make_stage("Order Confirmed", terminal=True, won=True),
            tenancy.make_stage("Dropped", terminal=True)]
    asyncio.run(db.workflows.insert_one({"tenant_id": T, "entity": "quote", "stages": flow, "enforced": False}))
    asyncio.run(db.quotes.update_one({"id": "open"}, {"$set": {"stage": "Order Confirmed"}}))
    start = (today - timedelta(days=60)).isoformat()
    body = c.get(f"/api/analytics/tracker?division=D%26W&start={start}&end={today.isoformat()}", headers=ADMIN).json()
    assert next(k["value"] for k in body["kpis"] if k["key"] == "pipeline") == 40000
    assert "open" not in {r["id"] for r in c.get("/api/followups/going-cold", headers=ADMIN).json()["rows"]}
    assert c.get("/api/quotes/open/workspace", headers=ADMIN).json()["quote"]["derived_status"] == "Won"
