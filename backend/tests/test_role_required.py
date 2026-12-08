"""A non-administrator needs a valid Role (F14), and moving existing accounts onto one is safe.

Before: an account with no Role could do view/create/edit/delete on every module through the API;
only the screens its `pages` list showed stood in the way. Now it can sign in and open nothing, the
same as an account whose Role was deleted, belongs to another company, or is switched off.
ALLOW_ROLELESS_ACCOUNTS=1 (permissions.ROLELESS_ACCESS) is the explicit transitional switch.

HTTP-level, real app, in-memory database, synthetic people."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import permissions  # noqa: E402
import role_migration as rm  # noqa: E402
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
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": ["leads"], "created_at": NOW, **extra}


WHO = {"boss": ("adm", "admin"), "good": ("good", "user"), "none": ("none", "user"), "gone": ("gone", "user"),
       "off": ("off", "user"), "foreign": ("foreign", "user"), "full": ("full", "user"), "acct": ("acct", "accountant"),
       "multi": ("multi", "user"), "away": ("away", "user")}


async def _seed(db):
    await db.users.insert_many([
        _user("adm", "boss", "admin", pages=None),
        _user("good", "good", role_id="r-ok"),
        _user("none", "none", pages=["leads", "quotes"]),                       # no Role at all
        _user("gone", "gone", role_id="r-deleted", pages=["leads"]),            # Role no longer exists
        _user("off", "off", role_id="r-off"),                                   # Role switched off
        _user("foreign", "foreign", role_id="r-foreign"),                       # a Role from another company
        _user("full", "full", pages=None),                                      # unrestricted pages, no Role
        _user("acct", "acct", "accountant", pages=["payroll"]),
        _user("multi", "multi", pages=["leads", "quotes", "pipeline", "dashboard", "weird-page"]),
        _user("away", "away", pages=["leads"], active=False),
    ])
    await db.roles.insert_many([
        {"id": "r-ok", "tenant_id": TENANT, "name": "Leads", "permissions": [grant("leads", "view", "create", "edit")], "active": True},
        {"id": "r-off", "tenant_id": TENANT, "name": "Off", "permissions": [grant("leads", "view")], "active": False},
        {"id": "r-foreign", "tenant_id": OTHER, "name": "Theirs", "permissions": [grant("leads", "view")], "active": True},
    ])
    await db.leads.insert_one({"id": "l1", "tenant_id": TENANT, "name": "Asha", "phone": "9876543210",
                               "assigned_to": "Good", "stage": "New", "created_at": NOW})


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["role_required"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


def _do(client, who, method, path, body=None):
    uid, role = WHO[who]
    headers = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, path, headers=headers, **({"json": body} if body is not None else {}))


# --- access ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("who,may", [("boss", True), ("good", True), ("none", False), ("gone", False),
                                      ("off", False), ("foreign", False), ("full", False)])
def test_only_an_administrator_or_a_valid_role_opens_a_module(world, who, may):
    client, db = world
    assert _do(client, who, "GET", "/api/leads").status_code == (200 if may else 403), who
    r = _do(client, who, "POST", "/api/leads", {"date": "2026-10-02", "name": "New", "phone": "9000000001", "source": "Walk-in", "reference": "Walk-in desk"})
    assert r.status_code == (200 if who in ("boss", "good") else 403), (who, r.status_code)
    if not may:
        assert asyncio.run(db.leads.count_documents({})) == 1, "a refused request must not write"


def test_a_role_from_another_company_or_switched_off_grants_nothing(world):
    client, _ = world
    for who in ("foreign", "off", "gone"):
        assert _do(client, who, "GET", "/api/leads").status_code == 403, who


def test_an_account_without_a_role_cannot_use_the_money_or_hr_routes_either(world):
    client, _ = world
    for path in ("/api/payments", "/api/v1/payroll", "/api/v1/leave", "/api/v1/attendance", "/api/outstanding", "/api/reports/summary"):
        r = _do(client, "none", "GET", path)
        if path == "/api/v1/leave" or path == "/api/v1/attendance":
            assert r.json() == [] or r.status_code == 200      # your own records only, as for everyone
        else:
            assert r.status_code in (403, 404), (path, r.status_code)
    assert _do(client, "none", "GET", "/api/v1/payroll").status_code == 403


def test_the_company_wide_record_counts_are_for_administrators(world):
    client, _ = world
    assert _do(client, "boss", "GET", "/api/data-centre/collections").status_code == 200
    for who in ("good", "none", "acct"):
        assert _do(client, who, "GET", "/api/data-centre/collections").status_code == 403, who


def test_the_payroll_page_alone_no_longer_makes_someone_hr(world, monkeypatch):
    client, db = world
    asyncio.run(db.users.update_one({"id": "none"}, {"$set": {"pages": ["payroll"]}}))
    assert _do(client, "none", "GET", "/api/v1/payroll").status_code == 403
    assert _do(client, "acct", "GET", "/api/v1/payroll").status_code == 200          # the accountant designation stands
    monkeypatch.setattr(permissions, "ROLELESS_ACCESS", True)                        # the transitional switch
    assert _do(client, "none", "GET", "/api/v1/payroll").status_code == 200


def test_a_deactivated_account_with_a_role_still_cannot_sign_in(world):
    client, _ = world
    assert _do(client, "away", "GET", "/api/auth/me").status_code == 401


# --- what the screens are told ------------------------------------------------------------------

@pytest.mark.parametrize("who,needs", [("boss", False), ("good", False), ("none", True), ("gone", True),
                                        ("off", True), ("foreign", True), ("full", True)])
def test_me_says_whether_the_person_needs_a_role(world, who, needs):
    client, _ = world
    r = _do(client, who, "GET", "/api/auth/me")
    assert r.status_code == 200 and r.json()["needs_role"] is needs


def test_sign_in_says_so_too(world, monkeypatch):
    client, db = world
    from auth import hash_pin
    asyncio.run(db.users.update_one({"id": "none"}, {"$set": {"pin_hash": hash_pin("4321")}}))
    r = client.post("/api/auth/login", json={"username": "none", "pin": "4321"})
    assert r.status_code == 200 and r.json()["user"]["needs_role"] is True


def test_the_transitional_switch_is_visible_and_restores_old_access(world, monkeypatch):
    client, _ = world
    # roleless_access is a fingerprinting aid on an unauthenticated route, so it's behind
    # READY_TOKEN (see test_ready_detail_fields_need_a_token below for the gate itself).
    monkeypatch.setattr(server, "READY_TOKEN", "t-secret")
    h = {"X-Ready-Token": "t-secret"}
    assert client.get("/api/ready", headers=h).json()["roleless_access"] is False
    monkeypatch.setattr(permissions, "ROLELESS_ACCESS", True)
    assert client.get("/api/ready", headers=h).json()["roleless_access"] is True
    assert _do(client, "none", "GET", "/api/leads").status_code == 200
    assert _do(client, "none", "GET", "/api/auth/me").json()["needs_role"] is False
    assert _do(client, "gone", "GET", "/api/leads").status_code == 403         # a missing Role is never unrestricted


def test_ready_detail_fields_need_a_token(world, monkeypatch):
    """storage, roleless_access and commit used to be readable by anyone, no sign-in needed —
    a fingerprinting aid for free. They're folded into the body only with the right token."""
    client, _ = world
    plain = client.get("/api/ready").json()
    assert set(plain) == {"status", "mongo", "environment", "version"}
    assert client.get("/api/ready", headers={"X-Ready-Token": "whatever"}).json() == plain   # unset token: never on
    monkeypatch.setattr(server, "READY_TOKEN", "t-secret")
    assert client.get("/api/ready").json() == plain                                           # no header: still off
    assert client.get("/api/ready", headers={"X-Ready-Token": "wrong"}).json() == plain        # wrong token: still off
    full = client.get("/api/ready", headers={"X-Ready-Token": "t-secret"}).json()
    assert {"storage", "roleless_access", "commit"} <= set(full)


