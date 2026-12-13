"""
Fold old spellings of staff names into one staff account (docs/STAFF_NAMES.md). One-off, owner-approved only.

Walk-ins, leads, quotations and orders loaded from the enquiry book carry the person's name as it was typed ("GK",
"G.K", "Rooth/Gk", "#NAME?"). The owner confirms which person each spelling means in a mapping file; this script then:

- sets each record's person to that staff account (name and id), keeping what was typed in `owner_was`;
- gives a joint entry ("Rooth/Gk") shared credit (`team_credit`, even shares, the first name as owner);
- blanks a spelling mapped to nobody (Unassigned);
- renames commission payouts paid to a person (one person only; joint ones are listed, not changed);
- saves the mapping as the company's `staff_names` aliases, so the scorecard and future saves use it;
- with --strict, turns strict names on (a new name has to be a staff account).

Names the mapping doesn't cover are left as they are and listed. Nothing is written without --apply. Every changed
record's previous values are kept in `staff_name_migrations`, and --undo RUN_ID puts them back.

Mapping file (JSON). Staff are named as their account is named (or by its username); [] means nobody:

    {"aliases": {"G.K": ["Ganesh Kumar"], "Gk": ["Ganesh Kumar"], "#NAME?": [], "c": []},
     "no_login": ["Venkat", "Mahesh"]}

Joint entries need no line of their own when each part is a staff name or an alias.

`no_login` names people who keep their records but have no sign-in: staff who have left, partners without a CRM login.
Each gets a deactivated staff account (no password, cannot sign in) unless an account with that name already exists,
the way Salesforce and Dynamics keep a deactivated user as the owner of their old records. An admin can give one a
sign-in later (Users: set a password and switch it on). --undo removes the accounts a run made.

    MONGO_URL=... python backend/tools/staff_names_migrate.py --mapping mapping.json            # dry run
    MONGO_URL=... python backend/tools/staff_names_migrate.py --mapping mapping.json --apply
    MONGO_URL=... python backend/tools/staff_names_migrate.py --undo <run id>
"""
import argparse
import asyncio
import json
import os
import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

env = BACKEND / ".env"
if env.exists():
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

import staff_names as sn  # noqa: E402

BACKUP = "staff_name_migrations"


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
        raise SystemExit("The mapping names staff who aren't one account (add them to no_login, or fix the name):\n"
                         + "\n".join(problems))
    return out


def plan_payout(row: dict, staff: "sn.Staff"):
    """A commission payout paid to a person: renamed when its payee is one known person."""
    typed = str(row.get("payee") or "").strip()
    r = staff.resolve(typed)
    if r["status"] == "ok" and len(r["people"]) == 1 and r["people"][0]["name"] != typed:
        return {"$set": {"payee": r["people"][0]["name"], "payee_was": typed}}
    return None


async def run(db, tenant: str, mapping: dict, apply: bool, strict: bool):
    users = await db.users.find({"tenant_id": tenant}, {"_id": 0, "id": 1, "name": 1, "username": 1, "active": 1,
                                                        "shared_login": 1}).to_list(2000)
    if not users:
        raise SystemExit(f"No users in tenant {tenant!r}.")
    run_id = uuid.uuid4().hex[:12]
    print(("APPLYING" if apply else "DRY RUN, nothing written") + f" (tenant {tenant}, run {run_id})\n")
    made = no_login_accounts(mapping, users, tenant, run_id)
    for acc in made:
        print(f"no-login account {'made' if apply else 'to make'}: {acc['name']}")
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
        print(f"{coll}: {n} record(s) {'changed' if apply else 'to change'}")
        for (typed, label), c in sorted(changes.items(), key=lambda x: -x[1]):
            print(f"    {typed!r:32} -> {label}  x{c}")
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
    print(f"commission_payouts: {n} payee name(s) {'renamed' if apply else 'to rename'}")
    if unknown:
        print("\nNot in the mapping, left as typed:")
        for (coll, typed), c in sorted(unknown.items(), key=lambda x: -x[1]):
            print(f"    {coll:10} {typed!r:32} x{c}")
    if apply:
        setting = {"aliases": aliases, "updated_at": datetime.now(timezone.utc).isoformat(), "last_run": run_id}
        if strict:
            setting["strict"] = True
        await db.settings.update_one({"key": "staff_names", "tenant_id": tenant},
                                     {"$set": setting, "$setOnInsert": {"key": "staff_names", "tenant_id": tenant}},
                                     upsert=True)
        print(f"\nSaved {len(aliases)} alias(es){' and turned strict names on' if strict else ''}. "
              f"Undo with --undo {run_id}")
    print(f"\nTOTAL records: {total}")


async def undo(db, run_id: str):
    gone = (await db.users.delete_many({"created_by_run": run_id, "no_login": True})).deleted_count
    if gone:
        print(f"Removed {gone} no-login account(s) run {run_id} made.")
    n = 0
    async for b in db[BACKUP].find({"run_id": run_id}, {"_id": 0}):
        restore = {k: v for k, v in b["before"].items() if k not in b.get("missing", [])}
        unset = {k: "" for k in b.get("missing", [])}
        change = {**({"$set": restore} if restore else {}), **({"$unset": unset} if unset else {})}
        if change:
            await db[b["collection"]].update_one({"tenant_id": b["tenant_id"], "id": b["id"]}, change)
            n += 1
    print(f"Put back {n} record(s) from run {run_id}. The saved aliases stay; clear settings staff_names by hand "
          f"if they should go too.")


async def main(args):
    from motor.motor_asyncio import AsyncIOMotorClient
    url = os.environ.get("MONGO_URL")
    if not url:
        raise SystemExit("Set MONGO_URL to the target cluster.")
    db = AsyncIOMotorClient(url)[os.environ.get("DB_NAME", "madio_crm")]
    if args.undo:
        await undo(db, args.undo)
        return
    if not args.mapping:
        raise SystemExit("Give --mapping FILE (or --undo RUN_ID).")
    mapping = json.loads(Path(args.mapping).read_text(encoding="utf-8"))
    await run(db, args.tenant, mapping, args.apply, args.strict)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mapping", help="JSON file: {\"aliases\": {spelling: [staff name, ...]}}")
    p.add_argument("--tenant", default=os.environ.get("DEFAULT_TENANT", "madio"))
    p.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    p.add_argument("--strict", action="store_true", help="with --apply: new names must be staff accounts from now on")
    p.add_argument("--undo", help="put back the records a run changed")
    asyncio.run(main(p.parse_args()))
