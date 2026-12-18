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

from datetime import datetime, timedelta, timezone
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


# ---- Roles and permission sets (docs/ROLE_ACCESS.md "How access is decided") ----
# A Role is a person's base access (Salesforce's profile): exactly one each. A permission set is an extra bundle of
# grants given to individual people on top of their Role; it can only ever add. Both live in the `roles` collection
# (so one cached read serves both), told apart by `kind`.
ROLE_KIND = "role"
SET_KIND = "permission_set"
KINDS = (ROLE_KIND, SET_KIND)

# Special access: what a module grant cannot say, because it is about a field or a sensitive job rather than a
# list of records. Before this, each was a hard-coded account type ("accountant") or a tick on the person.
SPECIAL_ACCESS = {
    "view_cost": "See landing prices and margins on stock, quotations and purchase orders",
    "view_supplier_names": "See supplier names (vendors, stock, manufacturer orders, project partners)",
    "view_project_money": "See project cost, margin, incentive and petty-cash budget",
    "run_payroll": "Run payroll and see everyone's salary",
    "manage_attendance": "See and correct everyone's attendance (board, muster, routes)",
    # Salesforce-style custom permission: closing a quotation into a sales order (POST /convert/quote-to-sale) was
    # administrator-only; a Role or permission set can now carry it (MADIO: the Sales Manager Role).
    "convert_quotes": "Convert quotations to sales orders",
    # Changing a converted order's lines, quantities, prices and terms (POST /sales/{id}/amend,
    # docs/SALE_AMENDMENTS.md). Whoever may convert quotations may amend the orders too.
    "amend_sales": "Amend sales orders after conversion (lines, quantities, prices)",
    # The promoters / partners (docs/SALES_DASHBOARDS.md "Partner analytics"): the dashboards read the whole company,
    # every division and person, with sales and collections, read-only. Never opens a record or a list by itself.
    "view_company_analytics": "Partner analytics: company-wide dashboards with sales and collections (read-only)",
    # How a sales order's full value is to be paid, by bank and in cash (PUT /sales/{id}/payment-split,
    # docs/PAYMENT_SPLIT.md). The owner asked for this to be his and the accountant's alone.
    "split_payments": "Set a sales order's bank / cash payment split",
    # Cash amounts: the cash part of a payment split, and every figure the privacy toggle masks (cashbook, Finance ->
    # Payments' Other part, vendor and manufacturer cash payments, P&L settlement spend). Without it the server always
    # masks them, whatever the request asks (owner, Dec 16 2026: audits).
    "view_cash": "See cash amounts (cash parts of payments, cashbook, privacy-masked figures)",
    "manage_catalogue": "Catalogue work: product pictures, documents and details (landing prices stay hidden)",
}

# Landing prices and cash (owner, Dec 16 2026): "Except the admin and promoters no one should be able to see landing
# prices or cash components. Have to be cautious with exposure to Audits." These come only from an administrator
# account or a PERMISSION SET given to the person by name, never from an account type, the person's old "Can see
# landing price" tick, or a Role (a Role is shared by everyone in it). So the people who hold them are a short list an
# administrator can read off Users & access. Salesforce: field-level security granted by permission set only;
# Dynamics: a field security profile given to named users.
GUARDED_SPECIAL = frozenset({"view_cost", "view_cash", "split_payments"})
# Catalogue work (pictures, documents, product details, the virtual catalogue's own fields) used to sit behind landing
# prices. It has its own key so staff keep doing it without seeing them (owner's choice, Dec 16 2026). Anyone whose
# landing-price access stopped counting (a Role tick, the old personal tick, the accountant) keeps catalogue work.
CATALOGUE_FROM_COST = "manage_catalogue"
# The one exception (owner, Dec 18 2026: "give that access to that particular role. And ensure that I can disable or
# enable from time to time"): the company's Promoter Role, flagged `promoter: True` by the server alone (never from a
# form), carries landing prices and cash as two switches only an administrator flips on People & access. Its people are
# still a short named list (whoever the administrator puts on that Role), and guarded_report lists them.
# Salesforce: a permission set group the admin mutes / unmutes; Dynamics 365: a field security profile switched per team.
PROMOTER_FLAG = "promoter"
# The account types that carry special access of their own, unchanged from before (never configurable away, so the
# accounts login keeps exactly what it had). Everything else comes from a Role or a permission set.
ACCOUNT_TYPE_SPECIAL = {
    # What the accounts login had before convert_quotes existed; new special access is never added here by itself.
    # split_payments added Dec 2026 at the owner's request: the payment split is the owner's and the accountant's.
    # Dec 16 2026: view_cost and split_payments came off (GUARDED_SPECIAL); an administrator can give them back to the
    # accountant through a permission set.
    "accountant": frozenset({"view_supplier_names", "view_project_money", "run_payroll", "manage_attendance",
                             "manage_catalogue"}),
}


