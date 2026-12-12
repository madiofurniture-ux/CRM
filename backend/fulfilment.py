"""Hybrid quotations and order fulfilment (docs/HYBRID_FULFILMENT.md).

Pure rules, no database: server.py's "Hybrid fulfilment" block does the reads and writes.

Every quotation / sales order line has one of three behaviours (Salesforce Revenue Cloud's product "fulfilment type",
Dynamics 365's line "delivery type"):

  stocked_furniture      a stock item (or a set of stock pieces). Quoting shows what is free (on hand − held); the
                         order holds it at confirmation; the invoice issues it (docs/STOCK_FLOW.md).
  catalog_specification  MAP finishes and Doors & Windows openings: a specification (finish, size, glazing, profile),
                         never stock, never blocked on stock. Bought for the order when it names a vendor; otherwise
                         the person marks it supplied by our own team / materials.
  custom_requisition     bespoke or vendor-sourced: a vendor, an agreed cost and the margin on the line. Always bought
                         for the order.

One quotation and its order may mix all three. Bought lines are grouped by vendor into purchase orders that name the
order (sale_id) and the order line (sales_order_item_id), once per line however often the order is edited or the
action is pressed again.
"""
from __future__ import annotations

from typing import Iterable

import lifecycle as lc

STOCKED, SPEC, CUSTOM = "stocked_furniture", "catalog_specification", "custom_requisition"
BEHAVIORS = (STOCKED, SPEC, CUSTOM)
PROCURED = (SPEC, CUSTOM)
LABELS = {STOCKED: "From stock", SPEC: "Specification (made to order)", CUSTOM: "Custom / from a vendor"}

# Divisions whose lines are specifications by default (quotation_templates.division_key spellings).
SPEC_DIVISIONS = ("D&W", "MAP")

# Order line (sales_order_items) statuses.
AWAITING_STOCK = "awaiting_stock"        # stocked line the shelf can't fully cover yet
NEEDS_VENDOR = "needs_vendor"            # bought line with no vendor chosen
PENDING_VENDOR = "pending_vendor"        # on a purchase order, goods not all in
READY = "ready_for_dispatch"
DISPATCHED = "dispatched"
INSTALLED = "installed"
CANCELLED = "cancelled"
ITEM_STATUSES = (AWAITING_STOCK, NEEDS_VENDOR, PENDING_VENDOR, READY, DISPATCHED, INSTALLED, CANCELLED)

# Order roll-up (sales.fulfilment_status), in the order an order moves through them.
ROLLUP = ("awaiting_procurement", "partially_ready", "ready_for_dispatch", "dispatched", "installed")

# A sales order in one of these stages buys its lines (sales workflow, tenancy.DEFAULT_STAGES["sale"]).
PROCURE_STAGES = ("confirmed", "in progress", "processing")


def clean_behavior(value) -> str:
    """'' (not chosen: the default applies) or one of BEHAVIORS. Raises ValueError otherwise."""
    v = str(value or "").strip().lower()
    if not v:
        return ""
    aliases = {"stock": STOCKED, "stocked": STOCKED, "inventory": STOCKED, "spec": SPEC, "specification": SPEC,
               "catalog": SPEC, "catalogue": SPEC, "custom": CUSTOM, "requisition": CUSTOM, "vendor": CUSTOM,
               "order": CUSTOM}
    v = aliases.get(v, v)
    if v not in BEHAVIORS:
        raise ValueError(f"A line's type is one of: {', '.join(BEHAVIORS)}")
    return v


def default_behavior(line: dict, stock_skus: Iterable[str], division: str = "") -> str:
    """The line's behaviour when nobody chose one (every line saved before this existed):
    a code that is a stock item or a set → stocked; a D&W / MAP line, or one measured in mm, with a typology or with
    wastage → specification; anything else (typed by hand, a vendor catalogue item) → custom requisition."""
    chosen = str(line.get("behavior") or "")
    if chosen in BEHAVIORS:
        return chosen
    sku = str(line.get("sku") or "").strip()
    if sku and sku in set(stock_skus or ()):
        return STOCKED
    import quotation_templates as qt
    if qt.division_key(division) in SPEC_DIVISIONS or line.get("dim_unit") == "mm" or line.get("typology") \
            or lc.money(line.get("wastage_pct")) > 0:
        return SPEC
    return CUSTOM


def procure_stage(stage) -> bool:
    return str(stage or "").strip().lower() in PROCURE_STAGES


def agreed_unit_cost(line: dict) -> float:
    """What one ordered unit costs from the vendor: the line's MFG / agreed rate over the base it bills on
    (D&W: ₹/sft × the opening's area), divided by the quantity. 0 when no cost was entered."""
    qty = lc.money(line.get("qty")) or 1
    total = lc.line_cost(line)
    return round(total / qty, 2) if total > 0 else 0.0


def sell_unit_price(line: dict) -> float:
    """What the customer pays for one ordered unit, before GST (the line's amount over its quantity)."""
    qty = lc.money(line.get("qty")) or 1
    amount = lc.money(line.get("amount")) or lc.money(lc.calc_line(dict(line)).get("amount"))
    return round(amount / qty, 2)


def margin(sell_unit: float, unit_cost: float, qty: float) -> dict:
    """{per_unit, total, pct} of selling price over cost (pct of the selling price). Zeros when either is missing."""
    sell, cost, q = lc.money(sell_unit), lc.money(unit_cost), lc.money(qty)
    if sell <= 0 or cost <= 0:
        return {"per_unit": 0.0, "total": 0.0, "pct": 0.0}
    per = round(sell - cost, 2)
    return {"per_unit": per, "total": round(per * q, 2), "pct": round(per / sell * 100, 2)}


