"""Creditors (docs/PAYABLES.md): payables.py, GET /finance/payables and GET /finance/vendor-statement."""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import customer_statement as cs  # noqa: E402
import payables as pay  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

# The production role rule (tests/conftest.py): an account with no Role gets nothing.
STRICT_ROLES = True
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ROLES = {"accounts": [grant("cashbook", "view", "create")],
         "cash-own": [grant("cashbook", "view", "create", scope="own")]}

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
ACCOUNTS = {"id": "u2", "tenant_id": "madio", "name": "Asha", "role": "user", "role_id": "role-accounts",
            "username": "asha", "special_access": ["view_cash"]}         # holds the "Landing prices and cash" set
SITE = {"id": "u3", "tenant_id": "madio", "name": "Ravi", "role": "user", "role_id": "role-cash-own", "username": "ravi"}
ROLELESS = {"id": "u4", "tenant_id": "madio", "name": "New", "role": "user", "username": "new"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["payables"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


ageing_route = _route("/api/finance/payables", "GET")
statement_route = _route("/api/finance/vendor-statement", "GET")

# V1: a received PO billed in April (100,000 + 20,000 cash part), part paid; an issued PO not billed yet with an
# advance; a draft PO that doesn't count. V2: a delivered vendor order and a vendor order linked to a committed PO.
POS = [{"id": "PO1", "po_no": "PO-001", "date": "2026-04-01", "status": "Received", "vendor_id": "V1",
        "vendor_name": "Sri Timber", "grand_total": 100000, "cash_part": 20000},
       {"id": "PO2", "po_no": "PO-002", "date": "2026-06-10", "status": "Issued", "vendor_id": "V1",
        "vendor_name": "Sri Timber", "grand_total": 50000},
       {"id": "PO3", "po_no": "PO-003", "date": "2026-06-11", "status": "Draft", "vendor_id": "V1", "grand_total": 999},
       {"id": "PO4", "po_no": "PO-004", "date": "2026-05-01", "status": "Received", "vendor_id": "V2",
        "vendor_name": "Glassworks", "grand_total": 30000, "manufacturer_order_id": "MO2"}]
MOS = [{"id": "MO1", "order_code": "MO-2605-001", "date": "2026-05-01", "delivered_date": "2026-05-20",
        "status": "Delivered", "vendor_id": "V2", "vendor_name": "Glassworks", "final_total": 40000,
        "payments": [{"id": "m1", "date": "2026-05-02", "mode": "BANK_TRANSFER", "amount": 10000},
                     {"id": "m2", "date": "2026-05-03", "mode": "OTHER", "amount": 5000}]},
       {"id": "MO2", "order_code": "MO-2605-002", "date": "2026-05-01", "status": "Installed", "vendor_id": "V2",
        "vendor_name": "Glassworks", "final_total": 30000, "po_id": "PO4",
        "payments": [{"id": "m3", "date": "2026-05-05", "mode": "BANK_TRANSFER", "amount": 12000}]},
       {"id": "MO3", "order_code": "MO-2605-003", "date": "2026-05-01", "status": "Quoted", "vendor_id": "V2",
        "final_total": 7777}]
BILLS = [{"purchase_order_id": "PO1", "vendor_invoice_no": "ST-77", "date": "2026-04-05"}]
VPS = [{"id": "VP1", "purchase_order_id": "PO1", "date": "2026-04-20", "amount": 60000, "mode": "Bank", "kind": "part",
        "reference_no": "UTR9", "status": "Recorded"},
       {"id": "VP2", "purchase_order_id": "PO1", "date": "2026-04-21", "amount": 9999, "mode": "Bank",
        "status": "Cancelled"},
       {"id": "VP3", "purchase_order_id": "PO2", "date": "2026-06-12", "amount": 15000, "mode": "UPI", "kind": "advance",
        "status": "Recorded"}]
CASH = [{"id": "CE1", "purchase_order_id": "PO1", "type": "CASH_OUT", "status": "Approved", "amount": 20000,
         "date": "2026-04-25"},
        # The wallet side of VP1 and of a vendor-order payment: counted from their own records, not again here.
        {"id": "CE2", "purchase_order_id": "PO1", "type": "CASH_OUT", "status": "Approved", "amount": 60000,
         "vendor_payment_id": "VP1"},
        {"id": "CE3", "purchase_order_id": "PO4", "type": "CASH_OUT", "status": "Approved", "amount": 12000,
         "manufacturer_order_id": "MO2"},
        {"id": "CE4", "purchase_order_id": "PO1", "type": "CASH_OUT", "status": "Rejected", "amount": 5000}]
AS_OF = date(2026, 6, 30)


def _rows(**kw):
    return {r["id"]: r for r in pay.purchases(POS, MOS, BILLS, VPS, CASH, **kw)["rows"]}


# ---- rules ----

def test_each_purchase_and_payment_counts_once():
    rows = _rows()
    assert set(rows) == {"PO1", "PO2", "PO4", "MO1"}      # draft PO, quoted order and the PO-linked order are out
    po1 = rows["PO1"]
    assert po1["value"] == 12000000                         # bill with GST plus the cash part, in paise
    assert po1["paid"] == 8000000                           # VP1 + CE1; the cancelled payment and wallet sides are out
    assert po1["billed"] and po1["date"] == "2026-04-05" and po1["bill_nos"] == ["ST-77"]
    assert rows["PO4"]["paid"] == 1200000 and rows["PO4"]["linked_order"] == "MO-2605-002"
    assert rows["MO1"]["paid"] == 1500000 and rows["MO1"]["date"] == "2026-05-20"
    assert not rows["PO2"]["billed"]


def test_ageing_buckets_on_order_and_advances():
    aged = pay.ageing(pay.purchases(POS, MOS, BILLS, VPS, CASH)["rows"], AS_OF)
    t = aged["totals"]
    # PO1 owes 40,000 from Apr 5 (86 days); PO4 owes 18,000 from May 1 (60 days); MO1 owes 25,000 from May 20 (41).
    assert t["d61_90"] == 4000000 and t["d31_60"] == 1800000 + 2500000 and t["d0_30"] == 0
    assert t["owed"] == sum(t[k] for k, _ in pay.AGEING_BUCKETS)
    # PO2 isn't billed: 35,000 is still to pay on order, and the 15,000 paid on it is an advance.
    assert t["on_order"] == 3500000 and t["advance"] == 1500000
    assert t["net"] == t["owed"] - t["advance"]
    v1 = next(v for v in aged["vendors"] if v["vendor_id"] == "V1")
    assert v1["owed"] == 4000000 and v1["advance"] == 1500000 and v1["purchases"] == 2
    assert aged["purchases"][0]["ref"] == "PO-001"          # oldest first


def test_ageing_as_of_an_earlier_day_leaves_out_later_purchases_and_payments():
    rows = pay.purchases(POS, MOS, BILLS, VPS, CASH)["rows"]
    t = pay.ageing(rows, date(2026, 4, 22))["totals"]
    # Only PO1 existed: billed Apr 5 (17 days), VP1 paid Apr 20; CE1 (Apr 25) and everything ordered later are out.
    assert t["d0_30"] == 6000000 and t["owed"] == 6000000 and t["on_order"] == 0 and t["purchases"] == 1
    # On Apr 3 PO1 was ordered but its bill (Apr 5) hadn't come: all of it is on order, nothing owed yet.
    t = pay.ageing(rows, date(2026, 4, 3))["totals"]
    assert t["owed"] == 0 and t["on_order"] == 12000000 and t["advance"] == 0


def test_privacy_and_cash_part_hide_rows_and_count_them():
    out = pay.purchases(POS, MOS, BILLS, VPS, CASH, show_other=False)
    assert {r["id"] for r in out["rows"]} == {"PO1", "PO2"} and out["hidden"] == 2   # MO1 and PO4 (linked to MO2)
    out = pay.purchases(POS, MOS, BILLS, VPS, CASH, show_cash_part=False)
    assert "PO1" not in {r["id"] for r in out["rows"]} and out["hidden"] == 1


def test_statement_debits_bills_and_credits_payments():
    v1 = [r for r in pay.purchases(POS, MOS, BILLS, VPS, CASH)["rows"] if r["vendor_id"] == "V1"]
    st = cs.build(pay.statement_entries(v1), "2026-04-01", "2026-06-30")
    assert st["opening"] == "0.00" and st["debit"] == "120000.00" and st["credit"] == "95000.00"
    assert st["closing"] == "25000.00" and st["closing_side"] == "owed"
    assert [l["kind"] for l in st["lines"]][0] == "purchase"
    assert "advance, not billed yet" in st["lines"][-1]["detail"]
    # From May the April entries make the opening balance.
    st = cs.build(pay.statement_entries(v1), "2026-05-01", "")
    assert st["opening"] == "40000.00" and st["closing"] == "25000.00"


# ---- routes ----

async def _seed():
    await server.db.roles.insert_many([{"id": f"role-{k}", "tenant_id": "madio", "name": k, "permissions": v}
                                       for k, v in ROLES.items()])
    for v in ({"id": "V1", "name": "Sri Timber", "code": "VEN-001", "gstin": "", "vendor_type": "Supplier"},
              {"id": "V2", "name": "Glassworks", "code": "VEN-002", "gstin": "36AAAAA0000A1Z5", "phone": "9",
               "vendor_type": "Manufacturer"}):
        await server.db.vendors.insert_one(tenancy.stamp(dict(v), "vendors", ADMIN))
    for coll, docs in (("purchase_orders", POS), ("manufacturer_orders", MOS), ("vendor_bills", BILLS),
                       ("vendor_payments", VPS), ("cashbook_entries", CASH)):
        for d in docs:
            await server.db[coll].insert_one(tenancy.stamp(dict(d), coll, ADMIN))
    # Another company's purchase stays out.
    await server.db.purchase_orders.insert_one(tenancy.stamp({"id": "POX", "po_no": "X", "status": "Received",
                                                              "vendor_id": "V1", "grand_total": 5555}, "purchase_orders",
                                                             OTHER))


def test_ageing_route_for_admin_with_privacy_off():
    async def go():
        await _seed()
        out = await ageing_route(as_of="2026-06-30", mask_other=False, user=ADMIN)
        assert out["totals"]["owed"] == "83000.00" and out["totals"]["on_order"] == "35000.00"
        assert out["hidden"] == 0 and "X" not in [p["ref"] for p in out["purchases"]]
        assert {v["vendor_name"] for v in out["vendors"]} == {"Sri Timber", "Glassworks"}
        # Privacy mode (the default) leaves the vendor orders out and says so.
        out = await ageing_route(as_of="2026-06-30", user=ADMIN)
        assert out["hidden"] == 2 and out["totals"]["owed"] == "40000.00"
    run(go())


def test_ageing_route_access_and_redaction():
    async def go():
        await _seed()
        for who in (SITE, ROLELESS):
            with pytest.raises(HTTPException) as e:
                await ageing_route(user=who)
            assert e.value.status_code == 403
        # The accounts team sees vendor codes, not names, and not a PO with a cash part.
        out = await ageing_route(as_of="2026-06-30", mask_other=False, user=ACCOUNTS)
        assert {v["vendor_name"] for v in out["vendors"]} == {"VEN-001", "VEN-002"}
        assert "PO-001" not in [p["ref"] for p in out["purchases"]] and out["hidden"] == 1
    run(go())


def test_vendor_statement_route():
    async def go():
        await _seed()
        out = await statement_route(vendor_id="V1", start="2026-04-01", end="2026-06-30", user=ADMIN)
        assert out["vendor"]["name"] == "Sri Timber" and out["closing"] == "25000.00"
        assert "X" not in [l["ref"] for l in out["lines"]]
        with pytest.raises(HTTPException) as e:
            await statement_route(vendor_id="V1", start="2026-07-01", end="2026-04-01", user=ADMIN)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException) as e:
            await statement_route(vendor_id="nope", user=ADMIN)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            await statement_route(vendor_id="V1", user=SITE)
        assert e.value.status_code == 403
        out = await statement_route(vendor_id="V2", mask_other=False, user=ACCOUNTS)
        assert out["vendor"]["name"] == "VEN-002" and out["closing"] == "43000.00"
        assert out["vendor"]["gstin"] == "" and out["vendor"]["phone"] == ""
    run(go())
