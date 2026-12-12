"""Amending a sales order after its quotation was converted (docs/SALE_AMENDMENTS.md).

A converted quotation stays locked as the record of what was offered (docs/LEAD_TO_CASH.md). Changes the customer
asks for after that are made on the order as an amendment: its lines (products, quantities, prices) and its order
terms (discount, transport, deal price). Each amendment is kept in `sale_amendments` with who, when, why, what
changed and the order as it was before, so nothing is lost.

This module is the pure part: cleaning the lines a screen sends, working out what changed, and the checks that stop
an amendment the money or the deliveries can't follow. server.py does the reads and writes ("Sale amendments").
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

import lifecycle as lc

# What a person may change on an order line. Everything else on a kept line (code, HSN, type, group, specs, picture,
# opening, finish) stays as converted; a new line takes these plus an optional stock code.
EDITABLE = ("description", "qty", "rate", "unit", "w", "h")
# Never taken from a screen: landing prices and the vendor are cost fields (server.QUOTE_LINE_COST_FIELDS), and the
# rest is worked out here.
NEVER_FROM_CLIENT = ("cost_rate", "markup", "estimate_id", "price_list_id", "vendor_id", "amount", "sft", "sft_each",
                     "sft_measured", "rate_auto", "price_auto", "_id")
TERM_KEYS = ("discount", "discount_pct", "transport", "deal_price", "deal_price_basis")
REASON_MAX = 500
MAX_LINES = 500
# Fields on the order only an amendment writes (an edit form can't).
SERVER_OWNED = ("amend_terms", "amend_totals", "amendment_count", "amended_at", "amended_by")


class AmendError(ValueError):
    """A problem with what was sent (400)."""


def _num(value: Any) -> float:
    return lc.money(value)


def _text(value: Any, limit: int = 500) -> str:
    return str(value if value is not None else "").strip()[:limit]


def line_key(line: dict, idx: int, sale_id: str) -> str:
    """The id an order line goes by. A line copied from the quotation has its quotation line's id; a line on an
    order typed in by hand may have none, and is then known by its place (the same key the order's fulfilment rows
    use, server._order_line_id)."""
    return str(line.get("id") or f"{sale_id}:{idx}")


def line_keys(lines: Any) -> list:
    """What makes two versions of an order's lines the same order: each line's id, name, code, quantity, rate, unit
    and size. An edit form that sends the lines back unchanged passes; any real change goes through an amendment."""
    out = []
    for ln in lines if isinstance(lines, list) else []:
        if isinstance(ln, dict):
            out.append((_text(ln.get("id")), _text(ln.get("description")), _text(ln.get("sku")), _num(ln.get("qty")),
                        _num(ln.get("rate")), _text(ln.get("unit")), _num(ln.get("w")), _num(ln.get("h"))))
    return out


def keyed_lines(lines: Iterable[dict], sale_id: str) -> list[dict]:
    """The order's lines, each with its id filled in (see line_key)."""
    return [{**ln, "id": line_key(ln, i, sale_id)} for i, ln in enumerate(lines or []) if isinstance(ln, dict)]


def legacy_challan_keys(lines: Iterable[dict], sale_id: str) -> dict:
    """{old challan key: new line id} for lines that had no id: delivery challans knew them as "L<place>"
    (delivery_challans.order_lines)."""
    out = {}
    for i, ln in enumerate(lines or []):
        if isinstance(ln, dict) and not ln.get("id"):
            out[f"L{i}"] = f"{sale_id}:{i}"
    return out


def clean_terms(raw: Optional[dict], current: dict) -> dict:
    """The order terms after the amendment: what was sent, else what the order has now."""
    raw = raw if isinstance(raw, dict) else {}
    out = {k: current.get(k) for k in TERM_KEYS}
    for k in ("discount", "discount_pct", "transport", "deal_price"):
        if k in raw:
            v = raw.get(k)
            if v in (None, ""):
                out[k] = 0.0 if k != "deal_price" else None
                continue
            n = _num(v)
            if n < 0:
                raise AmendError(f"{k.replace('_', ' ').capitalize()} can't be negative.")
            if k == "discount_pct" and n > 100:
                raise AmendError("The discount can't be more than 100%.")
            out[k] = n
    if "deal_price_basis" in raw:
        out["deal_price_basis"] = "excl" if str(raw.get("deal_price_basis") or "").lower().startswith("excl") else "incl"
    if not _num(out.get("deal_price")):
        out["deal_price"] = None
    out["deal_price_basis"] = out.get("deal_price_basis") or "incl"
    for k in ("discount", "discount_pct", "transport"):
        out[k] = _num(out.get(k))
    return out


