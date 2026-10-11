"""Project costing and the project page: who may read and change them, and one order per quote.

Project costing (estimated and actual cost, gross profit, margin) and the project summary ride
the Projects grant, by design (docs: Delivery go-live). What they must not do is hand out
another module's records or another company's project:

* GET /projects/{id}/summary returned the project's payment receipts (amount, mode, bank
  reference) and its quotations (numbers, totals) to a Role that has the Projects grant and
  nothing else. Receipts need a money grant (sales, invoice-gen or cashbook) and quotations
  need the Quotes grant, as they do everywhere else. The totals the project page needs to show
  payment status (received, pending, overdue) stay with the Projects grant.
* A project id from another company reads as absent on every project route.
* Costing refuses a negative amount and keeps nothing from the refused request.

And a conversion that is pressed twice at once (a double click, a retried mobile call) made two
orders for one quote with the same order number: the "is there already an order?" check and the
insert were separate steps, so both requests passed the check. Conversions now take turns.

HTTP-level where it can be, real app, in-memory database, synthetic data."""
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
OTHER = "other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def _user(uid, username, role="user", tenant=TENANT, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": ["projects"], "created_at": NOW, **extra}


WHO = {"boss": ("adm", "admin"), "legacy": ("leg", "user"), "viewer": ("vw", "user"), "supervisor": ("sup", "user"),
       "seller": ("sel", "user"), "quoter": ("quo", "user"), "leadonly": ("lo", "user"), "outsider": ("out", "admin")}


async def _seed(db):
    await db.users.insert_many([
        _user("adm", "boss", "admin", pages=None),
        _user("leg", "legacy"),                                         # no Role: the pages era
        _user("vw", "viewer", role_id="r-view"),
        _user("sup", "supervisor", role_id="r-sup"),
        _user("sel", "seller", role_id="r-sel"),
        _user("quo", "quoter", role_id="r-quo"),
        _user("lo", "leadonly", role_id="r-lead"),
        _user("out", "outsider", "admin", tenant=OTHER, pages=None),
    ])
    await db.roles.insert_many([
        {"id": "r-view", "tenant_id": TENANT, "name": "Project viewer", "permissions": [grant("projects", "view")]},
        {"id": "r-sup", "tenant_id": TENANT, "name": "Supervisor", "permissions": [grant("projects", "view", "edit")]},
        {"id": "r-sel", "tenant_id": TENANT, "name": "Seller", "permissions": [grant("projects", "view"), grant("sales", "view")]},
        {"id": "r-quo", "tenant_id": TENANT, "name": "Quoter", "permissions": [grant("projects", "view"), grant("quotes", "view")]},
        {"id": "r-lead", "tenant_id": TENANT, "name": "Leads", "permissions": [grant("leads", "view")]},
    ])
    await db.projects.insert_many([
        {"id": "p1", "tenant_id": TENANT, "project_no": "P-1", "customer": "Acme", "division": "Furniture", "value": 500000.0,
         "stage": "Execution", "sale_id": "s1", "quote_id": "q1", "created_at": NOW,
         "costing": {"estimated": {"Material": 200000.0}, "actual": {"Material": 260000.0, "Labour": 40000.0}}},
        {"id": "px", "tenant_id": OTHER, "project_no": "P-X", "customer": "Elsewhere", "division": "Furniture", "value": 10000.0,
         "stage": "Survey", "created_at": NOW, "costing": {"estimated": {"Material": 1.0}, "actual": {}}},
    ])
    await db.payments.insert_one({"id": "pay1", "tenant_id": TENANT, "date": "2026-10-02", "amount": 150000.0, "direction": "In",
                                  "mode": "UPI", "reference": "UTR123456", "against_sale_id": "s1", "created_at": NOW})
    await db.quotes.insert_one({"id": "q1", "tenant_id": TENANT, "quote_no": "AF-1", "version": 1, "stage": "Won", "status": "Won",
                                "grand_total": 500000.0, "by_user": "Rep One", "date": "2026-09-01", "created_at": NOW})


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["project_access"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _do(client, who, method, path, body=None):
    uid, role = WHO[who]
    headers = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, path, headers=headers, **({"json": body} if body is not None else {}))


def _stored_costing(db, pid="p1"):
    return asyncio.run(db.projects.find_one({"id": pid}, {"_id": 0}))["costing"]


# --- costing ----------------------------------------------------------------------------------

@pytest.mark.parametrize("who,can_read,can_edit", [
    ("boss", True, True), ("legacy", True, True), ("supervisor", True, True),
    ("viewer", True, False), ("seller", True, False), ("quoter", True, False),
    ("leadonly", False, False),
])
def test_costing_follows_the_projects_grant(world, who, can_read, can_edit):
    client, db = world
    before = _stored_costing(db)
    assert _do(client, who, "GET", "/api/projects/p1/costing").status_code == (200 if can_read else 403), who
    r = _do(client, who, "PUT", "/api/projects/p1/costing", {"actual": {"Material": 111.0}})
    assert r.status_code == (200 if can_edit else 403), (who, r.status_code, r.text[:120])
    assert (_stored_costing(db)["actual"]["Material"] == 111.0) == can_edit
    if not can_edit:
        assert _stored_costing(db) == before, "a refused edit must leave the costing alone"