def margin_variance(item: dict) -> dict:
    """Line-item margin variance once goods are received: quoted selling price − actual unit cost, beside the margin
    the quotation planned on (selling price − agreed cost). `variance` < 0 means the line earns less than quoted."""
    sell = lc.money(item.get("sell_unit_price"))
    planned = margin(sell, item.get("unit_cost"), item.get("qty"))
    actual = margin(sell, item.get("actual_unit_cost"), item.get("qty"))
    have_actual = lc.money(item.get("actual_unit_cost")) > 0
    return {"planned_margin": planned["per_unit"], "actual_margin": actual["per_unit"] if have_actual else None,
            "margin_variance": round(actual["per_unit"] - planned["per_unit"], 2)
            if have_actual and lc.money(item.get("unit_cost")) > 0 else None,
            "actual_margin_total": actual["total"] if have_actual else None,
            "actual_margin_pct": actual["pct"] if have_actual else None}


def weighted_cost(prev_qty: float, prev_cost: float, qty: float, cost: float) -> float:
    """Average unit cost over two receipts (a line received in parts at different prices)."""
    pq, pc, q, c = lc.money(prev_qty), lc.money(prev_cost), lc.money(qty), lc.money(cost)
    if c <= 0:
        return round(pc, 2)
    if pq <= 0 or pc <= 0:
        return round(c, 2)
    return round((pq * pc + q * c) / (pq + q), 2)


def item_status(item: dict, free_for_it: float | None = None) -> str:
    """An order line's status from what is recorded on it. `free_for_it`: for a stocked line, how much of its qty the
    order holds now (None = leave the stored status)."""
    if item.get("status") in (CANCELLED, DISPATCHED, INSTALLED):
        return item["status"]
    qty = lc.money(item.get("qty"))
    if item.get("behavior") == STOCKED:
        if free_for_it is None:
            return item.get("status") or READY
        return READY if free_for_it >= qty - 0.005 else AWAITING_STOCK
    if item.get("self_supplied"):
        return READY
    if item.get("purchase_order_id"):
        return READY if lc.money(item.get("received_qty")) >= lc.money(item.get("ordered_qty") or qty) - 0.005 \
            else PENDING_VENDOR
    return NEEDS_VENDOR if not item.get("vendor_id") else PENDING_VENDOR


def needs_po(item: dict) -> bool:
    """A bought line still to go on a purchase order: it has a vendor, isn't on one, isn't cancelled or own-supplied."""
    return (item.get("behavior") in PROCURED and bool(item.get("vendor_id")) and not item.get("purchase_order_id")
            and not item.get("self_supplied") and item.get("status") != CANCELLED and lc.money(item.get("qty")) > 0)


def group_by_vendor(items: Iterable[dict]) -> dict:
    """{vendor_id: [items]} of the lines still to go on a purchase order, in order-line order."""
    out: dict = {}
    for it in sorted(items, key=lambda i: int(i.get("position") or 0)):
        if needs_po(it):
            out.setdefault(it["vendor_id"], []).append(it)
    return out


def po_line(item: dict, tax_pct: float) -> dict:
    """The purchase order line for one order line: description, qty, agreed cost, HSN (goods) or SAC (services),
    and the order line it is bought for. Stock codes are not carried on bought lines (goods bought for an order are
    not general stock unless someone receives them into a stock item)."""
    return {"description": str(item.get("description") or "")[:500], "qty": lc.money(item.get("qty")) or 1,
            "unit": item.get("unit") or "", "rate": lc.money(item.get("unit_cost")),
            "hsn": "" if item.get("sac") else (item.get("hsn") or ""), "sac": item.get("sac") or "",
            "tax_pct": lc.money(tax_pct), "discount_pct": 0, "sku": "",
            "sales_order_item_id": item["id"], "sale_line_id": item.get("line_id") or "",
            "opening_id": item.get("opening_id") or ""}


def rollup(items: Iterable[dict], sale: dict | None = None) -> str:
    """The order's fulfilment status: installed / dispatched from the order itself (stage Completed; delivery
    challans Dispatched or Delivered), otherwise from its lines: every live line ready → ready_for_dispatch, some →
    partially_ready, none → awaiting_procurement. '' for an order with no lines."""
    sale = sale or {}
    live = [i for i in items if i.get("status") != CANCELLED]
    if not live:
        return ""
    stage = str(sale.get("stage") or "").strip().lower()
    if stage == "completed" or all(i.get("status") == INSTALLED for i in live):
        return "installed"
    if str(sale.get("delivery_status") or "") in ("Dispatched", "Delivered") or stage == "delivered" \
            or all(i.get("status") in (DISPATCHED, INSTALLED) for i in live):
        return "dispatched"
    ready = sum(1 for i in live if i.get("status") in (READY, DISPATCHED, INSTALLED))
    if ready == len(live):
        return "ready_for_dispatch"
    return "partially_ready" if ready else "awaiting_procurement"


def is_service_line(line: dict) -> bool:
    """A service (application, installation, labour) is taxed under a SAC code; goods under HSN. A SAC starts 99."""
    sac = str(line.get("sac") or "").strip()
    if sac:
        return True
    hsn = str(line.get("hsn") or "").strip()
    return hsn.startswith("99")
