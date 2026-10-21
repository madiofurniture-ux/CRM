"""Test-wide setup.

Accounts with no Role are denied by default (permissions.ROLELESS_ACCESS is False). Most of the
suite predates that rule and uses a plain `user` account as a stand-in for "some signed-in
person" while testing something else, so those tests run with the transitional switch ON, the
same switch an administrator would set on Render (ALLOW_ROLELESS_ACCOUNTS=1) during migration.

A test module opts in to the real default by setting `STRICT_ROLES = True` at module level, or
a single test by marking it `@pytest.mark.strict_roles`. The files that test access control
itself do (test_role_gates, test_reference_writes, test_role_required, test_project_*).

Likewise most tests sign in accounts that have only a PIN. In production a PIN session may do nothing
but choose a password (auth.password_setup_required); the suite runs with ALLOW_PIN_SESSIONS on unless a
module sets `STRICT_PASSWORDS = True` (test_login_security does).
"""
import pytest

import auth
import permissions


def pytest_configure(config):
    config.addinivalue_line("markers", "strict_roles: run with the production default (no Role, no access)")


@pytest.fixture(autouse=True)
def _roleless_switch(request):
    strict = request.node.get_closest_marker("strict_roles") is not None or getattr(request.module, "STRICT_ROLES", False)
    before = permissions.ROLELESS_ACCESS
    permissions.ROLELESS_ACCESS = not strict
    yield
    permissions.ROLELESS_ACCESS = before


@pytest.fixture(autouse=True)
def _pin_session_switch(request):
    before = auth.PIN_SESSIONS_ALLOWED
    auth.PIN_SESSIONS_ALLOWED = not getattr(request.module, "STRICT_PASSWORDS", False)
    yield
    auth.PIN_SESSIONS_ALLOWED = before