def clean_lines(raw: Any, current: list[dict], new_id) -> list[dict]:
    """The order's lines after the amendment, from what the screen sent.

    A line carrying the id of one of the order's lines is that line with its editable fields changed; anything else
    is a new line (a fresh id). A line of the order the screen leaves out is taken off. Quantities must be above
    zero, rates zero or more, and every line needs a description or a stock code."""
    if not isinstance(raw, list):
        raise AmendError("Send the order's lines as a list.")
    if not raw:
        raise AmendError("An order needs at least one line. To call the whole order off, cancel it instead.")
    if len(raw) > MAX_LINES:
        raise AmendError(f"An order can carry at most {MAX_LINES} lines.")
    by_id = {str(ln.get("id")): ln for ln in current if ln.get("id")}
    seen, out = set(), []
    for n, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise AmendError(f"Line {n} isn't readable.")
        lid = str(item.get("id") or "")
        base = by_id.get(lid) if lid and lid not in seen else None
        if base is not None:
            line = {k: v for k, v in base.items() if k not in ("amount", "sft", "sft_each", "sft_measured")}
            seen.add(lid)
        else:
            line = {"id": new_id(), "added_by_amendment": True}
            sku = _text(item.get("sku"), 60)
            if sku:
                line["sku"] = sku
            for k in ("hsn", "group"):
                if item.get(k):
                    line[k] = _text(item.get(k), 80)
        for k in EDITABLE:
            if k in item:
                line[k] = _text(item.get(k)) if k in ("description", "unit") else _num(item.get(k))
        if not _text(line.get("description")) and not _text(line.get("sku")):
            raise AmendError(f"Line {n} needs a description.")
        if _num(line.get("qty")) <= 0:
            raise AmendError(f"Line {n} ({_label(line)}) needs a quantity above zero. Remove the line to take it off.")
        if _num(line.get("rate")) < 0:
            raise AmendError(f"Line {n} ({_label(line)}) can't have a negative rate.")
        for k in ("w", "h"):
            if _num(line.get(k)) < 0:
                raise AmendError(f"Line {n} ({_label(line)}) can't have a negative size.")
        # A line's own discount (list price `mrp`, `discount_pct`) follows a rate typed here.
        if base is not None and "rate" in item and _num(item.get("rate")) != _num(base.get("rate")):
            mrp = _num(line.get("mrp"))
            if mrp > 0 and _num(line["rate"]) <= mrp:
                line["discount_pct"] = round((1 - _num(line["rate"]) / mrp) * 100, 2)
            else:
                line.pop("discount_pct", None)
        for k in NEVER_FROM_CLIENT:
            if base is None or k not in base:
                line.pop(k, None)
        out.append(lc.calc_line(line))
    return out


def _label(line: dict) -> str:
    return _text(line.get("description") or line.get("sku") or "Item", 60)


_WATCHED = (("description", "name"), ("qty", "qty"), ("rate", "rate"), ("unit", "unit"), ("w", "width"),
            ("h", "height"), ("amount", "amount"))


