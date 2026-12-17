"""The lists of modules the server, the Role Manager and the screens each keep must agree.

Four lists describe "what can be switched on, granted and guarded": the server's
ALL_MODULE_IDS (what a company can switch on or off), the pages the app routes (NAV and
App.js), the Role Manager's module rows, and AuthContext's GATED_MODULES (the screens that
follow a Role's matrix instead of the page list). They drifted before, each time with a
real symptom:

* a routed page missing from ALL_MODULE_IDS shows "No access" to everyone, an administrator
  included, as soon as a company saves its module list;
* a module the server enforced but the Role Manager could not grant ("projects") meant a
  Role could never use those routes;
* a module the server enforces for Roles but the screens do not follow ("discussions") shows
  a page that then answers 403.

These tests read the sources and fail when a new screen or module is added to one list and
not the others."""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend" / "src"
sys.path.insert(0, str(BACKEND))

import server  # noqa: E402

ALL_MODULES = set(server.ALL_MODULE_IDS)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _js_array(source: str, name: str) -> list:
    """The string items of `const NAME = [ ... ];` in a JS file."""
    m = re.search(rf"const\s+{name}\s*=\s*\[(.*?)\];", source, re.S)
    assert m, f"{name} not found"
    body = re.sub(r"//[^\n]*", "", m.group(1))
    return re.findall(r'"([^"]+)"', body)


def _nav_rows():
    """(id, perm targets) for every NAV item in nav.js."""
    rows = []
    for m in re.finditer(r"\{\s*app:\s*\"[a-z]+\",\s*id:\s*\"([a-z0-9-]+)\"(?:,\s*perm:\s*(\[[^\]]*\]|\"[a-z-]+\"))?", _read(FRONTEND / "lib" / "nav.js")):
        perms = re.findall(r'"([a-z-]+)"', m.group(2) or "")
        rows.append((m.group(1), perms))
    return rows


def _server_enforced_modules() -> set:
    """Every module a Role is checked against somewhere in the backend."""
    found = set()
    for path in BACKEND.glob("*.py"):
        src = _read(path)
        found |= set(re.findall(r'_require_permission\(\s*"([a-z\-]+)"', src))
        found |= set(re.findall(r'\bmodule\s*=\s*"([a-z\-]+)"', src))
        found |= set(re.findall(r'perm\.can\([^,]+,[^,]+,\s*"([a-z\-]+)"', src))
    for name in ("RECEIPT_MODULES", "FINANCE_MODULES", "REPORT_MODULES", "PROJECT_PICKER_MODULES", "CUSTOMER_LOOKUP_MODULES"):
        found |= set(getattr(server, name))
    for modules in server.DOCUMENT_ENTITY_MODULES.values():
        found |= set(modules)
    return found


# One list for the Role Manager and the screens since the access clean-up (lib/access.js: GATED_MODULES = MODULES).
ACCESS_JS = _read(FRONTEND / "lib" / "access.js")
ROLE_MANAGER = set(_js_array(ACCESS_JS, "MODULES"))
assert re.search(r"export const GATED_MODULES = MODULES;", ACCESS_JS), "GATED_MODULES must be the Role Manager's MODULES"
GATED = ROLE_MANAGER
# Modules the server guards by other means or that no screen reads through the Role Manager:
HR_MODULES = {"payroll", "leave", "hr-attendance"}  # api_hr.py: admin / accountant / a Role that grants them
UNUSED_ENFORCED = {"attendance"}             # make_crud(sites), an API no screen calls
NO_SCREEN_YET = {"budgets", "wallets"}       # backend-only modules (api_budget.py, api_wallets.py): no screen, flagged off
UNUSED_ENFORCED = UNUSED_ENFORCED | NO_SCREEN_YET
NOT_A_PAGE = {"documents"}                   # attachments live inside other records, there is no Documents screen


def _toggled_by_another_module() -> set:
    """Role modules that lib/pageAccess.js's TENANT_TOGGLE_OF switches on and off with a real company module
    ("documents" follows "quotes"): a company can switch them, through that module."""
    m = re.search(r"const\s+TENANT_TOGGLE_OF\s*=\s*\{(.*?)\};", _read(FRONTEND / "lib" / "pageAccess.js"), re.S)
    assert m, "TENANT_TOGGLE_OF not found"
    pairs = re.findall(r'"?([a-z-]+)"?\s*:\s*"([a-z-]+)"', m.group(1))
    return {k for k, v in pairs if v in ALL_MODULES}


def test_every_screen_the_app_routes_is_a_module_a_company_can_switch_on():
    routed = set(re.findall(r'ProtectedRoute page="([a-z0-9-]+)"', _read(FRONTEND / "App.js")))
    nav_ids = {i for i, perms in _nav_rows() if not perms}                     # a `perm` row rides another grant
    missing = sorted((routed | nav_ids) - ALL_MODULES - _toggled_by_another_module())
    assert not missing, f"screens not in server.ALL_MODULE_IDS (they vanish for everyone once a company saves its modules): {missing}"


def test_a_screen_that_rides_another_grant_rides_a_real_one():
    for page, perms in _nav_rows():
        for target in perms:
            assert target in ALL_MODULES | _toggled_by_another_module(), f"{page} rides '{target}', which is not a module"


def test_the_role_manager_offers_every_module_the_server_checks():
    ungrantable = _server_enforced_modules() - ROLE_MANAGER - UNUSED_ENFORCED
    assert not ungrantable, (f"the server checks a Role against {sorted(ungrantable)} but the Role Manager cannot grant "
                             "it, so no Role could ever use those routes. Add it to MODULES in lib/access.js.")


def test_the_role_manager_offers_nothing_the_server_ignores():
    inert = ROLE_MANAGER - _server_enforced_modules() - HR_MODULES      # api_hr.py checks payroll / leave through _can_hr
    assert not inert, f"Role Manager rows that change nothing on the server: {sorted(inert)}"


def test_the_screens_follow_the_matrix_for_every_page_the_server_guards_by_role():
    pages_the_server_guards = (ROLE_MANAGER & ALL_MODULES) - NOT_A_PAGE
    not_followed = pages_the_server_guards - GATED
    assert not not_followed, (f"the server answers 403 on {sorted(not_followed)} for a Role without a grant, but the "
                              "screens still show it from the page list. Add it to MODULES in lib/access.js.")
    stray = GATED - ROLE_MANAGER - HR_MODULES
    assert not stray, f"GATED_MODULES lists {sorted(stray)}, which the server does not guard by Role"


def test_default_roles_only_grant_modules_a_company_can_switch_on():
    granted = {p["module"] for r in server.DEFAULT_ROLES for p in r["permissions"]}
    assert granted <= ALL_MODULES, sorted(granted - ALL_MODULES)
    assert "projects" in granted and "analytics" in granted


def test_the_server_and_the_role_manager_list_the_same_grantable_modules():
    # server.ROLE_MODULES is what the Role migration may grant; the Role Manager is what a person may tick.
    assert set(server.ROLE_MODULES) == ROLE_MANAGER, sorted(set(server.ROLE_MODULES) ^ ROLE_MANAGER)


def test_the_server_and_the_screens_grant_the_same_modules():
    assert set(server.ROLE_MODULES) == ROLE_MANAGER
    assert set(server.ACCESS_MODULE_LABELS) == set(server.ROLE_MODULES)
