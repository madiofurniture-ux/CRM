"""Stock clearance combos: ready-made sets from furniture already in the store, priced into "under ₹1 lakh / 1.5 lakh /
2 lakh" bands on a thinner margin, oldest stock first, rebuilt by themselves as stock sells and prices change
(docs/CLEARANCE_COMBOS.md).

A RECIPE says what goes together: "Dining set" = a dining table + as many dining chairs as it seats; "Bed + mattress";
"Sofa or recliner + centre table". `build` reads the stock that is free to sell
(on hand − held by orders, the same figure as the quotation stock check), finds each recipe's pieces by what they are
(stock_categories.suggest on the item's name, else its category), pairs them (shared model words, same bed size), and
prices each combo from MRP (Jags, Dec 18: "Combos should be based on the MRP"):

* MRP total L = the pieces' MADIO price `mrp` × qty, before GST;
* the offer is L less the clearance discount (`discount_pct`), rounded down to a price that reads well (₹86,999), or
  pulled to just under a band (₹99,999) when that cut is no more than `max_discount_pct` off L;
* when every piece has a landing cost C, the offer never goes below the lowest margin: floor price
  = C / (1 − extras − lowest margin), extras = architect commission % + delivery % of the price. Pieces with no landing
  cost still make combos (the MRP decides); their margin shows as not known to landing-price holders;
* combos above the top band, or saving the customer less than `min_saving_pct` off L, are left out.

Cost and margin are worked out here only when the caller hands costs in; server.py does that only for landing-price
holders and never stores cost or margin on a combo. Pure functions: no database, no FastAPI.

How the two big CRMs do it, and what is taken:
* Dynamics 365 Sales: product bundles (required components with quantities) and price lists with discount lists.
  -> each combo is a bundle of stock pieces with quantities, priced as one, and the quotation keeps one line per piece
  with the combo's discount on each, so GST and totals stay the engine's.
* Salesforce Revenue Cloud / Commerce: promotions with eligibility rules and a margin guard on discounts.
  -> recipes are the rules; the lowest margin is the guard (combos under it are flagged, never hidden from the
  landing-price holder who can decide), and promotions refresh from live stock instead of being retyped.
"""
from __future__ import annotations

import math
import re
from typing import Iterable, Optional

import stock_categories

CODE_PREFIX = "CLR"
MAX_COMBOS = 80
MAX_PARTNERS = 2                    # combos per anchor piece (a table with its two best chair matches)
DEFAULT_BANDS = (100000.0, 150000.0, 200000.0)
STATUSES = ("Active", "Sold out", "Dropped", "Hidden")
SELLABLE = ("In Stock", "Display", "")

# recipe id -> name, anchor role, other parts [(role, qty | "seats")], what it is for
RECIPES = {
    "dining": {"name": "Dining set", "anchor": "Dining Tables", "parts": [("Dining Chairs", "seats")]},
    "bed": {"name": "Bed + mattress", "anchor": "Beds", "parts": [("Mattresses", 1)]},
    "sofa": {"name": "Sofa or recliner + centre table", "anchor": ("Sofas", "Recliners"), "parts": [("Coffee Tables", 1)]},
}
DEFAULTS = {"recipes": ["dining", "bed", "sofa"], "bands": list(DEFAULT_BANDS), "discount_pct": 15.0,
            "max_discount_pct": 25.0, "margin_floor_pct": 10.0, "oc_pct": 0.0, "delivery_pct": 0.0, "min_saving_pct": 5.0, "min_age_days": 0,
            "default_seats": 6, "auto": True}

_GENERIC = {"dining", "table", "tables", "chair", "chairs", "bed", "beds", "mattress", "mattresses", "sofa", "sofas",
            "coffee", "centre", "center", "side", "seater", "seat", "seats", "str", "set", "sets", "with", "and", "the",
            "king", "queen", "single", "double", "size", "pcs", "pc", "nos", "no", "piece", "pieces", "storage", "box",
            "hydraulic", "inch", "inches", "mm", "cm", "ft", "x", "a", "of", "for", "in", "new", "model", "only", "top",
            "glass", "wooden", "wood", "solid", "fabric", "leather", "seater", "l", "shape", "shaped", "corner", "3", "2",
            "1", "4", "5", "6", "8"}
