"""Assets: what was installed (docs/DATA_MODEL_FIXES.md "Assets").

An `assets` row is one installed thing on a project: a window or door (D&W), a piece of furniture, or a finished area
(Madio Architectural Plasters). They are written from the project's order lines (`sales_order_items`) when the
Installation milestone (Application for Madio Architectural Plasters) is ticked; unticking never deletes one. Service
tickets point at the asset they are about (`asset_id`).

One asset per unit where units are told apart (Furniture and D&W lines with a whole-number quantity: each window,
each chair, so each can carry its own serial and room), else one per line (Madio Architectural Plasters areas, and
quantities in sq ft / metres). Nothing here reads or writes the database.
"""
from __future__ import annotations

from typing import Iterable, Optional

import lifecycle as lc

MAX_UNITS_PER_LINE = 50              # a line of 500 tiles is one asset, not 500
SKIP_STATUSES = {"cancelled", "removed_from_order"}


def per_unit(division: str, qty) -> int:
    """How many assets a line makes: its whole-number quantity (Furniture / D&W, up to MAX_UNITS_PER_LINE), else 1."""
    div = lc.deal_division({"division": division})
    try:
        q = float(qty or 0)
    except (TypeError, ValueError):
        q = 0.0
    if div == "map" or q <= 0 or q != int(q) or q > MAX_UNITS_PER_LINE:
        return 1
    return int(q)


def plan(project: dict, items: Iterable[dict], openings: Optional[dict] = None, existing: Iterable[dict] = (),
         installed_on: str = "", warranty_id: str = "") -> list:
    """The assets a project's order lines should have that it doesn't yet (by order line + unit number).

    `items` are its `sales_order_items`; `openings` {opening id: opening} gives a D&W unit its room; `existing` are
    the project's stored assets. Lines cancelled or taken off the order make none."""
    openings = openings or {}
    have = {(a.get("order_line_id"), int(a.get("unit_no") or 1)) for a in existing or ()}
    division = str(project.get("division") or "")
    out = []
    for it in sorted(items or (), key=lambda i: (str(i.get("sale_id") or ""), i.get("position") or 0)):
        if str(it.get("status") or "").lower() in SKIP_STATUSES or it.get("removed_from_order"):
            continue
        opening = openings.get(it.get("opening_id") or "") or {}
        n = per_unit(it.get("division") or division, it.get("qty"))
        for unit in range(1, n + 1):
            if (it.get("id"), unit) in have:
                continue
            out.append({
                "project_id": project.get("id", ""), "sale_id": it.get("sale_id", ""), "order_line_id": it.get("id", ""),
                "unit_no": unit, "units": n, "opening_id": it.get("opening_id") or "",
                "sku": it.get("sku") or "", "description": str(it.get("description") or "")[:300],
                "qty": lc.money(it.get("qty")) if n == 1 else 1, "unit": it.get("unit") or "",
                "location": str(opening.get("room") or opening.get("location") or "")[:120],
                "serial_no": "", "installed_on": installed_on, "warranty_id": warranty_id,
                "customer_id": project.get("customer_id", ""),
                "division": it.get("division") or division, "status": "Installed",
            })
    return out


def label(asset: dict) -> str:
    """How a ticket form names an asset: description, unit, room, serial."""
    bits = [asset.get("description") or asset.get("sku") or "Item"]
    if int(asset.get("units") or 1) > 1:
        bits.append(f"#{asset.get('unit_no')}")
    if asset.get("location"):
        bits.append(f"({asset['location']})")
    if asset.get("serial_no"):
        bits.append(f"S/N {asset['serial_no']}")
    return " ".join(str(b) for b in bits)
