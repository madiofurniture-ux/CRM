"""Salaries, other people's attendance and leave are for HR, not for every login.

api_hr.py's gate was "admin or accountant, or the permission engine". The engine says
yes to view/create/edit/delete for every account that has no Role (the pages era), so
any ordinary staff login could list every payroll run, run payroll for a colleague
(which saves it), and log or read anyone's attendance. Now an account without a Role
reaches payroll only if an administrator gave it the Payroll page, and then only for
view/create/edit; approving (statutory settings, status changes) stays with the
administrator, the accountant, or a Role that grants it. Leave and attendance of other
people follow the same rule; everyone still sees and files their own.

HTTP-level, real app, in-memory database, synthetic people."""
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


def _user(uid, username, role="user", **extra):
    return {"id": uid, "tenant_id": TENANT, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333333", "pages": ["leads"], "created_at": NOW, **extra}


PAYROLL_CALC = {"employee_id": "emp2", "period_start": "2026-10-01", "period_end": "2026-10-31"}
ATTEND = {"employee_id": "emp2", "date": "2026-10-05", "check_in": "2026-10-05T09:00:00+00:00"}


async def _seed(db):
    await db.users.insert_many([
        _user("adm", "boss", "admin", pages=None),
        _user("acc", "acct", "accountant"),
        _user("emp1", "ravi", base_pay_rate=90000.0, pay_model="monthly"),                 # ordinary staff, no Role
        _user("emp2", "meera", base_pay_rate=45000.0, pay_model="monthly"),
        _user("pay", "payclerk", pages=["dashboard", "payroll"]),                           # given the Payroll page
        _user("hr", "hrrole", role_id="role-hr"),
        _user("sal", "salesrole", role_id="role-sales"),
        _user("rcp", "reception", role_id="role-reception"),
    ])
    await db.roles.insert_many([
        {"id": "role-hr", "tenant_id": TENANT, "name": "HR", "permissions": [
            grant("payroll", "view", "create", "edit"), grant("leave", "view", "approve")]},
        {"id": "role-sales", "tenant_id": TENANT, "name": "Sales", "permissions": [grant("leads", "view")]},
        # The kiosk login: may log/read anyone's attendance (a Helper with no CRM login of their own)
        # but has no payroll grant at all — must not reach payroll through this door.
        {"id": "role-reception", "tenant_id": TENANT, "name": "Reception", "permissions": [
            grant("hr-attendance", "view", "create")]},
    ])
    await db.hr_attendance_logs.insert_many([
        {"id": "a1", "tenant_id": TENANT, "employee_id": "emp1", "date": "2026-10-04", "status": "Present", "created_at": NOW},
        {"id": "a2", "tenant_id": TENANT, "employee_id": "emp2", "date": "2026-10-04", "status": "Present", "created_at": NOW}])
    await db.leave_requests.insert_many([
        {"id": "lv1", "tenant_id": TENANT, "employee_id": "emp1", "leave_type": "Paid", "date_from": "2026-10-10",
         "date_to": "2026-10-10", "status": "Pending", "created_at": NOW},
        {"id": "lv2", "tenant_id": TENANT, "employee_id": "emp2", "leave_type": "Paid", "date_from": "2026-10-12",
         "date_to": "2026-10-12", "status": "Pending", "created_at": NOW}])


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["hr_access"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(_seed(db))
    return TestClient(server.app), db


WHO = {"boss": ("adm", "admin"), "acct": ("acc", "accountant"), "ravi": ("emp1", "user"), "payclerk": ("pay", "user"),
       "hrrole": ("hr", "user"), "salesrole": ("sal", "user"), "reception": ("rcp", "user")}


def _h(who):
    uid, role = WHO[who]
    return {"Authorization": "Bearer " + auth.create_token(uid, who, role)}


def _do(client, who, method, path, body=None):
    return client.request(method, path, headers=_h(who), **({"json": body} if body is not None else {}))


def _first_run(db):
    return asyncio.run(db.payroll_periods.find_one({}, {"_id": 0}))


# --- payroll ------------------------------------------------------------------------------

ALLOWED_PAYROLL = {"boss", "acct", "payclerk", "hrrole"}


@pytest.mark.parametrize("who", list(WHO))
def test_only_hr_can_run_or_read_payroll(world, who):
    client, db = world
    r = _do(client, who, "POST", "/api/v1/payroll/calculate", PAYROLL_CALC)
    may = who in ALLOWED_PAYROLL
    assert r.status_code == (200 if may else 403), (who, r.status_code, r.text[:160])
    if not may:
        assert _first_run(db) is None, "a refused calculation must not save a payroll run"
    else:
        assert _first_run(db) is not None
    # reading
    listing = _do(client, who, "GET", "/api/v1/payroll")
    assert listing.status_code == (200 if may else 403), (who, listing.status_code)
    if may:
        run_id = _first_run(db)["id"]
        assert _do(client, who, "GET", f"/api/v1/payroll/{run_id}").status_code == 200
    assert _do(client, who, "GET", "/api/v1/payroll/policy").status_code == (200 if may else 403), who


@pytest.mark.parametrize("who,may", [("boss", True), ("acct", True), ("payclerk", False), ("hrrole", False),
                                      ("ravi", False), ("salesrole", False)])
def test_changing_payroll_settings_still_needs_approval_rights(world, who, may):
    client, _ = world
    r = _do(client, who, "PUT", "/api/v1/payroll/policy", {"pf_rate": 12.0})
    assert (r.status_code == 200) == may, (who, r.status_code, r.text[:160])


# --- attendance of other people ---------------------------------------------------------------

def test_a_person_logs_and_reads_their_own_attendance_not_a_colleagues(world):
    client, db = world
    assert _do(client, "ravi", "POST", "/api/v1/attendance", ATTEND).status_code == 403          # for Meera
    assert asyncio.run(db.hr_attendance_logs.count_documents({"date": "2026-10-05"})) == 0
    own = {**ATTEND, "employee_id": "emp1"}
    assert _do(client, "ravi", "POST", "/api/v1/attendance", own).status_code == 200
    mine = _do(client, "ravi", "GET", "/api/v1/attendance").json()
    assert {r["employee_id"] for r in mine} == {"emp1"}
    # asking for a colleague by name does not widen it (the same self-service rule as leave)
    asked = _do(client, "ravi", "GET", "/api/v1/attendance?employee_id=emp2").json()
    assert "emp2" not in {r["employee_id"] for r in asked}


@pytest.mark.parametrize("who", ["boss", "acct", "payclerk", "hrrole"])
def test_hr_logs_and_reads_everyones_attendance(world, who):
    client, db = world
    assert _do(client, who, "POST", "/api/v1/attendance", ATTEND).status_code == 200
    assert {r["employee_id"] for r in _do(client, who, "GET", "/api/v1/attendance").json()} == {"emp1", "emp2"}


def test_a_narrow_attendance_grant_logs_anyones_attendance_but_not_payroll(world):
    """Reception: a kiosk login for marking a Helper's (no CRM login of their own) arrival. Granted
    "hr-attendance" alone, not "payroll" — must reach the hr_attendance_logs API for anyone, and
    nothing payroll-shaped."""
    client, _ = world
    assert _do(client, "reception", "POST", "/api/v1/attendance", ATTEND).status_code == 200
    assert {r["employee_id"] for r in _do(client, "reception", "GET", "/api/v1/attendance").json()} == {"emp1", "emp2"}
    assert _do(client, "reception", "POST", "/api/v1/payroll/calculate", PAYROLL_CALC).status_code == 403
    assert _do(client, "reception", "GET", "/api/v1/payroll").status_code == 403


def test_the_narrow_attendance_grant_is_not_server_pys_own_attendance_module(world):
    """"hr-attendance" (api_hr.py's kiosk grant) must stay a different permission from server.py's own
    "attendance" module (Sites CRUD, GPS regularize/mark-absent approval) — granting one must not also
    hand reception the other, or a front-desk kiosk login could edit the GPS geofence sites or approve
    a colleague's attendance correction."""
    client, _ = world
    assert _do(client, "reception", "POST", "/api/sites", {"site_name": "HQ"}).status_code == 403
    assert _do(client, "reception", "GET", "/api/sites").status_code == 403


# --- leave -------------------------------------------------------------------------------------

def test_leave_is_own_for_staff_and_everyones_for_hr(world):
    client, _ = world
    assert {r["employee_id"] for r in _do(client, "ravi", "GET", "/api/v1/leave").json()} == {"emp1"}
    # the Payroll page does not make someone HR for leave (there is no Leave page to grant): their own only
    assert {r["employee_id"] for r in _do(client, "payclerk", "GET", "/api/v1/leave").json()} == set()
    for who in ("boss", "acct", "hrrole"):
        assert {r["employee_id"] for r in _do(client, who, "GET", "/api/v1/leave").json()} == {"emp1", "emp2"}, who


@pytest.mark.parametrize("who,may", [("boss", True), ("acct", True), ("hrrole", True), ("ravi", False),
                                      ("payclerk", False), ("salesrole", False)])
def test_only_hr_decides_leave(world, who, may):
    client, db = world
    r = _do(client, who, "POST", "/api/v1/leave/lv2/status", {"status": "Approved"})
    assert (r.status_code == 200) == may, (who, r.status_code, r.text[:140])
    assert asyncio.run(db.leave_requests.find_one({"id": "lv2"}))["status"] == ("Approved" if may else "Pending")


def test_nobody_files_leave_in_a_colleagues_name_unless_hr(world):
    client, _ = world
    body = {"employee_id": "emp2", "leave_type": "Paid", "date_from": "2026-11-01", "date_to": "2026-11-01"}
    assert _do(client, "ravi", "POST", "/api/v1/leave", body).status_code == 403
    assert _do(client, "ravi", "POST", "/api/v1/leave", {**body, "employee_id": "emp1"}).status_code == 200
    assert _do(client, "hrrole", "POST", "/api/v1/leave", body).status_code == 200
