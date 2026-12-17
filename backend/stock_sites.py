"""Stock sites and transfers between them (docs/STOCK_SITES.md).

A company keeps stock at one or more sites: MADIO's Kondapur showroom and Bollaram godown. One site is the default
(the showroom). An item's `qty` stays the stock of record; `site_stock` = [{site_id, qty}] lists the pieces kept at
the OTHER sites, `in_transit` the pieces on a dispatched transfer, and the default site holds the rest:
qty - sum(site_stock) - in_transit. So every movement that names no site (sales, receipts, counts) works at the
default site exactly as before, and an item never split reads as all at the default site.

A transfer (`stock_transfers`, TR/26-27/0001) moves pieces from one site to another: Draft -> Dispatched (the pieces
leave the source and are "on the way") -> Received (they reach the destination), or Draft -> Cancelled. The total
quantity never changes, so the company's stock value doesn't either (Dynamics 365 transfer orders with an in-transit
warehouse; Salesforce Field Service product transfers: Shipped -> Received).
"""
from __future__ import annotations

import re
from typing import Iterable

SETTINGS_KEY = "stock_sites"
MAX_SITES = 12
MAX_LINES = 100
SITE_KINDS = ("showroom", "godown", "site", "other")
STATUSES = ("Draft", "Dispatched", "Received", "Cancelled")
OPEN = ("Draft", "Dispatched")
IN_TRANSIT = "In transit"


def _num(v) -> float:
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if f != f else round(f, 3)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name or "").casefold()).strip("-")[:40] or "site"


def default_sites() -> list:
    """A company that set up no sites keeps everything at one: its main store."""
    return [{"id": "main", "name": "Main store", "kind": "showroom", "address": "", "default": True}]


