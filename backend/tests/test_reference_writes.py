"""Who may change roles, teams, vendors, floors, commission rules and quote lines.

These collections were registered without a module, so any signed-in person could
create, edit and delete them. The worst case was `roles`: a Role that granted only
`leads: view` could PUT its own Role to grant everything and was then let into every
module the matrix guards — the whole permission system rewritable by anyone.

Roles and teams are now administrator-only to change (everyone may still read them,
the UI needs both). Vendors and floors are reference lists everyone reads but only
stock people change; commission rules and quote lines follow the commissions and
quotes modules. An administrator works as before, and so does an account with no
Role everywhere except roles and teams, which only an administrator may change
(the Role Manager and Teams screens are administrator-only in the app already).

Over HTTP, in-memory database, synthetic data."""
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


EVERYTHING = [grant(m, *ACTIONS) for m in ("leads", "customers", "quotes", "sales", "inventory", "cashbook",
                                          "invoice-gen", "commissions", "projects")]
ROLES = {
    "leads-only": [grant("leads", "view")],
    "stock": [grant("inventory", "view", "create", "edit", "delete")],
    "quoter": [grant("quotes", "view", "create", "edit", "delete")],
    "commissions": [grant("commissions", "view", "create", "edit", "delete")],
    "rep-own": [grant("quotes", "view", "create", "edit", "delete", scope="own")],
}
ALWAYS = ("boss", "legacy")


