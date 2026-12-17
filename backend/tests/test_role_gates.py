"""A Role only opens what its matrix grants, on the routes that move money or workflow.

The Role Manager matrix used to be enforced only by the make_crud() list/create/
edit/delete routes. Everything that sat beside them — recording or deleting a
payment, re-pricing or revising a quote, moving a project's stage, converting a
lead, the finance reports — answered any signed-in person, so a Role that granted
only `leads: view` could still post a payment or read the whole receivables book.

Each case below is a route and the roles that may use it; every other role must be
refused (403) with nothing written. Administrators and accounts that have no Role
(every account that existed before Roles) keep working exactly as before.

Over HTTP, against the real app, with an in-memory database and synthetic data."""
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
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ROLES = {
    # Can see leads and nothing else.
    "leads-only": [grant("leads", "view")],
    # A sales team member: the sales side of the house, company-wide.
    "sales": [grant(m, "view", "create", "edit")
              for m in ("leads", "customers", "quotes", "sales", "visitors", "analytics", "projects")],
    # Accounts as seeded: money modules, may approve, may not delete.
    "accounts": [grant(m, "view", "create", "edit", "approve") for m in ("invoice-gen", "cashbook")],
    # The same, once an admin has also ticked Delete.
    "accounts-can-delete": [grant(m, "view", "create", "edit", "delete") for m in ("invoice-gen", "cashbook")],
    # A salesperson limited to their own records.
    "rep-own": [grant(m, "view", "create", "edit", scope="own") for m in ("leads", "quotes", "sales", "analytics")],
    # The stock room: inventory and nothing to do with customers or money.
    "stock-only": [grant("inventory", "view", "create", "edit", "delete")],
}
ROLE_USERS = list(ROLES)
STRICT_ROLES = True
ALWAYS = {"boss"}                  # an administrator; an account with no Role is now refused (F14)


def _user(uid, username, role="user", **extra):
    return {"id": uid, "tenant_id": TENANT, "username": username,
            "name": "Own Rep" if username == "rep-own" else username.title(),
            "role": role, "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": None,
            "created_at": NOW, **extra}