# --- assigning roles ---------------------------------------------------------------------------

def test_a_new_non_admin_account_must_have_a_real_role(world):
    client, db = world
    base = {"username": "newbie", "name": "Newbie", "pin": "2468", "role": "user"}
    assert _do(client, "boss", "POST", "/api/auth/users", base).status_code == 400
    assert _do(client, "boss", "POST", "/api/auth/users", {**base, "role_id": "nope"}).status_code == 400
    assert _do(client, "boss", "POST", "/api/auth/users", {**base, "role_id": "r-foreign"}).status_code == 400
    assert _do(client, "boss", "POST", "/api/auth/users", {**base, "role_id": "r-off"}).status_code == 400
    assert asyncio.run(db.users.count_documents({"username": "newbie"})) == 0
    assert _do(client, "boss", "POST", "/api/auth/users", {**base, "role_id": "r-ok"}).status_code == 200
    # an administrator needs none
    assert _do(client, "boss", "POST", "/api/auth/users", {**base, "username": "boss2", "name": "Newbie Two", "role": "admin"}).status_code == 200


def test_a_role_cannot_be_taken_away_or_a_person_demoted_into_none(world):
    client, db = world
    assert _do(client, "boss", "PUT", "/api/auth/users/good", {"role_id": ""}).status_code == 400
    assert _do(client, "boss", "PUT", "/api/auth/users/good", {"role_id": "r-foreign"}).status_code == 400
    assert asyncio.run(db.users.find_one({"id": "good"}))["role_id"] == "r-ok"
    asyncio.run(db.users.insert_one(_user("adm2", "boss2", "admin", pages=None)))
    assert _do(client, "boss", "PUT", "/api/auth/users/adm2", {"role": "user"}).status_code == 400
    assert _do(client, "boss", "PUT", "/api/auth/users/adm2", {"role": "user", "role_id": "r-ok"}).status_code == 200
    assert _do(client, "boss", "PUT", "/api/auth/users/none", {"role_id": "r-ok"}).status_code == 200


