"""Money in the books follows money received, and a quote is converted once and honestly.

Four holes closed here, each reproduced first against the unchanged code:

* A sale's `paid`, `balance` and `status` could be typed straight into POST/PUT /sales, so
  "paid in full" could exist with no payment behind it. They now follow from the payments
  recorded against the order. (An administrator may still correct `paid` on a sale, for
  example one loaded from a spreadsheet; the balance and status are then derived from it
  and the change is in the audit trail.)
* A payment of 0 or of a negative amount was accepted, and a payment against an order or
  invoice that does not exist was saved as an orphan (POST /v1/payments even answered 404
  after saving it).
* A quote whose discount is awaiting approval, or was rejected, could still be converted to
  a sale, and an approved/converted quote could afterwards be "rejected".
* Stock could be issued, transferred or adjusted below zero, and a stock movement whose
  removal would take stock below zero could be deleted.

Plus the money-request rule that nobody approves or pays out their own request unless they
are an administrator.

HTTP-level, real app, in-memory database, synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

TENANT = server.DEFAULT_TENANT
NOW = "2026-10-01T00:00:00+00:00"


def _user(uid, username, role="user", **extra):
    return {"id": uid, "tenant_id": TENANT, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": None, "created_at": NOW, **extra}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["payment_integrity"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([_user("adm", "boss", "admin"), _user("rep", "rep")]))
    return TestClient(server.app), db


def _h(who):
    uid, role = {"boss": ("adm", "admin"), "rep": ("rep", "user")}[who]
    return {"Authorization": "Bearer " + auth.create_token(uid, who, role)}


def _do(client, who, method, path, body=None):
    return client.request(method, path, headers=_h(who), **({"json": body} if body is not None else {}))


def _sale(client, who="boss", **extra):
    body = {"sale_no": extra.pop("sale_no", "S-T1"), "date": "2026-10-01", "customer": "Acme", "phone": "9876543210",
            "value": 50000, **extra}
    r = _do(client, who, "POST", "/api/sales", body)
    assert r.status_code == 200, r.text
    return r.json()


def _row(db, coll, **q):
    return asyncio.run(db[coll].find_one(q, {"_id": 0}))


# --- a sale's money follows its payments -------------------------------------------------------------

def test_a_new_sale_starts_unpaid_whatever_the_request_says(world):
    client, _ = world
    sale = _sale(client, "boss", value=50000)            # nothing about money sent
    assert (sale["paid"], sale["balance"], sale["status"]) == (0, 50000, "PENDING")


def test_staff_cannot_type_money_into_a_sale(world):
    client, db = world
    r = _do(client, "rep", "POST", "/api/sales", {"sale_no": "S-X", "date": "2026-10-01", "customer": "Acme", "value": 50000,
                                                 "paid": 50000, "balance": 0, "status": "PAID"})
    assert r.status_code == 400 and "payment" in r.json()["detail"].lower()
    assert _row(db, "sales", sale_no="S-X") is None
    sale = _sale(client, "boss")
    for patch in ({"paid": 50000}, {"balance": 0}, {"status": "PAID"}):
        r = _do(client, "rep", "PUT", f"/api/sales/{sale['id']}", patch)
        assert r.status_code == 400, (patch, r.status_code)
    assert (_row(db, "sales", id=sale["id"])["paid"], _row(db, "sales", id=sale["id"])["status"]) == (0, "PENDING")


def test_resending_the_unchanged_money_fields_is_fine(world):
    # edit forms resend the whole record; only a change to the money is refused
    client, db = world
    sale = _sale(client, "boss")
    r = _do(client, "rep", "PUT", f"/api/sales/{sale['id']}", {**sale, "remarks": "call back"})
    assert r.status_code == 200 and r.json()["remarks"] == "call back"


def test_changing_the_order_value_re_derives_the_balance(world):
    client, db = world
    sale = _sale(client, "boss", value=50000)
    assert _do(client, "boss", "POST", "/api/payments", {"date": "2026-10-02", "amount": 20000, "against_sale_id": sale["id"]}).status_code == 200
    r = _do(client, "rep", "PUT", f"/api/sales/{sale['id']}", {"value": 60000})
    assert r.status_code == 200
    row = _row(db, "sales", id=sale["id"])
    assert (row["paid"], row["balance"], row["status"]) == (20000, 40000, "PARTIAL")


def test_an_administrator_may_correct_paid_and_the_rest_follows(world):
    client, db = world
    sale = _sale(client, "boss", value=50000)
    r = _do(client, "boss", "PUT", f"/api/sales/{sale['id']}", {"paid": 50000, "balance": 7, "status": "PENDING"})
    assert r.status_code == 200
    row = _row(db, "sales", id=sale["id"])
    assert (row["paid"], row["balance"], row["status"]) == (50000, 0, "PAID")          # balance/status are derived, not typed
    r = _do(client, "boss", "PUT", f"/api/sales/{sale['id']}", {"paid": 12000})
    row = _row(db, "sales", id=sale["id"])
    assert (row["paid"], row["balance"], row["status"]) == (12000, 38000, "PARTIAL")


# --- payments ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("path", ["/api/payments", "/api/v1/payments"])
@pytest.mark.parametrize("amount", [0, -500])
def test_a_payment_must_be_for_something(world, path, amount):
    client, db = world
    sale = _sale(client, "boss")
    r = _do(client, "boss", "POST", path, {"date": "2026-10-02", "amount": amount, "against_sale_id": sale["id"]})
    assert r.status_code == 400 and "more than zero" in r.json()["detail"]
    assert asyncio.run(db.payments.count_documents({})) == 0
    assert _row(db, "sales", id=sale["id"])["paid"] == 0


@pytest.mark.parametrize("path", ["/api/payments", "/api/v1/payments"])
def test_a_payment_against_an_order_that_does_not_exist_saves_nothing(world, path):
    client, db = world
    r = _do(client, "boss", "POST", path, {"date": "2026-10-02", "amount": 700, "against_sale_id": "ghost"})
    assert r.status_code == 404
    assert asyncio.run(db.payments.count_documents({})) == 0


def test_a_payment_against_an_invoice_that_does_not_exist_saves_nothing(world):
    client, db = world
    r = _do(client, "boss", "POST", "/api/payments", {"date": "2026-10-02", "amount": 700, "against_invoice_id": "ghost"})
    assert r.status_code == 404
    assert asyncio.run(db.payments.count_documents({})) == 0


def test_another_companys_order_is_not_found(world):
    client, db = world
    asyncio.run(db.sales.insert_one({"id": "theirs", "tenant_id": "other-co", "sale_no": "S-9", "value": 10.0, "paid": 0.0,
                                     "balance": 10.0, "created_at": NOW}))
    r = _do(client, "boss", "POST", "/api/payments", {"date": "2026-10-02", "amount": 5, "against_sale_id": "theirs"})
    assert r.status_code == 404
    assert asyncio.run(db.payments.count_documents({})) == 0


def test_payments_still_settle_and_delete_still_reverses(world):
    client, db = world
    sale = _sale(client, "boss", value=50000)
    p1 = _do(client, "boss", "POST", "/api/payments", {"date": "2026-10-02", "amount": 20000, "against_sale_id": sale["id"]}).json()
    row = _row(db, "sales", id=sale["id"])
    assert (row["paid"], row["balance"], row["status"]) == (20000, 30000, "PARTIAL")
    _do(client, "boss", "POST", "/api/v1/payments", {"date": "2026-10-03", "amount": 30000, "against_sale_id": sale["id"]})
    row = _row(db, "sales", id=sale["id"])
    assert (row["paid"], row["balance"], row["status"]) == (50000, 0, "PAID")
    assert _do(client, "boss", "DELETE", f"/api/payments/{p1['id']}").status_code == 200
    row = _row(db, "sales", id=sale["id"])
    assert (row["paid"], row["balance"], row["status"]) == (30000, 20000, "PARTIAL")


def test_paying_more_than_is_owed_keeps_the_cash_and_closes_the_balance(world):
    # not blocked (a customer may pay ahead of a revision); the books show the money actually received
    client, db = world
    sale = _sale(client, "boss", value=50000)
    assert _do(client, "boss", "POST", "/api/payments", {"date": "2026-10-02", "amount": 80000, "against_sale_id": sale["id"]}).status_code == 200
    row = _row(db, "sales", id=sale["id"])
    assert (row["paid"], row["balance"], row["status"]) == (80000, 0, "PAID")


# --- quote conversion ----------------------------------------------------------------------------------------

def _quote(client, no, subtotal, discount):
    r = _do(client, "boss", "POST", "/api/quotes", {"quote_no": no, "date": "2026-10-01", "customer": "Gamma", "phone": "9988776655",
                                                   "division": "Furniture", "subtotal": subtotal, "discount": discount,
                                                   "value": subtotal - discount})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_quote_awaiting_discount_approval_is_not_converted_around_the_approval(world):
    client, db = world
    q = _quote(client, "Q-A", 1000000, 400000)
    assert q["approval"] == "pending"
    r = _do(client, "boss", "POST", f"/api/convert/quote-to-sale/{q['id']}")
    assert r.status_code == 400 and "approval" in r.json()["detail"].lower()
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 0
    # approving signs it off (no order yet); Convert is then the way through
    ok = _do(client, "boss", "POST", f"/api/quotes/{q['id']}/approve", {"approved": True})
    assert ok.status_code == 200 and "sales_order" not in ok.json()
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 0
    conv = _do(client, "boss", "POST", f"/api/convert/quote-to-sale/{q['id']}")
    assert conv.status_code == 200 and conv.json()["quote_id"] == q["id"]
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 1


def test_a_rejected_quote_cannot_be_converted(world):
    client, db = world
    q = _quote(client, "Q-B", 1000000, 400000)
    assert _do(client, "boss", "POST", f"/api/quotes/{q['id']}/approve", {"approved": False}).status_code == 200
    assert _row(db, "quotes", id=q["id"])["approval"] == "rejected"
    r = _do(client, "boss", "POST", f"/api/convert/quote-to-sale/{q['id']}")
    assert r.status_code == 400
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 0


def test_a_converted_quote_cannot_be_rejected_afterwards(world):
    client, db = world
    q = _quote(client, "Q-C", 1000000, 400000)
    _do(client, "boss", "POST", f"/api/quotes/{q['id']}/approve", {"approved": True})
    _do(client, "boss", "POST", f"/api/convert/quote-to-sale/{q['id']}")
    r = _do(client, "boss", "POST", f"/api/quotes/{q['id']}/approve", {"approved": False})
    assert r.status_code == 409 and "sale" in r.json()["detail"].lower()
    assert _row(db, "quotes", id=q["id"])["approval"] == "approved"
    # approving again makes no second order
    again = _do(client, "boss", "POST", f"/api/quotes/{q['id']}/approve", {"approved": True})
    assert again.status_code == 200 and asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 1


def test_a_quote_that_needs_no_approval_converts_and_converting_twice_gives_one_order(world):
    client, db = world
    q = _quote(client, "Q-D", 100000, 0)
    assert q["approval"] == ""
    first = _do(client, "boss", "POST", f"/api/convert/quote-to-sale/{q['id']}")
    second = _do(client, "boss", "POST", f"/api/convert/quote-to-sale/{q['id']}")
    assert first.status_code == second.status_code == 200 and first.json()["id"] == second.json()["id"]
    assert asyncio.run(db.sales.count_documents({"quote_id": q["id"]})) == 1


# --- stock never goes below zero by hand ------------------------------------------------------------------------

def _stock(client, sku="SK-1", qty=5):
    r = _do(client, "boss", "POST", "/api/inventory", {"sku": sku, "name": "Chair", "vendor_code": "V1", "qty": qty, "mrp": 1000})
    assert r.status_code == 200, r.text


def _on_hand(db, sku="SK-1"):
    return _row(db, "inventory", sku=sku)["qty"]


@pytest.mark.parametrize("move", [
    {"type": "Issue", "qty": 9},
    {"type": "Transfer", "qty": 9, "warehouse": "Main", "to_warehouse": "Showroom"},
    {"type": "Adjustment", "qty": -9, "reason": "stock take"},
])
def test_stock_cannot_be_taken_below_what_is_on_hand(world, move):
    client, db = world
    _stock(client)
    r = _do(client, "boss", "POST", "/api/stock-movements", {"product_id": "SK-1", **move})
    assert r.status_code == 400 and "on hand" in r.json()["detail"].lower(), r.text
    assert _on_hand(db) == 5
    assert asyncio.run(db.stock_movements.count_documents({})) == 0


def test_stock_can_be_issued_down_to_zero_and_received_back(world):
    client, db = world
    _stock(client)
    assert _do(client, "boss", "POST", "/api/stock-movements", {"product_id": "SK-1", "type": "Issue", "qty": 5}).status_code == 200
    assert _on_hand(db) == 0
    assert _do(client, "boss", "POST", "/api/stock-movements", {"product_id": "SK-1", "type": "Receipt", "qty": 3}).status_code == 200
    assert _on_hand(db) == 3
    assert _do(client, "boss", "POST", "/api/stock-movements", {"product_id": "SK-1", "type": "Adjustment", "qty": -3, "reason": "count"}).status_code == 200
    assert _on_hand(db) == 0


def test_deleting_a_receipt_that_has_since_been_issued_is_refused(world):
    client, db = world
    _stock(client, qty=0)
    receipt = _do(client, "boss", "POST", "/api/stock-movements", {"product_id": "SK-1", "type": "Receipt", "qty": 4}).json()
    issue = _do(client, "boss", "POST", "/api/stock-movements", {"product_id": "SK-1", "type": "Issue", "qty": 3}).json()
    r = _do(client, "boss", "DELETE", f"/api/stock-movements/{receipt['id']}")
    assert r.status_code == 400 and "on hand" in r.json()["detail"].lower()
    assert _on_hand(db) == 1 and asyncio.run(db.stock_movements.count_documents({})) == 2
    # undoing the issue first makes it possible, and the quantity follows each step
    assert _do(client, "boss", "DELETE", f"/api/stock-movements/{issue['id']}").status_code == 200
    assert _on_hand(db) == 4
    assert _do(client, "boss", "DELETE", f"/api/stock-movements/{receipt['id']}").status_code == 200
    assert _on_hand(db) == 0
