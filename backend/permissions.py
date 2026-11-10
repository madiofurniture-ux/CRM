"""Role/Team permission resolution — pure functions, no DB, no FastAPI.

Layered ON TOP OF (never replacing) the existing admin/user + pages system:
a user with role_id set is governed by their Role's module matrix. A
non-admin account WITHOUT a valid Role (none assigned, the Role was deleted,
or the Role is switched off) is denied every module action: it used to get
view/create/edit/delete on everything, with only the screens' `pages` list
standing in the way. `ROLELESS_ACCESS` is the explicit, logged, temporary
switch (env ALLOW_ROLELESS_ACCOUNTS=1) that restores the old behaviour while an
administrator assigns Roles (see docs/ROLE_MIGRATION.md). `user.role == "admin"` is always a full-
access bypass regardless of role_id: the one guarantee that can never be
configured away, so a role misconfiguration can never lock an entity out of
itself (see can()/scope_for()).

Tenant/entity isolation (tenancy.py) is a completely separate, harder
boundary and is never affected by anything here — this module only decides
what an already-tenant-scoped user may do *inside* their own tenant.
"""
from __future__ import annotations

from typing import Optional

ACTIONS = ["view", "create", "edit", "delete", "approve", "export"]
SCOPES = ["own", "team", "all"]

# The old system had no per-action concept at all: a "user" account with a
# page in its `pages` grant could view/create/edit/DELETE freely on that
# page — the only axis was "can you see this page or not." A legacy account
# (role_id == "") must keep that exact behavior, or P2 silently revokes
# access existing staff already had (acceptance criterion: "existing normal
# users should retain their existing permissions"). Only approve/export are
# genuinely new actions the old system never exposed here, so those still
# require an explicit role grant even for legacy accounts.
LEGACY_IMPLICIT_ACTIONS = {"view", "create", "edit", "delete"}

# Off by default: an account with no valid Role gets nothing. server.py sets this
# from ALLOW_ROLELESS_ACCOUNTS at start-up, logs a warning when it is on, and
# shows it in /api/ready. It exists so the deploy that turns enforcement on does
# not lock staff out before an administrator has assigned Roles.
ROLELESS_ACCESS = False


def find_role(roles: list[dict], role_id: str) -> Optional[dict]:
    """The Role with this id, unless it has been switched off (a switched-off Role grants nothing)."""
    role = next((r for r in roles if r.get("id") == role_id), None)
    return None if role is not None and role.get("active") is False else role


def has_valid_role(user: dict, roles: list[dict]) -> bool:
    """Administrators need none. Everyone else needs a Role that exists and is on."""
    if user.get("role") == "admin":
        return True
    return bool(user.get("role_id")) and find_role(roles, user["role_id"]) is not None


def permission_for(role: Optional[dict], module: str) -> dict:
    """The effective {view,create,edit,delete,approve,export,scope} for a
    module under a role. No role, or no entry for this module, means every
    action is denied (own scope) — permissions are opt-in, not opt-out."""
    empty = {a: False for a in ACTIONS}
    empty["scope"] = "own"
    if not role:
        return empty
    perm = next((p for p in role.get("permissions", []) if p.get("module") == module), None)
    if not perm:
        return empty
    out = {a: bool(perm.get(a, False)) for a in ACTIONS}
    out["scope"] = perm.get("scope") or "own"
    return out


def can(user: dict, roles: list[dict], module: str, action: str) -> bool:
    """Would `user` be allowed `action` on `module`?"""
    # A deactivated account can do nothing, an admin's included: this used to come
    # second, so the admin bypass let a deactivated administrator through.
    if user.get("active") is False:
        return False
    if user.get("role") == "admin":
        return True
    role_id = user.get("role_id")
    if not role_id:
        return ROLELESS_ACCESS and action in LEGACY_IMPLICIT_ACTIONS
    role = find_role(roles, role_id)
    return bool(permission_for(role, module).get(action))


def scope_for(user: dict, roles: list[dict], module: str) -> str:
    """"own" | "team" | "all" — which records `can(view)` actually covers."""
    if user.get("role") == "admin":
        return "all"
    role_id = user.get("role_id")
    if not role_id:
        return "all" if ROLELESS_ACCESS else "own"   # only reachable with the transitional switch; "own" otherwise
    role = find_role(roles, role_id)
    return permission_for(role, module).get("scope", "own")


def scope_query(scope: str, owner_field: Optional[str], user: dict, team_member_names: list[str]) -> dict:
    """Mongo filter fragment for a data scope — {} (no restriction) for "all"
    or when the collection has no single owner-name field to filter on."""
    if not owner_field or scope == "all":
        return {}
    if scope == "own":
        return {owner_field: user.get("name", "")}
    if scope == "team":
        return {owner_field: {"$in": team_member_names or [user.get("name", "")]}}
    return {}


# ---- Divisions a Role works in (sales records: visitors, leads, quotations, sales orders) ----

def divisions_for(user: dict, roles: list[dict]) -> Optional[list]:
    """The divisions this person's Role is limited to, or None for every division. An administrator, an account
    without a Role, and a Role with no division ticked are not limited."""
    if user.get("role") == "admin" or not user.get("role_id"):
        return None
    role = find_role(roles, user["role_id"])
    divisions = [str(d).strip() for d in (role or {}).get("divisions") or [] if str(d or "").strip()]
    return divisions or None


def division_query(divisions: Optional[list]) -> dict:
    """Mongo filter for records inside `divisions`: the record's main division, or any of the divisions a
    walk-in / lead wants, is one of them. A record with no division yet is everyone's to pick up."""
    if divisions is None:
        return {}
    return {"$or": [{"division": {"$in": [*divisions, "", None]}}, {"divisions": {"$in": list(divisions)}}]}


def division_ok(record: dict, divisions: Optional[list]) -> bool:
    """The same rule as division_query, for a record already in hand."""
    if divisions is None:
        return True
    main = str((record or {}).get("division") or "").strip()
    wanted = [str(d).strip() for d in (record or {}).get("divisions") or [] if str(d or "").strip()]
    if not main and not wanted:
        return True
    return main in divisions or any(d in divisions for d in wanted)


def is_last_active_admin(user_id: str, users: list[dict]) -> bool:
    """True if `user_id` is the only active role=="admin" account left —
    demoting/deactivating/deleting them would leave the entity unmanageable."""
    admins = [u for u in users if u.get("role") == "admin" and u.get("active", True)]
    return len(admins) == 1 and admins[0].get("id") == user_id