# A module split off another one: a Role / permission set with no row of its own for it reads the older module's row,
# so splitting changes nobody's access until an administrator sets the new row (docs/VENDOR_ORDERS.md).
MODULE_FALLBACK = {"vendor-orders": "inventory"}


def kind_of(role: Optional[dict]) -> str:
    return SET_KIND if (role or {}).get("kind") == SET_KIND else ROLE_KIND


def is_promoter_role(role: Optional[dict]) -> bool:
    """The company's Promoter Role (PROMOTER_FLAG), the one Role whose landing-price and cash ticks count."""
    return kind_of(role) == ROLE_KIND and (role or {}).get(PROMOTER_FLAG) is True


def find_role(roles: list[dict], role_id: str) -> Optional[dict]:
    """The Role with this id, unless it has been switched off (a switched-off Role grants nothing). A permission
    set is never anyone's Role."""
    role = next((r for r in roles if r.get("id") == role_id), None)
    if role is not None and (role.get("active") is False or kind_of(role) == SET_KIND):
        return None
    return role


# ---- Access until a date (Salesforce: permission set assignment expiration) ----
# `users.permission_set_until` = {set_id: "YYYY-MM-DD"}: the last day (India time, the business's own clock) the set
# counts for that person. From the next day it adds nothing, without anyone having to remember to take it away. A set
# with no date counts until it is taken away, as before. An end date only ever narrows access.
IST = timezone(timedelta(hours=5, minutes=30))


def today_ist() -> str:
    return datetime.now(IST).date().isoformat()


def set_until(user: dict, set_id: str) -> str:
    """The last day this person's permission set counts, or "" for no end date."""
    until = (user.get("permission_set_until") or {}).get(set_id) or ""
    return until if isinstance(until, str) else ""


def set_ended(user: dict, set_id: str, today: Optional[str] = None) -> bool:
    """True once the set's last day is behind us. Dates are ISO (YYYY-MM-DD), so they compare as text."""
    until = set_until(user, set_id)
    return bool(until) and until < (today or today_ist())


def permission_sets_for(user: dict, roles: list[dict], today: Optional[str] = None) -> list[dict]:
    """The switched-on permission sets given to this person whose end date (if any) has not passed. They add to a
    Role, so without a valid Role they count for nothing (a person with no Role opens nothing, whatever sets they
    hold)."""
    ids = [i for i in (user.get("permission_set_ids") or []) if i]
    if not ids or not user.get("role_id") or find_role(roles, user["role_id"]) is None:
        return []
    today = today or today_ist()
    return [r for r in roles if r.get("id") in ids and kind_of(r) == SET_KIND and r.get("active") is not False
            and not set_ended(user, r.get("id"), today)]


def grants_for(user: dict, roles: list[dict]) -> list[dict]:
    """Every Role / permission set that applies to this person: their Role first, then their sets."""
    role = find_role(roles, user.get("role_id") or "") if user.get("role_id") else None
    return ([role] if role else []) + permission_sets_for(user, roles)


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
    if not perm and module in MODULE_FALLBACK:
        return permission_for(role, MODULE_FALLBACK[module])
    if not perm:
        return empty
    out = {a: bool(perm.get(a, False)) for a in ACTIONS}
    out["scope"] = perm.get("scope") or "own"
    return out


_SCOPE_RANK = {s: i for i, s in enumerate(SCOPES)}


def effective_permission(user: dict, roles: list[dict], module: str) -> dict:
    """The person's Role and permission sets for one module, added together: an action any of them grants is
    granted, and the scope is the widest among the grants that open the module."""
    out = permission_for(None, module)
    widest = None
    for grant in grants_for(user, roles):
        p = permission_for(grant, module)
        for a in ACTIONS:
            out[a] = out[a] or p[a]
        if any(p[a] for a in ACTIONS) and (widest is None or _SCOPE_RANK.get(p["scope"], 0) > _SCOPE_RANK.get(widest, 0)):
            widest = p["scope"]
    out["scope"] = widest or "own"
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
    return bool(effective_permission(user, roles, module).get(action))


