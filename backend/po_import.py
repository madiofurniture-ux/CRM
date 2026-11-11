"""Purchase order import (docs/PO_IMPORT.md): add the POs in MADIO's Purchase Order book to a company that already
has data, without replacing anything.

The book is read by the same reader the go-live load uses (go_live_import._purchase_orders: one PO per PO number,
rows without a number add lines to the PO above, vendors spelled alike are one vendor). This module only decides what
to ADD: a PO number the company already has is left alone, a vendor that is already in Master Data is reused, and
only the missing ones are made. Stock, quotations, customers and everything else in the workbook are ignored.

Pure (no db, no FastAPI): server.py reads the company's POs and vendors, calls `plan`, and writes what it returns.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

import go_live_import as gl
import lifecycle as lc

MAX_POS = 2000
SOURCE = "po import"


class BookError(ValueError):
    """The file can't be read as a Purchase Order book; the message is fit to show."""


def po_key(no: Any) -> str:
    """A PO number compared without spaces or case: "AF/25-26/174" == "af / 25-26 / 174"."""
    return re.sub(r"\s+", "", str(no or "")).upper()


def _name_key(name: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def read_book(raw: bytes) -> dict:
    """The POs and vendors in a Purchase Order book, with the reader's own notes. Raises BookError."""
    try:
        sheets = gl.load_workbooks([("Purchase Order book", raw)])
    except ValueError as e:
        raise BookError(str(e))
    if not gl._find(sheets, "Purchase Order", "Purchase Orders"):
        raise BookError("This workbook has no sheet called “Purchase Order”. Choose MADIO's Purchase Order book.")
    try:
        built = gl.build(sheets)
    except Exception as e:                      # a malformed sheet: say so instead of a server error
        raise BookError(f"Couldn't read the Purchase Order sheet ({type(e).__name__}).")
    pos = built["records"]["purchase_orders"]
    if not pos:
        raise BookError("No purchase orders were found on the Purchase Order sheet.")
    if len(pos) > MAX_POS:
        raise BookError(f"The book has {len(pos)} purchase orders; import at most {MAX_POS} at a time.")
    return {"pos": pos, "vendors": built["records"]["vendors"],
            "notes": [r for r in built["report"] if str(r.get("sheet", "")).lower().startswith("purchase order")]}


def _match_vendors(book_vendors: list, tenant_vendors: list) -> dict:
    """book vendor id -> ("existing", tenant vendor, how) or ("new", book vendor, ""). An exact name (ignoring case,
    spaces and punctuation) is a sure match; otherwise the book's own "same supplier, spelled differently" key counts
    only when exactly one of the company's vendors has it, and the preview says so."""
    by_name: dict = {}
    by_key: dict = {}
    for v in tenant_vendors:
        by_name.setdefault(_name_key(v.get("name")), []).append(v)
        by_key.setdefault(gl.vendor_key(str(v.get("name") or "")), []).append(v)
    out = {}
    for bv in book_vendors:
        exact = by_name.get(_name_key(bv["name"]), [])
        if len(exact) >= 1:
            out[bv["id"]] = ("existing", exact[0], "")
            continue
        similar = by_key.get(gl.vendor_key(bv["name"]), [])
        if len(similar) == 1 and bv["name"] != "Vendor not recorded":
            out[bv["id"]] = ("existing", similar[0], "similar name")
        else:
            out[bv["id"]] = ("new", bv, "")
    return out


def plan(book: dict, existing_pos: Iterable[dict], tenant_vendors: list, *, by_user: str) -> dict:
    """What importing would do. `rows` is one line per PO in the book (state "new" or "exists"), `new_pos` and
    `new_vendors` are the documents to write (without tenant stamps), `summary` the totals for the preview."""
    existing_pos = list(existing_pos)
    have = {po_key(p.get("po_no")) for p in existing_pos}
    match = _match_vendors(book["vendors"], tenant_vendors)
    # Codes for the vendors that have to be made: after the company's own highest, in book order.
    taken = list(tenant_vendors)
    new_vendors, resolved = [], {}
    for bv in book["vendors"]:
        kind, v, how = match[bv["id"]]
        if kind == "existing":
            resolved[bv["id"]] = v
            continue
        nv = {"id": bv["id"], "name": bv["name"], "code": "", "vendor_type": "Supplier", "division": "", "phone": "",
              "contact_person": "", "active": True, "created_at": bv.get("created_at") or "", "source": SOURCE}
        nv["code"] = lc.next_vendor_code(taken)
        taken.append(nv)
        new_vendors.append(nv)
        resolved[bv["id"]] = nv

    rows, new_pos, seen = [], [], set()
    for po in book["pos"]:
        key = po_key(po.get("po_no"))
        v = resolved.get(po.get("vendor_id")) or {}
        flags = []
        if not po.get("grand_total"):
            flags.append("no value")
        if v.get("name") == "Vendor not recorded":
            flags.append("vendor not recorded")
        state = "exists" if key in have else ("duplicate" if key in seen else "new")
        seen.add(key)
        rows.append({"po_no": po["po_no"], "date": po.get("date", ""), "vendor": v.get("name", ""),
                     "division": po.get("division", ""), "status": po.get("status", ""),
                     "lines": len(po.get("line_items") or []), "total": po.get("grand_total", 0),
                     "state": state, "flags": flags, "vendor_is_new": v.get("source") == SOURCE})
        if state != "new":
            continue
        doc = {k: val for k, val in po.items() if k != "_id"}
        doc.update(vendor_id=v.get("id", ""), vendor_name=v.get("name", ""), vendor_code=v.get("code", ""),
                   source=SOURCE, by_user=by_user, imported=True)
        new_pos.append(doc)

    added = [r for r in rows if r["state"] == "new"]
    used_new = {r["vendor"] for r in added if r["vendor_is_new"]}
    new_vendors = [nv for nv in new_vendors if nv["name"] in used_new]
    summary = {
        "in_book": len(rows), "new": len(added), "already_there": sum(1 for r in rows if r["state"] == "exists"),
        "new_value": round(sum(r["total"] or 0 for r in added), 2),
        "first_date": min((r["date"] for r in added if r["date"]), default=""),
        "last_date": max((r["date"] for r in added if r["date"]), default=""),
        "new_status": {s: sum(1 for r in added if r["status"] == s) for s in sorted({r["status"] for r in added})},
        "no_value": sum(1 for r in added if "no value" in r["flags"]),
        "vendor_not_recorded": sum(1 for r in added if "vendor not recorded" in r["flags"]),
        "new_vendors": [nv["name"] for nv in new_vendors],
        "similar_vendors": [{"book": bv["name"], "crm": match[bv["id"]][1].get("name", "")}
                            for bv in book["vendors"] if match[bv["id"]][0] == "existing" and match[bv["id"]][2]],
        "next_number": next_number(existing_pos, new_pos),
    }
    return {"rows": rows, "new_pos": new_pos, "new_vendors": new_vendors, "summary": summary}


def next_number(existing_pos: Iterable[dict], new_pos: Iterable[dict], when=None) -> str:
    """The number the next PO made on screen will get once these are in."""
    return lc.next_po_no([*existing_pos, *new_pos], when)
