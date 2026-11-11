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
              "calls-log", "record-chain", "financial-year", "data-centre", "approvals"}
# Pages only an administrator may use. Never proposed.
ADMIN_PAGES = {"roles", "teams", "roles-permissions", "audit-trail", "go-live", "flows", "forms", "staff-import"}

ACTIONS = ("view", "create", "edit", "delete", "approve", "export")

# Payroll and leave were never part of "every page": the old HR check needed the Payroll page itself, and only
# for view / create / edit. They are never granted by an unrestricted page list and never with delete.
HR_MODULES = {"payroll", "leave"}
# Report-only modules: there is nothing to create, edit or delete.
VIEW_ONLY = {"analytics"}
# Modules where delete, or seeing every record, matters most.
MONEY_MODULES = {"sales", "invoice-gen", "cashbook", "petty", "commissions"}
SENSITIVE_DELETE = MONEY_MODULES | {"inventory", "customers", "quotes", "projects", "leads", "visitors", "architects"}


def modules_for_pages(pages, grantable: list) -> tuple[list, list]:
    """(modules to grant, pages left for a person to decide).

    `pages` None means the account was unrestricted: every grantable module is proposed and the
    caller flags it for review."""
    if pages is None:
        return sorted(m for m in grantable if m not in HR_MODULES), []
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


def role_name(modules: list, without_delete: bool = False) -> str:
    label = ", ".join(modules) if modules else "no modules"
    return (f"Migrated: {label}" + (" (no delete)" if without_delete else ""))[:80]


def allowed_actions(module: str, without_delete: bool = False) -> tuple:
    """What the pages era gave: view / create / edit / delete, on every record. No approve, no export.
    Payroll and leave: never delete. `without_delete` drops delete everywhere (tick it back in Role Manager)."""
    if module in VIEW_ONLY:
        return ("view",)
    if module in HR_MODULES or without_delete:
        return ("view", "create", "edit")
    return ("view", "create", "edit", "delete")


def role_permissions(modules: list, without_delete: bool = False) -> list:
    return [{"module": m, **{a: a in allowed_actions(m, without_delete) for a in ACTIONS}, "scope": "all"} for m in modules]


def module_sources(pages, grantable: list) -> dict:
    """{module: {"pages": [pages that led to it], "direct": the page IS the module}} for the report."""
    if pages is None:
        return {m: {"pages": ["(unrestricted)"], "direct": False} for m in sorted(grantable) if m not in HR_MODULES}
    out: dict = {}
    for page in pages:
        module = page if page in grantable else PAGE_TO_MODULE.get(page)
        if module and module in grantable:
            e = out.setdefault(module, {"pages": [], "direct": False})
            e["pages"].append(page)
            e["direct"] = e["direct"] or page == module
    return dict(sorted(out.items()))


def risk_flags(pages, detail: dict, without_delete: bool) -> list:
    """Where the proposed Role could reach beyond what the account's duties (its screens) suggest.
    Informational: a person decides; none of these blocks the migration."""
    flags = []
    if pages is None:
        flags.append("had unrestricted pages: every module except payroll and leave is proposed; review each one")
    for m, e in detail.items():
        if not e["direct"] and pages is not None:
            flags.append(f"{m}: reached only through the page(s) {', '.join(e['pages'])}, but the Role opens the whole {m} module")
    if not without_delete:
        deletes = sorted(m for m in detail if m in SENSITIVE_DELETE)
        if deletes:
            flags.append("can delete records in: " + ", ".join(deletes))
    if "cashbook" in detail:
        flags.append("cashbook: sees every cashbook, the Deal and company P&L, and project cost, margin and incentive")
    if "analytics" in detail:
        flags.append("analytics: company-wide reports and totals, not only their own")
    if "sales" in detail:
        flags.append("sales: includes recording customer receipts against any order")
    if detail and not (set(detail) <= {"tasks", "meetplan", "calls", "record-contacts"}):
        flags.append("scope is all records on every module (as before); tighten to own/team in Role Manager if their duties are narrower")
    return flags


def propose(users: list, roles: list, grantable: list, without_delete: bool = False) -> dict:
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
        detail = module_sources(u.get("pages"), grantable)
        flags = risk_flags(u.get("pages"), detail, without_delete)
        name = role_name(modules, without_delete)
        reuse = existing_by_name.get(name)
        if not reuse:
            new_roles.setdefault(name, modules)
        accounts.append({
            "user_id": u["id"], "username": u.get("username", ""), "name": u.get("name", ""),
            "problem": "role no longer exists or is switched off" if rid else "no Role assigned",
            "previous_role_id": rid, "pages": u.get("pages"),
            "proposed_role": name, "role_exists": bool(reuse), "role_id": reuse["id"] if reuse else "",
            "modules": modules, "unmapped_pages": unmapped,
            "module_detail": detail, "flags": flags,
            "actions": {m: list(allowed_actions(m, without_delete)) for m in modules},
            "review": u.get("pages") is None or bool(unmapped) or not modules,
            "review_reason": ("had unrestricted pages" if u.get("pages") is None else
                              "pages with no matching module: " + ", ".join(unmapped) if unmapped else
                              "no module would be granted" if not modules else ""),
        })
    return {"accounts": accounts, "without_delete": without_delete,
            "roles_to_create": [{"name": n, "modules": m} for n, m in sorted(new_roles.items())],
            "needs_review": sum(1 for a in accounts if a["review"])}
