"""Bank / cash payment split on a sales order (docs/PAYMENT_SPLIT.md): payment_split.py and its routes."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import payment_split as ps  # noqa: E402
import permissions as perm  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
# The accountant given the "Landing prices and cash" permission set (the split is no longer the account type's own).
ACCOUNTANT = {"id": "u2", "tenant_id": "madio", "name": "Accounts", "role": "accountant", "username": "acc",
              "special_access": ["split_payments", "view_cash", "view_cost"]}
PLAIN_ACCOUNTANT = {"id": "u4", "tenant_id": "madio", "name": "Accounts 2", "role": "accountant", "username": "acc2"}
STAFF = {"id": "u3", "tenant_id": "madio", "name": "Ravi", "role": "staff", "username": "ravi"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["split"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


get_s = _route("/api/sales/{sale_id}/payment-split", "GET")
put_s = _route("/api/sales/{sale_id}/payment-split", "PUT")
del_s = _route("/api/sales/{sale_id}/payment-split", "DELETE")


async def _seed(value=590000, paid=0, payments=()):
    sale = {"id": "S1", "sale_no": "SO-001", "customer": "Rao", "date": "2026-12-01", "value": value,
            "tax_total": 90000, "paid": paid, "balance": value - paid, "status": "PENDING", "by_user": "Admin"}
    await server.db.sales.insert_one(tenancy.stamp(sale, "sales", ADMIN))
    for i, p in enumerate(payments):
        await server.db.payments.insert_one(tenancy.stamp({"id": f"P{i}", "against_sale_id": "S1", "direction": "In",
                                                           **p}, "payments", ADMIN))


# ---- rules ----

def test_modes_and_received():
    assert ps.leg_of("Other") == "cash" and ps.leg_of("Cash") == "cash"
    assert ps.leg_of("Bank") == ps.leg_of("UPI") == ps.leg_of("Cheque") == "bank"
    got = ps.received([{"amount": 100000, "mode": "Bank"}, {"amount": 50000, "mode": "Other"},
                       {"amount": 10000, "mode": "Other", "direction": "Refund"}])
    assert got == {"bank": 100000, "cash": 40000}


def test_plan_must_add_up_to_the_full_value():
    assert ps.clean_plan(500000, 90000, 590000) == {"bank": 500000, "cash": 90000}
    assert ps.clean_plan("590000", 0, 590000) == {"bank": 590000, "cash": 0}
    with pytest.raises(ValueError, match="full order value"):
        ps.clean_plan(500000, 0, 590000)                  # would leave part of the order outside the split
    with pytest.raises(ValueError, match="negative"):
        ps.clean_plan(600000, -10000, 590000)
    with pytest.raises(ValueError, match="no value"):
        ps.clean_plan(0, 0, 0)


def test_inr_groups_indian_style():
    assert ps.inr(590000) == "₹5,90,000"
    assert ps.inr(12345678.5) == "₹1,23,45,678.50"
    assert ps.inr(999) == "₹999"


def test_summary_tracks_each_part_and_flags_269st():
    sale = {"value": 590000, "balance": 290000, "status": "PARTIAL",
            "payment_split": {"bank": 350000, "cash": 240000}}
    out = ps.summary(sale, [{"amount": 300000, "mode": "Bank"}])
    assert out["legs"]["bank"] == {"planned": 350000, "received": 300000, "due": 50000, "over": 0}
    assert out["legs"]["cash"]["due"] == 240000
    assert out["balance"] == 290000 and out["status"] == "PARTIAL"
    assert any("269ST" in w for w in out["warnings"])          # planned cash of ₹2.4 lakh

    small = ps.summary({"value": 590000, "payment_split": {"bank": 500000, "cash": 90000}},
                       [{"amount": 100000, "mode": "Other"}])
    assert any("more than the cash part" in w for w in small["warnings"])
    assert not any("269ST" in w for w in small["warnings"])


def test_summary_notices_a_changed_order_value():
    out = ps.summary({"value": 600000, "payment_split": {"bank": 500000, "cash": 90000}}, [])
    assert any("Set the split again" in w for w in out["warnings"])


def test_summary_without_a_plan_still_shows_receipts_by_mode():
    out = ps.summary({"value": 100000}, [{"amount": 250000, "mode": "Other"}])
    assert out["plan"] is None and out["legs"]["cash"]["received"] == 250000
    assert any("269ST" in w for w in out["warnings"])


def test_only_owner_and_accountant_hold_the_permission():
    assert perm.has_special(ADMIN, "split_payments")
    assert perm.has_special(ACCOUNTANT, "split_payments")
    assert not perm.has_special(PLAIN_ACCOUNTANT, "split_payments")
    assert not perm.has_special(STAFF, "split_payments")


# ---- routes ----

def test_set_read_and_clear_a_split():
    run(_seed(payments=[{"amount": 200000, "mode": "Bank", "utr": "UTR1"}]))
    view = run(put_s("S1", server.PaymentSplitIn(bank=500000, cash=90000), user=ACCOUNTANT))
    assert view["plan"]["bank"] == 500000 and view["plan"]["set_by"] == "Accounts"
    assert view["legs"]["bank"]["due"] == 300000 and view["can_edit"]
    stored = run(server.db.sales.find_one({"id": "S1"}))
    assert stored["payment_split"]["cash"] == 90000 and stored["value"] == 590000     # value untouched
    view = run(del_s("S1", user=ADMIN))
    assert view["plan"] is None
    assert "payment_split" not in run(server.db.sales.find_one({"id": "S1"}))


def test_split_that_misses_the_value_is_refused():
    run(_seed())
    with pytest.raises(HTTPException) as e:
        run(put_s("S1", server.PaymentSplitIn(bank=400000, cash=90000), user=ADMIN))
    assert e.value.status_code == 422


def test_staff_cannot_set_a_split():
    run(_seed())
    with pytest.raises(HTTPException) as e:
        run(put_s("S1", server.PaymentSplitIn(bank=590000, cash=0), user=STAFF))
    assert e.value.status_code == 403


def test_another_company_gets_not_found():
    run(_seed())
    with pytest.raises(HTTPException) as e:
        run(put_s("S1", server.PaymentSplitIn(bank=590000, cash=0), user=OTHER))
    assert e.value.status_code == 404


def test_ordinary_sale_edit_cannot_write_the_split():
    run(_seed())
    doc = {"payment_split": {"bank": 1, "cash": 0}, "remarks": "x"}
    existing = run(server.db.sales.find_one({"id": "S1"}, {"_id": 0}))
    run(server.normalize_sale(doc, existing, ADMIN))
    assert "payment_split" not in doc


def test_cash_receipt_warning_at_two_lakh():
    run(_seed(payments=[{"amount": 150000, "mode": "Other"}, {"amount": 60000, "mode": "Other"}]))
    w = run(server._cash_receipt_warnings({"against_sale_id": "S1", "mode": "Other", "direction": "In",
                                           "amount": 60000}, ADMIN))
    assert w and "269ST" in w[0] and "Section 186 of the Income-tax Act, 2025" in w[0]
    assert run(server._cash_receipt_warnings({"against_sale_id": "S1", "mode": "Bank", "direction": "In",
                                              "amount": 60000}, ADMIN)) == []


def test_cash_from_one_customer_in_a_day_is_added_up_across_orders():
    run(_seed())
    for i, (sale, amt) in enumerate((("S1", 120000), ("S2", 90000))):
        run(server.db.payments.insert_one(tenancy.stamp({"id": f"D{i}", "against_sale_id": sale, "customer_id": "C1",
                                                          "date": "2026-12-12", "direction": "In", "mode": "Other",
                                                          "amount": amt}, "payments", ADMIN)))
    w = run(server._cash_receipt_warnings({"against_sale_id": "S2", "customer_id": "C1", "date": "2026-12-12",
                                           "mode": "Other", "direction": "In", "amount": 90000}, ADMIN))
    assert w and "in a day" in w[0] and "₹2,10,000" in w[0]
    # a different day stays under the limit
    assert run(server._cash_receipt_warnings({"against_sale_id": "S2", "customer_id": "C1", "date": "2026-12-13",
                                              "mode": "Other", "direction": "In", "amount": 90000}, ADMIN)) == []


def test_daily_cash_warning_rule():
    assert ps.daily_cash_warning(199999.99, "2026-12-12") is None
    assert "Section 186" in ps.daily_cash_warning(200000, "2026-12-12")