def clean_sites(rows, previous: Iterable[dict] | None = None) -> list:
    """The sites list as saved: names required and unique (case ignored), ids kept from the saved list (matched by
    id, else by name) or made from the name, exactly one default (the first, if none is marked). Raises ValueError."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("Keep at least one site")
    if len(rows) > MAX_SITES:
        raise ValueError(f"At most {MAX_SITES} sites")
    prev = list(previous or [])
    prev_ids = {p.get("id") for p in prev}
    prev_by_name = {str(p.get("name") or "").casefold(): p.get("id") for p in prev}
    out, names, ids = [], set(), set()
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError("Each site needs a name")
        name = re.sub(r"\s+", " ", str(r.get("name") or "")).strip()[:60]
        if not name:
            raise ValueError("Each site needs a name")
        if name.casefold() in names:
            raise ValueError(f"{name} is listed twice")
        names.add(name.casefold())
        sid = str(r.get("id") or "").strip()
        if sid not in prev_ids:
            # A new site: the saved id of a site of the same name, else a clean id it came with, else one from the name.
            sid = prev_by_name.get(name.casefold()) or (sid if re.fullmatch(r"[a-z0-9-]{1,40}", sid) else _slug(name))
        base, n = sid, 2
        while sid in ids:
            sid, n = f"{base}-{n}", n + 1
        ids.add(sid)
        kind = str(r.get("kind") or "other").strip().lower()
        out.append({"id": sid, "name": name, "kind": kind if kind in SITE_KINDS else "other",
                    "address": re.sub(r"\s+", " ", str(r.get("address") or "")).strip()[:200],
                    "default": bool(r.get("default"))})
    marked = [s for s in out if s["default"]]
    first = marked[0] if marked else out[0]
    for s in out:
        s["default"] = s is first
    return out


def sites_of(saved: dict | None) -> list:
    rows = (saved or {}).get("sites")
    try:
        return clean_sites(rows, rows) if rows else default_sites()
    except ValueError:
        return default_sites()


def default_site(sites: list) -> dict:
    return next((s for s in sites if s.get("default")), sites[0])


def site_named(sites: list, site_id: str) -> dict | None:
    return next((s for s in sites if s.get("id") == site_id), None)


def clean_site_stock(rows, sites: list, qty, in_transit=0) -> list:
    """`site_stock` as saved: pieces at the non-default sites, one row per site (a site named twice is added up),
    zero rows and the default site dropped (it holds the rest). Never more than is in stock. Raises ValueError."""
    home = default_site(sites)["id"]
    known = {s["id"]: s["name"] for s in sites}
    totals: dict = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        sid = str(r.get("site_id") or "")
        if sid == home:
            continue
        if sid not in known:
            raise ValueError("Pick a site from the list")
        q = _num(r.get("qty"))
        if q < 0:
            raise ValueError("A site can't hold less than 0")
        if q:
            totals[sid] = round(totals.get(sid, 0) + q, 3)
    if sum(totals.values()) + _num(in_transit) > _num(qty) + 1e-9:
        raise ValueError(f"The sites add up to more than the {_num(qty):g} in stock")
    return [{"site_id": sid, "qty": q} for sid, q in totals.items()]


def trim_site_stock(rows: list, qty, in_transit=0) -> list:
    """Stock fell below what the other sites hold: the default site's rest went first (it is what's left), then
    pieces come off the other sites from the end of the list, so the sites never add up to more than is in stock."""
    room = max(0.0, _num(qty) - _num(in_transit))
    out = [{"site_id": r.get("site_id"), "qty": _num(r.get("qty"))} for r in rows or [] if _num(r.get("qty")) > 0]
    over = sum(r["qty"] for r in out) - room
    for r in reversed(out):
        if over <= 1e-9:
            break
        take = min(r["qty"], over)
        r["qty"] = round(r["qty"] - take, 3)
        over -= take
    return [r for r in out if r["qty"] > 0]


def by_site(item: dict, sites: list) -> list:
    """[{site_id, name, qty, default}] for every site, default first: what the item has at each."""
    home = default_site(sites)
    held = {r.get("site_id"): _num(r.get("qty")) for r in item.get("site_stock") or []}
    rest = max(0.0, _num(item.get("qty")) - sum(held.values()) - _num(item.get("in_transit")))
    rows = [{"site_id": home["id"], "name": home["name"], "qty": round(rest, 3), "default": True}]
    rows += [{"site_id": s["id"], "name": s["name"], "qty": held.get(s["id"], 0.0), "default": False}
             for s in sites if s["id"] != home["id"]]
    return rows


def qty_at(item: dict, sites: list, site_id: str) -> float:
    return next((r["qty"] for r in by_site(item, sites) if r["site_id"] == site_id), 0.0)


def after_move(item: dict, sites: list, site_id: str, delta: float, *, transit: float = 0.0) -> dict:
    """The item's {site_stock, in_transit} once `delta` pieces arrive at (+) or leave (-) `site_id` and `transit`
    pieces go on (+) or come off (-) the road. The default site needs no row: it is whatever is left."""
    home = default_site(sites)["id"]
    rows = [{"site_id": r.get("site_id"), "qty": _num(r.get("qty"))} for r in item.get("site_stock") or []]
    if site_id and site_id != home and delta:
        row = next((r for r in rows if r["site_id"] == site_id), None)
        if row is None:
            row = {"site_id": site_id, "qty": 0.0}
            rows.append(row)
        row["qty"] = round(max(0.0, row["qty"] + delta), 3)
    return {"site_stock": [r for r in rows if r["qty"] > 0],
            "in_transit": round(max(0.0, _num(item.get("in_transit")) + transit), 3)}


def clean_lines(lines) -> list:
    """Transfer lines: [{inventory_id, qty}], quantities above 0, one line per item (added up). Raises ValueError."""
    out: dict = {}
    for ln in lines or []:
        if not isinstance(ln, dict):
            continue
        iid = str(ln.get("inventory_id") or "").strip()
        q = _num(ln.get("qty"))
        if not iid:
            continue
        if q <= 0:
            raise ValueError("Each line needs a quantity above 0")
        out[iid] = round(out.get(iid, 0) + q, 3)
    if not out:
        raise ValueError("Add at least one item to move")
    if len(out) > MAX_LINES:
        raise ValueError(f"At most {MAX_LINES} items on one transfer")
    return [{"inventory_id": iid, "qty": q} for iid, q in out.items()]


def short_at_source(lines: list, items: dict, sites: list, from_site: str) -> list:
    """Lines asking for more than the source site has: [{inventory_id, sku, name, wanted, there}]."""
    short = []
    for ln in lines:
        it = items.get(ln["inventory_id"])
        there = qty_at(it, sites, from_site) if it else 0.0
        if not it or there + 1e-9 < _num(ln["qty"]):
            short.append({"inventory_id": ln["inventory_id"], "sku": (it or {}).get("sku", ""),
                          "name": (it or {}).get("name", ""), "wanted": _num(ln["qty"]), "there": there})
    return short


def next_transfer_no(existing: Iterable[dict], fy: str) -> str:
    """TR/26-27/0001: one running series per financial year."""
    fy_short = fy[2:] if len(fy) == 7 else fy
    stem = f"TR/{fy_short}/"
    top = 0
    for t in existing:
        no = str(t.get("transfer_no") or "")
        if no.startswith(stem):
            m = re.search(r"(\d+)\s*$", no)
            if m:
                top = max(top, int(m.group(1)))
    return f"{stem}{top + 1:04d}"


def site_or_default(sites: list, site_id) -> dict:
    """The site a document names, else the default site (a blank or a removed site takes from the default)."""
    return site_named(sites, str(site_id or "")) or default_site(sites)


def order_shortfall(held: dict, items: dict, sites: list, site_id: str) -> list:
    """Pieces an order still holds that the site it takes from doesn't have: [{sku, name, wanted, there}].
    `held` is {sku: pieces still held for the order}, `items` {sku: item}. Never blocks: a note for the order page."""
    short = []
    for sku, wanted in (held or {}).items():
        it = items.get(sku)
        if not it or _num(wanted) <= 0:
            continue
        there = qty_at(it, sites, site_id)
        if there + 0.0005 < _num(wanted):
            short.append({"sku": sku, "name": it.get("name", ""), "wanted": round(_num(wanted), 3),
                          "there": round(there, 3)})
    return short
