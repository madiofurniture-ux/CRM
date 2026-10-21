"""Rule-based lead scoring: the score explains itself, the next-best action
picks the one thing to do, weights are per company, and the routes respect
tenant and lead scope."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lead_scoring as ls  # noqa: E402
import server  # noqa: E402

TODAY = date(2026, 10, 20)
ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


def lead(**kw):
    base = {"id": "L1", "name": "Asha", "phone": "9876543210", "stage": "New", "date": "2026-10-19",
            "assigned_to": "Ravi", "follow_up_date": "2026-10-22", "priority": "Medium"}
    return {**base, **kw}


# ---------- engine ----------

def test_hot_lead_scores_high_and_says_why():
    l = lead(stage="Quoted", value=600000, source="Architect", architect_id="a1", requirement="Modular kitchen",
             visitor_id="v1", shortlist=[{"sku": "X"}], confidence_level=80, priority="Hot")
    out = ls.score_lead(l, quotes=[{"date": "2026-10-18", "grand_total": 650000, "quote_no": "Q-1"}],
                        calls=[{"date": "2026-10-19", "outcome": "Interested"}], today=TODAY)
    assert out["grade"] == "Hot" and out["score"] == 100
    labels = {r["label"] for r in out["reasons"]}
    assert "Visited the showroom" in labels and "Quotation sent (1)" in labels
    assert all({"kind", "label", "points"} <= set(r) for r in out["reasons"])


def test_cold_lead_decays():
    l = lead(date="2026-05-01", follow_up_date="2026-08-01", priority="Low")
    l["created_at"] = "2026-05-01T00:00:00Z"
    out = ls.score_lead(l, calls=[{"date": "2026-06-01", "outcome": "Not interested"}], today=TODAY)
    assert out["score"] == 0 and out["grade"] == "Cold"
    assert any("Silent for" in r["label"] for r in out["reasons"])


def test_closed_leads_are_not_scored():
    assert ls.score_lead(lead(stage="Won"), today=TODAY)["grade"] == "Won"
    assert ls.score_lead(lead(stage="Lost"), today=TODAY)["score"] == 0


@pytest.mark.parametrize("kw, calls, quotes, code", [
    ({"assigned_to": ""}, [], [], "assign"),
    ({"phone": ""}, [], [], "get_phone"),
    ({"follow_up_date": "2026-10-15"}, [], [], "follow_up"),
    ({"stage": "Contacted"}, [{"date": "2026-10-18", "outcome": "Callback", "callback_date": "2026-10-20"}], [],
     "call_back"),
    ({}, [], [], "first_call"),
    ({"stage": "Contacted", "shortlist": [{"sku": "A"}]}, [{"date": "2026-10-19", "outcome": "Interested"}], [],
     "quote_shortlist"),
    ({"stage": "Quoted", "follow_up_date": ""}, [], [{"date": "2026-10-10", "quote_no": "Q-7"}], "quote_follow_up"),
    ({"stage": "Contacted", "source": "Instagram"}, [{"date": "2026-10-19", "outcome": "Interested"}], [],
     "invite_visit"),
])
def test_next_best_action(kw, calls, quotes, code):
    na = ls.next_action(lead(**kw), calls=calls, quotes=quotes, today=TODAY)
    assert na["code"] == code, na
    assert na["label"] and na["why"]


def test_quote_follow_up_names_the_quote():
    na = ls.next_action(lead(stage="Quoted", follow_up_date=""), quotes=[{"date": "2026-10-10", "quote_no": "Q-7"}],
                        today=TODAY)
    assert "Q-7" in na["label"]


def test_rules_merge_and_validation():
    r = ls.rules({"quote_points": 20, "stage_points": {"Site visit": 9}})
    assert r["quote_points"] == 20 and r["stage_points"]["Site visit"] == 9 and r["stage_points"]["Quoted"] == 12
    assert ls.clean_rules({"quote_points": "20", "bogus": 1}) == {"quote_points": 20}
    for bad in ({"quote_points": 500}, {"hot_at": 30}, {"high_value": -1}, {"warm_sources": "x"},
                {"stage_points": {"A": "x"}}):
        with pytest.raises(ValueError):
            ls.clean_rules(bad)


def test_company_weights_change_the_score():
    l = lead(stage="Contacted")
    base = ls.score_lead(l, quotes=[{"date": "2026-10-19"}], today=TODAY)["score"]
    more = ls.score_lead(l, quotes=[{"date": "2026-10-19"}], rule_set=ls.rules({"quote_points": 30}),
                         today=TODAY)["score"]
    assert more == base + 18


# ---------- routes ----------

@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["lead_scoring_test"])


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


def run(c):
    return asyncio.run(c)


def test_routes_score_only_this_companys_open_leads():
    async def go():
        db = server.db
        await db.leads.insert_many([
            {**lead(id="a1", stage="Quoted", value=600000), "tenant_id": "acme"},
            {**lead(id="a2", stage="Won"), "tenant_id": "acme"},
            {**lead(id="g1"), "tenant_id": "globex"},
        ])
        await db.quotes.insert_one({"id": "q1", "lead_id": "a1", "date": "2026-10-19", "grand_total": 600000,
                                    "tenant_id": "acme"})
        await db.quotes.insert_one({"id": "q2", "lead_id": "g1", "date": "2026-10-19", "tenant_id": "globex"})
        await db.calls.insert_one({"id": "c1", "phone": "+91 98765 43210", "outcome": "Interested",
                                   "date": "2026-10-19", "tenant_id": "acme"})
        out = await _route("/api/leads/scores")(division="", user=ADMIN)
        assert set(out["scores"]) == {"a1"}
        assert out["top"][0]["id"] == "a1" and sum(out["counts"].values()) == 1
        one = await _route("/api/leads/{lead_id}/score")(lead_id="a1", user=ADMIN)
        labels = {r["label"] for r in one["reasons"]}
        assert "Quotation sent (1)" in labels and "Last call: interested" in labels
        with pytest.raises(HTTPException) as e:
            await _route("/api/leads/{lead_id}/score")(lead_id="g1", user=ADMIN)
        assert e.value.status_code == 404
    run(go())


def test_rules_are_saved_per_company():
    async def go():
        put = _route("/api/lead-scoring/rules", "PUT")
        get = _route("/api/lead-scoring/rules")
        await put(payload={"rules": {"quote_points": 25}}, user=ADMIN)
        assert (await get(user=ADMIN))["rules"]["quote_points"] == 25
        assert (await get(user=OTHER))["rules"]["quote_points"] == ls.DEFAULT_RULES["quote_points"]
        with pytest.raises(HTTPException) as e:
            await put(payload={"rules": {"hot_at": 10}}, user=ADMIN)
        assert e.value.status_code == 400
    run(go())
