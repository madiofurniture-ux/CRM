"""Opening up the sales Roles (role_access.py, docs/ROLE_ACCESS.md): only widens, only the sales Roles, repeatable; and the
staff import's new Roles start open."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import role_access as ra  # noqa: E402
import server  # noqa: E402
import staff_import as si  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


def _row(module, scope="own", **acts):
    base = {"view": True, "create": True, "edit": True, "delete": False, "approve": False, "export": False}
    base.update(acts)
    return {"module": module, "scope": scope, **base}


def _sales(name="Sales Executive"):
    return {"id": "r1", "name": name, "permissions": [_row(m) for m in ("leads", "quotes", "visitors", "tasks", "meetplan", "analytics")]}


def test_open_up_widens_the_sales_modules_and_adds_screens_but_nothing_else():
    perms, changes = ra.open_up(_sales())
    by = {p["module"]: p for p in perms}
    assert [by[m]["scope"] for m in ("leads", "quotes", "visitors")] == ["all"] * 3
    assert by["tasks"]["scope"] == "own" and by["meetplan"]["scope"] == "own"          # personal work stays personal
    assert by["analytics"]["scope"] == "own"                                           # only a manager widens analytics
    assert {k: by["inventory"][k] for k in ("view", "create", "edit", "delete")} == {"view": True, "create": False, "edit": False, "delete": False}
    assert (by["documents"]["view"], by["documents"]["create"], by["documents"]["delete"]) == (True, True, False)
    assert (by["whatsapp"]["view"], by["whatsapp"]["edit"], by["whatsapp"]["delete"]) == (True, True, False)
    assert all(p["delete"] is False and p["approve"] is False and p["export"] is False for p in perms)
    assert "Leads: own records → everyone's" in changes and "Stock: added (view)" in changes


def test_a_manager_also_gets_everyones_analytics_and_team_scope_widens():
    role = _sales("Manager")
    role["permissions"] = [_row("leads", "team", approve=True), _row("analytics", "team")]
    perms, changes = ra.open_up(role)
    by = {p["module"]: p for p in perms}
    assert by["leads"]["scope"] == "all" and by["leads"]["approve"] is True            # existing grants kept
    assert by["analytics"]["scope"] == "all"
    assert "Leads: team's records → everyone's" in changes


def test_it_only_widens_and_is_repeatable_and_never_mutates_the_input():
    role = _sales()
    before = repr(role)
    perms, _ = ra.open_up(role)
    assert repr(role) == before
    again, changes = ra.open_up({**role, "permissions": perms})
    assert changes == [] and again == perms
    # a module already wider, or a view that was off, is handled without removing anything
    r2 = {"name": "Associate", "permissions": [_row("inventory", "all", view=True, create=True, edit=True, delete=True)]}
    p2, _ = ra.open_up(r2)
    inv = next(p for p in p2 if p["module"] == "inventory")
    assert inv["delete"] is True and inv["create"] is True and inv["scope"] == "all"   # nothing taken away
    r3 = {"name": "Associate", "permissions": [_row("leads", "own", view=False)]}
    assert next(p for p in ra.open_up(r3)[0] if p["module"] == "leads")["scope"] == "own"   # a module they can't see isn't opened


def test_only_the_sales_roles_are_named():
    for n in ("Sales Executive", "sales executive", "Associate", "Manager", "Salesperson", "Sales Manager"):
        assert ra.is_sales_role(n)
    for n in ("Accounts", "Receptionist", "Finance Executive", "HR", "Watchman", "Marketing"):
        assert not ra.is_sales_role(n)


def test_the_staff_imports_new_sales_roles_start_open_and_others_do_not():
    for d in ("Sales Executive", "Associate", "Manager"):
        by = {p["module"]: p for p in si.role_permissions(d, server.DEFAULT_ROLES)}
        assert by["leads"]["scope"] == "all" and by["inventory"]["view"] and by["documents"]["view"] and by["whatsapp"]["view"], d
        assert not any(p["delete"] for p in by.values()), d
    rec = {p["module"]: p for p in si.role_permissions("Receptionist", server.DEFAULT_ROLES)}
    assert rec["leads"]["scope"] == "own" and "inventory" not in rec                    # not asked for
    assert si.role_permissions("Accountant", server.DEFAULT_ROLES)                       # untouched


@pytest.fixture
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["role_access_test"])


def run(c):
    return asyncio.run(c)


def test_preview_and_apply_through_the_routes(_db):
    async def go():
        db = server.db
        await db.roles.insert_many([
            {"id": "r1", "tenant_id": "acme", "name": "Sales Executive", "permissions": [_row("leads"), _row("quotes")], "divisions": ["Furniture"]},
            {"id": "r2", "tenant_id": "acme", "name": "Accounts", "permissions": [_row("cashbook", "all")]},
            {"id": "r3", "tenant_id": "globex", "name": "Sales Executive", "permissions": [_row("leads")]}])
        await db.users.insert_many([{"id": "u1", "tenant_id": "acme", "role_id": "r1", "active": True},
                                    {"id": "u2", "tenant_id": "acme", "role_id": "r1", "active": True},
                                    {"id": "u3", "tenant_id": "acme", "role_id": "r1", "active": False}])
        prev = await server.role_access_sales_preview(user=ADMIN)
        assert [(r["name"], r["people"]) for r in prev["roles"]] == [("Sales Executive", 2)]      # Accounts not listed; others' Roles not seen
        assert prev["roles"][0]["changes"] and "Stock" in prev["added"]
        out = await server.role_access_sales_apply(user=ADMIN)
        assert [c["name"] for c in out["changed"]] == ["Sales Executive"]
        r1 = await db.roles.find_one({"id": "r1"})
        assert r1["divisions"] == ["Furniture"]                                                   # a division limit is kept
        assert {p["module"]: p["scope"] for p in r1["permissions"]}["leads"] == "all"
        assert (await db.roles.find_one({"id": "r2"}))["permissions"][0]["scope"] == "all"        # untouched (was already all)
        assert (await db.roles.find_one({"id": "r3"}))["permissions"][0]["scope"] == "own"        # another company's Role untouched
        again = await server.role_access_sales_apply(user=ADMIN)
        assert again["changed"] == [] and again["unchanged"] == ["Sales Executive"]
        none = await server.role_access_sales_preview(user=OTHER)
        assert [r["people"] for r in none["roles"]] == [0]
    run(go())


def test_the_routes_are_admin_only():
    for path in ("/api/admin/role-access/sales", "/api/admin/role-access/sales/apply"):
        r = next(r for r in server.api.routes if getattr(r, "path", None) == path)
        assert "require_admin" in [d.call.__name__ for d in r.dependant.dependencies], path
