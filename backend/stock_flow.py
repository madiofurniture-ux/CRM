"""Stock reception and delivery as step-by-step work (docs/STOCK_FLOW.md).

Goods receipt: one per issued purchase order, Expected -> Arrived -> Checked -> Received (or Cancelled with the PO).
Delivery: the delivery challan's own Draft -> Dispatched -> Delivered. Each step hands a task to the person
responsible (workflow_rules + tenancy.DEFAULT_RULES); this module holds the pure parts: numbering, the short item
text, progress, which manual moves are allowed, and the items shown on the Work Scheduler / My day.
"""
from __future__ import annotations

import re

GRN_OPEN = ("Expected", "Arrived", "Checked")
GRN_MANUAL = {"Expected": ("Arrived", "Checked"), "Arrived": ("Checked",)}   # Received comes from Receive goods
DC_OPEN = ("Draft", "Dispatched")


def grn_no(po_no: str) -> str:
    """'PO-2610-007' -> 'GRN-2610-007'; anything else gets 'GRN-' in front."""
    po = str(po_no or "").strip()
    m = re.match(r"(?i)^PO[-/ ]?(.*)$", po)
    return f"GRN-{m.group(1) if m else po}" if po else "GRN"


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def items_text(lines: list, limit: int = 80) -> str:
    """'3 items, 12 pcs' — what the store person is waiting for, without prices or the vendor."""
    lines = [l for l in lines or [] if isinstance(l, dict)]
    qty = sum(_num(l.get("qty")) for l in lines)
    text = f"{len(lines)} item{'s' if len(lines) != 1 else ''}, {qty:g} pcs" if lines else "no items"
    return text[:limit]


def progress(lines: list, received: list | None) -> dict:
    ordered = sum(_num(l.get("qty")) for l in lines or [] if isinstance(l, dict))
    got = sum(_num(x) for x in (received or []))
    return {"ordered": round(ordered, 3), "received": round(min(got, ordered) if ordered else got, 3)}


def can_move(current: str, to: str) -> bool:
    return to in GRN_MANUAL.get(current, ())


def stock_item_grn(g: dict, day: str, today: str) -> dict:
    received_on = str(g.get("received_at") or "")[:10]
    on = received_on if g.get("status") == "Received" and received_on else str(g.get("expected_date") or "")
    return {"kind": "in", "id": g.get("id"), "no": g.get("grn_no", ""), "ref_no": g.get("po_no", ""),
            "title": f"{g.get('po_no', '')} · {g.get('items', '')}".strip(" ·"), "status": g.get("status", ""),
            "date": on, "person": g.get("assigned_to", ""), "late": g.get("status") in GRN_OPEN and bool(on) and on < today,
            "done": g.get("status") == "Received", "link": "/goods-receipts"}


def stock_item_dc(d: dict, today: str) -> dict:
    on = str(d.get("date") or "")
    return {"kind": "out", "id": d.get("id"), "no": d.get("dc_no", ""), "ref_no": d.get("sale_no", ""),
            "title": f"{d.get('dc_no', '')} · {d.get('customer', '')}".strip(" ·"), "status": d.get("status", ""),
            "date": on, "person": d.get("delivery_by") or d.get("by_user") or "",
            "late": d.get("status") in DC_OPEN and bool(on) and on < today,
            "done": d.get("status") == "Delivered", "link": "/delivery-challans"}
