"""Product sets (docs/PRODUCT_SETS_AND_SAMPLES.md "Sets"): a sofa 3+1+1, a 3+2, a dining 1+6 is sold as one
line but stocked as its pieces.

How the furniture trade does it (STORIS / Cin7 / Salesforce Revenue Cloud "bundle components"): every piece that
can stand on the floor or be sold alone is its own stock item (the 3-seater, the 1-seater, the 2-seater); the set
is a *kit* that names its pieces and how many of each. The set is never stock itself, so there is one count per
piece and no second count that drifts from it:

- how many sets can be sold now = the fewest whole sets the free pieces make (``available``);
- an order for a set holds its pieces, an invoice issues them, a credit note returns them (``expand``);
- a customer who wants only the 3-seater buys the piece; one who wants 3+2 instead of 3+1+1 is another set over the
  same pieces.

Pure functions; the routes and the stock ledger are in server.py ("Product sets" block)."""
from __future__ import annotations

import math
import re
from typing import Iterable

MAX_COMPONENTS = 12
STATUSES = ("Active", "Inactive")


def money(v) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def clean_components(rows: Iterable) -> list:
    """[{sku, qty, label}] with each piece once (repeated rows add up), whole positive quantities, at most
    MAX_COMPONENTS. Raises ValueError when nothing is left."""
    out: dict = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        sku = str(r.get("sku") or "").strip()[:60]
        try:
            qty = float(r.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0
        if not sku or qty <= 0:
            continue
        if qty != int(qty):
            raise ValueError(f"{sku}: a set holds whole pieces")
        label = str(r.get("label") or "").strip()[:60]
        if sku in out:
            out[sku]["qty"] += int(qty)
            out[sku]["label"] = out[sku]["label"] or label
        else:
            out[sku] = {"sku": sku, "qty": int(qty), "label": label}
    rows = list(out.values())
    if not rows:
        raise ValueError("A set needs at least one piece")
    if len(rows) > MAX_COMPONENTS:
        raise ValueError(f"A set can hold at most {MAX_COMPONENTS} different pieces")
    return rows


def configuration(components: list) -> str:
    """"3+1+1" from the pieces' seat counts when their labels say so ("3 seater", "1-seater"), else ""."""
    seats = []
    for c in components or []:
        m = re.search(r"(\d+)\s*-?\s*seat", str(c.get("label") or ""), re.I)
        if not m:
            return ""
        seats += [m.group(1)] * int(c.get("qty") or 0)
    return "+".join(sorted(seats, key=lambda s: -int(s))) if seats else ""


def available(components: list, positions: dict) -> dict:
    """How many whole sets the pieces make: on hand and free to sell (on hand − held by orders). A piece with no
    stock item counts as none. `short` names the pieces that limit it."""
    on_hand, free, limits = [], [], []
    for c in components or []:
        p = positions.get(c.get("sku")) or {}
        need = max(1, int(c.get("qty") or 1))
        oh = math.floor(max(0.0, money(p.get("on_hand"))) / need)
        fr = math.floor(max(0.0, money(p.get("available"))) / need)
        on_hand.append(oh)
        free.append(fr)
        limits.append((fr, c.get("sku")))
    sets_free = min(free) if free else 0
    return {"on_hand": min(on_hand) if on_hand else 0, "reserved": 0, "available": sets_free,
            "short": [sku for fr, sku in limits if fr == sets_free] if limits else []}


def expand(qtys: dict, sets: dict) -> dict:
    """{sku: qty} with every set sku replaced by its pieces × qty (pieces already on the list add up).
    `sets` is {set sku: components}."""
    out: dict = {}
    for sku, qty in (qtys or {}).items():
        comps = sets.get(sku)
        if comps:
            for c in comps:
                k = c["sku"]
                out[k] = round(out.get(k, 0.0) + money(qty) * int(c.get("qty") or 1), 3)
        else:
            out[sku] = round(out.get(sku, 0.0) + money(qty), 3)
    return out


def pieces_value(components: list, items: dict, field: str = "mrp") -> float:
    """The pieces' own prices added up (MRP, or landing cost with field="cost"), before GST."""
    return round(sum(money((items.get(c["sku"]) or {}).get(field)) * int(c.get("qty") or 1)
                     for c in components or []), 2)


def next_code(existing: Iterable[str], prefix: str = "SET") -> str:
    n = 0
    for code in existing or []:
        m = re.fullmatch(rf"{re.escape(prefix)}-(\d+)", str(code or ""))
        if m:
            n = max(n, int(m.group(1)))
    return f"{prefix}-{n + 1:04d}"