_SIZE_WORDS = {"king": "king", "queen": "queen", "single": "single", "double": "double", "twin": "single"}
_WHOLE_SET = re.compile(r"\bset\b|\+|\bwith\s+\d*\s*chairs?\b|\b\d\s*\+\s*\d\b|\bchairs?\b.*\btable\b|\btable\b.*\bchairs?\b")


class ComboError(ValueError):
    """A request refused with a message fit to show the person."""


def money(v) -> float:
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return 0.0
    return round(f, 2) if f == f else 0.0


def _num(raw, what: str, lo: float, hi: float, default):
    if raw is None or raw == "":
        return default
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise ComboError(f"{what} must be a number")
    if v != v or v < lo or v > hi:
        raise ComboError(f"{what} must be between {lo:g} and {hi:g}")
    return round(v, 2)


def clean_settings(raw: Optional[dict]) -> dict:
    """The company's clearance rules, with defaults filled in (a margin rule left blank takes the default)."""
    raw = raw or {}
    out = dict(DEFAULTS)
    recipes = raw.get("recipes")
    if isinstance(recipes, list):
        out["recipes"] = [r for r in dict.fromkeys(str(x) for x in recipes) if r in RECIPES]
    bands = raw.get("bands")
    if isinstance(bands, list) and bands:
        vals = sorted({_num(b, "A price band", 10000, 5e7, None) for b in bands if b not in (None, "")} - {None})
        if not vals or len(vals) > 6:
            raise ComboError("Give between one and six price bands")
        out["bands"] = vals
    out["discount_pct"] = _num(raw.get("discount_pct"), "Clearance discount off MRP %", 0, 70, DEFAULTS["discount_pct"])
    out["max_discount_pct"] = _num(raw.get("max_discount_pct"), "Most off MRP %", 0, 70,
                                   max(DEFAULTS["max_discount_pct"], out["discount_pct"]))
    if out["discount_pct"] > out["max_discount_pct"]:
        raise ComboError("The clearance discount is more than the most off MRP")
    out["margin_floor_pct"] = _num(raw.get("margin_floor_pct"), "Lowest margin %", 0, 80, DEFAULTS["margin_floor_pct"])
    out["oc_pct"] = _num(raw.get("oc_pct"), "Architect commission %", 0, 40, DEFAULTS["oc_pct"])
    out["delivery_pct"] = _num(raw.get("delivery_pct"), "Delivery %", 0, 40, DEFAULTS["delivery_pct"])
    if out["oc_pct"] + out["delivery_pct"] + out["margin_floor_pct"] >= 95:
        raise ComboError("Margin, commission and delivery together leave nothing for the stock")
    out["min_saving_pct"] = _num(raw.get("min_saving_pct"), "Least saving %", 0, 60, DEFAULTS["min_saving_pct"])
    out["min_age_days"] = int(_num(raw.get("min_age_days"), "Oldest piece at least (days)", 0, 3650, DEFAULTS["min_age_days"]))
    out["default_seats"] = int(_num(raw.get("default_seats"), "Chairs for a dining table that doesn't say", 2, 12,
                                    DEFAULTS["default_seats"]))
    out["auto"] = raw.get("auto", True) is not False
    return out


# ── reading the stock ─────────────────────────────────────────────────────────────

def _anchors(rec: dict) -> tuple:
    a = rec["anchor"]
    return tuple(a) if isinstance(a, (tuple, list)) else (a,)


def role_of(item: dict) -> str:
    """What a stock piece is, in the standard names ("Dining Chairs", "Beds" ...): from its name first (the go-live
    load left most categories blank or wrong), else its category."""
    name = str(item.get("name") or "")
    got = stock_categories.suggest(name, "Furniture") if name else ""
    if got:
        return got
    cat = str(item.get("category") or "").strip().lower()
    for role in {r for rec in RECIPES.values() for r in [*_anchors(rec), *[p for p, _ in rec["parts"]]]}:
        if cat in (role.lower(), role.lower().rstrip("s")):
            return role
    return ""