def test_editing_other_things_on_a_roleless_account_still_works(world):
    # fixing a phone number must not demand a Role first: the migration is done separately
    client, _ = world
    assert _do(client, "boss", "PUT", "/api/auth/users/none", {"phone": "9000000009"}).status_code == 200


# --- the migration ------------------------------------------------------------------------------

def _preview(client):
    r = _do(client, "boss", "GET", "/api/admin/role-migration")
    assert r.status_code == 200, r.text
    return r.json()


def test_only_an_administrator_sees_or_runs_the_migration(world):
    client, _ = world
    assert _do(client, "good", "GET", "/api/admin/role-migration").status_code == 403
    assert _do(client, "none", "POST", "/api/admin/role-migration", {"apply": True}).status_code == 403


def test_the_preview_lists_who_is_affected_and_changes_nothing(world):
    client, db = world
    before = asyncio.run(db.roles.count_documents({}))
    plan = _preview(client)
    by = {a["username"]: a for a in plan["accounts"]}
    assert set(by) == {"none", "gone", "off", "foreign", "full", "acct", "multi"}      # not the admin, not good, not the inactive one
    assert by["none"]["modules"] == ["leads", "quotes"] and by["none"]["review"] is False
    assert by["gone"]["problem"] == "role no longer exists or is switched off"
    assert by["full"]["review"] is True and "unrestricted" in by["full"]["review_reason"]
    assert by["multi"]["modules"] == ["leads", "quotes"] and by["multi"]["unmapped_pages"] == ["weird-page"]
    assert by["multi"]["review"] is True
    assert asyncio.run(db.roles.count_documents({})) == before
    assert asyncio.run(db.users.find_one({"id": "none"})).get("role_id") in (None, "")
    # "apply" must be said out loud
    r = _do(client, "boss", "POST", "/api/admin/role-migration", {})
    assert r.status_code == 200 and r.json()["applied"] is False
    assert asyncio.run(db.roles.count_documents({})) == before


