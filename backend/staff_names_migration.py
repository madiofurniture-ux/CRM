"""
Folding old spellings of staff names into staff accounts (docs/STAFF_NAMES.md): the work behind the admin screen
Settings > Staff names cleanup and the command-line tool tools/staff_names_migrate.py. Nothing is written unless
apply is set; every changed record is backed up in `staff_name_migrations` and undo(run_id) puts it back.
"""
import uuid
from collections import Counter
from datetime import datetime, timezone

import staff_names as sn

BACKUP = "staff_name_migrations"
SETTINGS = "settings:staff_names"  # backup row for the saved aliases


def _accounts_by_key(users: list) -> dict:
    """Name key -> accounts, active first; usernames count only where no account has that name."""
    by_key: dict = {}
    ranked = sorted((u for u in users if u.get("id")), key=lambda u: u.get("active") is False)
    for u in ranked:
        if u.get("name"):
            by_key.setdefault(sn.key(u["name"]), []).append(u)
    for u in ranked:
        k = sn.key(u.get("username"))
        if k and k not in by_key:
            by_key[k] = [u]
    return by_key


def no_login_accounts(mapping: dict, users: list, tenant: str, run_id: str) -> list:
    """The deactivated accounts to make for `no_login` names that are no account yet (sign-in impossible: no password,
    switched off, a username nobody would type)."""
    by_key = _accounts_by_key(users)
    out, seen = [], set()
    for name in mapping.get("no_login") or []:
        name = str(name or "").strip()
        k = sn.key(name)
        if not name or k in by_key or k in seen:
            continue
        seen.add(k)
        uid = uuid.uuid4().hex
        out.append({"id": uid, "name": name, "username": f"no-login-{uid[:12]}", "role": "user", "active": False,
                    "shared_login": False, "no_login": True, "pages": None, "icon": name[:2].upper(),
                    "color": "#8A8F8A", "tenant_id": tenant, "created_by_run": run_id,
                    "created_at": datetime.now(timezone.utc).isoformat()})
    return out


def aliases_to_ids(mapping: dict, users: list) -> dict:
    """{"G.K": ["Ganesh Kumar"]} -> {"G.K": ["<id>"]}, matching accounts by name, then username (spacing and capitals
    aside). An active account wins over a deactivated one of the same name. Stops on a staff name that is no account,
    or two accounts with that name."""
    by_key = _accounts_by_key(users)
    out, problems = {}, []
    for variant, names in (mapping.get("aliases") or {}).items():
        names = names if isinstance(names, list) else [names]
        ids = []
        for name in names:
            hits = by_key.get(sn.key(name), [])
            active = [u for u in hits if u.get("active") is not False]
            pick = active if active else hits
            if len(pick) != 1:
                problems.append(f"  {variant!r}: {name!r} is {'no account' if not hits else 'two accounts'}")
                continue
            ids.append(pick[0]["id"])
        out[variant] = ids
    if problems:
        raise ValueError("The mapping names staff who aren't one account (add them to no_login, or fix the name):\n"
                         + "\n".join(problems))
    return out


def plan_payout(row: dict, staff: "sn.Staff"):
    """A commission payout paid to a person: renamed when its payee is one known person."""
    typed = str(row.get("payee") or "").strip()
    r = staff.resolve(typed)
    if r["status"] == "ok" and len(r["people"]) == 1 and r["people"][0]["name"] != typed:
        return {"$set": {"payee": r["people"][0]["name"], "payee_was": typed}}
    return None