def is_whole_set(item: dict) -> bool:
    """A piece that is already a set ("DINING SET 6 SEATER", "table with 4 chairs"): not paired again."""
    return bool(_WHOLE_SET.search(str(item.get("name") or "").lower()))


def seats_of(item: dict, default: int) -> int:
    m = re.search(r"(\d{1,2})\s*(?:-|\s)?(?:seater|seats?|str)\b", str(item.get("name") or "").lower())
    if m and 2 <= int(m.group(1)) <= 12:
        return int(m.group(1))
    return default


def size_of(item: dict) -> str:
    words = set(re.findall(r"[a-z]+", str(item.get("name") or "").lower()))
    for w, size in _SIZE_WORDS.items():
        if w in words:
            return size
    return ""


def _tokens(item: dict) -> set:
    raw = re.findall(r"[a-z0-9]+", f"{item.get('name') or ''} {item.get('model_no') or ''}".lower())
    return {t for t in raw if t not in _GENERIC and len(t) > 1}


def _match(anchor: dict, part: dict, role: str) -> Optional[int]:
    """How well a part goes with the anchor (higher is better), or None when it must not be paired (a queen
    mattress with a king bed)."""
    score = 0
    if role == "Mattresses":
        a, b = size_of(anchor), size_of(part)
        if a and b and a != b:
            return None
        score += 3 if a and a == b else 0
    score += 2 * len(_tokens(anchor) & _tokens(part))
    if anchor.get("location") and anchor.get("location") == part.get("location"):
        score += 1
    return score


def pieces(items: Iterable[dict], positions: dict, settings: dict, ages: Optional[dict] = None) -> list:
    """The stock pieces a combo may use: Furniture, sellable status, free to sell, with a role and a MADIO price.
    [{sku, name, role, free, mrp, age_days, location, model_no, category, unit, item_id}]. `ages` {sku: days} (from
    date_added / created_at, worked out by the caller)."""
    out = []
    ages = ages or {}
    for it in items:
        sku = str(it.get("sku") or "").strip()
        if not sku or str(it.get("division") or "Furniture") != "Furniture":
            continue
        if str(it.get("status") or "") not in SELLABLE:
            continue
        free = money((positions.get(sku) or {}).get("available", it.get("qty")))
        mrp = money(it.get("mrp"))
        role = role_of(it)
        if free <= 0 or mrp <= 0 or not role:
            continue
        out.append({"sku": sku, "item_id": it.get("id") or "", "name": it.get("name") or sku, "role": role,
                    "free": free, "mrp": mrp, "age_days": int(ages.get(sku) or 0), "location": it.get("location") or "",
                    "model_no": it.get("model_no") or "", "category": it.get("category") or "", "unit": it.get("unit") or "pcs",
                    "whole_set": is_whole_set(it)})
    return out


# ── pricing ──────────────────────────────────────────────────────────────────────

def _extras(settings: dict) -> float:
    return (money(settings.get("oc_pct")) + money(settings.get("delivery_pct"))) / 100


def price_at_margin(cost: float, margin_pct: float, settings: dict) -> float:
    left = 1 - _extras(settings) - margin_pct / 100
    return round(cost / left, 2) if left > 0 and cost > 0 else 0.0


def net_margin_pct(price: float, cost: float, settings: dict) -> float:
    if price <= 0:
        return 0.0
    return round((1 - _extras(settings) - cost / price) * 100, 2)


def _charm_down(p: float) -> float:
    """₹87,432 -> ₹86,999; small amounts to the ₹99 below."""
    step = 1000 if p >= 10000 else 100
    v = math.floor(p / step) * step - 1
    return float(v if v > 0 else p)


def _charm_up(p: float) -> float:
    step = 1000 if p >= 10000 else 100
    return float(math.ceil((p + 1) / step) * step - 1)


