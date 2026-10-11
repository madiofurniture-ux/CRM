"""Moving accounts that have no Role onto one (F14). Pure functions, no database.

Until now an account with no Role was governed only by the screens its `pages` list showed, and
the API let it do anything on every module. Accounts now need a Role. This turns what each such
account could already open into a Role that says so on the server, so nobody is locked out and
nobody keeps more than their screens showed.

The proposal is shown to an administrator first (GET /api/admin/role-migration) and applied only
on request (POST with {"apply": true}). Nothing here approves or exports: those never came with
a page.
"""
from __future__ import annotations

# Pages (screens) that are not themselves a module in the Role Manager but are guarded by one on
# the server. Anything not here and not a module is reported as `unmapped_pages` for a person to
# decide; it is never guessed.
PAGE_TO_MODULE = {
    "pipeline": "leads", "quote-followups": "quotes", "quote-builder": "quotes", "dwsurvey": "quotes",
    "stock-ledger": "inventory", "inv-analytics": "inventory", "purchase-orders": "inventory",
    "manufacturer-orders": "inventory", "outstanding": "sales", "finance-payments": "invoice-gen",
    "reports": "analytics", "executive": "analytics", "data-health": "analytics",
    "project-pnl": "cashbook", "pnl": "cashbook", "expenses": "cashbook",
    "daily-planner": "tasks", "incentives": "commissions",
}
# Pages that need no Role grant at all: reference screens every signed-in person reads.
OPEN_PAGES = {"dashboard", "alerts", "attendance", "workflows", "master-data", "business", "custom-fields",
              "calls-log", "record-chain", "financial-year", "data-centre"}
# Pages only an administrator may use. Never proposed.
ADMIN_PAGES = {"roles", "teams", "roles-permissions", "audit-trail", "go-live", "flows"}

ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def modules_for_pages(pages, grantable: list) -> tuple[list, list]:
    """(modules to grant, pages left for a person to decide).

    `pages` None means the account was unrestricted: every grantable module is proposed and the
    caller flags it for review."""
    if pages is None:
        return sorted(grantable), []
    modules, unmapped = set(), []
    for page in pages:
        if page in grantable:
            modules.add(page)
        elif page in PAGE_TO_MODULE and PAGE_TO_MODULE[page] in grantable:
            modules.add(PAGE_TO_MODULE[page])
        elif page in OPEN_PAGES or page in ADMIN_PAGES:
            continue
        else:
            unmapped.append(page)
    return sorted(modules), sorted(unmapped)


def role_name(modules: list) -> str:
    label = ", ".join(modules) if modules else "no modules"
    return f"Migrated: {label}"[:80]


def role_permissions(modules: list) -> list:
    """What the pages era gave: view / create / edit / delete, on every record. No approve, no export."""
    return [{"module": m, **{a: a in ("view", "create", "edit", "delete") for a in ACTIONS}, "scope": "all"}
            for m in modules]


def propose(users: list, roles: list, grantable: list) -> dict:
    """What would change. `users` are the company's accounts (without pin_hash)."""
    valid = {r["id"] for r in roles if r.get("active") is not False}
    existing_by_name = {r.get("name"): r for r in roles if r.get("active") is not False}
    accounts, new_roles = [], {}
    for u in users:
        if u.get("role") == "admin" or u.get("active") is False:
            continue
        rid = u.get("role_id") or ""
        if rid and rid in valid:
            continue
        modules, unmapped = modules_for_pages(u.get("pages"), grantable)
        name = role_name(modules)
        reuse = existing_by_name.get(name)
        if not reuse:
            new_roles.setdefault(name, modules)
        accounts.append({
            "user_id": u["id"], "username": u.get("username", ""), "name": u.get("name", ""),
            "problem": "role no longer exists or is switched off" if rid else "no Role assigned",
            "previous_role_id": rid, "pages": u.get("pages"),
            "proposed_role": name, "role_exists": bool(reuse), "role_id": reuse["id"] if reuse else "",
            "modules": modules, "unmapped_pages": unmapped,
            "review": u.get("pages") is None or bool(unmapped) or not modules,
            "review_reason": ("had unrestricted pages" if u.get("pages") is None else
                              "pages with no matching module: " + ", ".join(unmapped) if unmapped else
                              "no module would be granted" if not modules else ""),
        })
    return {"accounts": accounts,
            "roles_to_create": [{"name": n, "modules": m} for n, m in sorted(new_roles.items())],
            "needs_review": sum(1 for a in accounts if a["review"])}
