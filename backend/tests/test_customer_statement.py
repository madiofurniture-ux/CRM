"""Customer statement (docs/CUSTOMER_STATEMENT.md): customer_statement.py and GET /finance/customer-statement."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import customer_statement as cs  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

# The production role rule (tests/conftest.py): an account with no Role gets nothing.
STRICT_ROLES = True
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ROLES = {"accounts": [grant("cashbook", "view", "create")],
         "sales-own": [grant("sales", "view", "create", "edit", scope="own")]}

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
ACCOUNTS = {"id": "u2", "tenant_id": "madio", "name": "Asha", "role": "user", "role_id": "role-accounts",
            "username": "asha"}
REP = {"id": "u3", "tenant_id": "madio", "name": "Ravi", "role": "user", "role_id": "role-sales-own", "username": "ravi"}
ROLELESS = {"id": "u4", "tenant_id": "madio", "name": "New", "role": "user", "username": "new"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["stmt"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


statement = _route("/api/finance/customer-statement", "GET")

SALES = [{"id": "S1", "sale_no": "SO-001", "date": "2026-04-10", "value": 90000, "credited": 10000},
         {"id": "S2", "sale_no": "SO-002", "date": "2026-06-01", "value": 50000}]
INVOICES = [{"id": "I1", "invoice_no": "MF/26-27/0001", "sale_id": "S1", "status": "Sent", "date": "2026-04-12", "total": 100000},
            {"id": "I2", "invoice_no": "T-77", "status": "Sent", "date": "2026-03-20", "total": 20000, "paid": 5000,
             "source": "tally"},
            {"id": "I3", "invoice_no": "MF/26-27/0009", "status": "Draft", "date": "2026-05-01", "total": 999}]
NOTES = [{"id": "C1", "credit_note_no": "CN/26-27/0001", "date": "2026-05-02", "status": "Issued", "total": 10000,
          "invoice_no": "MF/26-27/0001"},
         {"id": "C2", "credit_note_no": "CN/26-27/0002", "date": "2026-05-03", "status": "Cancelled", "total": 4000}]
PAYS = [{"id": "P1", "payment_id": "PAY-1", "date": "2026-04-10", "direction": "In", "amount": 40000, "mode": "Bank",
         "utr": "UTR123"},
        {"id": "P2", "payment_id": "PAY-2", "date": "2026-06-05", "direction": "In", "amount": 30000, "mode": "Other"},
        {"id": "P3", "payment_id": "PAY-3", "date": "2026-06-20", "direction": "Refund", "amount": 2000, "mode": "UPI"}]


# ---- rules ----

def test_entries_count_each_rupee_once():
    e = cs.entries(SALES, INVOICES, NOTES, PAYS)
    kinds = [(x["kind"], x["ref"]) for x in e]
    # The sale-linked invoice is not a second debit; the draft and the cancelled credit note are left out.
    assert ("invoice", "MF/26-27/0001") not in kinds and ("invoice", "MF/26-27/0009") not in kinds
    assert ("credit_note", "CN/26-27/0002") not in kinds
    sale = next(x for x in e if x["ref"] == "SO-001")
    assert sale["debit"] == 10000000                 # value before the credit note: 90,000 + 10,000
    assert "invoice MF/26-27/0001" in sale["detail"]
    tally_paid = next(x for x in e if x["detail"].startswith("Paid as recorded"))
    assert tally_paid["credit"] == 500000 and tally_paid["date"] == "2026-03-20"
    receipt = next(x for x in e if x["ref"] == "PAY-1")
    assert receipt["detail"] == "Receipt · Bank · Ref UTR123"
    assert next(x for x in e if x["ref"] == "PAY-2")["detail"] == "Receipt · Cash"
    refund = next(x for x in e if x["ref"] == "PAY-3")
    assert refund["debit"] == 200000 and refund["kind"] == "refund"
    # Same day: the order before its receipt.
    assert [x["ref"] for x in e if x["date"] == "2026-04-10"] == ["SO-001", "PAY-1"]


def test_statement_opening_running_and_closing():
    out = cs.build(cs.entries(SALES, INVOICES, NOTES, PAYS), "2026-04-01", "2026-06-30")
    # Before April: the Tally invoice 20,000 less 5,000 typed in as paid.
    assert out["opening"] == "15000.00"
    assert [l["balance"] for l in out["lines"]] == [
        "115000.00",   # SO-001 +1,00,000
        "75000.00",    # PAY-1 −40,000
        "65000.00",    # CN −10,000
        "115000.00",   # SO-002 +50,000
        "85000.00",    # PAY-2 −30,000
        "87000.00"]    # refund +2,000
    assert out["debit"] == "152000.00" and out["credit"] == "80000.00"
    assert out["closing"] == "87000.00" and out["closing_side"] == "owed"
    # Closing = opening + debit − credit, to the paisa.
    assert cs.paise(out["opening"]) + cs.paise(out["debit"]) - cs.paise(out["credit"]) == cs.paise(out["closing"])


def test_statement_end_date_and_advance():
    out = cs.build(cs.entries(SALES[:1], [], [], [{"id": "P", "date": "2026-04-01", "amount": 150000}]), "", "2026-04-05")
    assert out["closing"] == "-150000.00" and out["closing_side"] == "advance"
    assert len(out["lines"]) == 1                  # the order on 10 April is after the end date


def test_go_live_paid_on_the_order_counts_once():
    # 60,000 paid at go-live with no receipts, then a 10,000 receipt recorded against the order.
    sale = {"id": "S9", "sale_no": "SO-9", "date": "2026-04-01", "value": 100000, "paid": 70000}
    pay = {"id": "P9", "date": "2026-05-01", "amount": 10000, "against_sale_id": "S9"}
    out = cs.build(cs.entries([sale], [], [], [pay]))
    typed = [l for l in out["lines"] if l["detail"].startswith("Paid as recorded on the order")]
    assert len(typed) == 1 and typed[0]["credit"] == "60000.00" and typed[0]["date"] == "2026-04-01"
    assert out["closing"] == "30000.00"
    # Fully ledgered: no extra line.
    out = cs.build(cs.entries([{**sale, "paid": 10000}], [], [], [pay]))
    assert not any(l["detail"].startswith("Paid as recorded") for l in out["lines"])


def test_cancelled_order_owes_nothing_but_its_refund_shows():
    sale = {"id": "S8", "sale_no": "SO-8", "date": "2026-04-01", "value": 50000, "stage": "Cancelled"}
    pays = [{"id": "a", "date": "2026-04-02", "amount": 20000, "against_sale_id": "S8"},
            {"id": "b", "date": "2026-04-05", "amount": 20000, "direction": "Refund", "against_sale_id": "S8"}]
    out = cs.build(cs.entries([sale], [], [], pays))
    assert [l["kind"] for l in out["lines"]] == ["receipt", "refund"]
    assert out["closing"] == "0.00" and out["closing_side"] == "settled"


def test_paise_is_exact():
    e = cs.entries([], [], [], [{"id": "a", "date": "2026-01-01", "amount": 0.1},
                                 {"id": "b", "date": "2026-01-01", "amount": 0.2}])
    assert cs.build(e)["credit"] == "0.30"


# ---- route ----

async def _seed():
    await server.db.roles.insert_many([{"id": f"role-{k}", "tenant_id": "madio", "name": k, "permissions": v}
                                       for k, v in ROLES.items()])
    await server.db.customers.insert_one(tenancy.stamp({"id": "C-1", "public_id": "pub1", "name": "Rao", "phone": "9"},
                                                       "customers", ADMIN))
    for s in SALES:
        await server.db.sales.insert_one(tenancy.stamp({**s, "customer_id": "C-1", "customer": "Rao"}, "sales", ADMIN))
    for i in INVOICES:
        await server.db.invoices.insert_one(tenancy.stamp({**i, "customer_id": "C-1" if not i.get("sale_id") else "",
                                                           "customer": "Rao"}, "invoices", ADMIN))
    for n in NOTES:
        await server.db.credit_notes.insert_one(tenancy.stamp({**n, "invoice_id": "I1"}, "credit_notes", ADMIN))
    # P2 has no customer_id: it is found through its sales order.
    for p in PAYS:
        extra = {"against_sale_id": "S2"} if p["id"] == "P2" else {"customer_id": "C-1"}
        await server.db.payments.insert_one(tenancy.stamp({**p, **extra}, "payments", ADMIN))
    # Another customer's receipt and another company's sale stay out.
    await server.db.payments.insert_one(tenancy.stamp({"id": "PX", "customer_id": "C-2", "date": "2026-05-01",
                                                       "amount": 7777, "direction": "In"}, "payments", ADMIN))
    await server.db.sales.insert_one(tenancy.stamp({"id": "SX", "sale_no": "X", "customer_id": "C-1", "date": "2026-05-01",
                                                    "value": 5555}, "sales", OTHER))


def test_route_builds_the_statement_by_public_id():
    async def go():
        await _seed()
        out = await statement(customer_id="pub1", start="2026-04-01", end="2026-06-30", user=ADMIN)
        assert out["customer"]["name"] == "Rao"
        assert out["opening"] == "15000.00" and out["closing"] == "87000.00"
        refs = [l["ref"] for l in out["lines"]]
        assert "PAY-2" in refs and "PX" not in refs and "X" not in refs
    run(go())


def test_route_checks_dates_and_access():
    async def go():
        await _seed()
        with pytest.raises(HTTPException) as e:
            await statement(customer_id="C-1", start="2026-07-01", end="2026-04-01", user=ADMIN)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException) as e:
            await statement(customer_id="nope", user=ADMIN)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:
            await statement(customer_id="C-1", user=OTHER)
        assert e.value.status_code == 404
        # A Role limited to its own sales may not see a whole customer's account, nor may an account with no Role.
        for who in (REP, ROLELESS):
            with pytest.raises(HTTPException) as e:
                await statement(customer_id="C-1", user=who)
            assert e.value.status_code == 403
        # The accounts team's cashbook grant is enough.
        out = await statement(customer_id="C-1", start="2026-04-01", end="2026-06-30", user=ACCOUNTS)
        assert out["closing"] == "87000.00"
    run(go())
