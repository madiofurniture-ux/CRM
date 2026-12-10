"""Payment allocations (docs/DATA_MODEL_FIXES.md "Payment allocations"): a receipt placed on invoices, split over
several, outstanding = total − credit notes − what is placed (plus the order's unplaced money, oldest invoice first).
Synthetic data only."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pymongo.errors import DuplicateKeyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import allocations as alloc  # noqa: E402
import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
OTHER_T = "zz-other-co"
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "other", "admin")}
CLERK = {"Authorization": "Bearer " + auth.create_token("u1", "clerk", "user")}


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["payment_allocations"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "o1", "tenant_id": OTHER_T, "username": "other", "name": "Other Boss", "role": "admin"},
        {"id": "u1", "tenant_id": T, "username": "clerk", "name": "Clerk", "role": "user"},
    ]))
    run(db.customers.insert_many([{"id": cid, "tenant_id": T, "name": "ZZ Buyer", "phone": "9000000081"}
                                  for cid in ("C1", "C9")]))
    run(server.ensure_integrity_indexes())
    return TestClient(server.app), db


def _order(db, sid="S1", paid=0, invoices=((("I1", 1000, "2026-12-01"), ("I2", 600, "2026-12-03"))), tenant=T,
           customer="C1"):
    run(db.sales.insert_one({"id": sid, "tenant_id": tenant, "sale_no": f"SO-{sid}", "customer": "ZZ Buyer",
                             "customer_id": customer, "division": "D&W", "value": 1600, "paid": paid,
                             "balance": 1600 - paid, "status": "Confirmed", "date": "2026-12-01"}))
    for iid, total, day in invoices:
        run(db.invoices.insert_one({"id": iid, "tenant_id": tenant, "invoice_no": f"INV-{iid}", "sale_id": sid,
                                    "customer_id": customer, "division": "D&W", "total": total, "paid": 0,
                                    "balance": total, "status": "Sent", "date": day}))


def _inv(db, iid):
    return run(db.invoices.find_one({"id": iid}, {"_id": 0, "paid": 1, "balance": 1, "status": 1}))


def _pay(c, amount, headers=ADMIN, **extra):
    r = c.post("/api/payments", headers=headers, json={"date": "2026-12-08", "amount": amount, "mode": "UPI",
                                                       "customer": "ZZ Buyer", **extra})
    return r


# ── The rules (pure) ───────────────────────────────────────────────────────────────────────────────────────────
def test_unsplit_money_is_the_old_oldest_first_spread():
    invs = [{"id": "a", "total": 1000, "date": "2026-12-01"}, {"id": "b", "total": 600, "date": "2026-12-03"},
            {"id": "x", "total": 50, "date": "2026-11-01", "status": "Cancelled"}]
    assert alloc.invoice_paid(invs, [], sale_paid=1200) == {"a": 1000.0, "b": 200.0, "x": 0.0}
    placed = [{"invoice_id": "b", "amount": 600}]
    assert alloc.invoice_paid(invs, placed, sale_paid=1200) == {"a": 600.0, "b": 600.0, "x": 0.0}
    # Credit notes lower what an invoice can take.
    invs[0]["credited"] = 300
    assert alloc.invoice_paid(invs, [], sale_paid=1200)["a"] == 700.0


def test_default_rows_and_split_checks():
    order_pay = {"id": "p", "amount": 500, "against_sale_id": "S", "against_invoice_id": "b"}
    assert alloc.default_rows(order_pay) == [{"invoice_id": "", "sale_id": "S", "hint_invoice_id": "b",
                                              "amount": 500.0}]
    refund = {"id": "r", "amount": 100, "direction": "Refund", "against_invoice_id": "b"}
    assert alloc.default_rows(refund)[0]["amount"] == -100.0
    assert alloc.default_rows({"id": "q", "amount": 9}) == []
    invoices = {"a": {"id": "a", "invoice_no": "A", "total": 1000}, "b": {"id": "b", "invoice_no": "B", "total": 600}}
    assert alloc.check_split(order_pay, [{"invoice_id": "a", "amount": 300}, {"invoice_id": "b", "amount": 200}],
                             invoices, {}) == []
    errs = alloc.check_split(order_pay, [{"invoice_id": "b", "amount": 450}, {"invoice_id": "zz", "amount": 10}],
                             invoices, {"b": 300})
    assert any("owes 300" in e for e in errs) and any("can't take" in e for e in errs)
    assert any("more than the receipt" in e for e in alloc.check_split(
        order_pay, [{"invoice_id": "a", "amount": 400}, {"invoice_id": "b", "amount": 200}], invoices, {}))
    assert alloc.split_rows(order_pay, [{"invoice_id": "a", "amount": 300}]) == [
        {"invoice_id": "a", "sale_id": "S", "hint_invoice_id": "", "amount": 300.0},
        {"invoice_id": "", "sale_id": "S", "hint_invoice_id": "", "amount": 200.0}]


# ── Through the API ────────────────────────────────────────────────────────────────────────────────────────────
def test_receipt_on_an_order_keeps_old_balances_until_split(ctx):
    c, db = ctx
    _order(db)
    r = _pay(c, 1000, against_sale_id="S1")
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    rows = run(db.payment_allocations.find({}, {"_id": 0}).to_list(10))
    assert len(rows) == 1 and rows[0]["invoice_id"] == "" and rows[0]["sale_id"] == "S1" and rows[0]["amount"] == 1000
    assert rows[0]["tenant_id"] == T and rows[0]["division"] == "D&W" and rows[0]["created_by_id"] == "a1"
    assert (_inv(db, "I1")["paid"], _inv(db, "I2")["paid"]) == (1000, 0)          # oldest first, as before

    # Split: 400 on the first invoice, 600 on the second.
    r = c.put(f"/api/payments/{pid}/allocations", headers=ADMIN,
              json={"allocations": [{"invoice_id": "I1", "amount": 400}, {"invoice_id": "I2", "amount": 600}]})
    assert r.status_code == 200, r.text
    assert (_inv(db, "I1")["paid"], _inv(db, "I1")["balance"]) == (400, 600)
    assert (_inv(db, "I2")["paid"], _inv(db, "I2")["status"]) == (600, "Paid")
    seen = c.get(f"/api/payments/{pid}/allocations", headers=ADMIN).json()
    assert seen["split"] and sorted(a["invoice_no"] for a in seen["allocations"]) == ["INV-I1", "INV-I2"]
    inv = c.get("/api/invoices/I2/allocations", headers=ADMIN).json()
    assert (inv["placed"], inv["outstanding"], inv["from_order"]) == (600, 0, 0)

    # Refused: more than the invoice owes, more than the receipt, another order's invoice.
    _order(db, "S2", invoices=(("J1", 900, "2026-12-02"),))
    for bad in ([{"invoice_id": "I2", "amount": 700}],
                [{"invoice_id": "I1", "amount": 900}, {"invoice_id": "I2", "amount": 200}],
                [{"invoice_id": "J1", "amount": 100}]):
        r = c.put(f"/api/payments/{pid}/allocations", headers=ADMIN, json={"allocations": bad})
        assert r.status_code == 400, (bad, r.text)
    assert _inv(db, "I2")["paid"] == 600                                            # nothing moved

    # Back to the order: the old spread again.
    assert c.put(f"/api/payments/{pid}/allocations", headers=ADMIN, json={"allocations": []}).status_code == 200
    assert (_inv(db, "I1")["paid"], _inv(db, "I2")["paid"]) == (1000, 0)


def test_split_when_recording_and_a_second_receipt_on_the_same_invoice(ctx):
    c, db = ctx
    _order(db)
    r = _pay(c, 800, against_sale_id="S1", allocations=[{"invoice_id": "I2", "amount": 500},
                                                        {"invoice_id": "I1", "amount": 300}])
    assert r.status_code == 200, r.text
    assert "allocations" not in run(db.payments.find_one({"id": r.json()["id"]}))      # request-only
    assert (_inv(db, "I1")["paid"], _inv(db, "I2")["paid"]) == (300, 500)
    # A second receipt may only put the 100 still owed on I2.
    assert _pay(c, 200, against_sale_id="S1", allocations=[{"invoice_id": "I2", "amount": 200}]).status_code == 400
    assert run(db.payments.count_documents({})) == 1                                    # refused before saving
    r2 = _pay(c, 200, against_sale_id="S1", allocations=[{"invoice_id": "I2", "amount": 100}])
    assert r2.status_code == 200, r2.text
    assert (_inv(db, "I1")["paid"], _inv(db, "I2")["paid"]) == (400, 600)              # rest of r2 spread to I1


def test_receipts_with_no_order_split_over_the_customers_invoices(ctx):
    c, db = ctx
    for iid, total in (("K1", 300), ("K2", 500)):
        run(db.invoices.insert_one({"id": iid, "tenant_id": T, "invoice_no": f"INV-{iid}", "sale_id": "",
                                    "customer_id": "C9", "division": "Furniture", "total": total, "paid": 0,
                                    "balance": total, "status": "Sent", "date": "2026-12-01"}))
    r = _pay(c, 800, against_invoice_id="K1", customer_id="C9")
    assert r.status_code == 200, r.text
    assert _inv(db, "K1")["paid"] == 300 and _inv(db, "K2")["paid"] == 0
    pid = r.json()["id"]
    r = c.put(f"/api/payments/{pid}/allocations", headers=ADMIN,
              json={"allocations": [{"invoice_id": "K1", "amount": 300}, {"invoice_id": "K2", "amount": 500}]})
    assert r.status_code == 200, r.text
    assert (_inv(db, "K1")["status"], _inv(db, "K2")["status"]) == ("Paid", "Paid")


def test_split_receipt_and_its_invoice_are_guarded(ctx):
    c, db = ctx
    _order(db)
    run(db.invoices.update_one({"id": "I2"}, {"$set": {"status": "Draft"}}))
    pid = _pay(c, 300, against_sale_id="S1", allocations=[{"invoice_id": "I2", "amount": 300}]).json()["id"]
    r = c.delete(f"/api/payments/{pid}", headers=ADMIN)
    assert r.status_code == 409 and "INV-I2" in r.json()["detail"]
    r = c.delete("/api/invoices/I2", headers=ADMIN)
    assert r.status_code == 409 and "payments" in r.json()["detail"]
    assert c.put(f"/api/payments/{pid}/allocations", headers=ADMIN, json={"allocations": []}).status_code == 200
    assert c.delete(f"/api/payments/{pid}", headers=ADMIN).status_code == 200
    assert run(db.payment_allocations.count_documents({})) == 0
    assert run(db.sales.find_one({"id": "S1"}))["paid"] == 0


def test_another_company_cannot_read_or_split(ctx):
    c, db = ctx
    _order(db)
    pid = _pay(c, 100, against_sale_id="S1").json()["id"]
    assert c.get(f"/api/payments/{pid}/allocations", headers=OTHER).status_code == 404
    assert c.put(f"/api/payments/{pid}/allocations", headers=OTHER,
                 json={"allocations": [{"invoice_id": "I1", "amount": 100}]}).status_code == 404
    assert c.get("/api/invoices/I1/allocations", headers=OTHER).status_code == 404


def test_unique_receipt_per_invoice(ctx):
    _c, db = ctx
    row = {"tenant_id": T, "payment_id": "P1", "invoice_id": "I1", "amount": 1}
    run(db.payment_allocations.insert_one({"id": "x1", **row}))
    with pytest.raises(DuplicateKeyError):
        run(db.payment_allocations.insert_one({"id": "x2", **row}))
    run(db.payment_allocations.insert_one({"id": "x3", **row, "invoice_id": ""}))      # order-level rows: many
    run(db.payment_allocations.insert_one({"id": "x4", **row, "invoice_id": ""}))
    run(db.payment_allocations.insert_one({"id": "x5", **row, "tenant_id": OTHER_T}))


# ── Admin backfill ─────────────────────────────────────────────────────────────────────────────────────────────
def test_backfill_dry_run_then_apply_without_moving_balances(ctx):
    c, db = ctx
    _order(db, paid=1500)                     # 1500 on the order, only 1000 of it from a receipt (go-live typing)
    run(db.payments.insert_many([
        {"id": "p1", "tenant_id": T, "payment_id": "PAY-1", "amount": 1000, "against_sale_id": "S1",
         "against_invoice_id": "I2", "date": "2026-11-20"},
        {"id": "p2", "tenant_id": T, "payment_id": "PAY-2", "amount": 50, "against_invoice_id": "I9",
         "date": "2026-11-21"},
        {"id": "p3", "tenant_id": T, "payment_id": "PAY-3", "amount": 70, "date": "2026-11-22"},
        {"id": "p9", "tenant_id": OTHER_T, "payment_id": "PAY-9", "amount": 70, "against_sale_id": "S1"}]))
    run(server._sync_invoices({"id": "a1", "tenant_id": T, "role": "admin"}, sale_id="S1"))
    before = (_inv(db, "I1"), _inv(db, "I2"))
    preview = c.get("/api/admin/payment-allocations/backfill", headers=ADMIN)
    assert preview.status_code == 200, preview.text
    p = preview.json()
    assert (p["payments"], p["to_write"], p["by_kind"]) == (3, 2, {"order": 1, "invoice_only": 1, "on_account": 1})
    assert p["orders_paid_not_matching_receipts"] == 1 and p["gaps"][0]["gap"] == 500
    assert run(db.payment_allocations.count_documents({})) == 0

    done = c.post("/api/admin/payment-allocations/backfill", headers=ADMIN).json()
    assert (done["receipts"], done["written"]) == (2, 2)
    run(server._sync_invoices({"id": "a1", "tenant_id": T, "role": "admin"}, sale_id="S1"))
    assert (_inv(db, "I1"), _inv(db, "I2")) == before
    assert run(db.payment_allocations.find_one({"payment_id": "p1"}))["hint_invoice_id"] == "I2"
    assert run(db.payment_allocations.count_documents({"tenant_id": OTHER_T})) == 0
    assert c.post("/api/admin/payment-allocations/backfill", headers=ADMIN).json()["receipts"] == 0


def test_backfill_is_admin_only(ctx):
    c, _db = ctx
    assert c.get("/api/admin/payment-allocations/backfill", headers=CLERK).status_code == 403
    assert c.post("/api/admin/payment-allocations/backfill", headers=CLERK).status_code == 403
