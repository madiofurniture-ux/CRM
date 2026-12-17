"""Home overview (docs/HOME_OVERVIEW.md): the month from visitor to payment, four money totals and rule cards, each
part only for those who may open it. "We owe vendors" is purchase cost: landing-price access only (owner, Dec 16 2026)."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import home_overview as ho  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

TODAY = date(2026, 12, 17)
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
REP = {"id": "u2", "tenant_id": "madio", "name": "Ravi", "role": "user", "role_id": "role-rep", "username": "ravi",
       "special_access": []}


# ---------- pure rules ----------

def test_month_bounds_compare_the_same_days_last_month():
    start, end, ps, pe = ho.month_bounds(date(2026, 3, 31))
    assert (start, end, ps, pe) == (date(2026, 3, 1), date(2026, 3, 31), date(2026, 2, 1), date(2026, 2, 28))


def test_funnel_counts_this_month_and_names_the_biggest_drop():
    start, end, _, _ = ho.month_bounds(TODAY)
    visitors = [{"date": "2026-12-02"}] * 10 + [{"date": "2026-11-30"}]
    leads = [{"date": "2026-12-03"}] * 8
    quotes = [{"date": "2026-12-04"}] * 6
    sales = [{"date": "2026-12-05", "value": 100, "balance": 0, "delivery_status": "Delivered"},
             {"date": "2026-12-06", "value": 100, "balance": 50},
             {"date": "2026-12-07", "value": 100, "balance": 0, "stage": "Cancelled"}]
    out = ho.funnel(visitors=visitors, leads=leads, quotes=quotes, sales=sales, start=start, end=end)
    assert [(s["id"], s["value"]) for s in out["steps"]] == [
        ("visitors", 10), ("leads", 8), ("quotes", 6), ("orders", 2), ("delivered", 1), ("paid", 1)]
    assert out["biggest_drop"]["from"] == "Quotations" and out["biggest_drop"]["to"] == "Sales orders"


def test_a_quotation_brings_its_earlier_lead_and_walk_in_into_the_month():
    start, end, _, _ = ho.month_bounds(TODAY)
    visitors = [{"id": "v1", "date": "2026-12-02"}]
    older_visitors = [{"id": "v0", "date": "2026-11-20"}]
    leads = [{"id": "l1", "date": "2026-12-03", "visitor_id": "v1"}]
    older_leads = [{"id": "l0", "date": "2026-11-21", "visitor_id": "v0"},
                   {"id": "l9", "date": "2026-11-22", "customer_id": "c9"},
                   {"id": "l8", "date": "2026-11-23", "phone": "+91 98480 12345"}]
    quotes = [{"date": "2026-12-04", "lead_id": "l1"}, {"date": "2026-12-05", "lead_id": "l0"},
              {"date": "2026-12-06", "customer_id": "c9"}, {"date": "2026-12-07", "phone": "9848012345"},
              {"date": "2026-12-08"}]
    out = ho.funnel(visitors=visitors, leads=leads, quotes=quotes, sales=None, start=start, end=end,
                    older_leads=older_leads, older_visitors=older_visitors)
    steps = {s["id"]: s for s in out["steps"]}
    assert steps["visitors"]["value"] == 2                  # v1, and v0 behind the November lead l0
    assert steps["leads"]["value"] == 4 and steps["leads"]["from_earlier"] == 3
    assert steps["quotes"]["value"] == 5 and steps["quotes"]["no_lead"] == 1
    assert steps["leads"]["value"] + steps["quotes"]["no_lead"] >= steps["quotes"]["value"]


def test_a_source_the_caller_cannot_open_is_left_out_not_zero():
    start, end, _, _ = ho.month_bounds(TODAY)
    out = ho.funnel(visitors=None, leads=[], quotes=None, sales=None, start=start, end=end)
    assert [s["id"] for s in out["steps"]] == ["leads"]


def test_booked_compares_with_the_same_days_last_month():
    start, end, ps, pe = ho.month_bounds(TODAY)
    sales = [{"date": "2026-12-01", "value": 300}, {"date": "2026-11-10", "value": 200},
             {"date": "2026-11-25", "value": 999}]          # after Nov 17: not the same days
    out = ho.booked(sales, start=start, end=end, prev_start=ps, prev_end=pe)
    assert out == {"value": 300, "orders": 1, "previous": 200, "change_pct": 50.0}


def test_customers_owe_and_the_late_part():
    out = ho.customers_owe([{"date": "2026-10-01", "balance": 500}, {"date": "2026-12-10", "balance": 200},
                            {"date": "2026-10-01", "balance": 900, "status": "Cancelled"}], today=TODAY)
    assert out == {"value": 700, "orders": 2, "late": 500, "late_days": 30}


def test_vendor_risk_shows_codes_only_and_skips_ready_orders():
    orders = [{"id": "m1", "order_code": "MO-1", "vendor_code": "V07", "vendor_name": "Secret Mills", "actual_amount": 9,
               "status": "Confirmed", "promised_date": "2026-12-20"},
              {"id": "m2", "order_code": "MO-2", "status": "Ready", "promised_date": "2026-12-19"},
              {"id": "m3", "order_code": "MO-3", "status": "Quoted", "promised_date": "2027-02-01"}]
    rows = ho.vendor_risks(orders, today=TODAY)
    assert [r["order_code"] for r in rows] == ["MO-1"] and rows[0]["days_left"] == 3
    assert "vendor_name" not in rows[0] and "actual_amount" not in rows[0]


def test_keen_quotes_count_opens_in_the_last_seven_days():
    quotes = [{"id": "q1", "quote_no": "MAP-1", "stage": "Sent", "grand_total": 640000},
              {"id": "q2", "quote_no": "AF-2", "stage": "Won", "grand_total": 1}]
    shares = [{"quote_id": "q1", "opens": ["2026-12-15T10:00", "2026-12-16T10:00", "2026-12-17T09:00", "2026-11-01T00:00"]},
              {"quote_id": "q2", "opens": ["2026-12-16T10:00"] * 5}]
    rows = ho.keen_quotes(quotes, shares, today=TODAY)
    assert [(r["quote_no"], r["opens"]) for r in rows] == [("MAP-1", 3)]


def test_attention_cards_only_for_rules_with_something_to_show():
    cards = ho.attention(cold=[{"kind": "quote", "id": "q", "ref": "AF-9", "name": "X", "value": 1_200_000,
                                "idle_days": 9}], risks=[], keen=None)
    assert [c["id"] for c in cards] == ["cold"]
    assert ho.cold_quotes([{"kind": "quote", "value": 900_000, "idle_days": 30},
                           {"kind": "lead", "value": 5_000_000, "idle_days": 30},
                           {"kind": "quote", "value": 1_500_000, "idle_days": 3}]) == []


# ---------- the route ----------

@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["homeov"])
    monkeypatch.setattr(server, "_ist_today", lambda: TODAY)


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


overview = _route("/api/home/overview", "GET")


async def _seed():
    db = server.db
    await db.roles.insert_one({"id": "role-rep", "tenant_id": "madio", "name": "rep",
                               "permissions": [grant("leads", "view", scope="own"), grant("quotes", "view", scope="own"),
                                               grant("sales", "view", scope="own")]})
    for coll, doc in (("visitors", {"id": "v1", "date": "2026-12-02", "attend_person": "Ravi"}),
                      ("leads", {"id": "l1", "date": "2026-12-03", "assigned_to": "Ravi"}),
                      ("leads", {"id": "l2", "date": "2026-12-03", "assigned_to": "Someone else"}),
                      ("sales", {"id": "s1", "date": "2026-12-05", "by_user": "Ravi", "value": 100000, "balance": 40000}),
                      ("sales", {"id": "s2", "date": "2026-12-06", "by_user": "Someone else", "value": 900000,
                                 "balance": 0})):
        await db[coll].insert_one(tenancy.stamp(dict(doc), coll, ADMIN))


def test_a_rep_sees_their_own_month_and_no_company_money():
    run(_seed())
    out = run(overview(division="", user=REP))
    steps = {s["id"]: s["value"] for s in out["funnel"]["steps"]}
    assert "visitors" not in steps                     # no Visitors access: left out
    assert steps["leads"] == 1 and steps["orders"] == 1
    assert out["money"]["booked"]["value"] == 100000
    for hidden in ("customers_owe", "vendors_owed", "commissions"):
        assert hidden not in out["money"]


def test_admin_sees_the_whole_company_and_what_we_owe_vendors():
    run(_seed())
    out = run(overview(division="", user=ADMIN))
    steps = {s["id"]: s["value"] for s in out["funnel"]["steps"]}
    assert steps["visitors"] == 1 and steps["leads"] == 2 and steps["orders"] == 2
    assert out["money"]["customers_owe"]["value"] == 40000
    assert "vendors_owed" in out["money"]


def test_unknown_division_is_refused():
    with pytest.raises(server.HTTPException):
        run(overview(division="Shoes", user=ADMIN))


def test_eway_card_for_bills_running_out_on_undelivered_goods():
    bills = [
        {"ewb_no": "331000000001", "doc_no": "MF/26-27/0101", "customer": "ZZ Latha", "status": "Generated",
         "division": "Furniture", "expiry": {"state": "Expiring soon", "hours_left": 5.2, "can_extend": True}},
        {"ewb_no": "331000000002", "doc_no": "DC-12", "customer": "ZZ Ravi", "status": "Generated",
         "division": "Furniture", "expiry": {"state": "Expired", "hours_left": -3.0, "can_extend": True}},
        # Delivered, still valid, cancelled or drafted: nothing to flag.
        {"ewb_no": "331000000003", "status": "Generated", "expiry": {"state": "Delivered", "hours_left": -30}},
        {"ewb_no": "331000000004", "status": "Generated", "expiry": {"state": "Valid", "hours_left": 40}},
        {"ewb_no": "331000000005", "status": "Cancelled", "expiry": {"state": "Expired", "hours_left": -2}},
        {"ewb_no": "", "status": "Draft"},
    ]
    alerts = ho.eway_alerts(bills)
    assert [a["ewb_no"] for a in alerts] == ["331000000002", "331000000001"]
    assert ho.eway_alerts(bills, division="MAP") == []
    cards = ho.attention(cold=None, risks=None, keen=None, eway=alerts)
    assert [c["id"] for c in cards] == ["eway"]
    card = cards[0]
    assert card["tone"] == "negative" and card["count"] == 2 and "ran out 3 hours ago" in card["title"]
    assert card["to"] == "/eway-bills?q=331000000002" and card["action"] == "Extend on the portal"
    assert "₹" not in str(card)
    assert ho.attention(cold=None, risks=None, keen=None, eway=None) == []


def test_route_counts_the_earlier_lead_behind_a_quotation():
    async def go():
        await _seed()
        db = server.db
        await db.leads.insert_one(tenancy.stamp({"id": "l0", "date": "2026-11-20", "assigned_to": "Ravi",
                                                 "visitor_id": "v0"}, "leads", ADMIN))
        await db.visitors.insert_one(tenancy.stamp({"id": "v0", "date": "2026-11-19", "attend_person": "Ravi"},
                                                   "visitors", ADMIN))
        for q in ({"id": "q1", "date": "2026-12-04", "lead_id": "l0", "by_user": "Ravi"},
                  {"id": "q2", "date": "2026-12-05", "by_user": "Ravi"}):
            await db.quotes.insert_one(tenancy.stamp(dict(q), "quotes", ADMIN))
        out = await overview(division="", user=ADMIN)
        steps = {s["id"]: s for s in out["funnel"]["steps"]}
        assert steps["visitors"]["value"] == 2 and steps["leads"]["value"] == 3
        assert steps["leads"]["from_earlier"] == 1
        assert steps["quotes"]["value"] == 2 and steps["quotes"]["no_lead"] == 1
    run(go())