async def _seed(db):
    users = [_user("u-boss", "boss", "admin"),
             _user("u-legacy", "legacy", pages=["leads"])]       # the pages list is UI-only
    users += [_user(f"u-{r}", r, role_id=f"role-{r}") for r in ROLES]
    await db.users.insert_many(users)
    await db.roles.insert_many([{"id": f"role-{r}", "tenant_id": TENANT, "name": r, "permissions": p}
                                for r, p in ROLES.items()])
    sale = {"tenant_id": TENANT, "date": "2026-10-01", "customer": "Acme Buyer", "phone": "9876543210",
            "value": 900000.0, "paid": 250000.0, "balance": 650000.0, "status": "PARTIAL",
            "division": "Furniture", "created_at": NOW}
    await db.sales.insert_many([{**sale, "id": "s1", "sale_no": "S-1", "by_user": "Own Rep"},
                                {**sale, "id": "s2", "sale_no": "S-2", "by_user": "Someone Else"}])
    await db.payments.insert_one({"id": "pm1", "tenant_id": TENANT, "payment_id": "PAY-0001", "date": "2026-10-01",
                                  "amount": 250000.0, "customer": "Acme Buyer", "phone": "9876543210", "direction": "In",
                                  "against_sale_id": "s1", "created_at": NOW})
    base_quote = {"tenant_id": TENANT, "date": "2026-10-01", "customer": "Acme Buyer", "phone": "9876543210",
                  "value": 900000.0, "subtotal": 900000.0, "grand_total": 900000.0, "version": 1,
                  "division": "Furniture", "stage": "Quoted", "created_at": NOW}
    await db.quotes.insert_many([{**base_quote, "id": "q1", "quote_no": "AF-1", "by_user": "Own Rep"},
                                 {**base_quote, "id": "q2", "quote_no": "AF-2", "by_user": "Someone Else"}])
    base_lead = {"tenant_id": TENANT, "name": "Ravi", "date": "2026-10-01", "stage": "New", "source": "Walk-in",
                 "reference": "x", "created_at": NOW, "log": []}
    await db.leads.insert_many([{**base_lead, "id": "l1", "phone": "9876543210", "assigned_to": "Own Rep"},
                                {**base_lead, "id": "l2", "phone": "9123456780", "assigned_to": "Someone Else"}])
    await db.projects.insert_one({"id": "p1", "tenant_id": TENANT, "project_no": "P-1", "customer": "Acme Buyer",
                                  "phone": "9876543210", "stage": "Survey", "division": "Furniture", "created_at": NOW})
    await db.dw_surveys.insert_one({"id": "ds1", "tenant_id": TENANT, "survey_id": "DW-2610-001", "date": "2026-10-01",
                                    "customer": "Acme Buyer", "phone": "9876543210", "created_at": NOW})
    # A second, never-quoted survey for the delete gate: a quoted survey can't be deleted (docs/DATA_MODEL_FIXES.md).
    await db.dw_surveys.insert_one({"id": "ds2", "tenant_id": TENANT, "survey_id": "DW-2610-002", "date": "2026-10-01",
                                    "customer": "Acme Buyer", "phone": "9876543210", "created_at": NOW})
    await db.visitors.insert_one({"id": "v1", "tenant_id": TENANT, "name": "Meera", "phone": "9000000001",
                                  "date": "2026-10-01", "stage": "New", "created_at": NOW})


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["role_gates"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _headers(who):
    uid = {"boss": "u-boss", "legacy": "u-legacy"}.get(who, f"u-{who}")
    role = "admin" if who == "boss" else "user"
    return {"Authorization": "Bearer " + auth.create_token(uid, who, role)}


# By bank: a cash ("Other", the model default) receipt is the admin's and promoters' alone (test_cash_receipts_admin_only.py).
PAY = {"date": "2026-10-02", "amount": 111, "against_sale_id": "s1", "mode": "Bank"}
SPLIT = {"payment_mode": "BANK_TRANSFER", "receipt_date": "2026-10-02",
         "bank_transfer_component": {"taxable_amount": 1000, "gst_rate": 18}}
LOG = {"project_id": "p1", "log_date": "2026-10-02", "supervisor_name": "X", "work_completed_today": "Boxed up"}

MONEY = {"sales", "accounts", "accounts-can-delete"}          # sales or accounts, company-wide
RECEIPT_WRITERS = MONEY | {"rep-own"}                        # + a rep, on their own orders (see below)
ACCOUNTS = {"accounts", "accounts-can-delete"}               # the money modules themselves
REPORTS = {"sales", "accounts", "accounts-can-delete"}
QUOTES = {"sales", "rep-own"}

# (label, method, path, body, roles that may use it)
ROUTES = [
    ("receipts: list", "GET", "/api/payments", None, MONEY),
    ("receipts: record", "POST", "/api/payments", PAY, RECEIPT_WRITERS),
    ("receipts: record against an order", "POST", "/api/v1/payments", PAY, RECEIPT_WRITERS),
    ("receipts: delete", "DELETE", "/api/payments/pm1", None, {"accounts-can-delete"}),
    ("outstanding", "GET", "/api/outstanding", None, MONEY),
    ("finance payments: list", "GET", "/api/finance/payments", None, ACCOUNTS),
    ("finance payments: record", "POST", "/api/finance/payments", SPLIT, ACCOUNTS),
    ("reports", "GET", "/api/reports", None, REPORTS),
    ("data health", "GET", "/api/reports/data-health", None, REPORTS),
    ("division pulse", "GET", "/api/reports/division-pulse", None, REPORTS),
    ("command centre", "GET", "/api/overview/command-centre", None, REPORTS),
    ("pipeline analytics", "GET", "/api/analytics/pipeline", None, REPORTS),
    ("revenue analytics", "GET", "/api/analytics/revenue", None, REPORTS),
    ("quote: read", "GET", "/api/quotes/q1", None, QUOTES),
    ("quote: pdf", "GET", "/api/quotes/q1/pdf", None, QUOTES),
    ("quote: workspace", "GET", "/api/quotes/q1/workspace", None, QUOTES),
    ("quote: follow-ups", "GET", "/api/quotes/followups", None, QUOTES),
    ("quote: save total", "POST", "/api/quotes/q1/save-total", {"discount": 0}, QUOTES),
    ("quote: revise", "POST", "/api/quotes/q1/revise", None, QUOTES),
    ("convert lead to quote", "POST", "/api/convert/lead-to-quote/l1", None, QUOTES),
    ("start project from lead", "POST", "/api/leads/l1/start-project", None, {"sales"}),
    ("convert survey to quote", "POST", "/api/convert/survey-to-quote/ds1", None, QUOTES),
    ("convert visitor to lead", "POST", "/api/convert/visitor-to-lead/v1", None, {"sales"}),
    ("project: change stage", "PUT", "/api/projects/p1/stage", {"stage": "Execution"}, {"sales"}),
    ("project: read daily logs", "GET", "/api/projects/p1/daily-logs", None, {"sales"}),
    ("project: add a daily log", "POST", "/api/projects/p1/daily-logs", LOG, {"sales"}),
    ("D&W surveys: list", "GET", "/api/dw-surveys", None, QUOTES),
    ("D&W surveys: create", "POST", "/api/dw-surveys", {"customer": "Z"}, QUOTES),
    ("D&W surveys: edit", "PUT", "/api/dw-surveys/ds1", {"customer": "Z2"}, QUOTES),
    ("D&W surveys: delete", "DELETE", "/api/dw-surveys/ds2", None, set()),
    ("projects: list", "GET", "/api/projects", None, {"sales", "rep-own", "accounts", "accounts-can-delete", "stock-only"}),
    ("customer lookup", "GET", "/api/customers/search?q=Acme", None, {"sales", "rep-own", "leads-only"}),
    ("customer duplicates", "GET", "/api/customers/duplicates?name=Acme%20Buyer", None, {"sales", "rep-own", "leads-only"}),
    ("stakeholder search", "GET", "/api/stakeholders/search?query=Acme", None, {"sales"}),
    ("stock ledger summary", "GET", "/api/stock-movements/summary", None, {"stock-only"}),
    ("inventory analytics", "GET", "/api/analytics/inventory", None, {"stock-only"}),
    ("notification log", "GET", "/api/notifications", None, {"sales", "rep-own", "leads-only"}),
    ("agent conversations", "GET", "/api/agent-conversations?phone=9876543210", None, {"sales", "rep-own", "leads-only"}),
]
ROUTE_IDS = [f"{m} {p}" for _l, m, p, _b, _a in ROUTES]

WATCHED = ("payments", "sales", "quotes", "quote_lines", "projects", "leads", "dw_surveys", "finance_payments",
           "cashbook_entries", "project_daily_logs", "visitors", "tasks")


def _snapshot(db):
    async def grab():
        return {c: sorted(await db[c].find({}, {"_id": 0}).to_list(1000), key=lambda r: r.get("id", ""))
                for c in WATCHED}
    return asyncio.run(grab())


def _call(client, who, method, path, body):
    kw = {"headers": _headers(who)}
    if body is not None:
        kw["json"] = body
    return client.request(method, path, **kw)


def _cases():
    for label, method, path, body, allowed in ROUTES:
        for who in ROLE_USERS + sorted(ALWAYS):
            yield pytest.param(label, method, path, body, who, who in allowed or who in ALWAYS,
                               id=f"{method} {path} as {who}")


@pytest.mark.parametrize("label,method,path,body,who,may", list(_cases()))
def test_route_follows_the_role_matrix(world, label, method, path, body, who, may):
    client, db = world
    before = _snapshot(db)
    r = _call(client, who, method, path, body)
    if may:
        assert r.status_code == 200, f"{label}: {who} should be allowed, got {r.status_code} {r.text[:200]}"
    else:
        assert r.status_code == 403, f"{label}: {who} should be refused, got {r.status_code} {r.text[:200]}"
        assert "Not permitted" in r.json()["detail"]
        assert _snapshot(db) == before, f"{label}: a refused request changed data"


def test_every_gated_route_is_covered_for_every_role():
    assert len(ROUTES) >= 38
    assert {"leads-only", "sales", "accounts", "rep-own"} <= set(ROLE_USERS)


# --- scope: "own" means own, also when a record is fetched by its id ---------------

def test_a_record_outside_your_scope_looks_like_it_does_not_exist(world):
    client, _ = world
    for method, path, body in (("GET", "/api/quotes/q2", None), ("GET", "/api/quotes/q2/pdf", None),
                               ("GET", "/api/quotes/q2/workspace", None),
                               ("POST", "/api/quotes/q2/save-total", {"discount": 5}),
                               ("POST", "/api/quotes/q2/revise", None)):
        r = _call(client, "rep-own", method, path, body)
        assert r.status_code == 404, (method, path, r.status_code, r.text[:120])
    assert _call(client, "rep-own", "GET", "/api/quotes/q1", None).status_code == 200
    assert _call(client, "sales", "GET", "/api/quotes/q2", None).status_code == 200      # scope "all"


def test_a_rep_records_receipts_only_against_their_own_orders(world):
    client, db = world
    other = {**PAY, "against_sale_id": "s2"}                      # Someone Else's order
    for path in ("/api/payments", "/api/v1/payments"):
        assert _call(client, "rep-own", "POST", path, other).status_code == 404, path
        assert _call(client, "rep-own", "POST", path, PAY).status_code == 200, path
    assert asyncio.run(db.sales.find_one({"id": "s2"}))["paid"] == 250000.0          # untouched
    # sales and accounts hold an all-records grant, so any order is fine
    for who in ("sales", "accounts"):
        assert _call(client, who, "POST", "/api/payments", other).status_code == 200, who


def test_followups_list_only_what_the_role_may_see(world):
    client, db = world
    asyncio.run(db.quotes.update_many({}, {"$set": {"next_follow_up": "2026-10-01"}}))
    seen = {q["id"] for rows in _call(client, "rep-own", "GET", "/api/quotes/followups", None).json().values()
            for q in rows}
    assert seen == {"q1"}
    seen = {q["id"] for rows in _call(client, "sales", "GET", "/api/quotes/followups", None).json().values()
            for q in rows}
    assert seen == {"q1", "q2"}


def test_a_lead_outside_your_scope_cannot_be_converted(world):
    client, db = world
    quotes_before = asyncio.run(db.quotes.count_documents({}))
    assert _call(client, "rep-own", "POST", "/api/convert/lead-to-quote/l2", None).status_code == 404
    assert asyncio.run(db.quotes.count_documents({})) == quotes_before
    assert asyncio.run(db.leads.find_one({"id": "l2"}))["stage"] == "New"


# --- what a refused role cannot learn through the search and journey screens -----------

def _types(client, who, q="Acme"):
    r = client.get("/api/search", params={"q": q}, headers=_headers(who))
    assert r.status_code == 200, r.text
    return {x["type"] for x in r.json()}


def test_search_only_returns_what_the_role_may_open(world):
    client, db = world
    asyncio.run(db.customers.insert_one({"id": "c1", "tenant_id": TENANT, "name": "Acme Buyer", "phone": "9876543210",
                                         "created_at": NOW}))
    asyncio.run(db.leads.update_one({"id": "l1"}, {"$set": {"name": "Acme Lead"}}))
    assert _types(client, "leads-only") == {"lead"}
    assert {"lead", "customer", "quotation", "project"} <= _types(client, "sales")
    assert _types(client, "accounts") == set()
    assert _types(client, "stock-only") == set()
    assert {"lead", "customer", "quotation", "project"} <= _types(client, "boss")
    assert _types(client, "legacy") == set()               # no Role, no search results (F14)


def _journey(client, who, phone="9876543210"):
    return client.get(f"/api/journey/{phone}", headers=_headers(who))


def _event_kinds(body):
    return {e["kind"].split(" (")[0] for e in body["events"]}


def test_the_journey_hides_the_sections_a_role_cannot_open(world):
    client, _ = world
    leads = _journey(client, "leads-only")
    assert leads.status_code == 200
    body = leads.json()
    assert _event_kinds(body) == {"Lead"}, _event_kinds(body)
    assert body["linked"] == {"quotes": [], "sales": []}
    assert body["totals"]["quoted"] == body["totals"]["sold"] == body["totals"]["collected"] == 0
    assert body["project"] is None and body["customer"] is None and body["dw_survey"] is None
    assert body["incentives"] == []

    accounts = _journey(client, "accounts")                 # money modules: receipts only
    assert accounts.status_code == 200
    assert _event_kinds(accounts.json()) <= {"Payment"}
    assert accounts.json()["project"] is None and accounts.json()["linked"]["quotes"] == []

    assert _journey(client, "stock-only").status_code == 403    # nothing about a customer is theirs to see

    assert _journey(client, "legacy").status_code == 403       # an account with no Role sees no customer

    for who in ("sales", "boss"):
        full = _journey(client, who).json()
        assert {"Lead", "Quotation", "Sale", "Payment"} <= _event_kinds(full), (who, _event_kinds(full))
        assert full["project"] and full["project"]["id"] == "p1"


# --- the dashboard and the alert list only count what the role may open ---------------

def _stats(client, who):
    r = client.get("/api/dashboard/stats", headers=_headers(who))
    assert r.status_code == 200, r.text
    return r.json()


def _money_alerts(client, who):
    r = client.get("/api/alerts", headers=_headers(who))
    assert r.status_code == 200, r.text
    return [a for a in r.json()["alerts"] if a["group"] == "money" and a.get("coll") == "sales"]


def test_the_dashboard_only_totals_what_the_role_may_open(world):
    client, _ = world
    seen = {who: _stats(client, who) for who in ROLE_USERS + sorted(ALWAYS) + ["legacy"]}
    # two orders of 9,00,000: one is Own Rep's, one is Someone Else's
    assert seen["boss"]["total_sales"] == seen["sales"]["total_sales"] == 1800000
    assert seen["legacy"]["total_sales"] == seen["legacy"]["outstanding"] == seen["legacy"]["total_paid"] == 0   # no Role: no totals
    assert seen["rep-own"]["total_sales"] == 900000                    # own scope: just their own order
    assert seen["rep-own"]["outstanding"] == 650000
    for who in ("leads-only", "accounts", "stock-only"):
        assert seen[who]["total_sales"] == seen[who]["outstanding"] == seen[who]["total_paid"] == 0, who
    assert seen["leads-only"]["active_leads"] == 2 and seen["leads-only"]["pipeline_value"] == 0
    assert seen["stock-only"]["active_leads"] == 0


def test_the_alert_list_only_shows_money_the_role_may_open(world):
    client, _ = world
    assert len(_money_alerts(client, "boss")) == 2
    assert _money_alerts(client, "legacy") == []                 # no Role: no money alerts
    assert len(_money_alerts(client, "sales")) == 2
    assert len(_money_alerts(client, "rep-own")) == 1
    for who in ("leads-only", "accounts", "stock-only"):
        assert _money_alerts(client, who) == [], who


# --- an account with no Role (F14) ----------------------------------------------------

def test_an_account_without_a_role_is_refused_every_gated_route(world):
    # `pages` is a screen list; it used to be the only thing between such an account and the API.
    client, _ = world
    for label, method, path, body, _allowed in ROUTES:
        r = _call(client, "legacy", method, path, body)
        assert r.status_code == 403, (label, method, path, r.status_code)


def test_the_transitional_switch_restores_the_old_behaviour_and_nothing_more(world, monkeypatch):
    # ALLOW_ROLELESS_ACCOUNTS=1 is for the days between deploy and assigning Roles.
    import permissions
    monkeypatch.setattr(permissions, "ROLELESS_ACCESS", True)
    client, _ = world
    for label, method, path, body, _allowed in ROUTES:
        r = _call(client, "legacy", method, path, body)
        assert r.status_code == 200, (label, method, path, r.status_code)