async def run(db, tenant: str, mapping: dict, apply: bool, strict: bool, out=print) -> dict:
    """Fold the spellings for one company. Prints as it goes (out) and returns what it did or would do."""
    users = await db.users.find({"tenant_id": tenant}, {"_id": 0, "id": 1, "name": 1, "username": 1, "active": 1,
                                                        "shared_login": 1}).to_list(2000)
    if not users:
        raise ValueError(f"No users in tenant {tenant!r}.")
    run_id = uuid.uuid4().hex[:12]
    report = {"run_id": run_id, "tenant": tenant, "applied": bool(apply), "accounts": [], "collections": {},
              "payouts": 0, "unknown": [], "aliases": 0, "strict": bool(apply and strict), "total": 0}
    out(("APPLYING" if apply else "DRY RUN, nothing written") + f" (tenant {tenant}, run {run_id})\n")
    made = no_login_accounts(mapping, users, tenant, run_id)
    report["accounts"] = [a["name"] for a in made]
    for acc in made:
        out(f"no-login account {'made' if apply else 'to make'}: {acc['name']}")
        if apply:
            await db.users.insert_one(dict(acc))
    users = users + [{k: a[k] for k in ("id", "name", "username", "active", "shared_login")} for a in made]
    # A switched-off account is not matched by its typed name, so each no-login name is an alias of itself.
    mapping = {**mapping, "aliases": {**{str(n).strip(): [str(n).strip()] for n in mapping.get("no_login") or []
                                         if str(n or "").strip()}, **(mapping.get("aliases") or {})}}
    aliases = aliases_to_ids(mapping, users)
    staff = sn.Staff(users, aliases)
    unknown: Counter = Counter()
    total = 0
    for coll, (name_f, id_f) in sn.OWNER_FIELDS.items():
        changes: Counter = Counter()
        n = 0
        async for row in db[coll].find({"tenant_id": tenant}, {"_id": 0}):
            plan = sn.plan_record(row, coll, staff)
            typed = str(row.get(name_f) or "").strip()
            if plan is None:
                if typed and staff.resolve(typed)["status"] == "unknown" and not row.get(id_f):
                    unknown[(coll, typed)] += 1
                continue
            new = plan["$set"]
            label = (new.get(name_f) or sn.UNASSIGNED) + (" (shared)" if new.get("team_credit") else "")
            changes[(typed or "(blank)", label)] += 1
            n += 1
            if apply:
                before = {k: row.get(k, None) for k in new}
                await db[BACKUP].insert_one({"run_id": run_id, "tenant_id": tenant, "collection": coll,
                                             "id": row["id"], "before": before,
                                             "missing": [k for k in new if k not in row],
                                             "at": datetime.now(timezone.utc).isoformat()})
                await db[coll].update_one({"tenant_id": tenant, "id": row["id"]}, plan)
        total += n
        report["collections"][coll] = {"count": n, "changes": [
            {"typed": t, "to": lab, "count": cnt} for (t, lab), cnt in sorted(changes.items(), key=lambda x: -x[1])]}
        out(f"{coll}: {n} record(s) {'changed' if apply else 'to change'}")
        for (typed, label), c in sorted(changes.items(), key=lambda x: -x[1]):
            out(f"    {typed!r:32} -> {label}  x{c}")
    n = 0
    async for row in db.commission_payouts.find({"tenant_id": tenant, "payee_type": "user"}, {"_id": 0}):
        plan = plan_payout(row, staff)
        if not plan:
            if len(sn.parts(row.get("payee"))) > 1:
                unknown[("commission_payouts (joint payee, left as it is)", row.get("payee"))] += 1
            continue
        n += 1
        if apply:
            await db[BACKUP].insert_one({"run_id": run_id, "tenant_id": tenant, "collection": "commission_payouts",
                                         "id": row["id"], "before": {"payee": row.get("payee"), "payee_was": None},
                                         "missing": ["payee_was"], "at": datetime.now(timezone.utc).isoformat()})
            await db.commission_payouts.update_one({"tenant_id": tenant, "id": row["id"]}, plan)
    report["payouts"] = n
    out(f"commission_payouts: {n} payee name(s) {'renamed' if apply else 'to rename'}")
    if unknown:
        out("\nNot in the mapping, left as typed:")
        for (coll, typed), c in sorted(unknown.items(), key=lambda x: -x[1]):
            out(f"    {coll:10} {typed!r:32} x{c}")
    if apply:
        prev = await db.settings.find_one({"key": "staff_names", "tenant_id": tenant}, {"_id": 0})
        await db[BACKUP].insert_one({"run_id": run_id, "tenant_id": tenant, "collection": SETTINGS, "id": "staff_names",
                                     "before": prev, "at": datetime.now(timezone.utc).isoformat()})
        setting = {"aliases": aliases, "updated_at": datetime.now(timezone.utc).isoformat(), "last_run": run_id}
        if strict:
            setting["strict"] = True
        await db.settings.update_one({"key": "staff_names", "tenant_id": tenant},
                                     {"$set": setting, "$setOnInsert": {"key": "staff_names", "tenant_id": tenant}},
                                     upsert=True)
        out(f"\nSaved {len(aliases)} alias(es){' and turned strict names on' if strict else ''}. "
              f"Undo with --undo {run_id}")
    out(f"\nTOTAL records: {total}")
    report["unknown"] = [{"where": w, "typed": t, "count": cnt}
                         for (w, t), cnt in sorted(unknown.items(), key=lambda x: -x[1])]
    report["aliases"] = len(aliases)
    report["total"] = total
    return report


async def undo(db, run_id: str, tenant: str | None = None, out=print) -> dict:
    """Put back the records a run changed and remove the no-login accounts it made. With tenant, only that company's."""
    only = {"tenant_id": tenant} if tenant else {}
    gone = (await db.users.delete_many({"created_by_run": run_id, "no_login": True, **only})).deleted_count
    if gone:
        out(f"Removed {gone} no-login account(s) run {run_id} made.")
    n = 0
    async for b in db[BACKUP].find({"run_id": run_id, **only}, {"_id": 0}):
        if b["collection"] == SETTINGS:
            where = {"key": "staff_names", "tenant_id": b["tenant_id"]}
            if b.get("before"):
                await db.settings.replace_one(where, b["before"], upsert=True)
            else:
                await db.settings.delete_one(where)
            continue
        restore = {k: v for k, v in b["before"].items() if k not in b.get("missing", [])}
        unset = {k: "" for k in b.get("missing", [])}
        change = {**({"$set": restore} if restore else {}), **({"$unset": unset} if unset else {})}
        if change:
            await db[b["collection"]].update_one({"tenant_id": b["tenant_id"], "id": b["id"]}, change)
            n += 1
    out(f"Put back {n} record(s) and the name settings from before run {run_id}.")
    return {"run_id": run_id, "records": n, "accounts": gone}
