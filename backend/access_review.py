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
ROLE_FIELDS = ("id", "name", "permissions", "divisions", "active", "kind", "description", "special", "screens")
USER_FIELDS = ("id", "username", "name", "email", "role", "role_id", "team_id", "pages", "active", "shared_login",
               "can_view_cost", "all_divisions", "reports_to", "landing_page", "permission_set_ids", "screens_in_sets",
               "permission_set_until")
TEAM_FIELDS = ("id", "name", "manager_id", "division")


def person(user: dict, roles: list, teams: dict, same_name: int = 1) -> dict:
    """One account: its Role and permission sets, what together they open, its special access, and what stands in
    the way."""
    role = perm.find_role(roles, user.get("role_id") or "") if user.get("role_id") else None
    stored = next((r for r in roles if r.get("id") == user.get("role_id")), None)
    is_admin = user.get("role") == "admin"
    problems, notes, opens = [], [], []
    sets = perm.permission_sets_for(user, roles)
    held = [r for r in roles if r.get("id") in (user.get("permission_set_ids") or []) and perm.kind_of(r) == perm.SET_KIND]
    if user.get("active") is False:
        problems.append("This account is switched off: it cannot sign in.")
    if is_admin:
        notes.append("Administrator: full access to everything, whatever the Role says.")
    elif not user.get("role_id"):
        problems.append("No Role given." + (" The company still lets Role-less accounts work the old way, for now."
                                            if perm.ROLELESS_ACCESS else " This person can sign in but open nothing."))
    elif stored is None:
        problems.append("Their Role was deleted: it grants nothing. Give them a Role again.")
    elif perm.kind_of(stored) == perm.SET_KIND:
        problems.append(f"\"{stored.get('name', '')}\" is a permission set, not a Role: it grants nothing as a Role. Give them a Role.")
    elif role is None:
        problems.append(f"Their Role ({stored.get('name', '')}) is switched off: it grants nothing.")
    else:
        own, team = [], []
        modules = []
        for g in [role, *sets]:
            for p in g.get("permissions") or []:
                if p.get("module") not in modules:
                    modules.append(p.get("module"))
        for module in modules:
            p = perm.effective_permission(user, roles, module)
            actions = [a for a in perm.ACTIONS if p.get(a)]
            if not actions:
                continue
            scope = p.get("scope") or "own"
            from_sets = [g.get("name", "") for g in sets if any(perm.permission_for(g, module).get(a) for a in perm.ACTIONS)]
            opens.append({"module": module, "actions": actions, "scope": scope, "from_sets": from_sets})
            if module in OWNED and p.get("view"):
                (own if scope == "own" else team if scope == "team" else []).append(OWNED[module])
            if not p.get("view"):
                problems.append(f"{module}: other boxes are ticked but View is not, so the page stays shut.")
        if not opens:
            problems.append(f"Their Role ({role.get('name', '')}) has no boxes ticked: it opens nothing.")
        if own:
            notes.append("Sees only records in their own name (scope \"own\") for: " + ", ".join(own)
                         + ". Set the scope to \"all\" on the Role if they should see everyone's.")
        if team and user.get("all_divisions"):
            notes.append("In every team (Works in every division): \"team\" scope shows everyone's records for: "
                         + ", ".join(team) + ".")
        elif team:
            if not user.get("team_id") or user.get("team_id") not in teams:
                problems.append("The Role's scope is \"team\" for " + ", ".join(team)
                                + ", but this person is in no team, so they see only their own records. "
                                  "Put them in a team, or set the scope to \"all\".")
            else:
                notes.append(f"Sees their team's records ({teams[user['team_id']]}) for: " + ", ".join(team) + ".")
        if (own or team) and same_name > 1:
            problems.append("Another account has the same name: \"own\" records are matched by name, so the two see each other's.")
        if role.get("divisions") and not user.get("all_divisions"):
            notes.append("Limited to the divisions: " + ", ".join(role["divisions"]) + " (visitors, leads, quotations, sales orders).")
    off = [g.get("name", "") for g in held if g.get("active") is False]
    if off:
        problems.append("Permission set switched off, so it adds nothing: " + ", ".join(off) + ".")
    today = perm.today_ist()
    ended = [f"{g.get('name', '')} (last day {perm.set_until(user, g.get('id'))})"
             for g in held if perm.set_ended(user, g.get("id"), today)]
    if ended:
        notes.append("Access ended on its end date, so it adds nothing now: " + ", ".join(ended)
                     + ". Take it away to tidy up, or give a new date.")
    ending = [f"{g.get('name', '')} (last day {perm.set_until(user, g.get('id'))})" for g in held
              if perm.set_until(user, g.get("id")) and not perm.set_ended(user, g.get("id"), today)]
    if ending:
        notes.append("Ends by itself: " + ", ".join(ending) + ".")
    if held and not is_admin and not sets and not off and (role is None):
        problems.append("Permission sets only add to a Role: without a working Role they add nothing.")
    special = sorted(perm.special_access(user, roles))
    if user.get("role") in perm.ACCOUNT_TYPE_SPECIAL and not is_admin:
        notes.append(f"Account type \"{user['role']}\": carries special access of its own ("
                     + ", ".join(perm.SPECIAL_ACCESS[k].split(" (")[0] for k in sorted(perm.ACCOUNT_TYPE_SPECIAL[user['role']])) + ").")
    if user.get("shared_login"):
        notes.append("Shared login: left out of the staff pickers, and never the owner of a record.")
    return {"id": user.get("id"), "name": user.get("name", ""), "username": user.get("username", ""),
            "admin": is_admin, "active": user.get("active") is not False, "shared_login": bool(user.get("shared_login")),
            "account_type": user.get("role") or "user",
            "role_id": user.get("role_id") or "", "role_name": (stored or {}).get("name", ""),
            "permission_sets": [{"id": g.get("id"), "name": g.get("name", ""), "active": g.get("active") is not False,
                                 "until": perm.set_until(user, g.get("id")),
                                 "ended": perm.set_ended(user, g.get("id"), today)} for g in held],
            "special": special,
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
    return {"roles": [{**{k: r.get(k) for k in ROLE_FIELDS if k in r}, "kind": perm.kind_of(r),
                       "description": r.get("description") or "", "special": list(r.get("special") or []),
                       "screens": dict(r.get("screens") or {})} for r in roles],
            "teams": [{k: t.get(k) for k in TEAM_FIELDS if k in t} for t in teams],
            "users": [{k: u.get(k) for k in USER_FIELDS if k in u} for u in users]}


# What putting a snapshot back may set on a person. Never the account type (admin / user), a name or a sign-in.
RESTORE_USER_FIELDS = ("role_id", "team_id", "pages", "can_view_cost", "permission_set_ids", "permission_set_until")
# Put back on everyone, present in the backup or not: a backup from before screen ticks existed means "not moved",
# so the person's own "Other pages" ticks decide again (backend/screens.py).
RESTORE_USER_FLAGS = ("screens_in_sets",)
