"""Replace MADIO's MAP (texture/paint) Inventory items with the Nov 2026 price list.

Why
---
Reported: the MAP division's stock items in Inventory are out of date against the real texture/finish price
list (the same 17-texture list already used for the MAP Finish picklist, quotation_templates.py). This
deletes every existing Inventory item tagged division="MAP" and creates 17 new ones from the price list below
(name = texture, mrp = selling price, no cost/vendor — these are MADIO's own products, not vendor-supplied).

Deleting is explicit and irreversible: an item's DELETE /inventory/{id} has no guard against it having stock
movement or quotation-line history (checked while building this) — this tool deletes every current MAP item
regardless, by the owner's explicit choice. A deleted item's past stock movements and any quote lines that
picked it (by sku) are left as-is; they keep their own snapshotted name/rate, so old quotation PDFs are
unaffected, but a Stock Ledger report filtered to that sku would now show a sku with no matching item.

Goes through the app's own POST /inventory and DELETE /inventory/{id} handlers (not a raw Mongo write), so
tenancy, SKU uniqueness and the audit trail all behave exactly as they would from the Inventory screen.

Safety
------
Dry-run by default: lists what would be deleted and created, writes nothing. Pass --commit to actually do it.

Usage
-----
    python backend/tools/reload_map_inventory.py
    python backend/tools/reload_map_inventory.py --commit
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

from fastapi import HTTPException  # noqa: E402
from motor.motor_asyncio import AsyncIOMotorClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402

import server  # noqa: E402
import tenancy  # noqa: E402
from models import InventoryCreate, VendorCreate  # noqa: E402

# Nov 2026 price list, low to high selling price (the same list already loaded into the MAP Finish picklist).
PRICE_LIST = [
    ("Lime Wash", 160), ("Pearl Dazzle", 175), ("Stucco Marbre", 210), ("Marmarino", 230),
    ("Silcol", 230), ("Oyster", 235), ("2D Metallic", 235), ("Pearl Polo", 235), ("Cimento", 255),
    ("Aar Coat (LC)", 255), ("Stencils Without Embose", 255), ("Lime Wash Premium", 260),
    ("Stencils with Embose", 270), ("Sculp Paste (Stone Effect)", 370), ("Patina Effect", 430),
    ("Rust Effect", 430), ("Gold / Silver Leafing Art", 570),
]


def route(method: str, path: str):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise RuntimeError(f"route not found: {method} {path}")


def _err_text(e: Exception) -> str:
    if isinstance(e, HTTPException):
        return str(e.detail)
    if isinstance(e, ValidationError):
        return "; ".join(err["msg"] for err in e.errors())
    return str(e)


async def existing_map_items(db, user: dict) -> list[dict]:
    q = tenancy.scope({"division": {"$regex": "^MAP$", "$options": "i"}}, "inventory", user)
    return await db.inventory.find(q, {"_id": 0, "id": 1, "sku": 1, "name": 1}).to_list(2000)


async def delete_items(db, user: dict, items: list[dict], commit: bool) -> dict:
    delete_item = route("DELETE", "/api/inventory/{item_id}")
    counts = {"deleted": 0, "error": 0}
    for item in items:
        if not commit:
            counts["deleted"] += 1
            continue
        try:
            await delete_item(item["id"], user=user)
            counts["deleted"] += 1
        except Exception as e:  # noqa: BLE001 — report and continue, never abort the batch
            counts["error"] += 1
            print(f"    delete error ({item.get('sku')!r} {item.get('name')!r}): {_err_text(e)}")
    return counts


async def _in_house_vendor_id(db, user: dict, commit: bool) -> str:
    """MAP textures are applied by MADIO, not bought from a vendor — but InventoryCreate requires a real
    vendor_id (a blank one makes normalize_inventory clear vendor_code to "", which then fails the model's
    own "vendor code is required" check — checked while building this: there is no way to create a new
    Inventory item with no vendor at all). This finds an existing vendor record named "Madio" and uses its
    code; if none exists, it creates one (vendor_type="Manufacturer", through the real POST /vendors route)
    rather than failing the whole run."""
    v = await db.vendors.find_one(tenancy.scope({"name": {"$regex": "madio", "$options": "i"}}, "vendors", user),
                                  {"_id": 0, "id": 1})
    if v:
        return v["id"]
    print('    no "Madio" vendor record found — creating one (vendor_type="Manufacturer") for these items.')
    if not commit:
        return "dry-run-placeholder"
    create_vendor = route("POST", "/api/vendors")
    saved = await create_vendor(VendorCreate(name="Madio (in-house)", vendor_type="Manufacturer", division="MAP"),
                                user=user)
    return saved["id"] if isinstance(saved, dict) else saved.id


async def create_items(db, user: dict, commit: bool) -> dict:
    create = route("POST", "/api/inventory")
    counts = {"created": 0, "error": 0}
    vendor_id = await _in_house_vendor_id(db, user, commit)
    for i, (name, price) in enumerate(PRICE_LIST, start=1):
        payload = dict(
            # No category: a made-up one ("MAP Texture") 400s on any tenant whose stock categories list is
            # already non-empty (_check_picklists only skips the check for a blank value) — found the hard
            # way against production. Leave it for an admin to set from the real list in Master Data if they
            # want one; the item is fully usable without it.
            sku=f"MAP-{i:03d}", name=name, division="MAP",
            unit="sqft", mrp=float(price), cost=0, qty=0, vendor_code="IN-HOUSE", vendor_id=vendor_id,
            material_finish=name,
        )
        if not commit:
            counts["created"] += 1
            continue
        try:
            await create(InventoryCreate(**payload), user=user)
            counts["created"] += 1
        except Exception as e:  # noqa: BLE001 — same reasoning as delete_items
            counts["error"] += 1
            print(f"    create error ({name!r}): {_err_text(e)}")
    return counts


async def main(args) -> None:
    mongo_url, db_name = os.environ.get("MONGO_URL", ""), os.environ.get("DB_NAME", "")
    if not mongo_url or not db_name:
        print("MONGO_URL and DB_NAME must be set (environment or backend/.env).")
        return
    client = AsyncIOMotorClient(mongo_url, serverSelectionTimeoutMS=20000)
    server.db = client[db_name]
    await client.admin.command("ping")

    admin = await server.db.users.find_one({"role": "admin"}, {"_id": 0})
    if not admin:
        print("No admin user found in this database — cannot determine tenant_id. Aborting.")
        return
    print(f"Acting as admin user {admin.get('username')!r}, tenant_id={admin.get('tenant_id')!r}.")
    print("DRY RUN — nothing will be written.\n" if not args.commit else "COMMIT — writing real changes.\n")

    existing = await existing_map_items(server.db, admin)
    print(f"Existing MAP inventory items: {len(existing)}")
    for item in existing:
        print(f"    would delete: {item.get('sku')} — {item.get('name')}")
    dc = await delete_items(server.db, admin, existing, args.commit)
    print(f"  {dc}\n")

    print(f"New MAP items to create: {len(PRICE_LIST)}")
    cc = await create_items(server.db, admin, args.commit)
    print(f"  {cc}\n")

    if not args.commit:
        print("This was a dry run. Re-run with --commit to actually delete and create these items.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--commit", action="store_true", help="Actually delete and create (default: dry run).")
    asyncio.run(main(p.parse_args()))
