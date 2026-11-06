"""Read-only check: did every lead/quotation the AF Sheet import created get a real customer record?

Why
---
POST /leads and POST /quotes both run relations.link() on every create (server.py's make_crud, "quotes"
and "leads" are both in relations.LINKED/CREATES_CUSTOMER): a row with a name and a phone either links to
an existing customer with that phone, or gets a new (Prospect) customer created for it. A row with no
phone gets no customer_id at all — there was nothing to link it to. This finds and reports both.

This changes nothing. It only reads backend/tools/import_af_sheet_log.py's own rows
(remarks containing "Imported from the AF Sheet log") and checks the customers collection for each one's
customer_id.

Usage
-----
    python backend/tools/check_af_sheet_customers.py
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

env_path = BACKEND / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402

MARKER = "Imported from the AF Sheet log"


async def report(db, admin: dict, collection: str, name_field: str) -> None:
    q = {"tenant_id": admin["tenant_id"], "remarks": {"$regex": MARKER}}
    rows = await db[collection].find(q, {"_id": 0, "id": 1, name_field: 1, "phone": 1, "customer_id": 1}).to_list(5000)
    linked = [r for r in rows if r.get("customer_id")]
    unlinked = [r for r in rows if not r.get("customer_id")]
    print(f"\n{collection}: {len(rows)} rows imported from the AF Sheet log.")
    print(f"  with a customer_id:    {len(linked)}")
    print(f"  with no customer_id:   {len(unlinked)}  (no usable phone to link — expected, not an error)")

    missing = []
    for r in linked:
        cust = await db.customers.find_one({"id": r["customer_id"], "tenant_id": admin["tenant_id"]}, {"_id": 0, "id": 1})
        if not cust:
            missing.append(r)
    if missing:
        print(f"  !! {len(missing)} row(s) point at a customer_id with NO matching customer record:")
        for r in missing[:10]:
            print(f"       {r.get(name_field)!r} (phone {r.get('phone') or '(none)'}) -> missing customer {r['customer_id']}")
    else:
        print("  every customer_id linked above points at a real customer record.")

    if unlinked:
        print("  rows with no phone (so no customer could be linked or created):")
        for r in unlinked[:10]:
            print(f"       {r.get(name_field)!r}")
        if len(unlinked) > 10:
            print(f"       ... and {len(unlinked) - 10} more")


async def main() -> None:
    mongo_url, db_name = os.environ.get("MONGO_URL", ""), os.environ.get("DB_NAME", "")
    if not mongo_url or not db_name:
        print("MONGO_URL and DB_NAME must be set (environment or backend/.env).")
        return
    client = AsyncIOMotorClient(mongo_url, serverSelectionTimeoutMS=20000)
    db = client[db_name]
    await client.admin.command("ping")

    admin = await db.users.find_one({"role": "admin"}, {"_id": 0})
    if not admin:
        print("No admin user found in this database — cannot determine tenant_id. Aborting.")
        return
    print(f"Acting as admin user {admin.get('username')!r}, tenant_id={admin.get('tenant_id')!r}. Read-only — nothing is written.")

    await report(db, admin, "leads", "name")
    await report(db, admin, "quotes", "customer")


if __name__ == "__main__":
    asyncio.run(main())