def band_label(limit: float) -> str:
    lakh = limit / 100000
    return f"Under ₹{lakh:g} lakh" if lakh >= 1 else f"Under ₹{limit / 1000:g}k"


def offer_price(list_total: float, cost: float, settings: dict) -> Optional[dict]:
    """{price, band, band_label, saving_pct, stretched} or None when the combo doesn't make a clearance offer (above
    the top band, a cut bigger than the most off MRP, or too small a saving). `cost` 0 means not known: the MRP alone
    decides and the margin floor is left out."""
    if list_total <= 0:
        return None
    bands = sorted(settings.get("bands") or DEFAULT_BANDS)
    floor = price_at_margin(cost, settings["margin_floor_pct"], settings) if cost > 0 else 0.0
    lowest = max(floor, list_total * (1 - money(settings.get("max_discount_pct")) / 100))
    price = _charm_down(list_total * (1 - money(settings.get("discount_pct")) / 100))
    if price < lowest:
        price = _charm_up(lowest)
    stretched = False
    for b in bands:
        if price < b:
            break
        if price <= b * 1.08 and (b - 1) >= lowest:      # just over a band: bring it under, within the most off MRP
            price, stretched = b - 1, True
            break
    if price > list_total or not any(price < b for b in bands):
        return None
    saving = round((1 - price / list_total) * 100, 1)
    if saving < money(settings.get("min_saving_pct")):
        return None
    band = next(b for b in bands if price < b)
    return {"price": round(price, 2), "band": band, "band_label": band_label(band), "saving_pct": saving,
            "stretched": stretched}


def margin_card(price: float, cost: float, settings: dict) -> dict:
    """Landing-price holders only. `cost` 0 (a piece has no landing cost): margin not known."""
    floor = settings.get("margin_floor_pct")
    if cost <= 0:
        return {"cost": None, "gross": None, "gross_pct": None, "net_pct": None, "floor_pct": floor,
                "discount_pct": settings.get("discount_pct"), "status": "unknown"}
    net = net_margin_pct(price, cost, settings)
    return {"cost": round(cost, 2), "gross": round(price - cost, 2),
            "gross_pct": round((price - cost) / price * 100, 2) if price > 0 else 0.0, "net_pct": net,
            "floor_pct": floor, "discount_pct": settings.get("discount_pct"),
            "status": "below" if floor is not None and net < float(floor) else "ok"}


# ── building the combos ──────────────────────────────────────────────────────────

def combo_key(recipe: str, parts: list) -> str:
    return recipe + "|" + "|".join(f"{p['sku']}x{p['qty']:g}" for p in parts)