def scope_for(user: dict, roles: list[dict], module: str) -> str:
    """"own" | "team" | "all" — which records `can(view)` actually covers."""
    if user.get("role") == "admin":
        return "all"
    role_id = user.get("role_id")
    if not role_id:
        return "all" if ROLELESS_ACCESS else "own"   # only reachable with the transitional switch; "own" otherwise
    return effective_permission(user, roles, module).get("scope", "own")


def special_access(user: dict, roles: Optional[list[dict]] = None) -> frozenset:
    """The special access this person holds: everything for an administrator; what their account type carries
    ("accountant"); and what their Role and permission sets tick. Landing prices and cash (GUARDED_SPECIAL) only
    from a permission set or the Promoter Role's switches.
    `roles` None = only what the account itself says (no Role lookup)."""
    if user.get("active") is False:
        return frozenset()
    if user.get("role") == "admin":
        return frozenset(SPECIAL_ACCESS)
    out = set(ACCOUNT_TYPE_SPECIAL.get(user.get("role") or "", ())) - GUARDED_SPECIAL
    # The person's own "Can see landing price" tick no longer shows landing prices (GUARDED_SPECIAL); it keeps the
    # catalogue work it used to open.
    if user.get("can_view_cost"):
        out.add(CATALOGUE_FROM_COST)
    for grant in grants_for(user, roles or []):
        guarded_ok = kind_of(grant) == SET_KIND or is_promoter_role(grant)
        ticks = grant.get("special") or []
        out.update(k for k in ticks if k in SPECIAL_ACCESS and (guarded_ok or k not in GUARDED_SPECIAL))
        if "view_cost" in ticks and not guarded_ok:      # a Role's landing-price tick: catalogue work stays
            out.add(CATALOGUE_FROM_COST)
    return frozenset(out)


def has_special(user: dict, key: str) -> bool:
    """For the redaction helpers that hold only the user: the server puts the person's full special access on the
    signed-in user (`special_access`, worked out from their Role and sets on every request); anything else (a user
    built by a job or a test) falls back to what the account itself says. It only ever adds to the account's own."""
    user = user or {}
    if user.get("active") is False:
        return False
    if key in special_access(user):
        return True
    return key in (user.get("special_access") or ())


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
    without a Role, a person who works in every division (`users.all_divisions`, docs/ROLE_DIVISIONS.md "People who
    work in every division") and a Role with no division ticked are not limited."""
    if user.get("role") == "admin" or not user.get("role_id") or user.get("all_divisions"):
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


def guarded_report(users: list[dict], roles: list[dict]) -> dict:
    """Who sees landing prices and cash (GUARDED_SPECIAL), and what no longer gives them, for People & access.
    `holders`: every active person who holds at least one, with the keys and where each comes from ("Administrator
    account" or the permission set's name). `stale`: Roles that still tick one (a Role no longer grants them), people
    whose old "Can see landing price" tick is on, and accountant accounts (the account type no longer carries them)."""
    holders, ticks, accountants = [], [], []
    for u in users:
        if u.get("active") is False:
            continue
        name = u.get("name") or u.get("username") or ""
        if u.get("can_view_cost") and u.get("role") != "admin":
            ticks.append(name)
        if u.get("role") == "accountant":
            accountants.append(name)
        if u.get("role") == "admin":
            holders.append({"id": u.get("id"), "name": name, "keys": sorted(GUARDED_SPECIAL),
                            "via": ["Administrator account"], "until": {}})
            continue
        keys, via, until = set(), [], {}
        role = find_role(roles, u.get("role_id") or "")
        if is_promoter_role(role):
            got = GUARDED_SPECIAL.intersection(role.get("special") or [])
            if got:
                keys |= got
                via.append(f"{role.get('name') or 'Promoter'} role")
        for s in permission_sets_for(u, roles):
            got = GUARDED_SPECIAL.intersection(s.get("special") or [])
            if got:
                keys |= got
                via.append(s.get("name") or "")
                if set_until(u, s.get("id")):
                    until[s.get("name") or ""] = set_until(u, s.get("id"))
        if keys:
            holders.append({"id": u.get("id"), "name": name, "keys": sorted(keys), "via": via, "until": until})
    stale_roles = sorted(r.get("name") or "" for r in roles
                         if kind_of(r) == ROLE_KIND and not is_promoter_role(r) and GUARDED_SPECIAL.intersection(r.get("special") or []))
    return {"keys": {k: SPECIAL_ACCESS[k] for k in sorted(GUARDED_SPECIAL)},
            "holders": sorted(holders, key=lambda h: (h["via"] != ["Administrator account"], h["name"].lower())),
            "stale": {"roles": stale_roles, "ticks": sorted(ticks), "accountants": sorted(accountants)}}