def test_costing_still_adds_up(world):
    client, _ = world
    body = _do(client, "supervisor", "GET", "/api/projects/p1/costing").json()
    assert (body["revenue"], body["actual_total"], body["gross_profit"], body["margin_pct"]) == (500000.0, 300000.0, 200000.0, 40.0)
    assert (body["amount_received"], body["amount_pending"], body["payment_status"]) == (150000.0, 350000.0, "PARTIAL")


def test_a_negative_cost_is_refused_and_nothing_is_kept(world):
    client, db = world
    before = _stored_costing(db)
    r = _do(client, "supervisor", "PUT", "/api/projects/p1/costing",
            {"estimated": {"Material": 5.0}, "actual": {"Labour": -1.0}, "next_payment_due": "2026-12-01"})
    assert r.status_code == 400
    assert _stored_costing(db) == before
    assert not asyncio.run(db.projects.find_one({"id": "p1"})).get("next_payment_due")


def test_a_project_of_another_company_reads_as_absent(world):
    client, db = world
    for method, path, body in (("GET", "/api/projects/px/costing", None), ("PUT", "/api/projects/px/costing", {"actual": {"Material": 9.0}}),
                               ("GET", "/api/projects/px/summary", None), ("GET", "/api/projects/px/workflow", None)):
        assert _do(client, "boss", method, path, body).status_code == 404, (method, path)
    assert _stored_costing(db, "px")["actual"] == {}
    # and the other company's administrator cannot reach ours
    assert _do(client, "outsider", "GET", "/api/projects/p1/costing").status_code == 404
    assert _do(client, "outsider", "PUT", "/api/projects/p1/costing", {"actual": {"Material": 9.0}}).status_code == 404
    assert _stored_costing(db)["actual"]["Material"] == 260000.0


# --- the project page shows what the Role may open ---------------------------------------------

@pytest.mark.parametrize("who,payments,quotes", [
    ("boss", True, True), ("legacy", True, True),          # administrators and accounts without a Role: as before
    ("seller", True, False),                                # sales grant: receipts, no quotations
    ("quoter", False, True),                                # quotes grant: quotations, no receipts
    ("viewer", False, False), ("supervisor", False, False), # the Projects grant alone
])
def test_the_project_summary_holds_only_what_the_role_may_open(world, who, payments, quotes):
    client, _ = world
    r = _do(client, who, "GET", "/api/projects/p1/summary")
    assert r.status_code == 200, (who, r.status_code)
    body = r.json()
    assert bool(body["payments"]) == payments, who
    assert bool(body["quotes"]) == quotes, who
    # the page's own payment status is a Projects matter and stays
    assert body["costing"]["amount_received"] == 150000.0 and body["costing"]["payment_status"] == "PARTIAL", who
    if not payments:
        assert "UTR123456" not in r.text and "UPI" not in r.text, f"{who} was shown a receipt's mode or bank reference"
    if not quotes:
        assert "AF-1" not in r.text, f"{who} was shown a quotation number"


def test_the_summary_needs_the_projects_grant_at_all(world):
    client, _ = world
    assert _do(client, "leadonly", "GET", "/api/projects/p1/summary").status_code == 403


# --- one order per quote, however the requests arrive ---------------------------------------------

ADMIN = {"id": "adm", "tenant_id": TENANT, "username": "boss", "name": "Boss", "role": "admin"}


def _quote(db, qid, no, value=50000.0):
    asyncio.run(db.quotes.insert_one({"id": qid, "tenant_id": TENANT, "quote_no": no, "date": "2026-10-01", "customer": f"Cust {no}",
                                      "phone": "9876543210", "value": value, "subtotal": value, "grand_total": value,
                                      "division": "Furniture", "version": 1, "created_at": NOW}))


@pytest.fixture()
def slow_database_answers(monkeypatch):
    """A real database answers after the event loop has moved on to another request; the in-memory
    one answers at once, which hides the gap between "is there an order?" and "make one"."""
    def slowed(real):
        async def slow(*args, **kwargs):
            await asyncio.sleep(0)
            return await real(*args, **kwargs)
        return slow

    # one pause before the order is looked for, one between numbering it and saving it
    monkeypatch.setattr(server, "_refresh_quote_totals", slowed(server._refresh_quote_totals))
    monkeypatch.setattr(server, "_link", slowed(server._link))


def test_pressing_convert_twice_at_once_makes_one_order(world, slow_database_answers):
    _, db = world
    _quote(db, "qa", "Q-A")

    async def twice():
        return await asyncio.gather(server.quote_to_sale("qa", user=ADMIN), server.quote_to_sale("qa", user=ADMIN))

    first, second = asyncio.run(twice())
    assert first["id"] == second["id"]
    assert asyncio.run(db.sales.count_documents({"quote_id": "qa"})) == 1
    assert asyncio.run(db.projects.count_documents({"sale_id": first["id"]})) == 1


def test_converting_two_quotes_at_once_gives_two_different_order_numbers(world, slow_database_answers):
    _, db = world
    _quote(db, "qb", "Q-B")
    _quote(db, "qc", "Q-C")

    async def both():
        return await asyncio.gather(server.quote_to_sale("qb", user=ADMIN), server.quote_to_sale("qc", user=ADMIN))

    first, second = asyncio.run(both())
    assert first["id"] != second["id"]
    assert first["sale_no"] != second["sale_no"], "two orders were given the same number"
