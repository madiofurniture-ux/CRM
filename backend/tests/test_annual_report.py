"""Year-end report (docs/ANNUAL_REPORT.md): annual_report.py and GET /finance/annual-report."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import annual_report as ar  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

# The production role rule (tests/conftest.py): an account with no Role gets nothing.
STRICT_ROLES = True
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ROLES = {"accounts": [grant("cashbook", "view")], "cash-own": [grant("cashbook", "view", scope="own")]}
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
ACCOUNTS = {"id": "u2", "tenant_id": "madio", "name": "Asha", "role": "user", "role_id": "role-accounts",
            "username": "asha"}
SITE = {"id": "u3", "tenant_id": "madio", "name": "Ravi", "role": "user", "role_id": "role-cash-own", "username": "ravi"}
ROLELESS = {"id": "u4", "tenant_id": "madio", "name": "New", "role": "user", "username": "new"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}
TODAY = date(2026, 12, 12)


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["annual"])
    monkeypatch.setattr(server, "_ist_today", lambda: TODAY)


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


route = _route("/api/finance/annual-report", "GET")


# ---- pure rules ----

def test_periods_compare_a_year_in_progress_with_the_same_dates_a_year_earlier():
    p = ar.periods(2026, TODAY)
    assert (p["start"], p["end"], p["prev_start"], p["prev_end"]) == (
        date(2026, 4, 1), TODAY, date(2025, 4, 1), date(2025, 12, 12))
    assert p["to_date"] and p["label"] == "FY 2026-27" and p["prev_label"] == "FY 2025-26"
    # A finished year is set against the whole year before.
    p = ar.periods(2025, TODAY)
    assert (p["end"], p["prev_start"], p["prev_end"], p["to_date"]) == (
        date(2026, 3, 31), date(2024, 4, 1), date(2025, 3, 31), False)
    # 29 February a year back is 28 February.
    assert ar.periods(2023, date(2024, 2, 29))["prev_end"] == date(2023, 2, 28)
    with pytest.raises(ValueError):
        ar.periods(2027, TODAY)
    assert ar.fy_start_year(date(2027, 3, 31)) == 2026 and ar.fy_start_year(date(2026, 4, 1)) == 2026


def test_statement_change_and_hidden_lines():
    rows = ar.compare_statement({"revenue": 100000, "vendor_cost": 60000, "net_profit": None, "salaries": 0},
                                {"revenue": 50000, "vendor_cost": 0, "net_profit": 10000, "salaries": 0})
    by = {r["key"]: r for r in rows}
    assert by["revenue"]["change"] == 50000 and by["revenue"]["change_pct"] == 100.0
    assert by["vendor_cost"]["change_pct"] is None          # nothing last year: no per cent
    assert by["net_profit"]["change"] is None                # hidden in privacy mode
    assert "salaries" not in by                              # neither year has any


def test_named_rows_line_up_by_name():
    out = ar.compare_named([{"name": "Furniture", "revenue": 10}], [{"name": "MAP", "revenue": 4},
                                                                    {"name": "Furniture", "revenue": 6}], ("revenue",))
    assert [r["name"] for r in out] == ["Furniture", "MAP"]
    assert out[0]["revenue"] == {"this_year": 10, "last_year": 6, "change": 4}
    assert out[1]["revenue"] == {"this_year": 0.0, "last_year": 4, "change": -4}


def test_collected_is_net_of_refunds_by_payment_date():
    pays = [{"date": "2026-05-11", "direction": "In", "amount": 50000, "division": "Furniture"},
            {"date": "2026-06-01", "direction": "Refund", "amount": 5000, "division": "Furniture"},
            {"date": "2026-06-02", "direction": "In", "amount": 7000, "division": "MAP"},
            {"date": "2027-01-01", "direction": "In", "amount": 999}]
    assert ar.collected(pays, date(2026, 4, 1), TODAY) == 52000
    assert ar.collected(pays, date(2026, 4, 1), TODAY, "Furniture") == 45000


# ---- route ----

SALES = [{"id": "S1", "date": "2026-05-10", "division": "Furniture", "value": 118000, "tax_total": 18000},
         {"id": "S2", "date": "2025-06-01", "division": "MAP", "value": 50000},
         {"id": "S3", "date": "2026-01-15", "division": "Furniture", "value": 30000}]
POS = [{"id": "PO1", "date": "2026-05-12", "status": "Received", "division": "Furniture", "subtotal": 60000},
       {"id": "PO2", "date": "2025-06-05", "status": "Issued", "division": "MAP", "subtotal": 20000},
       {"id": "PO3", "date": "2026-05-20", "status": "Draft", "division": "Furniture", "subtotal": 99999}]
CASH = [{"id": "C1", "type": "CASH_OUT", "status": "Approved", "category": "Rent", "amount": 10000,
         "approved_at": "2026-07-01T10:00:00+05:30"}]
PAYS = [{"id": "P1", "date": "2026-05-11", "direction": "In", "amount": 50000, "division": "Furniture"},
        {"id": "P2", "date": "2026-06-01", "direction": "Refund", "amount": 5000, "division": "Furniture"},
        {"id": "P3", "date": "2025-06-02", "direction": "In", "amount": 50000, "division": "MAP"}]


async def _seed():
    await server.db.roles.insert_many([{"id": f"role-{k}", "tenant_id": "madio", "name": k, "permissions": v}
                                       for k, v in ROLES.items()])
    for coll, docs in (("sales", SALES), ("purchase_orders", POS), ("cashbook_entries", CASH), ("payments", PAYS)):
        for d in docs:
            await server.db[coll].insert_one(tenancy.stamp(dict(d), coll, ADMIN))
    # Another company's sale stays out.
    await server.db.sales.insert_one(tenancy.stamp({"id": "SX", "date": "2026-05-10", "division": "Furniture",
                                                    "value": 777777}, "sales", OTHER))


def test_route_this_year_to_date_against_last_year():
    async def go():
        await _seed()
        out = await route(mask_other=False, user=ADMIN)
        assert out["label"] == "FY 2026-27" and out["to_date"] and out["prev_end"] == "2025-12-12"
        by = {r["key"]: r for r in out["statement"]}
        assert (by["revenue"]["this_year"], by["revenue"]["last_year"]) == (100000, 50000)   # before GST; S3 is later
        assert (by["vendor_cost"]["this_year"], by["vendor_cost"]["last_year"]) == (60000, 20000)
        assert (by["gross_profit"]["this_year"], by["gross_profit"]["last_year"]) == (40000, 30000)
        assert by["overheads"]["this_year"] == 10000
        assert (by["net_profit"]["this_year"], by["net_profit"]["last_year"]) == (30000, 30000)
        assert by["net_profit"]["change"] == 0
        assert out["collected"] == {"this_year": 45000, "last_year": 50000, "change": -5000}
        assert [d["name"] for d in out["by_division"]] == ["Furniture", "MAP"]
        assert out["years"][0] == {"fy": 2026, "label": "FY 2026-27"} and len(out["months"]) == 9
        # A finished year counts the January sale, against the whole year before.
        out = await route(fy=2025, mask_other=False, user=ADMIN)
        by = {r["key"]: r for r in out["statement"]}
        assert (by["revenue"]["this_year"], by["revenue"]["last_year"]) == (80000, 0)
        assert out["prev_label"] == "FY 2024-25" and len(out["months"]) == 12
        # One division.
        out = await route(division="MAP", mask_other=False, user=ADMIN)
        by = {r["key"]: r for r in out["statement"]}
        assert (by["revenue"]["this_year"], by["revenue"]["last_year"]) == (0, 50000)
        assert out["collected"]["last_year"] == 50000
    run(go())


def test_route_privacy_mode_hides_spend_and_profit():
    async def go():
        await _seed()
        out = await route(user=ADMIN)
        by = {r["key"]: r for r in out["statement"]}
        assert by["revenue"]["this_year"] == 100000
        assert by["overheads"]["this_year"] is None and by["net_profit"]["change"] is None
        assert by["gross_profit"]["this_year"] is None and out["overheads_by_category"] == []
        assert out["masked"] is True
    run(go())


def test_route_access_and_bad_input():
    async def go():
        await _seed()
        for who in (SITE, ROLELESS):
            with pytest.raises(HTTPException) as e:
                await route(user=who)
            assert e.value.status_code == 403
        out = await route(mask_other=False, user=ACCOUNTS)
        assert {r["key"]: r for r in out["statement"]}["revenue"]["this_year"] == 100000
        for kwargs in ({"fy": 2027}, {"division": "Cars"}):
            with pytest.raises(HTTPException) as e:
                await route(user=ADMIN, **kwargs)
            assert e.value.status_code == 400
    run(go())
