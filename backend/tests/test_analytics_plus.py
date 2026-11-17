"""Analytics hub, second set: Overview, Follow-ups, Collections, Expenses, Projects. Numbers are worked by hand."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analytics_plus as ap  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

D = date.fromisoformat
S, E, TODAY = D("2026-09-01"), D("2026-09-30"), D("2026-09-30")
ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
REP = {"id": "u2", "tenant_id": "acme", "name": "Kiran", "role": "user", "role_id": "r-sales"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin"}


def k(out):
    return {x["key"]: x["value"] for x in out["kpis"]}


SALES = [{"id": "s1", "date": "2026-09-05", "value": 1000, "paid": 400, "balance": 600, "customer": "ZZ A", "division": "Furniture"},
         {"id": "s2", "date": "2026-09-10", "value": 500, "paid": 500, "balance": 0, "customer": "ZZ B", "division": "MAP"},
         {"id": "s3", "date": "2026-07-01", "value": 800, "paid": 0, "balance": 800, "customer": "ZZ A", "division": "Furniture"},
         {"id": "s4", "date": "2026-09-12", "value": 9999, "paid": 0, "balance": 9999, "customer": "ZZ C", "status": "Cancelled"}]
PAYMENTS = [{"date": "2026-09-05", "amount": 400, "direction": "In", "mode": "UPI", "kind": "Advance", "division": "Furniture", "received_by": "Kiran"},
            {"date": "2026-09-10", "amount": 500, "direction": "In", "mode": "Bank", "kind": "Final", "division": "MAP", "received_by": "Priya"},
            {"date": "2026-09-11", "amount": 100, "direction": "Refund", "mode": "Bank", "kind": "Refund", "division": "MAP", "received_by": "Priya"},
            {"date": "2026-09-12", "amount": 700, "direction": "Out", "mode": "Bank", "division": "Furniture"}]


def test_receipts_count_in_less_refunds_and_never_money_out():
    assert [ap.receipt_amount(p) for p in PAYMENTS] == [400, 500, -100, 0]


def test_collections_totals_aging_and_a_cancelled_order_is_not_owed():
    out = ap.collections_summary(PAYMENTS, SALES, S, E, today=TODAY)
    v = k(out)
    assert v["collected"] == 800 and v["receipts"] == 2 and v["avg_receipt"] == 450
    assert v["outstanding"] == 1400 and v["customers_owing"] == 1          # ZZ A: 600 + 800; the cancelled 9,999 is not owed
    assert v["paid_share"] == 60.0                                        # 900 paid of 1,500 ordered in September
    aging = {r["name"]: r["value"] for r in out["tables"]["outstanding_aging"]}
    assert aging["0–30 days"] == 600 and aging["Over 90 days"] == 800
    assert out["tables"]["top_outstanding"][0] == {"name": "ZZ A", "value": 1400, "orders": 2, "oldest_days": 91}
    assert {r["name"]: r["value"] for r in out["tables"]["by_mode"]} == {"Bank": 500, "UPI": 400}
    assert ap.collections_summary(PAYMENTS, SALES, S, E, today=TODAY, division="MAP")["kpis"][0]["value"] == 400


def test_overview_funnel_and_a_caller_without_spending_sees_none_of_it():
    visitors = [{"date": "2026-09-02"}] * 5
    leads = [{"date": "2026-09-03"}] * 3
    quotes = [{"date": "2026-09-04"}] * 2
    spend = [{"date": D("2026-09-06"), "amount": 300, "category": "Material", "kind": "project", "project_id": "p", "project": "P-1",
              "division": "Furniture", "wallet": "W", "remark": ""}]
    out = ap.overview(visitors, leads, quotes, SALES, PAYMENTS, spend, S, E)
    assert [(f["name"], f["value"]) for f in out["tables"]["funnel"]] == [
        ("Walk-ins", 5), ("Leads", 3), ("Quotations", 2), ("Orders", 2), ("Fully paid", 1)]
    assert out["tables"]["steps"][0]["rate"] == 60.0
    v = k(out)
    assert v["revenue"] == 1500 and v["collected"] == 800 and v["spent"] == 300 and v["net_cash"] == 500
    assert sum(r["spent"] for r in out["series"]["trend"]) == 300
    blind = ap.overview(visitors, leads, quotes, SALES, PAYMENTS, None, S, E)
    assert "spent" not in k(blind) and "spent" not in blind["series"]["trend"][0] and blind["has_spend"] is False


def test_spend_rows_follow_the_company_pnl_rules():
    entries = [{"type": "CASH_OUT", "status": "Approved", "amount": 1000, "category": "Material", "approved_at": "2026-09-03", "cashbook_id": "b1"},
               {"type": "CASH_OUT", "status": "Approved", "amount": 500, "category": "Vendor payment", "approved_at": "2026-09-03", "pnl_exclude": True},
               {"type": "CASH_OUT", "status": "Pending", "amount": 700, "category": "Food", "approved_at": "2026-09-03"},
               {"type": "CASH_IN", "status": "Approved", "amount": 900, "category": "Top-up", "approved_at": "2026-09-03"},
               {"type": "CASH_OUT", "status": "Approved", "amount": 250, "category": "Vendor payment", "approved_at": "2026-09-04"}]
    petty = [{"kind": "Out", "status": "Approved", "amount": 80, "category": "Food", "date": "2026-09-05", "description": "tea"},
             {"kind": "Out", "status": "Rejected", "amount": 99, "category": "Food", "date": "2026-09-05"}]
    rows = ap.spend_rows(entries, petty, {"b1": "p1"}, {"p1": {"project_no": "P-1", "division": "MAP"}}, {"b1": "Site wallet"})
    assert sorted((r["category"], r["amount"], r["kind"]) for r in rows) == [
        ("Food", 80, "overhead"), ("Material", 1000, "project"), ("Vendor payment", 250, "vendor")]
    out = ap.expenses_summary(rows, S, E)
    assert k(out)["spent"] == 1330 and k(out)["project_spend"] == 1000 and k(out)["overhead_spend"] == 80
    assert out["tables"]["by_category"][0]["name"] == "Material" and out["tables"]["by_category"][0]["share"] == 75.2
    assert out["tables"]["by_project"] == [{"name": "P-1", "value": 1000}]
    assert out["tables"]["by_wallet"][0] == {"name": "Site wallet", "value": 1000}
    assert ap.expenses_summary(rows, S, E, division="MAP")["kpis"][0]["value"] == 1000


STAGES = [{"key": "new", "label": "New"}, {"key": "won", "label": "Won", "terminal": True, "won": True},
          {"key": "lost", "label": "Lost", "terminal": True}]


def test_followups_on_time_late_overdue_and_leads_with_nothing_planned():
    tasks = [{"category": "Follow-up", "due_date": "2026-09-05", "done": True, "completed_at": "2026-09-05T10:00:00Z", "assigned_to": "Kiran", "title": "a"},
             {"category": "Follow-up", "due_date": "2026-09-06", "done": True, "completed_at": "2026-09-09T10:00:00Z", "assigned_to": "Kiran", "title": "b"},
             {"category": "Follow-up", "due_date": "2026-09-20", "done": False, "assigned_to": "Kiran", "title": "c", "priority": "High"},
             {"ref_type": "lead", "due_date": "2026-09-30", "done": False, "assigned_to": "Priya", "title": "d"},
             {"category": "General", "due_date": "2026-09-05", "done": False, "assigned_to": "Kiran", "title": "not a follow-up"},
             {"category": "Follow-up", "due_date": "2026-10-03", "done": False, "assigned_to": "Kiran", "title": "later"}]
    leads = [{"name": "ZZ L1", "stage": "New", "date": "2026-08-01", "assigned_to": "Kiran", "follow_up_date": ""},
             {"name": "ZZ L2", "stage": "New", "date": "2026-09-01", "assigned_to": "Kiran", "follow_up_date": "2026-09-20"},
             {"name": "ZZ L3", "stage": "New", "date": "2026-09-01", "assigned_to": "Kiran", "follow_up_date": "2026-10-20"},
             {"name": "ZZ L4", "stage": "Won", "date": "2026-09-01", "assigned_to": "Kiran"}]
    out = ap.followups_summary(tasks, leads, STAGES, S, E, today=TODAY)
    v = k(out)
    assert v["due"] == 4 and v["overdue"] == 1 and v["due_today"] == 1 and v["next_7"] == 1
    assert v["on_time_rate"] == 33.3        # 1 on time of the 3 decided (1 late, 1 overdue); the one due today is not missed yet
    kiran = next(r for r in out["tables"]["by_owner"] if r["name"] == "Kiran")
    assert (kiran["due"], kiran["on_time"], kiran["late"], kiran["overdue"]) == (3, 1, 1, 1)
    assert out["tables"]["overdue"][0]["days_late"] == 10
    assert {r["name"]: r["value"] for r in out["tables"]["overdue_aging"]}["8–14 days"] == 1
    assert [r["name"] for r in out["tables"]["leads_without_next"]] == ["ZZ L1", "ZZ L2"]
    assert out["tables"]["open_leads"] == 3


def test_projects_snapshot_value_balance_and_what_needs_attention():
    projects = [{"project_no": "P-1", "customer": "ZZ A", "stage": "Execution", "target_date": "2026-09-20", "sale_id": "s1", "division": "Furniture"},
                {"project_no": "P-2", "customer": "ZZ B", "stage": "Review", "target_date": "2026-12-01", "sale_id": "s2", "division": "MAP"},
                {"project_no": "P-3", "customer": "ZZ C", "stage": "Completed", "target_date": "2026-01-01", "sale_id": "s3", "division": "Furniture"}]
    out = ap.projects_summary(projects, SALES, today=TODAY)
    v = k(out)
    assert (v["active"], v["overdue"], v["value"], v["balance"]) == (2, 1, 1500, 600)
    assert [r["project_no"] for r in out["tables"]["attention"]] == ["P-1"]
    assert out["tables"]["attention"][0]["days_late"] == 10


@pytest.fixture()
def db(monkeypatch):
    d = AsyncMongoMockClient()["analytics_plus"]
    monkeypatch.setattr(server, "db", d)
    return d


def seed(db, coll, docs, user=ADMIN):
    async def go():
        for x in docs:
            await db[coll].insert_one(tenancy.stamp(dict(x), coll, user))
    asyncio.run(go())


def test_routes_scope_gate_and_keep_companies_apart(db, monkeypatch):
    seed(db, "sales", [{"id": "s1", "date": "2026-09-10", "value": 1000, "balance": 100, "by_user": "Kiran"},
                       {"id": "s2", "date": "2026-09-10", "value": 5000, "balance": 500, "by_user": "Priya"}])
    seed(db, "sales", [{"id": "s9", "date": "2026-09-10", "value": 99999, "balance": 1, "by_user": "Kiran"}], OTHER)
    seed(db, "payments", [{"date": "2026-09-10", "amount": 300, "direction": "In", "received_by": "Kiran"},
                          {"date": "2026-09-10", "amount": 700, "direction": "In", "received_by": "Priya"}])
    seed(db, "cashbooks", [{"id": "b1", "name": "Site wallet"}])
    seed(db, "cashbook_entries", [{"type": "CASH_OUT", "status": "Approved", "amount": 250, "category": "Material",
                                   "approved_at": "2026-09-10", "cashbook_id": "b1"}])
    seed(db, "tasks", [{"title": "mine", "category": "Follow-up", "due_date": "2026-09-05", "assigned_to": "Kiran", "done": False},
                       {"title": "theirs", "category": "Follow-up", "due_date": "2026-09-05", "assigned_to": "Priya", "done": False}])
    roles = [{"id": "r-sales", "permissions": [{"module": "analytics", "view": True, "scope": "own"}]}]

    async def roles_for(user):
        return roles

    async def no_team(user):
        return [user["name"]]
    monkeypatch.setattr(server, "_roles_for", roles_for)
    monkeypatch.setattr(server, "_team_member_names", no_team)

    async def go():
        hub = lambda tab, user: server.analytics_hub(tab, start="2026-09-01", end="2026-09-30", user=user)    # noqa: E731
        a = await hub("overview", ADMIN)
        assert a["scope"] == "all" and k(a)["revenue"] == 6000 and k(a)["collected"] == 1000 and k(a)["spent"] == 250
        r = await hub("overview", REP)
        assert r["scope"] == "mine" and k(r)["revenue"] == 1000 and k(r)["collected"] == 300 and "spent" not in k(r)
        c = await hub("collections", REP)
        assert k(c)["collected"] == 300 and k(c)["outstanding"] == 100
        e = await hub("expenses", ADMIN)
        assert k(e)["spent"] == 250 and e["tables"]["by_wallet"][0]["name"] == "Site wallet"
        with pytest.raises(HTTPException) as err:
            await hub("expenses", REP)
        assert err.value.status_code == 403
        f = await hub("followups", REP)
        assert [x["title"] for x in f["tables"]["overdue"]] == ["mine"]
        assert len((await hub("followups", ADMIN))["tables"]["overdue"]) == 2
        assert k(await hub("collections", OTHER))["collected"] == 0                # another company sees none of it
        assert k(await hub("projects", REP))["active"] == 0
    asyncio.run(go())
