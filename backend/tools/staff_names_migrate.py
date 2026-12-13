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

import staff_names as sn  # noqa: E402,F401
from staff_names_migration import (BACKUP, SETTINGS, _accounts_by_key, aliases_to_ids,  # noqa: E402,F401
                                   no_login_accounts, plan_payout, run, undo)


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
    try:
        await run(db, args.tenant, mapping, args.apply, args.strict)
    except ValueError as e:
        raise SystemExit(str(e))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mapping", help="JSON file: {\"aliases\": {spelling: [staff name, ...]}}")
    p.add_argument("--tenant", default=os.environ.get("DEFAULT_TENANT", "madio"))
    p.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    p.add_argument("--strict", action="store_true", help="with --apply: new names must be staff accounts from now on")
    p.add_argument("--undo", help="put back the records a run changed")
    asyncio.run(main(p.parse_args()))
