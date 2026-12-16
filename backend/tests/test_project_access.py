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

F22 adds two rules on top of those:

* Financial fields of a project (the cost breakdown and margin, the sales incentive, the petty-cash
  budget, and the site spend in the division pulse) are shown only to people who may see landing
  prices (administrator, accountant, "Can see landing price") or whose Role opens the Cashbook, and
  only they may edit costing. Everyone with Projects still sees the project and its payment status.
* A Role limited to "own" or "team" sees the projects it takes part in (engineer, project manager,
  sales rep, creator) plus projects nobody is assigned to yet, and can read or change no others.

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

STRICT_ROLES = True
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
       "seller": ("sel", "user"), "quoter": ("quo", "user"), "leadonly": ("lo", "user"), "outsider": ("out", "admin"),
       "finance": ("fin", "user"), "fm": ("fm", "user"), "acct": ("acc", "accountant"), "oldtick": ("otk", "user"),
       "rep1": ("rep1", "user"), "rep2": ("rep2", "user"), "rep3": ("rep3", "user"), "mgr": ("mgr", "user")}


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
        _user("fin", "finance", role_id="r-fin"),                                 # the Cashbook: sees project money
        _user("fm", "fm", role_id="r-fm", permission_set_ids=["p-guard"]),        # the "Landing prices and cash" set
        _user("otk", "oldtick", role_id="r-fm", can_view_cost=True),            # the old personal tick: no money now
        _user("acc", "acct", "accountant", role_id="r-view"),
        _user("rep1", "rep1", role_id="r-own", team_id="t1", name="Rep One"),
        _user("rep2", "rep2", role_id="r-own", team_id="t1", name="Rep Two"),
        _user("rep3", "rep3", role_id="r-own", name="Rep Three"),
        _user("mgr", "mgr", role_id="r-team", team_id="t1", name="Team Mgr"),
    ])
    await db.roles.insert_many([
        {"id": "r-view", "tenant_id": TENANT, "name": "Project viewer", "permissions": [grant("projects", "view")]},
        {"id": "r-sup", "tenant_id": TENANT, "name": "Supervisor", "permissions": [grant("projects", "view", "create", "edit")]},
        {"id": "r-fin", "tenant_id": TENANT, "name": "Finance", "permissions": [grant("projects", "view"), grant("cashbook", "view")]},
        {"id": "r-fm", "tenant_id": TENANT, "name": "Cost-authorised", "permissions": [grant("projects", "view", "create", "edit")]},
        {"id": "p-guard", "tenant_id": TENANT, "name": "Landing prices and cash", "kind": "permission_set", "permissions": [],
         "special": ["split_payments", "view_cash", "view_cost"]},
        {"id": "r-own", "tenant_id": TENANT, "name": "Own projects", "permissions": [grant("projects", "view", "edit", scope="own")]},
        {"id": "r-team", "tenant_id": TENANT, "name": "Team projects", "permissions": [grant("projects", "view", "edit", scope="team")]},
        {"id": "r-sel", "tenant_id": TENANT, "name": "Seller", "permissions": [grant("projects", "view"), grant("sales", "view")]},
        {"id": "r-quo", "tenant_id": TENANT, "name": "Quoter", "permissions": [grant("projects", "view"), grant("quotes", "view")]},
        {"id": "r-lead", "tenant_id": TENANT, "name": "Leads", "permissions": [grant("leads", "view")]},
    ])
    await db.projects.insert_many([
        {"id": "p1", "tenant_id": TENANT, "project_no": "P-1", "customer": "Acme", "division": "Furniture", "value": 500000.0,
         "stage": "Execution", "sale_id": "s1", "quote_id": "q1", "created_at": NOW, "phone": "9876543210",
         "assigned_engineer": "Rep One", "incentive_total": 12000.0, "budgeted_petty_cash": 30000.0,
         "costing": {"estimated": {"Material": 200000.0}, "actual": {"Material": 260000.0, "Labour": 40000.0}}},
        {"id": "p2", "tenant_id": TENANT, "project_no": "P-2", "customer": "Beta", "division": "MAP", "value": 90000.0, "stage": "Survey",
         "project_manager": "Rep Two", "created_at": NOW},
        {"id": "p3", "tenant_id": TENANT, "project_no": "P-3", "customer": "Gamma", "division": "D&W", "value": 70000.0, "stage": "Survey",
         "sales_rep_id": "Rep Three", "created_at": NOW},
        {"id": "p4", "tenant_id": TENANT, "project_no": "P-4", "customer": "Delta", "division": "Furniture", "value": 50000.0, "stage": "Survey",
         "assigned_engineer": "", "created_at": NOW},                                                  # nobody assigned yet
        {"id": "p5", "tenant_id": TENANT, "project_no": "P-5", "customer": "Eps", "division": "Furniture", "value": 40000.0, "stage": "Survey",
         "assigned_engineer": "Someone Else", "created_by": "Rep One", "created_at": NOW},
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
    ("boss", True, True), ("fm", True, True), ("oldtick", True, False), ("legacy", False, False),
    ("supervisor", True, False),        # may edit projects, but costing is for cost-authorised staff
    ("finance", True, False), ("viewer", True, False), ("seller", True, False), ("quoter", True, False),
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
    body = _do(client, "fm", "GET", "/api/projects/p1/costing").json()
    assert (body["revenue"], body["actual_total"], body["gross_profit"], body["margin_pct"]) == (500000.0, 300000.0, 200000.0, 40.0)
    assert (body["amount_received"], body["amount_pending"], body["payment_status"]) == (150000.0, 350000.0, "PARTIAL")


def test_a_negative_cost_is_refused_and_nothing_is_kept(world):
    client, db = world
    before = _stored_costing(db)
    r = _do(client, "fm", "PUT", "/api/projects/p1/costing",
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
    ("boss", True, True),                                   # an administrator sees it all
    ("finance", True, False),                               # the Cashbook is a money grant: receipts, no quotations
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


# --- F22: project money is for people authorised to see it -------------------------------------------

AUTHORISED = ("boss", "finance", "fm", "acct")                  # admin, Cashbook Role, landing-price set, accountant
RESTRICTED = ("viewer", "supervisor", "seller", "quoter", "oldtick")
FINANCIAL = ("costing", "incentive_total", "budgeted_petty_cash")


def _project_in(body):
    return body["project"] if "project" in body else body


@pytest.mark.parametrize("who", AUTHORISED + RESTRICTED)
def test_project_money_is_shown_only_to_the_authorised(world, who):
    client, _ = world
    may = who in AUTHORISED
    listing = {p["id"]: p for p in _do(client, who, "GET", "/api/projects").json()}
    summary = _do(client, who, "GET", "/api/projects/p1/summary").json()
    context = _do(client, who, "GET", "/api/projects/p1/context").json()
    costing = _do(client, who, "GET", "/api/projects/p1/costing").json()
    staged = _do(client, "boss", "GET", "/api/projects").json()           # (the unshaped truth, for comparison)
    assert any(p["id"] == "p1" and p.get("costing") for p in staged)
    for label, project in (("list", listing["p1"]), ("summary", summary["project"]), ("context", context["project"])):
        for f in FINANCIAL:
            assert (f in project and bool(project[f])) == may, f"{who}: {label} {'shows' if not may else 'hides'} {f}"
    if may:
        assert costing["gross_profit"] == 200000.0 and costing["margin_pct"] == 40.0 and not costing.get("restricted")
    else:
        assert costing.get("restricted") is True
        for f in ("gross_profit", "margin_pct", "actual_total", "estimated_total", "actual", "estimated", "variance"):
            assert f not in costing, f"{who} was shown {f}"
        assert "gross_profit" not in summary["costing"] and "margin_pct" not in summary["costing"]
    # the payment status is a Projects matter for everyone
    for c in (costing, summary["costing"]):
        assert (c["amount_received"], c["amount_pending"], c["payment_status"]) == (150000.0, 350000.0, "PARTIAL"), who


def test_the_journey_does_not_carry_project_money_either(world):
    client, _ = world
    asyncio.run(world[1].leads.insert_one({"id": "lj", "tenant_id": TENANT, "name": "Acme", "phone": "9876543210",
                                           "assigned_to": "x", "created_at": NOW}))
    for who, may in (("boss", True), ("viewer", False)):
        r = _do(client, who, "GET", "/api/journey/9876543210")
        assert r.status_code == 200, (who, r.status_code)
        project = r.json()["project"]
        assert project and project["id"] == "p1"
        assert ("costing" in project and bool(project["costing"])) == may, who
        assert ("incentive_total" in project) == may, who


def test_the_division_pulse_hides_site_spend_from_the_unauthorised(world):
    client, db = world
    asyncio.run(db.cashbooks.insert_one({"id": "cb1", "tenant_id": TENANT, "project_id": "p1", "initial_balance": 30000.0,
                                         "current_balance": 5000.0, "created_at": NOW}))
    def spend(who):
        r = _do(client, who, "GET", "/api/reports/division-pulse")
        assert r.status_code == 200, (who, r.status_code)
        return {row["division"]: row["total_site_spend"] for row in r.json()}
    assert spend("boss")["Furniture"] == 25000.0
    assert spend("viewer")["Furniture"] is None


@pytest.mark.parametrize("who,may", [("boss", True), ("fm", True), ("supervisor", False), ("rep1", False)])
def test_contract_value_and_paid_change_only_with_finance_rights(world, who, may):
    """Project edit lets site staff update the work; the contract value and the amount paid are money of record."""
    client, db = world
    for field, new in (("value", 1.0), ("paid", 99.0), ("estimated_value", 7.0)):
        before = asyncio.run(db.projects.find_one({"id": "p1"}, {"_id": 0}))
        r = _do(client, who, "PUT", "/api/projects/p1", {field: new})
        assert r.status_code == (200 if may else 403), (who, field, r.status_code, r.text[:160])
        after = asyncio.run(db.projects.find_one({"id": "p1"}, {"_id": 0}))
        assert (after.get(field) == new) == may
        if not may:
            assert after == before, "a refused edit changes nothing"


def test_a_whole_form_save_with_unchanged_money_still_works_for_site_staff(world):
    client, db = world
    r = _do(client, "supervisor", "PUT", "/api/projects/p1", {"value": 500000, "remarks": "Site cleared"})
    assert r.status_code == 200, r.text[:200]
    assert asyncio.run(db.projects.find_one({"id": "p1"}))["remarks"] == "Site cleared"


def test_a_new_project_cannot_carry_money_typed_by_someone_not_authorised(world):
    client, db = world
    body = {"project_no": "P-N1", "customer": "New Co", "division": "Furniture",
            "costing": {"actual": {"Material": 5.0}}, "incentive_total": 99999.0, "budgeted_petty_cash": 77777.0}
    r = _do(client, "supervisor", "POST", "/api/projects", body)
    assert r.status_code == 200, r.text
    row = asyncio.run(db.projects.find_one({"id": r.json()["id"]}))
    assert not row.get("costing") and row["incentive_total"] == 0 and row["budgeted_petty_cash"] == 0
    assert row["created_by"] == "Supervisor"
    assert not any(f in r.json() for f in FINANCIAL if r.json().get(f))
    # a cost-authorised person may, and the figures are validated like the costing route does
    ok = _do(client, "fm", "POST", "/api/projects", {**body, "project_no": "P-N2"})
    assert ok.status_code == 200 and ok.json()["costing"]["actual"]["Material"] == 5.0 and ok.json()["incentive_total"] == 99999.0
    bad = _do(client, "fm", "POST", "/api/projects", {**body, "project_no": "P-N3", "costing": {"actual": {"Material": -5.0}}})
    assert bad.status_code == 400


# --- F22: a Role limited to own / team sees the projects it takes part in -----------------------------

def _ids(client, who):
    r = _do(client, who, "GET", "/api/projects")
    assert r.status_code == 200, (who, r.status_code)
    return {p["id"] for p in r.json()}


def test_own_scope_lists_my_projects_and_the_unassigned_ones_only(world):
    client, _ = world
    assert _ids(client, "rep1") == {"p1", "p4", "p5"}        # engineer on p1, created p5, p4 has nobody yet
    assert _ids(client, "rep2") == {"p2", "p4"}              # project manager on p2
    assert _ids(client, "rep3") == {"p3", "p4"}              # the sales rep who won p3
    assert _ids(client, "mgr") == {"p1", "p2", "p4", "p5"}   # team scope: Rep One and Rep Two are on the team, Rep Three is not
    assert _ids(client, "boss") == {"p1", "p2", "p3", "p4", "p5"}
    assert _ids(client, "viewer") == {"p1", "p2", "p3", "p4", "p5"}      # scope "all"


@pytest.mark.parametrize("who,pid,visible", [
    ("rep1", "p1", True), ("rep1", "p5", True), ("rep1", "p4", True), ("rep1", "p2", False), ("rep1", "p3", False),
    ("mgr", "p2", True), ("mgr", "p3", False), ("rep3", "p1", False),
])
def test_a_project_outside_my_scope_reads_as_absent_on_every_route(world, who, pid, visible):
    client, _ = world
    for path in ("summary", "context", "costing", "workflow"):
        code = _do(client, who, "GET", f"/api/projects/{pid}/{path}").status_code
        # costing is restricted for these Roles but the project must still be found or not
        assert (code == 200) == visible, f"{who} {path} {pid}: {code}"
        if not visible:
            assert code == 404, (who, path, pid, code)


def test_changing_a_project_outside_my_scope_is_refused_and_changes_nothing(world):
    client, db = world
    before = asyncio.run(db.projects.find_one({"id": "p3"}, {"_id": 0}))
    assert _do(client, "rep1", "PUT", "/api/projects/p3", {"remarks": "hijack"}).status_code == 404
    assert _do(client, "rep1", "PUT", "/api/projects/p3/stage", {"stage": "Completed"}).status_code == 404
    assert _do(client, "rep1", "POST", "/api/projects/p3/milestones", {"name": "Production", "done": True}).status_code == 404
    assert asyncio.run(db.projects.find_one({"id": "p3"}, {"_id": 0})) == before
    # inside my scope it works
    assert _do(client, "rep1", "PUT", "/api/projects/p1", {"remarks": "visited site"}).status_code == 200
    assert _do(client, "rep1", "PUT", "/api/projects/p4/stage", {"stage": "Quoted"}).status_code == 200


def test_a_project_made_in_the_app_is_unassigned_until_someone_is_given_it(world):
    # the app records who created a project; that must not make it "theirs alone" and hide it from the people
    # about to be assigned to it
    client, db = world
    asyncio.run(db.roles.update_one({"id": "r-own"}, {"$set": {"permissions": [grant("projects", "view", "create", "edit", scope="own")]}}))
    made = _do(client, "rep3", "POST", "/api/projects", {"project_no": "P-NEW", "customer": "Fresh Co", "division": "Furniture"}).json()
    assert asyncio.run(db.projects.find_one({"id": made["id"]}))["created_by"] == "Rep Three"
    assert made["id"] in _ids(client, "rep3") and made["id"] in _ids(client, "rep1") and made["id"] in _ids(client, "rep2")
    assert _do(client, "boss", "PUT", f"/api/projects/{made['id']}", {"assigned_engineer": "Rep Two"}).status_code == 200
    assert made["id"] in _ids(client, "rep2") and made["id"] in _ids(client, "rep3")          # the creator keeps it
    assert made["id"] not in _ids(client, "rep1")                                                # assigned elsewhere: no longer open to others


def test_a_person_assigned_to_a_project_gains_it_and_loses_it_when_reassigned(world):
    client, db = world
    assert "p3" not in _ids(client, "rep1")
    assert _do(client, "boss", "PUT", "/api/projects/p3", {"assigned_engineer": "Rep One"}).status_code == 200
    assert "p3" in _ids(client, "rep1")
    assert _do(client, "boss", "PUT", "/api/projects/p3", {"assigned_engineer": "Rep Two", "sales_rep_id": "Rep Two"}).status_code == 200
    assert "p3" not in _ids(client, "rep1")


LOG = {"log_date": "2026-10-03", "supervisor_name": "Rep One", "work_completed_today": "fitted doors"}


def test_records_that_hang_off_a_project_follow_the_projects_visibility(world):
    client, db = world
    asyncio.run(db.service_tickets.insert_many([
        {"id": "t1", "tenant_id": TENANT, "project_id": "p1", "ticket_no": "T-1", "complaint": "loose hinge", "status": "OPEN", "created_at": NOW},
        {"id": "t3", "tenant_id": TENANT, "project_id": "p3", "ticket_no": "T-3", "complaint": "scratch", "status": "OPEN", "created_at": NOW}]))
    asyncio.run(db.site_surveys.insert_many([
        {"id": "s1x", "tenant_id": TENANT, "project_id": "p1", "survey_no": "S-1", "division": "Furniture", "created_at": NOW},
        {"id": "s3x", "tenant_id": TENANT, "project_id": "p3", "survey_no": "S-3", "division": "D&W", "created_at": NOW}]))
    asyncio.run(db.project_daily_logs.insert_many([
        {"id": "d1", "tenant_id": TENANT, "project_id": "p1", "log_date": "2026-10-02", "created_at": NOW},
        {"id": "d3", "tenant_id": TENANT, "project_id": "p3", "log_date": "2026-10-02", "created_at": NOW}]))
    # lists
    assert {t["id"] for t in _do(client, "rep1", "GET", "/api/service-tickets").json()} == {"t1"}
    assert {t["id"] for t in _do(client, "rep1", "GET", "/api/site-surveys").json()} == {"s1x"}
    assert {t["id"] for t in _do(client, "boss", "GET", "/api/service-tickets").json()} == {"t1", "t3"}
    assert {t["id"] for t in _do(client, "rep1", "GET", "/api/service-tickets?project_id=p3").json()} == set()
    # by id
    assert _do(client, "rep1", "GET", "/api/service-tickets/t1").status_code == 200
    assert _do(client, "rep1", "GET", "/api/service-tickets/t3").status_code == 404
    assert _do(client, "rep1", "PUT", "/api/service-tickets/t3", {"priority": "HIGH"}).status_code == 404
    assert _do(client, "rep1", "GET", "/api/site-surveys/s3x").status_code == 404
    assert _do(client, "rep1", "PUT", "/api/site-surveys/s3x", {"notes": "x"}).status_code == 404
    # daily logs: read and write
    assert [d["id"] for d in _do(client, "rep1", "GET", "/api/projects/p1/daily-logs").json()] == ["d1"]
    assert _do(client, "rep1", "GET", "/api/projects/p3/daily-logs").status_code == 404
    r = _do(client, "rep1", "POST", "/api/projects/p3/daily-logs", {**LOG, "project_id": "p3", "work_completed_today": "hijack"})
    assert r.status_code == 404 and asyncio.run(db.project_daily_logs.count_documents({"project_id": "p3"})) == 1
    assert _do(client, "rep1", "POST", "/api/projects/p1/daily-logs", {**LOG, "project_id": "p1"}).status_code == 200
    # new tickets / surveys only on projects in scope
    asyncio.run(db.roles.update_one({"id": "r-own"}, {"$set": {"permissions": [grant("projects", "view", "create", "edit", scope="own")]}}))
    assert _do(client, "rep1", "POST", "/api/service-tickets", {"project_id": "p3", "complaint": "x"}).status_code == 404
    assert _do(client, "rep1", "POST", "/api/service-tickets", {"project_id": "p1", "complaint": "x"}).status_code == 200


def test_scope_never_crosses_companies(world):
    client, _ = world
    assert _do(client, "outsider", "GET", "/api/projects/p2/summary").status_code == 404
    assert {p["id"] for p in _do(client, "outsider", "GET", "/api/projects").json()} == {"px"}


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
