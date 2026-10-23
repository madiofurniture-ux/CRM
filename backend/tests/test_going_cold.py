"""Going cold: open leads and quotations nobody has touched for N days and with no follow-up booked from today on
(operations.going_cold, GET /followups/going-cold, the Daily Planner's own list). Synthetic data."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import operations as ops  # noqa: E402
import server  # noqa: E402

TODAY = date(2026, 10, 23)


def ago(n, ref=TODAY):
    return (ref - timedelta(days=n)).isoformat()


def at(n, ref=TODAY):
    return ago(n, ref) + "T10:00:00+00:00"


def lead(lid, created, **kw):
    return {"id": lid, "name": f"ZZ {lid}", "stage": "Contacted", "division": "MAP", "assigned_to": "Ravi",
            "date": ago(created), "created_at": at(created), "value": 10000, **kw}


def quote(qid, created, **kw):
    return {"id": qid, "quote_no": f"QT-{qid}", "customer": f"ZZ {qid}", "stage": "Quoted", "division": "D&W",
            "by_user": "Ravi", "date": ago(created), "created_at": at(created), "grand_total": 50000, **kw}


def cold(leads=(), quotes=(), calls=(), **kw):
    return ops.going_cold(list(leads), list(quotes), list(calls), today=TODAY, **kw)


def ids(out):
    return [r["id"] for r in out["rows"]]


def test_untouched_open_deals_go_cold_and_activity_keeps_them_warm():
    out = cold(leads=[
        lead("old", 20),                                                       # nothing since it came in
        lead("noted", 30, log=[{"at": at(3), "text": "Called"}]),             # a note 3 days ago
        lead("moved", 30, stage_history=[{"from": "New", "to": "Qualified", "at": at(2)}]),  # a stage change 2 days ago
        lead("nagged", 30, log=[{"at": at(1), "kind": "reminder", "by": "System"}]),  # system reminders don't count
        lead("fresh", 5),
        # Typed in today for a walk-in 20 days back: the workflow's creation entry isn't activity.
        lead("backdated", 20, created_at=at(0), stage_history=[{"from": "", "to": "New", "at": at(0)}]),
        lead("edge", 14),                                                      # exactly the threshold
        lead("won", 60, stage="Won"), lead("lost", 60, stage="Lost"), lead("conv", 60, stage="Converted"),
    ])
    assert ids(out) == ["nagged", "backdated", "old", "edge"]
    assert out["rows"][1]["last_what"] == "Created"
    old = out["rows"][2]
    assert (old["kind"], old["idle_days"], old["last_what"], old["last_activity"]) == ("lead", 20, "Created", ago(20))
    assert out["rows"][0]["idle_days"] == 30


def test_a_booked_follow_up_means_planned_not_forgotten_but_an_overdue_one_is_cold():
    out = cold(leads=[lead("later", 40, follow_up_date=ago(-5)), lead("today", 40, follow_up_date=ago(0)),
                      lead("missed", 40, follow_up_date=ago(10))])
    assert ids(out) == ["missed"]
    assert out["rows"][0]["follow_up"] == ago(10) and out["rows"][0]["follow_up_overdue"] is True


def test_a_lead_and_its_open_quotation_are_one_deal():
    # Activity on the quotation keeps the lead warm (and the other way round).
    out = cold(leads=[lead("L1", 40)], quotes=[quote("Q1", 30, lead_id="L1", log=[{"at": at(2), "text": "Sent"}])])
    assert out["rows"] == []
    # Both cold: listed once, by the quotation, carrying its lead.
    out = cold(leads=[lead("L2", 40)], quotes=[quote("Q2", 30, lead_id="L2")])
    assert [(r["kind"], r["id"], r["lead_id"], r["idle_days"]) for r in out["rows"]] == [("quote", "Q2", "L2", 30)]
    # A quotation booked for a future follow-up keeps its lead off the list too.
    assert cold(leads=[lead("L3", 40)], quotes=[quote("Q3", 30, lead_id="L3", next_follow_up=ago(-2))])["rows"] == []
    # Linked by customer when the quotation has no lead id.
    out = cold(leads=[lead("L4", 40, customer_id="C4")], quotes=[quote("Q4", 30, customer_id="C4")])
    assert ids(out) == ["Q4"]


def test_a_call_to_the_customer_counts_as_activity():
    calls = [{"date": ago(1), "phone": "+91 90000 00011"}, {"date": ago(2), "customer_id": "C9"},
             {"date": ago(3), "lead_id": "L7"}]
    out = cold(leads=[lead("L5", 40, phone="9000000011"), lead("L6", 40, customer_id="C9"), lead("L7", 40),
                      lead("L8", 40, phone="9000000099")], calls=calls)
    assert ids(out) == ["L8"]
    out = cold(leads=[lead("L5", 40, phone="9000000011")], calls=calls, days=1)
    assert out["rows"][0]["last_what"] == "Call" and out["rows"][0]["idle_days"] == 1


def test_closed_and_won_quotations_are_left_out_and_imports_use_their_own_date():
    out = cold(quotes=[
        quote("open", 20),
        quote("lost", 40, stage="Lost"), quote("won", 40, stage="Won"),
        quote("sold", 40),                                                # turned into a sales order
        # A go-live import: created in the CRM today, but the quotation is from 40 days ago.
        quote("imported", 40, created_at=at(0), log=[{"at": at(35), "kind": "imported-note", "text": "Status: hot"}]),
        quote("expired", 60, valid_until=ago(30)),
    ], won_quote_ids={"sold"})
    assert ids(out) == ["expired", "imported", "open"]
    assert out["rows"][1]["last_what"] == "Timeline note" and out["rows"][1]["idle_days"] == 35
    assert out["rows"][0]["expired"] is True and out["rows"][2]["expired"] is False


def test_totals_by_owner_and_division_and_filters():
    out = cold(leads=[lead("a", 20), lead("b", 30, assigned_to="", division="Furniture", value=5000)],
               quotes=[quote("c", 25, by_user="Meena")])
    assert out["counts"] == {"total": 3, "leads": 2, "quotes": 1, "value": 65000}
    assert out["by_owner"] == [{"name": "Meena", "count": 1, "value": 50000}, {"name": "Ravi", "count": 1, "value": 10000},
                               {"name": "Unassigned", "count": 1, "value": 5000}]
    assert [d["name"] for d in out["by_division"]] == ["D&W", "MAP", "Furniture"]
    only = cold(leads=[lead("a", 20)], quotes=[quote("c", 25, by_user="Meena")], keep=lambda r: r["owner"] == "Meena")
    assert ids(only) == ["c"] and only["counts"]["total"] == 1


# ---------------------------------------------------------------- the API
T = server.DEFAULT_TENANT


def _h(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


ADMIN, RAVI = _h("a1", "boss", "admin"), _h("s1", "ravi")


def _client(monkeypatch):
    db = AsyncMongoMockClient()["going_cold"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    ref = date.fromisoformat(lc.today_iso())

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user"}])
        await db.leads.insert_many([
            {**lead("L-ravi", 20), "tenant_id": T, "date": ago(20, ref), "created_at": at(20, ref)},
            {**lead("L-meena", 25, assigned_to="Meena", division="Furniture"), "tenant_id": T,
             "date": ago(25, ref), "created_at": at(25, ref)},
            {**lead("L-warm", 25), "tenant_id": T, "date": ago(25, ref), "log": [{"at": at(1, ref), "text": "x"}]},
            {**lead("L-other", 50), "tenant_id": "othercorp", "date": ago(50, ref)}])
        await db.quotes.insert_many([
            {**quote("Q-ravi", 18), "tenant_id": T, "date": ago(18, ref), "created_at": at(18, ref)},
            {**quote("Q-meena", 22, by_user="Meena"), "tenant_id": T, "date": ago(22, ref)},
            {**quote("Q-other", 40), "tenant_id": "othercorp", "date": ago(40, ref)}])
        await db.calls.insert_one({"id": "c1", "tenant_id": "othercorp", "lead_id": "L-ravi", "date": ago(0, ref)})
    asyncio.run(seed())
    return TestClient(server.app)


def test_the_list_respects_company_and_scope(monkeypatch):
    c = _client(monkeypatch)
    r = c.get("/api/followups/going-cold", headers=ADMIN)
    assert r.status_code == 200, r.text
    body = r.json()
    # Another company's records (and its call on a lead with the same id) never come in.
    assert ids(body) == ["L-meena", "Q-meena", "L-ravi", "Q-ravi"]
    assert body["days"] == 14 and body["counts"]["total"] == 4

    assert ids(c.get("/api/followups/going-cold?division=Furniture", headers=ADMIN).json()) == ["L-meena"]
    assert c.get("/api/followups/going-cold?division=Plumbing", headers=ADMIN).status_code == 400
    assert ids(c.get("/api/followups/going-cold?assigned_to=Meena", headers=ADMIN).json()) == ["L-meena", "Q-meena"]
    assert ids(c.get("/api/followups/going-cold?days=21", headers=ADMIN).json()) == ["L-meena", "Q-meena"]

    # An account without a Role sees the quotations it raised (as on Quote Follow-ups), never Meena's.
    mine = c.get("/api/followups/going-cold", headers=RAVI).json()
    assert "Q-meena" not in ids(mine) and "Q-ravi" in ids(mine)
    assert c.get("/api/followups/going-cold").status_code in (401, 403)


def test_the_daily_planner_shows_my_own_cold_deals(monkeypatch):
    c = _client(monkeypatch)
    day = c.get("/api/my-day", headers=RAVI).json()
    assert [r["id"] for r in day["going_cold"]["rows"]] == ["L-ravi", "Q-ravi"]
    assert day["going_cold"]["count"] == 2 and day["stats"]["going_cold"] == 2