def diff_lines(before: list[dict], after: list[dict]) -> list[dict]:
    """What the amendment changes, line by line: [{kind added|removed|changed, line_id, label, fields?, before?,
    after?}]. `fields` {field: [from, to]}."""
    old = {str(ln.get("id")): lc.calc_line(dict(ln)) for ln in before}
    new = {str(ln.get("id")): ln for ln in after}
    out = []
    for lid, ln in new.items():
        if lid not in old:
            out.append({"kind": "added", "line_id": lid, "label": _label(ln),
                        "after": {"qty": _num(ln.get("qty")), "rate": _num(ln.get("rate")), "amount": _num(ln.get("amount"))}})
            continue
        was = old[lid]
        fields = {}
        for k, _w in _WATCHED:
            a, b = was.get(k), ln.get(k)
            same = _text(a) == _text(b) if k in ("description", "unit") else _num(a) == _num(b)
            if not same:
                fields[k] = [a if k in ("description", "unit") else _num(a), b if k in ("description", "unit") else _num(b)]
        if fields:
            out.append({"kind": "changed", "line_id": lid, "label": _label(ln), "fields": fields})
    for lid, ln in old.items():
        if lid not in new:
            out.append({"kind": "removed", "line_id": lid, "label": _label(ln),
                        "before": {"qty": _num(ln.get("qty")), "rate": _num(ln.get("rate")), "amount": _num(ln.get("amount"))}})
    return out


def diff_terms(before: dict, after: dict) -> dict:
    out = {}
    for k in TERM_KEYS:
        a, b = before.get(k), after.get(k)
        same = (_text(a) or "incl") == (_text(b) or "incl") if k == "deal_price_basis" else _num(a) == _num(b)
        if not same:
            out[k] = [a, b]
    return out


def _fmt(n: Any) -> str:
    v = _num(n)
    return f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"


def summary(changes: list[dict], terms: dict, value_before: Any, value_after: Any) -> str:
    """One line for the order's Activity: what changed and the value from → to."""
    words = {"description": "name", "qty": "qty", "rate": "rate", "unit": "unit", "w": "width", "h": "height"}
    parts = []
    for c in changes:
        if c["kind"] == "added":
            parts.append(f"added {c['label']} ({_fmt(c['after']['qty'])} × {_fmt(c['after']['rate'])})")
        elif c["kind"] == "removed":
            parts.append(f"removed {c['label']}")
        else:
            bits = [f"{words[k]} {v[0] if k in ('description', 'unit') else _fmt(v[0])} → "
                    f"{v[1] if k in ('description', 'unit') else _fmt(v[1])}"
                    for k, v in c["fields"].items() if k in words]
            if bits:
                parts.append(f"{c['label']}: " + ", ".join(bits))
    tw = {"discount": "discount", "discount_pct": "discount %", "transport": "transport", "deal_price": "deal price",
          "deal_price_basis": "deal price basis"}
    for k, (a, b) in terms.items():
        parts.append(f"{tw[k]} {a if k == 'deal_price_basis' else _fmt(a)} → {b if k == 'deal_price_basis' else _fmt(b)}")
    head = f"Order value ₹{_fmt(value_before)} → ₹{_fmt(value_after)}"
    return (head + ". " + "; ".join(parts))[:1500] if parts else head


def problems(*, after: list[dict], removed_ids: Iterable[str], on_challans: dict, paid: Any, value_after: Any,
             deal_met: bool = True, before: Optional[list[dict]] = None) -> list[str]:
    """What stops the amendment from being saved, in words staff can act on. `on_challans` {line id: qty already on a
    delivery challan that isn't cancelled}."""
    out = []
    by_id = {str(ln.get("id")): ln for ln in after}
    was = {str(ln.get("id")): ln for ln in before or []}
    for lid, qty in (on_challans or {}).items():
        if _num(qty) <= 0:
            continue
        ln = by_id.get(lid)
        if lid in set(removed_ids or ()):
            name = _label(was[lid]) if lid in was else "A line"
            out.append(f"{name}: {_fmt(qty)} already on delivery challans, so it can't be taken off. Cancel the "
                       "challan first, or keep the line.")
        elif ln is not None and _num(ln.get("qty")) < _num(qty) - 0.0005:
            out.append(f"{_label(ln)}: {_fmt(qty)} are already on delivery challans, so the quantity can't go below that.")
    if _num(value_after) < _num(paid) - 0.5:
        out.append(f"₹{_fmt(paid)} has already been received on this order, which is more than the amended value "
                   f"₹{_fmt(value_after)}. Record the refund first (a Refund payment), then amend.")
    if not deal_met:
        out.append("The deal price is more than the lines come to. Lower the deal price or clear it.")
    return out