def test_applying_gives_each_person_what_their_screens_showed_and_no_more(world):
    client, db = world
    r = _do(client, "boss", "POST", "/api/admin/role-migration", {"apply": True})
    assert r.status_code == 200 and r.json()["applied"] is True
    skipped = {s["username"] for s in r.json()["skipped"]}
    assert skipped == {"full", "multi"}, skipped                                        # need a person's decision
    assert "none" in {a["username"] for a in r.json()["assigned"]}
    # "none" had the leads and quotes pages: now a real Role grants exactly those
    assert _do(client, "none", "GET", "/api/leads").status_code == 200
    assert _do(client, "none", "GET", "/api/quotes").status_code == 200
    assert _do(client, "none", "GET", "/api/sales").status_code == 403
    assert _do(client, "none", "GET", "/api/auth/me").json()["needs_role"] is False
    role = asyncio.run(db.roles.find_one({"id": asyncio.run(db.users.find_one({"id": "none"}))["role_id"]}))
    assert role["tenant_id"] == TENANT and role["migrated"] is True
    assert all(not p["approve"] and not p["export"] for p in role["permissions"]), "approve/export never came with a page"
    assert all(p["scope"] == "all" for p in role["permissions"])
    assert asyncio.run(db.users.find_one({"id": "gone"}))["migrated_from_role_id"] == "r-deleted"
    # the ones skipped are still closed
    assert _do(client, "full", "GET", "/api/leads").status_code == 403
    # an audit entry exists for each change
    assert asyncio.run(db.audit_log.count_documents({"action": "user_role_assigned"})) >= len(r.json()["assigned"])


def test_applying_twice_changes_nothing_the_second_time(world):
    client, db = world
    _do(client, "boss", "POST", "/api/admin/role-migration", {"apply": True})
    roles_after = asyncio.run(db.roles.count_documents({}))
    second = _do(client, "boss", "POST", "/api/admin/role-migration", {"apply": True}).json()
    assert second["assigned"] == [] and second["roles_created"] == []
    assert asyncio.run(db.roles.count_documents({})) == roles_after


def test_review_cases_can_be_included_on_request_and_one_person_at_a_time(world):
    client, db = world
    r = _do(client, "boss", "POST", "/api/admin/role-migration", {"apply": True, "include_review": True, "user_ids": ["multi"]})
    assert [a["username"] for a in r.json()["assigned"]] == ["multi"]
    assert _do(client, "multi", "GET", "/api/quotes").status_code == 200
    assert _do(client, "full", "GET", "/api/leads").status_code == 403           # not named, still closed


def test_the_migration_never_reaches_another_company(world):
    client, db = world
    asyncio.run(db.users.insert_one(_user("o1", "otheruser", tenant=OTHER, pages=["leads"])))
    _do(client, "boss", "POST", "/api/admin/role-migration", {"apply": True, "include_review": True})
    assert asyncio.run(db.users.find_one({"id": "o1"})).get("role_id") in (None, "")
    assert all(r["tenant_id"] == TENANT for r in asyncio.run(db.roles.find({"migrated": True}).to_list(50)))


# --- the pure mapping ---------------------------------------------------------------------------

def test_pages_map_to_the_modules_that_guard_them():
    grantable = server.ROLE_MODULES
    assert rm.modules_for_pages(["pipeline", "quote-followups", "dashboard", "roles"], grantable) == (["leads", "quotes"], [])
    assert rm.modules_for_pages(["mystery"], grantable) == ([], ["mystery"])
    # unrestricted pages never carried payroll or leave (the old HR check needed the Payroll page itself)
    assert rm.modules_for_pages(None, grantable)[0] == sorted(m for m in grantable if m not in ("payroll", "leave"))


