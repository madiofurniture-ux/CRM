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
import os

import pytest

# The per-company memory (tenant_cache.py) is off for the suite: most tests write Roles or settings straight into the
# database and read them back at once. tests/test_tenant_cache.py switches it on for its own cases.
os.environ.setdefault("TENANT_CACHE_SECONDS", "0")

import auth
import permissions
import server
import po_store
from mongomock_motor import AsyncMongoMockClient

# Vendor orders live in purchase_orders (po_store.py): every test database is the merged layout production uses, so
# the whole suite runs against it. `db.raw` is the plain database (tests/test_po_store.py uses it for the old layout).
_plain_getitem = AsyncMongoMockClient.__getitem__
AsyncMongoMockClient.__getitem__ = lambda self, name: po_store.merged(_plain_getitem(self, name))

# A test sets up its own mock database with `monkeypatch.setattr(server.app.state, "db", db)`
# (alongside `monkeypatch.setattr(server, "db", db)`, which works fine). That one doesn't: Starlette's
# State stores attributes in its own `_state` dict, not in `__dict__`, so monkeypatch's optimisation
# of peeking at `target.__dict__` to remember the old value for teardown always finds nothing there and
# believes the attribute never existed — so at teardown it *deletes* `app.state.db` instead of restoring
# it, on the one `server.app` object shared by the whole test session. The next test that touches this
# pattern then crashes in setup, because monkeypatch itself raises when it can't find an old value to
# save. Captured once, before any test can corrupt it, and restored after every test regardless of what
# that test did — this is the fix for every affected file without touching each one.
_REAL_APP_STATE_DB = server.app.state.db


@pytest.fixture(autouse=True)
def _restore_app_state_db():
    yield
    server.app.state.db = _REAL_APP_STATE_DB


@pytest.fixture(autouse=True)
def _clear_stock_code_holds():
    # Stock codes held by a save in flight live in the server process (server._SKU_HOLDS, docs/STOCK_SKU.md); each
    # test starts with none, so a save a test meant to fail doesn't hold a code into the next test.
    server._SKU_HOLDS.clear()
    yield
    server._SKU_HOLDS.clear()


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