def _user(uid, username, role="user", **extra):
    return {"id": uid, "tenant_id": TENANT, "username": username,
            "name": "Own Rep" if username == "rep-own" else username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": None, "created_at": NOW, **extra}


async def _seed(db):
    await db.users.insert_many([_user("u-boss", "boss", "admin"), _user("u-legacy", "legacy")]
                               + [_user(f"u-{r}", r, role_id=f"role-{r}") for r in ROLES])
    await db.roles.insert_many([{"id": f"role-{r}", "tenant_id": TENANT, "name": r, "permissions": p, "active": True}
                                for r, p in ROLES.items()])
    await db.teams.insert_one({"id": "t1", "tenant_id": TENANT, "name": "North", "active": True, "created_at": NOW})
    await db.vendors.insert_one({"id": "vd1", "tenant_id": TENANT, "name": "Timber Co", "active": True, "created_at": NOW})
    await db.floors.insert_one({"id": "f1", "tenant_id": TENANT, "name": "Ground", "created_at": NOW})
    await db.commission_rules.insert_one({"id": "cr1", "tenant_id": TENANT, "name": "Architects 5%", "payee_type": "architect",
                                          "rate_pct": 5.0, "active": True, "created_at": NOW})
    quote = {"tenant_id": TENANT, "date": "2026-10-01", "customer": "Acme", "value": 1000.0, "version": 1,
             "division": "Furniture", "created_at": NOW}
    await db.quotes.insert_many([{**quote, "id": "q1", "quote_no": "AF-1", "by_user": "Own Rep"},
                                 {**quote, "id": "q2", "quote_no": "AF-2", "by_user": "Someone Else"}])
    line = {"tenant_id": TENANT, "version": 1, "description": "Sofa", "qty": 1, "rate": 1000.0, "created_at": NOW}
    await db.quote_lines.insert_many([{**line, "id": "ql1", "quote_id": "q1"}, {**line, "id": "ql2", "quote_id": "q2"}])
    await db.dw_surveys.insert_one({"id": "ds1", "tenant_id": TENANT, "survey_id": "DW-1", "customer": "Acme", "created_at": NOW})
    await db.dw_openings.insert_one({"id": "do1", "tenant_id": TENANT, "survey_id": "ds1", "type": "Window", "created_at": NOW})


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["reference_writes"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _h(who):
    uid = {"boss": "u-boss", "legacy": "u-legacy"}.get(who, f"u-{who}")
    return {"Authorization": "Bearer " + auth.create_token(uid, who, "admin" if who == "boss" else "user")}


def _do(client, who, method, path, body=None):
    return client.request(method, path, headers=_h(who), **({"json": body} if body is not None else {}))


# (label, method, path, body, roles that may) — everyone else gets 403; an administrator always may
WRITES = [
    ("role: create", "POST", "/api/roles", {"name": "Backdoor", "permissions": [dict(p) for p in EVERYTHING]}, set()),
    ("role: edit", "PUT", "/api/roles/role-leads-only", {"permissions": [dict(p) for p in EVERYTHING]}, set()),
    ("role: delete", "DELETE", "/api/roles/role-leads-only", None, set()),
    ("team: create", "POST", "/api/teams", {"name": "South"}, set()),
    ("team: edit", "PUT", "/api/teams/t1", {"name": "North 2"}, set()),
    ("team: delete", "DELETE", "/api/teams/t1", None, set()),
    ("vendor: create", "POST", "/api/vendors", {"name": "New Vendor"}, {"stock"}),
    ("vendor: edit", "PUT", "/api/vendors/vd1", {"name": "Timber Co 2"}, {"stock"}),
    ("vendor: delete", "DELETE", "/api/vendors/vd1", None, {"stock"}),
    ("floor: create", "POST", "/api/floors", {"name": "First"}, {"stock"}),
    ("floor: edit", "PUT", "/api/floors/f1", {"name": "Ground 2"}, {"stock"}),
    ("floor: delete", "DELETE", "/api/floors/f1", None, {"stock"}),
    ("commission rule: create", "POST", "/api/commission-rules", {"name": "Staff 2%", "payee_type": "user", "rate_pct": 2},
     {"commissions"}),
    ("commission rule: edit", "PUT", "/api/commission-rules/cr1", {"rate_pct": 90}, {"commissions"}),
    ("commission rule: delete", "DELETE", "/api/commission-rules/cr1", None, {"commissions"}),
    ("quote line: create", "POST", "/api/quote-lines", {"quote_id": "q1", "description": "Chair", "rate": 10},
     {"quoter", "rep-own"}),
    ("quote line: edit", "PUT", "/api/quote-lines/ql1", {"rate": 1}, {"quoter", "rep-own"}),
    ("quote line: delete", "DELETE", "/api/quote-lines/ql1", None, {"quoter", "rep-own"}),
    ("opening: create", "POST", "/api/dw-openings", {"survey_id": "ds1", "type": "Window"}, {"quoter", "rep-own"}),
    ("opening: edit", "PUT", "/api/dw-openings/do1", {"qty": 3}, {"quoter", "rep-own"}),
    ("opening: delete", "DELETE", "/api/dw-openings/do1", None, {"quoter", "rep-own"}),
]
WATCHED = ("roles", "teams", "vendors", "floors", "commission_rules", "quote_lines", "dw_openings", "quotes")


def _snapshot(db):
    async def grab():
        return {c: sorted(await db[c].find({}, {"_id": 0}).to_list(500), key=lambda r: r.get("id", "")) for c in WATCHED}
    return asyncio.run(grab())


ADMIN_ONLY = ("role:", "team:")        # an account with no Role is not an administrator, and is refused these


def _cases():
    for label, method, path, body, allowed in WRITES:
        for who in list(ROLES) + list(ALWAYS):
            may = who in allowed or who == "boss" or (who == "legacy" and not label.startswith(ADMIN_ONLY))
            yield pytest.param(label, method, path, body, who, may, id=f"{method} {path} as {who}")


@pytest.mark.parametrize("label,method,path,body,who,may", list(_cases()))
def test_who_may_change_reference_data(world, label, method, path, body, who, may):
    client, db = world
    before = _snapshot(db)
    r = _do(client, who, method, path, body)
    if may:
        assert r.status_code == 200, f"{label}: {who} should be allowed, got {r.status_code} {r.text[:200]}"
    else:
        assert r.status_code == 403, f"{label}: {who} should be refused, got {r.status_code} {r.text[:200]}"
        assert _snapshot(db) == before, f"{label}: a refused request changed data"


def test_everyone_can_still_read_the_lists_the_screens_need(world):
    client, _ = world
    for who in list(ROLES) + list(ALWAYS):
        for path in ("/api/roles", "/api/teams", "/api/vendors", "/api/floors"):
            assert _do(client, who, "GET", path).status_code == 200, (who, path)


def test_a_role_cannot_grant_itself_more(world):
    client, db = world
    assert _do(client, "leads-only", "GET", "/api/customers").status_code == 403
    attempt = _do(client, "leads-only", "PUT", "/api/roles/role-leads-only",
                  {"permissions": [dict(p) for p in EVERYTHING]})
    assert attempt.status_code == 403
    role = asyncio.run(db.roles.find_one({"id": "role-leads-only"}))
    assert [p["module"] for p in role["permissions"]] == ["leads"]
    assert _do(client, "leads-only", "GET", "/api/customers").status_code == 403       # still not let in


def test_commission_rules_are_not_readable_without_the_commissions_grant(world):
    client, _ = world
    assert _do(client, "leads-only", "GET", "/api/commission-rules").status_code == 403
    assert _do(client, "commissions", "GET", "/api/commission-rules").status_code == 200


def test_quote_lines_follow_the_quote_they_belong_to(world):
    client, db = world
    # a rep limited to their own quotes cannot add to, re-price or remove lines on someone else's
    for method, path, body in (("POST", "/api/quote-lines", {"quote_id": "q2", "description": "Extra", "rate": 5}),
                               ("PUT", "/api/quote-lines/ql2", {"rate": 1})):
        assert _do(client, "rep-own", method, path, body).status_code == 404, (method, path)
    assert asyncio.run(db.quote_lines.find_one({"id": "ql2"}))["rate"] == 1000.0
    assert asyncio.run(db.quote_lines.count_documents({"quote_id": "q2"})) == 1
    # on their own quote it works, and a quoter with an all-records grant can use either
    assert _do(client, "rep-own", "PUT", "/api/quote-lines/ql1", {"rate": 1}).status_code == 200
    assert _do(client, "quoter", "PUT", "/api/quote-lines/ql2", {"rate": 1}).status_code == 200


def test_the_lists_a_role_may_not_read_stay_closed(world):
    client, _ = world
    for path in ("/api/quote-lines", "/api/dw-openings"):
        assert _do(client, "leads-only", "GET", path).status_code == 403, path
        assert _do(client, "quoter", "GET", path).status_code == 200, path
