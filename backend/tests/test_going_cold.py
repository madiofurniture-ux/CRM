"""Going Cold (docs/FOLLOWUPS.md): open leads and quotations without meaningful activity for 3 / 7 / 14 days (needs
attention / going cold / at risk, a company may change them), each with a suggested next step; totals by step, owner and
division; past lost reasons beside them; the person's own in the Daily Planner. Synthetic data."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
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


def lead(lid, idle, **kw):
    return {"id": lid, "name": f"ZZ {lid}", "stage": "Contacted", "division": "MAP", "assigned_to": "Ravi",
            "date": ago(idle), "created_at": at(idle), "value": 10000, **kw}


def quote(qid, idle, **kw):
    return {"id": qid, "quote_no": f"QT-{qid}", "customer": f"ZZ {qid}", "stage": "Quoted", "division": "D&W",
            "by_user": "Ravi", "date": ago(idle), "created_at": at(idle), "grand_total": 50000, **kw}


def cold(leads=(), quotes=(), calls=(), **kw):
    return ops.going_cold(list(leads), list(quotes), list(calls), today=TODAY, **kw)


def ids(out):
    return [r["id"] for r in out["rows"]]


def by_id(out):
    return {r["id"]: r for r in out["rows"]}


# ------------------------------------------------------------- the rules
def test_each_threshold_and_its_boundaries():
    out = by_id(cold(leads=[lead(f"d{n}", n) for n in (0, 2, 3, 6, 7, 13, 14, 40)]))
    assert {k: v["bucket"] for k, v in out.items()} == {
        "d3": "needs_attention", "d6": "needs_attention", "d7": "going_cold", "d13": "going_cold",
        "d14": "at_risk", "d40": "at_risk"}                                   # 0 and 2 days: not on the list
    assert out["d40"]["idle_days"] == 40 and out["d40"]["last_activity"] == ago(40)
    # A company's own steps.
    mine = by_id(cold(leads=[lead("a", 4), lead("b", 9)], thresholds={"needs_attention": 5, "going_cold": 9, "at_risk": 30}))
    assert list(mine) == ["b"] and mine["b"]["bucket"] == "going_cold"


def test_thresholds_are_checked_and_fall_back_safely():
    assert ops.cold_thresholds(None) == ops.cold_thresholds({"needs_attention": "x"}) == ops.COLD_THRESHOLDS
    assert ops.cold_thresholds({"needs_attention": 2, "going_cold": 5, "at_risk": 10}) == \
        {"needs_attention": 2, "going_cold": 5, "at_risk": 10}
    for bad in ({"needs_attention": 7, "going_cold": 7, "at_risk": 14}, {"needs_attention": 0, "going_cold": 7, "at_risk": 14},
                {"needs_attention": 3, "going_cold": 7}, {"needs_attention": 3, "going_cold": 7, "at_risk": 400}):
        with pytest.raises(ValueError):
            ops.validate_cold_thresholds(bad)


def test_future_follow_ups_are_planned_not_forgotten():
    rows = [lead("later", 40, follow_up_date=ago(-5)), lead("today", 40, follow_up_date=ago(0)),
            lead("missed", 40, follow_up_date=ago(10))]
    out = cold(leads=rows)
    assert ids(out) == ["missed"]
    missed = out["rows"][0]
    assert missed["follow_up_overdue"] is True and missed["next_follow_up"] == ago(10) and not missed["scheduled"]
    assert "missed" in missed["next_action"]
    shown = by_id(cold(leads=rows, include_scheduled=True))        # the user asked to see them
    assert set(shown) == {"later", "today", "missed"}
    assert shown["later"]["scheduled"] is True and shown["later"]["next_follow_up"] == ago(-5)
    assert shown["later"]["idle_days"] == 40 and shown["later"]["follow_up_overdue"] is False


def test_closed_leads_and_closed_quotations_are_left_out():
    out = cold(leads=[lead("open", 20), lead("won", 20, stage="Won"), lead("lost", 20, stage="Lost"),
                      lead("conv", 20, stage="Converted")],
               quotes=[quote("q-open", 20), quote("q-won", 20, stage="Won"), quote("q-lost", 20, stage="Lost"),
                       quote("q-cancel", 20, stage="Cancelled"), quote("q-status", 20, status="Lost"),
                       quote("q-sold", 20),                                  # turned into a sales order
                       quote("q-expired", 20, valid_until=ago(1)),           # the offer has lapsed
                       quote("q-valid", 20, valid_until=ago(-5))],
               won_quote_ids={"q-sold"})
    assert sorted(ids(out)) == ["open", "q-open", "q-valid"]
    # Lapsed offers on request (a D&W offer holds 3 days): flagged, with their own suggestion. Closed ones never.
    lapsed = by_id(cold(quotes=[quote("q-expired", 20, valid_until=ago(1)), quote("q-lost", 20, stage="Lost")],
                        include_expired=True))
    assert list(lapsed) == ["q-expired"] and lapsed["q-expired"]["expired"] is True
    assert lapsed["q-expired"]["next_action"].startswith("The offer's validity has passed")


def test_legacy_and_missing_history():
    out = by_id(cold(leads=[
        {"id": "only-created", "name": "A", "stage": "New", "created_at": at(9)},          # no business date
        {"id": "day-first", "name": "B", "stage": "New", "date": "05-10-2026"},            # older day-first text
        {"id": "nothing", "name": "C", "stage": "New"},                                    # no date at all: left out
        lead("junk-log", 9, log=["odd", {"text": "no date"}, None], stage_history=[None, {"to": "X"}]),
    ]))
    assert set(out) == {"only-created", "day-first", "junk-log"}
    assert out["only-created"]["idle_days"] == 9 and out["day-first"]["idle_days"] == 18
    assert out["junk-log"]["last_what"] == "Created"


def test_meaningful_activity_resets_the_timer():
    rows = [lead("note", 30, log=[{"at": at(1), "text": "Discussed sizes"}]),
            lead("called", 30, log=[{"at": at(2), "kind": "call", "text": "Spoke"}]),
            lead("replied", 30, log=[{"at": at(1), "kind": "customer-reply", "text": "Will confirm"}]),
            lead("moved", 30, stage_history=[{"from": "New", "to": "Qualified", "at": at(2)}]),
            lead("callog", 30, phone="+91 90000 00011"),
            lead("task", 30)]
    calls = [{"date": ago(1), "phone": "9000000011"}]
    tasks = [{"ref": "task", "ref_type": "lead", "completed_at": at(1)}]
    assert cold(leads=rows, calls=calls, tasks=tasks)["rows"] == []
    assert cold(quotes=[quote("rev", 30, revised_at=at(2))])["rows"] == []
    # The label says what it was.
    out = by_id(cold(leads=[lead("called", 30, log=[{"at": at(5), "kind": "call", "text": "Spoke"}])]))
    assert (out["called"]["last_what"], out["called"]["idle_days"]) == ("Call", 5)


def test_views_and_irrelevant_edits_do_not_reset_it():
    out = by_id(cold(leads=[
        lead("edited", 20, updated_at=at(0)),                                                 # any edit / background job
        lead("reminded", 20, log=[{"at": at(0), "kind": "reminder", "by": "System", "text": "No follow-up"}]),
        lead("typed-later", 20, created_at=at(0), stage_history=[{"from": "", "to": "New", "at": at(0)}]),
    ], tasks=[{"ref": "edited", "ref_type": "lead", "completed_at": ""}]))                  # unticked again
    assert {k: v["idle_days"] for k, v in out.items()} == {"edited": 20, "reminded": 20, "typed-later": 20}


def test_a_lead_and_its_open_quotation_are_one_deal():
    assert cold(leads=[lead("L1", 40)], quotes=[quote("Q1", 30, lead_id="L1", log=[{"at": at(1), "text": "Sent"}])])["rows"] == []
    out = cold(leads=[lead("L2", 40, phone="9000000022")], quotes=[quote("Q2", 30, lead_id="L2")])
    assert [(r["kind"], r["id"], r["lead_id"], r["idle_days"], r["phone"]) for r in out["rows"]] == \
        [("quote", "Q2", "L2", 30, "9000000022")]
    assert cold(leads=[lead("L3", 40)], quotes=[quote("Q3", 30, lead_id="L3", next_follow_up=ago(-2))])["rows"] == []
    assert ids(cold(leads=[lead("L4", 40, customer_id="C4")], quotes=[quote("Q4", 30, customer_id="C4")])) == ["Q4"]


def test_suggested_next_steps():
    out = by_id(cold(leads=[lead("new", 5, stage="New"), lead("qual", 5, stage="Qualified"), lead("risk", 20)],
                     quotes=[quote("neg", 5, stage="Negotiation"), quote("sent", 5), quote("qrisk", 20)]))
    assert out["new"]["next_action"].startswith("Call to understand the requirement")
    assert out["qual"]["next_action"] == "Prepare and send the quotation"
    assert "mark the lead Lost" in out["risk"]["next_action"]
    assert out["neg"]["next_action"].startswith("Call to close")
    assert out["sent"]["next_action"].startswith("Call to check the quotation")
    assert "mark it Lost" in out["qrisk"]["next_action"]


def test_totals_count_multi_division_leads_in_each_division_but_money_once():
    out = cold(leads=[lead("multi", 10, division="Furniture", divisions=["Furniture", "D&W"], value=30000),
                      lead("map", 20, value=5000, assigned_to="")],
               quotes=[quote("q", 8, by_user="Meena", grand_total=80000)])
    assert out["counts"] == {"total": 3, "leads": 2, "quotes": 1, "value": 115000}
    divs = {d["name"]: d for d in out["by_division"]}
    assert (divs["D&W"]["count"], divs["D&W"]["leads"], divs["D&W"]["quotes"], divs["D&W"]["value"]) == (2, 1, 1, 80000)
    assert (divs["Furniture"]["count"], divs["Furniture"]["value"]) == (1, 30000)
    assert sum(d["value"] for d in out["by_division"]) == out["counts"]["value"]        # money counted once
    assert {o["name"]: (o["leads"], o["quotes"]) for o in out["by_owner"]} == \
        {"Ravi": (1, 0), "Meena": (0, 1), "Unassigned": (1, 0)}
    assert {k: v["count"] for k, v in out["by_bucket"].items()} == {"needs_attention": 0, "going_cold": 2, "at_risk": 1}


# ---------------------------------------------------------------- the API
T = server.DEFAULT_TENANT


def _h(uid, username, role="user"):
    return {"Authorization": "Bearer " + auth.create_token(uid, username, role)}


ADMIN, MONA, RAVI, MEENA, NISHA = _h("a1", "boss", "admin"), _h("m1", "mona"), _h("s1", "ravi"), _h("s2", "meena"), \
    _h("n1", "nisha")
OTHER = _h("o1", "oc", "admin")


def _role(rid, scope, modules=("leads", "quotes", "tasks")):
    return {"id": rid, "tenant_id": T, "name": rid, "permissions": [
        {"module": m, "view": True, "create": True, "edit": True, "delete": False, "approve": False, "export": False,
         "scope": scope} for m in modules]}


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["going_cold"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    ref = date.fromisoformat(lc.today_iso())
    d = lambda n: ago(n, ref)                    # noqa: E731
    stamp = lambda n: at(n, ref)                 # noqa: E731

    def L(lid, idle, **kw):
        return {**lead(lid, idle), "tenant_id": T, "date": d(idle), "created_at": stamp(idle), **kw}

    async def seed():
        await db.roles.insert_many([_role("mgr", "team"), _role("sales", "own"), _role("tasks-only", "own", ("tasks",))])
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "m1", "tenant_id": T, "username": "mona", "name": "Mona", "role": "user", "role_id": "mgr", "team_id": "t1"},
            {"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user", "role_id": "sales", "team_id": "t1"},
            {"id": "s2", "tenant_id": T, "username": "meena", "name": "Meena", "role": "user", "role_id": "sales", "team_id": "t2"},
            {"id": "n1", "tenant_id": T, "username": "nisha", "name": "Nisha", "role": "user", "role_id": "tasks-only"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.leads.insert_many([
            L("L-ravi", 20, phone="9000000031"),
            L("L-meena", 8, assigned_to="Meena", division="Furniture", divisions=["Furniture", "D&W"], value=30000),
            L("L-un", 4, assigned_to=""),
            L("L-warm", 25, log=[{"at": stamp(1), "kind": "call", "text": "x"}]),
            L("L-booked", 30, follow_up_date=d(-1)),
            L("L-lost", 30, stage="Lost", lost_reason="Price too high", lost_at=stamp(10), value=9000),
            L("L-oldlost", 300, stage="Lost", lost_reason="Budget changed", lost_at=stamp(200)),
            {**L("L-other", 50), "tenant_id": "othercorp"}])
        await db.quotes.insert_many([
            {**quote("Q-ravi", 10), "tenant_id": T, "date": d(10), "created_at": stamp(10), "grand_total": 80000},
            {**quote("Q-lost", 40, by_user="Meena", stage="Lost", lost_reason="Bought from a competitor",
                     lost_at=stamp(5)), "tenant_id": T, "date": d(40)},
            {**quote("Q-other", 40), "tenant_id": "othercorp", "date": d(40)}])
        # Another company's call on the same phone must not warm our lead.
        await db.calls.insert_one({"id": "c1", "tenant_id": "othercorp", "phone": "9000000031", "date": d(0)})
    asyncio.run(seed())
    return TestClient(server.app), db, ref


def _get(c, headers, **params):
    r = c.get("/api/followups/going-cold", headers=headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_queue_for_a_manager_with_filters_totals_and_past_losses(world):
    c, db, ref = world
    out = _get(c, ADMIN)
    assert ids(out) == ["L-ravi", "Q-ravi", "L-meena", "L-un"]
    assert [r["bucket"] for r in out["rows"]] == ["at_risk", "going_cold", "going_cold", "needs_attention"]
    assert out["thresholds"] == ops.COLD_THRESHOLDS and out["labels"]["at_risk"] == "At risk"
    assert out["counts"] == {"total": 4, "leads": 3, "quotes": 1, "value": 10000 + 80000 + 30000 + 10000}
    divs = {x["name"]: (x["count"], x["value"]) for x in out["by_division"]}
    assert divs == {"MAP": (2, 20000), "D&W": (2, 80000), "Furniture": (1, 30000)}
    # Past losses, separately: last 90 days only.
    assert [x["name"] for x in out["lost"]["leads"]] == ["Price too high"]
    assert [x["name"] for x in out["lost"]["quotes"]] == ["Bought from a competitor"] and out["lost"]["days"] == 90

    assert ids(_get(c, ADMIN, division="D&W")) == ["Q-ravi", "L-meena"]            # a multi-division lead counts
    assert ids(_get(c, ADMIN, assigned_to="Meena")) == ["L-meena"]
    shown = by_id(_get(c, ADMIN, include_scheduled="true"))
    assert shown["L-booked"]["scheduled"] is True and shown["L-booked"]["next_follow_up"] == ago(-1, ref)
    assert c.get("/api/followups/going-cold?division=Plumbing", headers=ADMIN).status_code == 400
    assert set(ids(_get(c, OTHER))) == {"L-other", "Q-other"}                     # another company sees only its own


def test_each_person_sees_what_their_role_allows(world):
    c, db, ref = world
    assert set(ids(_get(c, RAVI))) == {"L-ravi", "Q-ravi", "L-un"}           # own, plus unassigned leads
    assert set(ids(_get(c, MEENA))) == {"L-meena", "L-un"}
    assert set(ids(_get(c, MONA))) == {"L-ravi", "Q-ravi", "L-un"}           # her team (Mona, Ravi), not Meena
    ravi = _get(c, RAVI)
    assert [x["name"] for x in ravi["lost"]["leads"]] == ["Price too high"] and ravi["lost"]["quotes"] == []
    assert c.get("/api/followups/going-cold", headers=NISHA).status_code == 403
    assert c.get("/api/followups/going-cold").status_code in (401, 403)


def test_activity_resets_it_but_views_and_other_edits_do_not(world):
    c, db, ref = world
    c.get("/api/leads", headers=ADMIN)                                                     # looking at it
    assert c.put("/api/leads/L-ravi", json={"requirement": "Wall texture, 3 rooms"}, headers=ADMIN).status_code == 200
    assert by_id(_get(c, ADMIN))["L-ravi"]["idle_days"] == 20
    r = c.post("/api/log/lead/L-ravi", json={"text": "Spoke, wants samples", "kind": "call"}, headers=RAVI)
    assert r.status_code == 200, r.text
    assert "L-ravi" not in ids(_get(c, ADMIN))
    assert c.post("/api/quotes/Q-ravi/revise", headers=ADMIN).status_code == 200            # a revised offer
    assert "Q-ravi" not in ids(_get(c, ADMIN))
    asyncio.run(db.tasks.insert_one({"id": "tk", "tenant_id": T, "ref": "L-meena", "ref_type": "lead", "done": True,
                                     "completed_at": at(0, ref), "title": "Follow up"}))
    assert "L-meena" not in ids(_get(c, ADMIN))


def test_booking_a_follow_up_makes_one_task_for_the_owner_and_shows_in_their_planner(world):
    c, db, ref = world
    tomorrow, later = ago(-1, ref), ago(-3, ref)
    # The manager books Ravi's lead twice: still one Follow-up task, and it is Ravi's, not the manager's.
    for when in (tomorrow, later):
        assert c.put("/api/leads/L-ravi", json={"follow_up_date": when}, headers=ADMIN).status_code == 200
    tasks = asyncio.run(db.tasks.find({"ref": "L-ravi", "ref_type": "lead"}, {"_id": 0}).to_list(10))
    assert [(t["assigned_to"], t["due_date"], t["category"]) for t in tasks] == [("Ravi", later, "Follow-up")]
    assert "L-ravi" not in ids(_get(c, ADMIN))
    assert by_id(_get(c, ADMIN, include_scheduled="true"))["L-ravi"]["idle_days"] == 20      # booking isn't contact
    ravi_day = c.get(f"/api/my-day?date={later}", headers=RAVI).json()
    assert any(t.get("ref") == "L-ravi" for t in ravi_day["me"]["tasks"])
    boss_day = c.get(f"/api/my-day?date={later}", headers=ADMIN).json()
    assert not any(t.get("ref") == "L-ravi" for t in boss_day["me"]["tasks"])
    # A quotation's follow-up date: off the queue, onto its owner's planner.
    assert c.put("/api/quotes/Q-ravi", json={"next_follow_up": tomorrow}, headers=ADMIN).status_code == 200
    assert "Q-ravi" not in ids(_get(c, ADMIN))
    assert [q["id"] for q in c.get(f"/api/my-day?date={tomorrow}", headers=RAVI).json()["quote_followups"]] == ["Q-ravi"]


def test_the_daily_planner_shows_my_own_cold_deals_and_creates_nothing(world):
    c, db, ref = world
    count = lambda: asyncio.run(db.tasks.count_documents({}))      # noqa: E731
    before = count()
    for _ in range(3):
        ravi = c.get("/api/my-day", headers=RAVI).json()
    assert count() == before                                          # opening the planner makes no tasks
    assert [r["id"] for r in ravi["going_cold"]["rows"]] == ["L-ravi", "Q-ravi"]          # never the unassigned one
    assert ravi["going_cold"]["count"] == 2 and ravi["stats"]["going_cold"] == 2
    assert ravi["going_cold"]["thresholds"] == ops.COLD_THRESHOLDS
    assert c.get("/api/my-day", headers=ADMIN).json()["going_cold"]["rows"] == []           # the boss owns none
    meena = c.get("/api/my-day", headers=MEENA).json()
    assert [r["id"] for r in meena["going_cold"]["rows"]] == ["L-meena"]


def test_a_company_sets_its_own_steps(world):
    c, db, ref = world
    assert c.get("/api/followups/going-cold/settings", headers=RAVI).json()["thresholds"] == ops.COLD_THRESHOLDS
    new = {"needs_attention": 3, "going_cold": 5, "at_risk": 30}
    assert c.put("/api/followups/going-cold/settings", json={"thresholds": new}, headers=RAVI).status_code == 403
    bad = c.put("/api/followups/going-cold/settings", json={"thresholds": {**new, "at_risk": 4}}, headers=ADMIN)
    assert bad.status_code == 400
    assert c.put("/api/followups/going-cold/settings", json={"thresholds": new}, headers=ADMIN).status_code == 200
    out = by_id(_get(c, ADMIN))
    assert (out["L-ravi"]["bucket"], out["L-meena"]["bucket"]) == ("going_cold", "going_cold")
    assert c.get("/api/followups/going-cold/settings", headers=OTHER).json()["thresholds"] == ops.COLD_THRESHOLDS