def _sets_free(parts: list, free: dict) -> int:
    """How many whole combos the free pieces make (a piece used twice in one combo counts twice)."""
    need: dict = {}
    for p in parts:
        need[p["sku"]] = need.get(p["sku"], 0) + p["qty"]
    return int(min(free.get(s, 0) // q for s, q in need.items())) if need else 0


def build(stock: list, costs: dict, settings: dict) -> list:
    """Every clearance combo today's stock makes, oldest stock first. `stock` is `pieces(...)`, `costs` {sku: landing
    cost}: used only to hold the lowest margin when every piece of a combo has one (the price comes from MRP). Each combo:
    {key, recipe, name, title, parts:[{sku, name, role, qty, unit_price, amount, age_days}], list_total, price, band,
    band_label, saving_pct, sets_free, age_days, stretched, cost, net_margin_pct, margin_status}. Cost fields are for
    the caller to strip."""
    free = {p["sku"]: p["free"] for p in stock}
    by_role: dict = {}
    for p in stock:
        by_role.setdefault(p["role"], []).append(p)
    for lst in by_role.values():
        lst.sort(key=lambda p: (-p["age_days"], p["name"].lower()))
    out = []
    seen = set()
    for rid in settings.get("recipes") or []:
        rec = RECIPES.get(rid)
        if not rec:
            continue
        anchors = sorted((p for r in _anchors(rec) for p in by_role.get(r, [])),
                         key=lambda p: (-p["age_days"], p["name"].lower()))
        for anchor in anchors:
            if anchor["whole_set"]:
                continue
            options = [[]]
            ok = True
            for role, qty in rec["parts"]:
                n = seats_of(anchor, settings["default_seats"]) if qty == "seats" else int(qty)
                cands = []
                for p in by_role.get(role, []):
                    if p["sku"] == anchor["sku"] or p["whole_set"] or p["free"] < n:
                        continue
                    s = _match(anchor, p, role)
                    if s is None:
                        continue
                    cands.append((s, p["age_days"], p, n))
                cands.sort(key=lambda c: (-c[0], -c[1], c[2]["name"].lower()))
                cands = cands[:MAX_PARTNERS]
                if not cands:
                    ok = False
                    break
                options = [o + [(c[2], c[3])] for o in options for c in cands][:MAX_PARTNERS * 2]
            if not ok:
                continue
            for opt in options[:MAX_PARTNERS]:
                rows = [{"sku": anchor["sku"], "name": anchor["name"], "role": anchor["role"], "qty": 1.0,
                         "unit_price": anchor["mrp"], "amount": anchor["mrp"], "age_days": anchor["age_days"]}]
                for p, n in opt:
                    rows.append({"sku": p["sku"], "name": p["name"], "role": p["role"], "qty": float(n),
                                 "unit_price": p["mrp"], "amount": round(p["mrp"] * n, 2), "age_days": p["age_days"]})
                key = combo_key(rid, rows)
                if key in seen:
                    continue
                seen.add(key)
                age = max(r["age_days"] for r in rows)
                if age < int(settings.get("min_age_days") or 0):
                    continue
                sets = _sets_free(rows, free)
                if sets < 1:
                    continue
                listed = round(sum(r["amount"] for r in rows), 2)
                known = all(money(costs.get(r["sku"])) > 0 for r in rows)
                cost = round(sum(money(costs.get(r["sku"])) * r["qty"] for r in rows), 2) if known else 0.0
                offer = offer_price(listed, cost, settings)
                if not offer:
                    continue
                pieces_n = int(sum(r["qty"] for r in rows))
                title = _title(rid, rows)
                net = net_margin_pct(offer["price"], cost, settings) if cost > 0 else None
                status = "unknown" if net is None else ("below" if net < float(settings["margin_floor_pct"]) else "ok")
                out.append({"key": key, "recipe": rid, "name": rec["name"], "title": title, "parts": rows,
                            "pieces": pieces_n, "list_total": listed, **offer, "sets_free": sets, "age_days": age,
                            "cost": cost, "net_margin_pct": net,
                            "margin_status": status})
    out.sort(key=lambda c: (-c["age_days"], c["band"], -c["saving_pct"], c["title"].lower()))
    return out[:MAX_COMBOS]


def _title(recipe: str, rows: list) -> str:
    anchor = rows[0]["name"]
    if recipe == "dining":
        return f"{anchor} + {rows[1]['qty']:g} chairs"
    if recipe == "bed":
        return f"{anchor} + mattress"
    if recipe == "sofa":
        return f"{anchor} + centre table"
    return anchor


COST_KEYS = ("cost", "net_margin_pct", "margin_status", "margin")


def strip_cost(combo: dict) -> dict:
    return {k: v for k, v in combo.items() if k not in COST_KEYS}


# ── keeping the saved list in step ───────────────────────────────────────────────

def next_code(existing: Iterable[str]) -> str:
    n = 0
    for code in existing or []:
        m = re.fullmatch(rf"{CODE_PREFIX}-(\d+)", str(code or ""))
        if m:
            n = max(n, int(m.group(1)))
    return f"{CODE_PREFIX}-{n + 1:04d}"


SAVED_FIELDS = ("recipe", "name", "title", "parts", "pieces", "list_total", "price", "band", "band_label", "saving_pct",
                "sets_free", "age_days", "stretched")


# What the offer catalogue and offer sheets print: a change to any of these makes the catalogue again.
VISIBLE_FIELDS = ("title", "name", "parts", "list_total", "price", "band", "saving_pct", "status")



def _shown(combo: dict, key: str):
    """A field as the offer pages print it (a piece's age in days is not printed, so it changing daily is no change)."""
    v = combo.get(key)
    if key == "parts":
        return [{k: p.get(k) for k in ("sku", "name", "qty", "unit_price")} for p in v or []]
    return v


def reconcile(saved: list, fresh: list, free: dict, now: str, bands: Iterable[float] = ()) -> dict:
    """What a rebuild changes. `saved` are the stored combos, `fresh` today's `build` (cost stripped), `free`
    {sku: pieces free now}. Returns {insert: [combo], update: [(id, fields)], counts}. A saved combo:
    * still made today: updated (price, sets, age), status Active unless someone Hid it; a typed price
      (`price_override`) is kept while it is still below today's list total, else it is cleared and today's worked-out
      price used (it would no longer be a saving);
    * not made today because a piece is no longer free: Sold out; otherwise (a rule or a price moved it out): Dropped.
    Nothing is deleted, so a link or quotation that names a combo still finds it."""
    by_key = {c["key"]: c for c in fresh}
    inserts, updates = [], []
    counts = {"new": 0, "updated": 0, "sold_out": 0, "dropped": 0, "active": 0, "changed": 0}
    bands = sorted(float(b) for b in bands or ())
    for s in saved:
        f = by_key.pop(s.get("key"), None)
        if f:
            fields = {k: f[k] for k in SAVED_FIELDS}
            override = bool(s.get("price_override"))
            if override and f["list_total"] and float(s.get("price") or 0) < f["list_total"]:
                fields["price"] = s["price"]
                fields["saving_pct"] = round((1 - s["price"] / f["list_total"]) * 100, 1)
                band = next((b for b in bands if fields["price"] < b), None)
                if band:
                    fields.update(band=band, band_label=band_label(band))
            elif override:                                       # list total fell to or under the typed price
                override = False
                fields["price_override"] = False
            status = "Hidden" if s.get("status") == "Hidden" else "Active"
            if s.get("price") != fields["price"] and not override:
                fields["price_history"] = (list(s.get("price_history") or []) + [{"at": now, "from": s.get("price"),
                                                                                  "to": fields["price"]}])[-20:]
            fields.update(status=status, refreshed_at=now)
            counts["changed"] += any(_shown(s, k) != _shown(fields, k) for k in VISIBLE_FIELDS)
            updates.append((s["id"], fields))
            counts["updated"] += 1
            counts["active"] += status == "Active"
            continue
        if s.get("status") in ("Sold out", "Dropped"):
            continue
        parts = s.get("parts") or []
        short = _sets_free(parts, free) < 1 if parts else True
        status = "Sold out" if short else ("Hidden" if s.get("status") == "Hidden" else "Dropped")
        updates.append((s["id"], {"status": status, "refreshed_at": now, "sets_free": 0 if short else s.get("sets_free", 0)}))
        counts["sold_out" if short else "dropped"] += 1
    for f in by_key.values():
        inserts.append({**{k: f[k] for k in SAVED_FIELDS}, "key": f["key"], "status": "Active", "refreshed_at": now,
                        "created_at": now, "price_history": []})
        counts["new"] += 1
        counts["active"] += 1
    return {"insert": inserts, "update": updates, "counts": counts}


def share_text(combo: dict, company: str = "MADIO") -> str:
    """A WhatsApp-ready message (no cost, no stock count)."""
    lines = [f"*{combo.get('band_label', '')} clearance offer* from {company}", "", combo.get("title", "")]
    for p in combo.get("parts") or []:
        lines.append(f"• {p['qty']:g} × {p['name']}")
    lines += ["", f"Offer price: ₹{combo.get('price', 0):,.0f} + GST (list ₹{combo.get('list_total', 0):,.0f}, "
                  f"you save {combo.get('saving_pct', 0):g}%)", "Ready stock at our Kondapur showroom, while it lasts."]
    return "\n".join(lines)
