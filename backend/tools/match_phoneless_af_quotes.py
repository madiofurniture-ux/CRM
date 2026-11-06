"""Read-only: for the AF Sheet-imported quotations with no customer link (no phone in that sheet row),
list possible matching customers by name, for a person to eyeball and link by hand.

Why
---
check_af_sheet_customers.py found 9 imported quotations with no customer_id, because their sheet row had
no phone to link or create one from (e.g. "Prabhakar Rao - Yapral"). Some of those people may already be
customers under a different record (created from a visitor row, an older quote, etc.) that happens to have
a phone. Matching that automatically by name alone is exactly how MADIO got a wrong-customer link before —
this only SUGGESTS candidates; it links nothing.

What it does
------------
For each imported quote with no customer_id, takes the name before " - " in its `customer` field (skips
"Unnamed" / "?" — nothing to search for), and lists any customer whose name contains it or it contains the
customer's name (case-insensitive), with phone/address/stage so a person can tell a real match from a
coincidence.

Usage
-----
    python backend/tools/match_phoneless_af_quotes.py
"""
from __future__ import annotations

import asyncio
import os
import re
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
NOTHING_TO_SEARCH = {"", "unnamed", "?"}


def quote_name(customer_field: str) -> str:
    """"Prabhakar Rao - Yapral" -> "Prabhakar Rao"; "Unnamed" / "?" -> ""."""
    name = str(customer_field or "").split(" - ")[0].strip()
    return "" if name.lower() in NOTHING_TO_SEARCH else name


async def candidates(db, tenant_id: str, name: str) -> list[dict]:
    rows = await db.customers.find({"tenant_id": tenant_id}, {"_id": 0, "id": 1, "name": 1, "phone": 1,
                                                               "address": 1, "stage": 1}).to_list(20000)
    low = name.lower()
    out = []
    for r in rows:
        cname = str(r.get("name") or "").lower()
        if cname and (cname in low or low in cname):
            out.append(r)
    return out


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
    tenant_id = admin["tenant_id"]
    print(f"Acting as admin user {admin.get('username')!r}, tenant_id={tenant_id!r}. Read-only — links nothing.\n")

    rows = await db.quotes.find(
        {"tenant_id": tenant_id, "remarks": {"$regex": MARKER}, "customer_id": {"$in": [None, ""]}},
        {"_id": 0, "id": 1, "quote_no": 1, "customer": 1, "reference": 1, "value": 1}).to_list(500)
    print(f"{len(rows)} imported quotation(s) with no customer link:\n")

    for row in rows:
        name = quote_name(row.get("customer"))
        print(f"- {row.get('quote_no')} {row.get('customer')!r} (reference: {row.get('reference') or '(none)'}, "
              f"value ₹{row.get('value') or 0:,.0f})")
        if not name:
            print("    no name in the sheet row to search by — nothing to suggest.\n")
            continue
        matches = await candidates(db, tenant_id, name)
        if not matches:
            print("    no customer with a matching name — looks like a genuinely new contact.\n")
            continue
        for m in matches:
            print(f"    possible match: {m.get('name')!r}  phone {m.get('phone') or '(none)'}  "
                  f"stage {m.get('stage') or '(none)'}  address {m.get('address') or '(none)'}  id={m['id']}")
        print()


if __name__ == "__main__":
    asyncio.run(main())
