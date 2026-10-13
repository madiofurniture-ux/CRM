"""Read-only catalogue inventory: what the Virtual Catalogue and stock actually hold, before anything is migrated.

Counts and shapes only. It prints no prices, no vendor names or codes, no customer data and no picture bytes.
It never writes. Run it on staging first, then (once you approve) against production with a read-only database user:

    cd backend
    MONGO_URL=... DB_NAME=... python tools/catalogue_inventory.py --out inventory.json     # keep the file out of the repository

Sections: products per division and category; completeness of every field; pictures (count, size, undecodable or
remote references, items with none); datasheets and documents already attached; duplicate or inconsistent values
(category spelling, repeated names, mixed dimension formats); and which "Label: value" specification lines
could become structured attributes (counted, never applied).
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import collections
import io
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

LABELS = {"material": "material", "finish": "finish", "colour": "colour", "color": "colour", "size": "size",
          "dimensions": "size", "glass": "glass", "series": "series", "style": "style", "texture": "texture",
          "application": "application", "profile": "profile", "colour code": "colour_code", "shade": "colour"}
FIELDS = ("name", "subtitle", "category", "division", "dimensions", "description", "features", "mrp", "unit", "lead_time", "moq",
          "images", "thumb", "gst_pct", "hsn")
LABEL_RE = re.compile(r"^\s*([A-Za-z][A-Za-z ]{1,24}?)\s*[:\-]\s*(.+)$")
DATA_URL = re.compile(r"^data:image/(png|jpe?g|webp|gif);base64,", re.I)


def _filled(v) -> bool:
    return bool(v) if not isinstance(v, (int, float)) else v != 0


def _image_report(images: list) -> dict:
    ok = bad = remote = 0
    total = 0
    try:
        from PIL import Image
    except Exception:                                                  # Pillow is a normal dependency; be safe anyway
        Image = None
    for src in images or []:
        s = str(src or "")
        if not DATA_URL.match(s):
            remote += 1 if s.startswith(("http://", "https://", "/")) else 0
            bad += 0 if s.startswith(("http://", "https://", "/")) else 1
            continue
        try:
            raw = base64.b64decode(s.split(",", 1)[1], validate=False)
            total += len(raw)
            if Image:
                Image.open(io.BytesIO(raw)).verify()
            ok += 1
        except Exception:
            bad += 1
    return {"ok": ok, "undecodable": bad, "remote": remote, "bytes": total}


def _norm(v: str) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip().lower()


def _dim_format(v: str) -> str:
    v = str(v or "")
    if not v.strip():
        return "empty"
    unit = "mm" if re.search(r"\bmm\b", v, re.I) else "cm" if re.search(r"\bcm\b", v, re.I) else "ft/in" if re.search(r"\b(ft|feet|inch|in|\")\b", v, re.I) else "no unit"
    parts = len(re.findall(r"\d+(?:\.\d+)?", v))
    return f"{unit}, {parts} number(s)"


def report_for(items: list, stock: list, docs: list, catalogues: list) -> dict:
    out: dict = {"virtual_items": len(items), "stock_items": len(stock)}
    by = collections.Counter((i.get("division") or "(none)") for i in items)
    out["by_division"] = dict(sorted(by.items()))
    out["by_division_category"] = {d: dict(sorted(collections.Counter((i.get("category") or "(none)") for i in items
                                                                      if (i.get("division") or "(none)") == d).items()))
                                   for d in sorted(by)}
    out["by_status"] = dict(collections.Counter((i.get("status") or "(none)") for i in items))
    n = max(len(items), 1)
    out["completeness_pct"] = {f: round(100 * sum(1 for i in items if _filled(i.get(f))) / n, 1) for f in FIELDS}
    out["completeness_pct_by_division"] = {
        d: {f: round(100 * sum(1 for i in items if (i.get("division") or "(none)") == d and _filled(i.get(f))) / max(by[d], 1), 1)
            for f in ("category", "dimensions", "description", "features", "images", "mrp", "lead_time")} for d in sorted(by)}
    imgs = [_image_report(i.get("images")) for i in items]
    out["pictures"] = {
        "items_without_a_picture": sum(1 for i in items if not i.get("images")),
        "items_with_several": sum(1 for i in items if len(i.get("images") or []) > 1),
        "pictures_total": sum(len(i.get("images") or []) for i in items),
        "decodable": sum(r["ok"] for r in imgs), "undecodable_or_unknown_reference": sum(r["undecodable"] for r in imgs),
        "remote_references": sum(r["remote"] for r in imgs),
        "largest_item_kb": round(max([r["bytes"] for r in imgs] or [0]) / 1024),
        "total_mb": round(sum(r["bytes"] for r in imgs) / 1048576, 2),
        "items_with_alt_text": sum(1 for i in items if i.get("image_meta")),
        "storage": "inside each catalogue document in MongoDB (data: URLs); thumbnails in `thumb`",
    }
    stock_img = collections.Counter("data_url" if str(s.get("image_url") or "").startswith("data:image/") else
                                    "remote_or_path" if s.get("image_url") else "none" for s in stock)
    out["stock_pictures"] = dict(stock_img)
    out["stock_by_division"] = dict(collections.Counter((s.get("division") or "(none)") for s in stock))
    out["documents"] = {
        "attached_to_catalogue_items": sum(1 for d in docs if d.get("entity_type") == "virtual_item"),
        "documents_total": len(docs), "by_entity_type": dict(collections.Counter(d.get("entity_type") or "(none)" for d in docs)),
        "catalogues_module": dict(collections.Counter(c.get("kind") or "(none)" for c in catalogues)),
        "catalogues_with_a_product_link": sum(1 for c in catalogues if c.get("sku") or c.get("product_skus")),
    }
    cats = collections.defaultdict(set)
    for i in items:
        if i.get("category"):
            cats[_norm(i["category"])].add(i["category"])
    names = collections.Counter((i.get("division"), _norm(i.get("name"))) for i in items if i.get("name"))
    dims = collections.Counter(_dim_format(i.get("dimensions")) for i in items)
    out["inconsistencies"] = {
        "category_spellings_that_differ_only_by_case_or_spacing": [sorted(v) for v in cats.values() if len(v) > 1],
        "repeated_names_in_a_division": sum(1 for c in names.values() if c > 1),
        "dimension_formats": dict(dims),
        "skus_repeated": sum(1 for c in collections.Counter(i.get("sku") for i in items).values() if c > 1),
    }
    cand = collections.Counter()
    values = collections.defaultdict(collections.Counter)
    for i in items:
        seen = set()
        for f in i.get("features") or []:
            m = LABEL_RE.match(str(f))
            if m and _norm(m.group(1)) in LABELS:
                key = LABELS[_norm(m.group(1))]
                if key not in seen:
                    cand[(i.get("division") or "(none)", key)] += 1
                    seen.add(key)
                values[key][_norm(m.group(2))[:40]] += 1
    out["attribute_candidates_in_specification_lines"] = {
        "note": "counted only. Nothing is migrated automatically; a person confirms each value.",
        "items_with_a_labelled_line": {f"{d} / {k}": c for (d, k), c in sorted(cand.items())},
        "distinct_values": {k: len(v) for k, v in sorted(values.items())},
    }
    out["attributes_already_set"] = sum(1 for i in items if i.get("attributes"))
    return out


async def inventory(db) -> dict:
    tenants = sorted({t for coll in (db.virtual_items, db.inventory) for t in await coll.distinct("tenant_id") if t})
    if await db.inventory.count_documents({"tenant_id": {"$in": [None, ""]}}) or await db.virtual_items.count_documents({"tenant_id": {"$in": [None, ""]}}):
        tenants.append("")                                              # records the tenant backfill has not stamped yet
    result = {}
    for t in tenants:
        q = {"tenant_id": t} if t else {"tenant_id": {"$in": [None, ""]}}
        items = await db.virtual_items.find(q, {"_id": 0, "cost": 0, "vendor": 0, "vendor_id": 0, "vendor_code": 0,
                                                "vendor_item_code": 0, "markup": 0, "margin": 0, "match_key": 0}).to_list(100000)
        stock = await db.inventory.find(q, {"_id": 0, "sku": 1, "division": 1, "category": 1, "image_url": 1}).to_list(100000)
        docs = await db.documents.find(q, {"_id": 0, "entity_type": 1}).to_list(200000)
        cats = await db.catalogues.find(q, {"_id": 0, "kind": 1, "sku": 1, "product_skus": 1}).to_list(10000)
        result[t or "(unstamped)"] = report_for(items, stock, docs, cats)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", help="write the JSON report here (outside the repository)")
    args = ap.parse_args()
    url, name = os.environ.get("MONGO_URL"), os.environ.get("DB_NAME")
    if not url or not name:
        sys.exit("Set MONGO_URL and DB_NAME (a read-only user is enough).")
    from motor.motor_asyncio import AsyncIOMotorClient
    db = AsyncIOMotorClient(url)[name]
    res = asyncio.run(inventory(db))
    text = json.dumps(res, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text)
        print(f"wrote {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
