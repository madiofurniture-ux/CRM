"""Bill matching (docs/BILL_MATCHING.md): bill_matching.py and the /finance/matching routes."""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import bill_matching as bm  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

# The production role rule (tests/conftest.py): an account with no Role gets nothing.
STRICT_ROLES = True
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")
TODAY = date.today()


def d(days_ago: int) -> str:
    return (TODAY - timedelta(days=days_ago)).isoformat()


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ROLES = {"accounts": [grant("cashbook", "view", "create", "edit")],
         "reader": [grant("cashbook", "view")],
         "cash-own": [grant("cashbook", "view", "create", "edit", scope="own")]}

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
PROMOTER = {"id": "u2", "tenant_id": "madio", "name": "Kiran", "role": "user", "role_id": "role-accounts",
            "username": "kiran", "special_access": ["view_cash", "view_supplier_names"]}
ACCOUNTS = {"id": "u3", "tenant_id": "madio", "name": "Asha", "role": "user", "role_id": "role-accounts",
            "username": "asha", "special_access": []}                  # no cash, no supplier names
READER = {"id": "u5", "tenant_id": "madio", "name": "Mo", "role": "user", "role_id": "role-reader", "username": "mo"}
SITE = {"id": "u4", "tenant_id": "madio", "name": "Ravi", "role": "user", "role_id": "role-cash-own", "username": "ravi"}
ROLELESS = {"id": "u6", "tenant_id": "madio", "name": "New", "role": "user", "username": "new"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


def line(qty, rate, tax=18):
    return {"description": "Ply", "qty": qty, "rate": rate, "tax_pct": tax, "discount_pct": 0}


# PO1: 10 x 1,000 + 18% = 11,800, 5 received, billed 11,800 (more than received), paid 11,800 twice-ish.
# PO2: fully received 20 days ago, no bill. PO3: has a cash part (admin and promoters only), paid over.
# PO4: draft, never counted. PO5 and PO6: both carry bill INV-77 from V2.
POS = [
    {"id": "PO1", "po_no": "PO-001", "date": d(30), "status": "Issued", "vendor_id": "V1", "vendor_name": "Sri Timber",
     "line_items": [line(10, 1000)], "received_qty": [5], "grand_total": 11800, "cash_part": 0},
    {"id": "PO2", "po_no": "PO-002", "date": d(40), "status": "Received", "vendor_id": "V1",
     "vendor_name": "Sri Timber", "line_items": [line(2, 5000)], "received_qty": [2], "grand_total": 11800},
    {"id": "PO3", "po_no": "PO-003", "date": d(25), "status": "Received", "vendor_id": "V2", "vendor_name": "Glassworks",
     "line_items": [line(1, 10000, 0)], "received_qty": [1], "grand_total": 10000, "cash_part": 5000},
    {"id": "PO4", "po_no": "PO-004", "date": d(5), "status": "Draft", "vendor_id": "V1", "grand_total": 999},
    {"id": "PO5", "po_no": "PO-005", "date": d(15), "status": "Received", "vendor_id": "V2",
     "vendor_name": "Glassworks", "line_items": [line(1, 1000, 0)], "received_qty": [1], "grand_total": 1000},
    {"id": "PO6", "po_no": "PO-006", "date": d(14), "status": "Received", "vendor_id": "V2",
     "vendor_name": "Glassworks", "line_items": [line(1, 1000, 0)], "received_qty": [1], "grand_total": 1000},
]
BILLS = [{"id": "B1", "purchase_order_id": "PO1", "vendor_invoice_no": "ST/101", "date": d(20), "total": 11800},
         {"id": "B3", "purchase_order_id": "PO3", "vendor_invoice_no": "G-9", "date": d(20), "total": 10000},
         {"id": "B5", "purchase_order_id": "PO5", "vendor_invoice_no": "INV-77", "date": d(12), "total": 1000},
         {"id": "B6", "purchase_order_id": "PO6", "vendor_invoice_no": "inv 77", "date": d(11), "total": 1000}]
# An attached vendor invoice for the same bill as B1 is the same bill, not a second one.
INVOICES = [{"id": "I1", "po_id": "PO1", "invoice_no": "ST-101", "date": d(20), "grand_total": 11800,
             "status": "attached"}]
TALLY = [
    # Copy of B1: not counted again, not "without a PO".
    {"id": "T1", "voucher_no": "P1", "supplier_ref": "ST/101", "date": d(19), "vendor_id": "V1", "party": "Sri Timber",
     "total": 11800, "crm_vendor_bill_id": "B1"},
    # A Tally bill with no PO, value close to PO2: suggested.
    {"id": "T2", "voucher_no": "P2", "supplier_ref": "ST/150", "date": d(18), "vendor_id": "V1",
     "party": "Sri Timber Pvt", "total": 11750},
    # Entered twice in Tally.
    {"id": "T3", "voucher_no": "P3", "supplier_ref": "Z-1", "date": d(10), "vendor_id": "V3", "party": "Zed",
     "total": 500, "matched_po_id": "PO-gone"},
    {"id": "T4", "voucher_no": "P4", "supplier_ref": "z1", "date": d(9), "vendor_id": "V3", "party": "Zed",
     "total": 500, "matched_po_id": "PO-gone"},
    {"id": "T5", "voucher_no": "P5", "supplier_ref": "X", "date": d(9), "vendor_id": "V3", "total": 9,
     "cancelled": True},
]
VPS = [{"id": "VP1", "purchase_order_id": "PO1", "date": d(10), "amount": 6000, "mode": "Bank", "reference_no": "UTR1234"},
       {"id": "VP2", "purchase_order_id": "PO1", "date": d(10), "amount": 6000, "mode": "Bank", "reference_no": ""},
       {"id": "VP3", "purchase_order_id": "PO3", "date": d(8), "amount": 12000, "mode": "Bank"},
       {"id": "VP4", "purchase_order_id": "PO3", "date": d(7), "amount": 4000, "mode": "Cash"},
       {"id": "VP5", "purchase_order_id": "PO2", "date": d(6), "amount": 100, "mode": "UPI", "reference_no": "UTR1234"},
       {"id": "VP6", "purchase_order_id": "PO2", "date": d(6), "amount": 50, "mode": "Bank", "status": "Cancelled"}]
CASH = [{"id": "C1", "purchase_order_id": "PO3", "type": "CASH_OUT", "status": "Approved", "amount": 1000,
         "date": d(7)}]
GRNS = [{"id": "G1", "purchase_order_id": "PO1", "receipts": [{"at": d(21) + "T10:00:00"}]},
        {"id": "G2", "purchase_order_id": "PO2", "received_at": d(20) + "T09:00:00", "receipts": []}]

SALES = [{"id": "S1", "sale_no": "MF-001", "customer": "Anil", "customer_id": "K1", "value": 50000, "status": "PARTIAL",
          "balance": 20000, "date": d(30)},
         {"id": "S2", "sale_no": "MF-002", "customer": "Bina", "customer_id": "K2", "value": 10000, "status": "PAID",
          "date": d(30)}]
PAYS = [{"id": "R1", "payment_id": "RC-1", "customer_id": "K1", "date": d(20), "direction": "In", "amount": 30000,
         "mode": "Bank", "utr": "HDFC0001234", "against_sale_id": "S1"},
        {"id": "R2", "payment_id": "RC-2", "customer_id": "K1", "date": d(5), "direction": "In", "amount": 20000,
         "mode": "UPI", "utr": "HDFC0001234"},                         # same UTR as R1, and not on an order
        {"id": "R3", "payment_id": "RC-3", "customer_id": "K2", "date": d(9), "direction": "In", "amount": 8000,
         "mode": "Bank", "against_invoice_id": "INV2"},
        {"id": "R4", "payment_id": "RC-4", "customer_id": "K2", "date": d(9), "direction": "In", "amount": 8000,
         "mode": "Bank", "against_sale_id": "S2"},                     # same customer, amount, day and mode as R3
        {"id": "R5", "payment_id": "RC-5", "customer_id": "K2", "date": d(4), "direction": "In", "amount": 3000,
         "mode": "Other"}]                                             # a cash receipt with no order
INVS = [{"id": "INV2", "sale_id": "S2"}]


def checks(flags):
    out = {}
    for f in flags:
        out.setdefault(f["check"], []).append(f)
    return out


def vendor(show_cash=True):
    return bm.vendor_checks(POS, BILLS, INVOICES, TALLY, VPS, CASH, {"PO1": d(21), "PO2": d(20)}, TODAY,
                            show_cash=show_cash, since=TODAY - timedelta(days=180))


# ---------------------------------------------------------------- pure rules
def test_tolerance_and_bill_numbers():
    assert bm.tolerance(0) == 100 and bm.tolerance(100000_00) == 50000      # ₹1, or 0.5% of ₹1 lakh = ₹500
    assert bm.bill_no(" INV-0042 ") == bm.bill_no("inv/0042") == "inv0042"


def test_vendor_checks_with_cash():
    out = vendor()
    c = checks(out["flags"])
    assert out["hidden"] == 0
    # PO1 billed 11,800 once (the attached invoice, the CRM bill and the Tally copy are one bill), received 5,900.
    assert [f["ref"] for f in c["billed_not_received"]] == ["PO-001"]
    assert c["billed_not_received"][0]["amount"] == "5900.00"
    assert "bill_over_po" not in c
    # PO2: received 20 days ago, no bill.
    assert [f["ref"] for f in c["received_no_bill"]] == ["PO-002"]
    # PO3: 12,000 bank + 4,000 cash + 1,000 wallet = 17,000 against 15,000 (10,000 + 5,000 cash part).
    # PO1: the two 6,000 payments make 12,000 against 11,800.
    over = {f["ref"]: f for f in c["paid_over_po"]}
    assert set(over) == {"PO-001", "PO-003"} and over["PO-003"]["amount"] == "2000.00"
    # Two 6,000 payments on PO1 the same day; reference UTR1234 on two payments of V1.
    dup = {tuple(sorted(r["id"] for r in f["records"])) for f in c["duplicate_payment"]}
    assert dup == {("VP1", "VP2"), ("VP1", "VP5")}
    # INV-77 on PO5 and PO6; Z-1 twice in Tally (the cancelled voucher doesn't count).
    bills = {tuple(sorted(r["id"] for r in f["records"])) for f in c["duplicate_bill"]}
    assert bills == {("PO5", "PO6"), ("T3", "T4")}
    # Only T2 is a Tally bill with no PO. PO2 (11,800, same vendor, not billed) is suggested; PO1 is fully billed.
    nopo = c["tally_bill_no_po"]
    assert [f["ref_id"] for f in nopo] == ["T2"]
    assert [s["po_no"] for s in nopo[0]["suggestions"]] == ["PO-002"]


def test_vendor_checks_without_cash_leave_cash_out():
    out = vendor(show_cash=False)
    c = checks(out["flags"])
    assert out["hidden"] == 1                                          # PO3 has a cash part
    refs = {f["ref"] for f in out["flags"]}
    assert "PO-003" not in refs and {f["ref"] for f in c["paid_over_po"]} == {"PO-001"}
    assert all("Cash" not in r["label"] for f in out["flags"] for r in f["records"])


def test_received_value_counts_charges_in_full():
    po = {"status": "Issued", "line_items": [line(4, 100, 0), {**line(1, 50, 0), "is_charge": True}],
          "received_qty": [1, 0]}
    assert bm.received_value(po) == 150_00


def test_customer_checks():
    out = bm.customer_checks(PAYS, SALES, INVS, TODAY, show_cash=True, since=TODAY - timedelta(days=180))
    c = checks(out["flags"])
    nos = {f["ref_id"]: f for f in c["receipt_no_order"]}
    assert set(nos) == {"R2", "R5"}
    assert nos["R2"]["suggestions"][0]["sale_no"] == "MF-001"         # Anil's open order
    assert [f["ref"] for f in c["paid_over_order"]] == ["MF-002"]       # 16,000 on a 10,000 order
    assert c["paid_over_order"][0]["amount"] == "6000.00"
    dup = {tuple(sorted(r["id"] for r in f["records"])) for f in c["duplicate_receipt"]}
    assert dup == {("R1", "R2"), ("R3", "R4")}


def test_customer_checks_without_cash():
    out = bm.customer_checks(PAYS, SALES, INVS, TODAY, show_cash=False)
    assert "R5" not in {f["ref_id"] for f in out["flags"]}


def test_reviews_hold_until_the_figures_change():
    flags = vendor()["flags"]
    f = next(x for x in flags if x["check"] == "paid_over_po")
    bm.merge_reviews(flags, [{"key": f["key"], "fingerprint": f["fingerprint"], "status": "ok", "by": "Kiran"}])
    assert f["review"]["status"] == "ok"
    flags = vendor()["flags"]
    bm.merge_reviews(flags, [{"key": f["key"], "fingerprint": "changed", "status": "ok"}])
    assert next(x for x in flags if x["key"] == f["key"])["review"] is None
    assert bm.summary(flags)["paid_over_po"]["open"] == 2


# ---------------------------------------------------------------- routes
@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["matching"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


list_route = _route("/api/finance/matching", "GET")
review_route = _route("/api/finance/matching/review", "POST")
link_route = _route("/api/finance/matching/tally-link", "POST")


async def _seed():
    await server.db.roles.insert_many([{"id": f"role-{k}", "tenant_id": "madio", "name": k, "permissions": v}
                                       for k, v in ROLES.items()])
    for v in ({"id": "V1", "name": "Sri Timber", "code": "VEN-001", "vendor_type": "Supplier"},
              {"id": "V2", "name": "Glassworks", "code": "VEN-002", "vendor_type": "Manufacturer"},
              {"id": "V3", "name": "Zed Hardware", "code": "VEN-003", "vendor_type": "Supplier"}):
        await server.db.vendors.insert_one(tenancy.stamp(dict(v), "vendors", ADMIN))
    for coll, docs in (("purchase_orders", POS), ("vendor_bills", BILLS), ("po_invoices", INVOICES),
                       ("tally_purchases", TALLY), ("vendor_payments", VPS), ("cashbook_entries", CASH),
                       ("goods_receipts", GRNS), ("sales", SALES), ("payments", PAYS), ("invoices", INVS),
                       ("customers", [{"id": "K1", "name": "Anil"}, {"id": "K2", "name": "Bina"}])):
        for doc in docs:
            await server.db[coll].insert_one(tenancy.stamp(dict(doc), coll, ADMIN))
    await server.db.purchase_orders.insert_one(tenancy.stamp(
        {"id": "POX", "po_no": "X", "status": "Received", "vendor_id": "V1", "grand_total": 5555,
         "line_items": [line(1, 1)], "received_qty": [1]}, "purchase_orders", OTHER))


def test_route_for_admin_shows_everything():
    async def go():
        await _seed()
        out = await list_route(user=ADMIN)
        c = checks(out["flags"])
        assert out["show_cash"] and out["customers_shown"]
        assert "PO-003" in {f["ref"] for f in c["paid_over_po"]}
        assert "X" not in {f["ref"] for f in out["flags"]}            # another company's PO
        assert {f["ref_id"] for f in c["receipt_no_order"]} == {"R2", "R5"}
        assert any(f["party_name"] == "Sri Timber" for f in out["flags"] if f["side"] == "vendor")
        assert out["summary"]["received_no_bill"]["open"] == 1
    run(go())


def test_route_without_cash_or_supplier_names():
    async def go():
        await _seed()
        out = await list_route(user=ACCOUNTS)
        assert not out["show_cash"] and "hidden" not in out              # not even a count of cash-part POs
        assert "PO-003" not in {f["ref"] for f in out["flags"]}
        assert "R5" not in {f["ref_id"] for f in out["flags"]}         # the cash receipt
        names = {f["party_name"] for f in out["flags"] if f["side"] == "vendor"}
        assert "Sri Timber" not in names and "Sri Timber Pvt" not in names and "VEN-001" in names
    run(go())


def test_route_gates():
    async def go():
        await _seed()
        for who in (SITE, ROLELESS):
            with pytest.raises(HTTPException) as e:
                await list_route(user=who)
            assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:                        # view only: may look, not mark
            await review_route(server.MatchReviewBody(key="x", status="ok"), user=READER)
        assert e.value.status_code == 403
    run(go())


def test_review_marks_audits_and_reopens():
    async def go():
        await _seed()
        out = await list_route(user=PROMOTER)
        f = next(x for x in out["flags"] if x["check"] == "received_no_bill")
        await review_route(server.MatchReviewBody(key=f["key"], status="fixing", note="Asked vendor"), user=PROMOTER)
        out = await list_route(user=PROMOTER)
        g = next(x for x in out["flags"] if x["key"] == f["key"])
        assert g["review"]["status"] == "fixing" and g["review"]["note"] == "Asked vendor"
        assert out["flags"][-1]["key"] == f["key"]                     # reviewed ones last
        log = await server.db.audit_log.find_one({"action": "bill_match_review"})
        assert log and "PO-002" in log["detail"]
        await review_route(server.MatchReviewBody(key=f["key"], status="open"), user=PROMOTER)
        out = await list_route(user=PROMOTER)
        assert next(x for x in out["flags"] if x["key"] == f["key"])["review"] is None
        with pytest.raises(HTTPException) as e:
            await review_route(server.MatchReviewBody(key=f["key"], status="maybe"), user=PROMOTER)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException) as e:
            await review_route(server.MatchReviewBody(key="nope", status="ok"), user=PROMOTER)
        assert e.value.status_code == 404
    run(go())


def test_review_cannot_reach_a_cash_flag_without_cash():
    async def go():
        await _seed()
        out = await list_route(user=ADMIN)
        f = next(x for x in out["flags"] if x["check"] == "paid_over_po")
        with pytest.raises(HTTPException) as e:
            await review_route(server.MatchReviewBody(key=f["key"], status="ok"), user=ACCOUNTS)
        assert e.value.status_code == 404
    run(go())


def test_tally_link():
    async def go():
        await _seed()
        await link_route(server.TallyLinkBody(tally_id="T2", po_id="PO2"), user=ACCOUNTS)
        t = await server.db.tally_purchases.find_one({"id": "T2"})
        assert t["matched_po_id"] == "PO2" and t["matched_by"] == "Asha"
        out = await list_route(user=ACCOUNTS)
        refs = {f["ref"] for f in checks(out["flags"]).get("received_no_bill", [])}
        assert "PO-002" not in refs                                    # now billed through the Tally bill
        assert "T2" not in {f["ref_id"] for f in checks(out["flags"]).get("tally_bill_no_po", [])}
        assert await server.db.audit_log.find_one({"action": "bill_match_tally_link"})
        # Another vendor's PO, a draft, or a PO with a cash part (no cash access) are refused.
        for po, code in (("PO5", 400), ("PO4", 400), ("PO3", 404), ("POX", 404)):
            with pytest.raises(HTTPException) as e:
                await link_route(server.TallyLinkBody(tally_id="T2", po_id=po), user=ACCOUNTS)
            assert e.value.status_code == code, po
        await link_route(server.TallyLinkBody(tally_id="T2"), user=ACCOUNTS)
        t = await server.db.tally_purchases.find_one({"id": "T2"})
        assert "matched_po_id" not in t
    run(go())
