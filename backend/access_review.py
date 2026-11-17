"""Who can do what, and why not: a plain reading of each account against its Role (pure functions).

Roles & Permissions → People and access. Nothing here grants anything: `permissions.py` decides; this only says, per
person, what that decision comes to and the usual reasons it is less than the administrator meant. docs/ROLE_ACCESS.md
"""
from __future__ import annotations

import permissions as perm

# Modules whose lists are filtered by the record's owner name (make_crud owner_field), so "own" / "team" bite.
OWNED = {"leads": "leads", "quotes": "quotations", "sales": "sales orders", "tasks": "tasks", "calls": "calls",
         "invoice-gen": "invoices", "meetplan": "meetings", "petty": "petty cash", "inventory": "purchase orders",
         "projects": "projects"}

# What a snapshot keeps of a Role and of a person: access only, never a password, PIN or token.
ROLE_FIELDS = ("id", "name", "permissions", "divisions", "active")
USER_FIELDS = ("id", "username", "name", "email", "role", "role_id", "team_id", "pages", "active", "shared_login",
               "can_view_cost", "reports_to", "landing_page")
TEAM_FIELDS = ("id", "name", "manager_id", "division")


def person(user: dict, roles: list, teams: dict, same_name: int = 1) -> dict:
    """One account: its Role, what the Role opens, and what stands in the way."""
    role = perm.find_role(roles, user.get("role_id") or "") if user.get("role_id") else None
    stored = next((r for r in roles if r.get("id") == user.get("role_id")), None)
    is_admin = user.get("role") == "admin"
    problems, notes, opens = [], [], []
    if user.get("active") is False:
        problems.append("This account is switched off: it cannot sign in.")
    if is_admin:
        notes.append("Administrator: full access to everything, whatever the Role says.")
    elif not user.get("role_id"):
        problems.append("No Role given." + (" The company still lets Role-less accounts work the old way, for now."
                                            if perm.ROLELESS_ACCESS else " This person can sign in but open nothing."))
    elif stored is None:
        problems.append("Their Role was deleted: it grants nothing. Give them a Role again.")
    elif role is None:
        problems.append(f"Their Role ({stored.get('name', '')}) is switched off: it grants nothing.")
    else:
        own, team = [], []
        for p in role.get("permissions") or []:
            actions = [a for a in perm.ACTIONS if p.get(a)]
            if not actions:
                continue
            scope = p.get("scope") or "own"
            opens.append({"module": p.get("module"), "actions": actions, "scope": scope})
            if p.get("module") in OWNED and p.get("view"):
                (own if scope == "own" else team if scope == "team" else []).append(OWNED[p["module"]])
            if not p.get("view"):
                problems.append(f"{p.get('module')}: other boxes are ticked but View is not, so the page stays shut.")
        if not opens:
            problems.append(f"Their Role ({role.get('name', '')}) has no boxes ticked: it opens nothing.")
        if own:
            notes.append("Sees only records in their own name (scope \"own\") for: " + ", ".join(own)
                         + ". Set the scope to \"all\" on the Role if they should see everyone's.")
        if team:
            if not user.get("team_id") or user.get("team_id") not in teams:
                problems.append("The Role's scope is \"team\" for " + ", ".join(team)
                                + ", but this person is in no team, so they see only their own records. "
                                  "Put them in a team, or set the scope to \"all\".")
            else:
                notes.append(f"Sees their team's records ({teams[user['team_id']]}) for: " + ", ".join(team) + ".")
        if (own or team) and same_name > 1:
            problems.append("Another account has the same name: \"own\" records are matched by name, so the two see each other's.")
        if role.get("divisions"):
            notes.append("Limited to the divisions: " + ", ".join(role["divisions"]) + " (visitors, leads, quotations, sales orders).")
    if user.get("shared_login"):
        notes.append("Shared login: left out of the staff pickers, and never the owner of a record.")
    return {"id": user.get("id"), "name": user.get("name", ""), "username": user.get("username", ""),
            "admin": is_admin, "active": user.get("active") is not False, "shared_login": bool(user.get("shared_login")),
            "role_id": user.get("role_id") or "", "role_name": (stored or {}).get("name", ""),
            "team": teams.get(user.get("team_id") or "", ""), "opens": opens, "problems": problems, "notes": notes}


def review(users: list, roles: list, teams: list) -> list:
    team_names = {t.get("id"): t.get("name", "") for t in teams}
    names: dict = {}
    for u in users:
        key = str(u.get("name") or "").strip().lower()
        names[key] = names.get(key, 0) + 1
    rows = [person(u, roles, team_names, names.get(str(u.get("name") or "").strip().lower(), 1)) for u in users]
    return sorted(rows, key=lambda r: (not r["problems"], r["name"].lower()))


def snapshot(users: list, roles: list, teams: list) -> dict:
    """The access set-up worth keeping: Roles, teams, and each person's Role / team / pages. No secrets."""
    return {"roles": [{k: r.get(k) for k in ROLE_FIELDS if k in r} for r in roles],
            "teams": [{k: t.get(k) for k in TEAM_FIELDS if k in t} for t in teams],
            "users": [{k: u.get(k) for k in USER_FIELDS if k in u} for u in users]}


# What putting a snapshot back may set on a person. Never the account type (admin / user), a name or a sign-in.
RESTORE_USER_FIELDS = ("role_id", "team_id", "pages", "can_view_cost")