# --- how far the proposed Role reaches ------------------------------------------------------------

def test_payroll_and_leave_are_never_given_with_delete_or_by_an_unrestricted_page_list():
    perms = {p["module"]: p for p in rm.role_permissions(["payroll", "leave", "leads"])}
    assert not perms["payroll"]["delete"] and not perms["leave"]["delete"] and perms["leads"]["delete"]
    assert perms["payroll"]["view"] and perms["payroll"]["edit"] and not perms["payroll"]["approve"]
    reports = rm.role_permissions(["analytics"])[0]                  # a report module has nothing to create, edit or delete
    assert reports["view"] and not (reports["create"] or reports["edit"] or reports["delete"])


def test_without_delete_grants_view_create_edit_only_and_names_the_role_so():
    perms = rm.role_permissions(["leads", "sales"], without_delete=True)
    assert all(p["view"] and p["create"] and p["edit"] and not p["delete"] and not p["approve"] and not p["export"] for p in perms)
    assert rm.role_name(["leads"], True) != rm.role_name(["leads"], False)


def test_the_report_flags_where_a_role_reaches_beyond_the_screens():
    grantable = server.ROLE_MODULES
    detail = rm.module_sources(["outstanding", "reports", "leads", "project-pnl"], grantable)
    assert detail["sales"] == {"pages": ["outstanding"], "direct": False}            # a report page opens the whole sales module
    assert detail["leads"]["direct"] is True
    flags = " | ".join(rm.risk_flags(["outstanding", "reports", "leads", "project-pnl"], detail, False))
    assert "sales: reached only through the page(s) outstanding" in flags
    assert "can delete records in: cashbook, leads, sales" in flags
    assert "cashbook:" in flags and "project cost, margin" in flags and "analytics:" in flags
    assert "leads: reached only" not in flags
    narrow = " | ".join(rm.risk_flags(["leads"], rm.module_sources(["leads"], grantable), True))
    assert "delete" not in narrow and "reached only" not in narrow


def test_unrestricted_accounts_are_flagged_and_get_no_payroll(world):
    client, _ = world
    plan = _preview(client)
    full = next(a for a in plan["accounts"] if a["username"] == "full")
    assert "payroll" not in full["modules"] and "leave" not in full["modules"]
    assert any("unrestricted" in f for f in full["flags"]) and full["review"] is True


def test_the_preview_and_apply_can_leave_delete_out(world):
    client, db = world
    plan = _do(client, "boss", "GET", "/api/admin/role-migration?without_delete=true").json()
    none = next(a for a in plan["accounts"] if a["username"] == "none")
    assert none["proposed_role"].endswith("(no delete)") and all("delete" not in v for v in none["actions"].values())
    r = _do(client, "boss", "POST", "/api/admin/role-migration", {"apply": True, "without_delete": True, "user_ids": ["none"]})
    assert r.status_code == 200 and r.json()["applied"] is True
    role = asyncio.run(db.roles.find_one({"id": asyncio.run(db.users.find_one({"id": "none"}))["role_id"]}))
    assert role["name"].endswith("(no delete)") and not any(p["delete"] for p in role["permissions"])


def test_ready_shows_which_commit_is_running(world, monkeypatch):
    client, _ = world
    monkeypatch.setattr(server, "READY_TOKEN", "t-secret")
    h = {"X-Ready-Token": "t-secret"}
    monkeypatch.setenv("RENDER_GIT_COMMIT", "0123456789abcdef0123")
    assert client.get("/api/ready", headers=h).json()["commit"] == "0123456789ab"
    monkeypatch.delenv("RENDER_GIT_COMMIT")
    monkeypatch.delenv("GIT_COMMIT", raising=False)
    assert client.get("/api/ready", headers=h).json()["commit"] == ""
