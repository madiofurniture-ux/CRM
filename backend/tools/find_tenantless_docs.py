"""Read-only check for documents missing `tenant_id` in the tenant-scoped collections.

Why
---
Every document in this app must carry `tenant_id` (CLAUDE.md's first "never break" rule) — every write goes
through `tenancy.stamp()`, and every read through `tenancy.scope()`, which "fails closed": a document with no
`tenant_id` matches no tenant-scoped query and is simply invisible in the app, forever. A script that writes
straight to MongoDB and skips `tenancy.stamp()` (as `backend/tools/load_af_sheet.py` and
`backend/tools/migrate_from_sheets.py` both do) leaves exactly this kind of orphaned, dead-on-arrival document
behind if it's ever run with real writes.

This makes no changes. It only counts and samples; nothing is deleted or modified. Run it wherever the
database's `MONGO_URL` / `DB_NAME` are set (the Render shell, or locally with those exported) — never on your own
machine against a URL you don't recognise.

Usage
-----
    python backend/tools/find_tenantless_docs.py                  # every tenant-scoped collection
    python backend/tools/find_tenantless_docs.py --collections visitors leads quotes sales
    python backend/tools/find_tenantless_docs.py --show 5          # print up to 5 non-identifying samples per collection
"""
from __future__ import annotations

import argparse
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

import tenancy  # noqa: E402

NO_TENANT = {"$or": [{"tenant_id": {"$exists": False}}, {"tenant_id": ""}, {"tenant_id": None}]}

# Fields safe to print: never a name, phone, email or address.
SAFE_FIELDS = ("id", "created_at", "date", "fy", "quote_no", "sale_no", "stage", "source")


async def main(collections: list[str], show: int) -> None:
    mongo_url = os.environ.get("MONGO_URL", "")
    db_name = os.environ.get("DB_NAME", "")
    if not mongo_url or not db_name:
        print("MONGO_URL and DB_NAME must be set in the environment (or backend/.env) before running this.")
        return
    client = AsyncIOMotorClient(mongo_url, serverSelectionTimeoutMS=20000)
    db = client[db_name]
    await client.admin.command("ping")
    print(f"Connected. db_name={db_name!r} — this only reads; nothing is written.\n")

    names = collections or sorted(tenancy.TENANT_COLLECTIONS)
    total_orphans = 0
    for coll in names:
        total = await db[coll].count_documents({})
        orphans = await db[coll].count_documents(NO_TENANT)
        total_orphans += orphans
        print(f"{coll:<20} total={total:<8} missing tenant_id={orphans}")
        if orphans and show:
            async for doc in db[coll].find(NO_TENANT, {"_id": 0}).limit(show):
                sample = {k: doc.get(k) for k in SAFE_FIELDS if k in doc}
                print(f"    sample: {sample}")

    print(f"\n{total_orphans} document(s) across {len(names)} collection(s) have no tenant_id.")
    if total_orphans:
        print("These are invisible to the app (tenancy.scope matches nothing without a tenant_id) — they are not")
        print("costing correctness today, only disk space. Nothing here deletes them; that is a separate, explicit")
        print("step once you've confirmed what they are.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--collections", nargs="*", default=None,
                   help="Collections to check (default: every tenant-scoped collection).")
    p.add_argument("--show", type=int, default=3, help="Non-identifying samples to print per collection (default 3, 0 to disable).")
    args = p.parse_args()
    asyncio.run(main(args.collections, args.show))
