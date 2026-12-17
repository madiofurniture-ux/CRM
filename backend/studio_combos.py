"""Ready-made flat combos for the Architect Studio (docs/STUDIO_KITS.md, "Flat combos").

A combo is a studio kit made from a TEMPLATE: the usual loose furniture of a 2 or 3 bedroom flat (a 3-seater and a
2-seater sofa, static or recliner, a dining set, a bed per bedroom, one or two accent chairs). `fill` picks each
piece's product from one collection (a supplier's catalogue, e.g. Living Concepts, or the whole furniture catalogue)
so that the combo's price lands inside its band (₹5 to 6 lakh before GST by default), and gives every piece swap
choices of the same kind from the same collection, nearest in price first, so a partner can swap a piece and stay
close to the band. Sofas get both static and recliner swap choices.

How the big CRMs do it, and what is taken:
* Salesforce CPQ "guided selling": a few questions (here: flat type, sofa style, collection) choose the bundle, and
  "option filters" limit each option to a family of products.  -> a template per flat type, a sofa style, and swap
  choices filtered to the same kind of piece in the same collection.
* Dynamics 365 "product families" group products; a bundle is built from a family.  -> the collection is the
  supplier's catalogue the pieces come from.

Pure functions only: no database, no FastAPI. The server hands in products (code, name, category, price) and gets
back kit slots. Landing cost is never looked at here: the pick is on MADIO's selling price."""
from __future__ import annotations

import re
from typing import Iterable, Optional

COMBO_BAND = (500000.0, 600000.0)        # Jags, 16 Dec 2026: "around five to six lakhs", thin margin, for volume
SOFA_STYLES = ("static", "recliner")
MAX_OPTIONS = 8

# kind, room, label, qty, optional, and what the piece should be (seats for sofas and dining, size for beds).
_LIVING = [
    {"key": "sofa3", "kind": "sofa", "room": "Living room", "label": "3-seater sofa", "qty": 1, "seats": 3},
    {"key": "sofa2", "kind": "sofa", "room": "Living room", "label": "2-seater sofa", "qty": 1, "seats": 2},
]
TEMPLATES = {
    "2BHK": {
        "label": "2 bedroom flat", "flat_type": "2BHK",
        "slots": _LIVING + [
            {"key": "chair", "kind": "accent_chair", "room": "Living room", "label": "Accent chair", "qty": 1, "optional": True},
            {"key": "dining", "kind": "dining", "room": "Dining", "label": "Dining set", "qty": 1, "seats": 6},
            {"key": "bed1", "kind": "bed", "room": "Master bedroom", "label": "King bed", "qty": 1, "size": "king"},
            {"key": "bed2", "kind": "bed", "room": "Bedroom 2", "label": "Queen bed", "qty": 1, "size": "queen"},
        ],
    },
    "3BHK": {
        "label": "3 bedroom flat", "flat_type": "3BHK",
        "slots": _LIVING + [
            {"key": "chair", "kind": "accent_chair", "room": "Living room", "label": "Accent chairs", "qty": 2, "optional": True},
            {"key": "dining", "kind": "dining", "room": "Dining", "label": "Dining set", "qty": 1, "seats": 6},
            {"key": "bed1", "kind": "bed", "room": "Master bedroom", "label": "King bed", "qty": 1, "size": "king"},
            {"key": "bed2", "kind": "bed", "room": "Bedroom 2", "label": "Queen bed", "qty": 1, "size": "queen"},
            {"key": "bed3", "kind": "bed", "room": "Bedroom 3", "label": "Queen bed", "qty": 1, "size": "queen"},
        ],
    },
}
KIND_NAMES = {"sofa": "sofa", "bed": "bed", "dining": "dining set", "accent_chair": "accent chair"}


class ComboError(ValueError):
    """A request refused with a message fit to show the person."""


def _money(v) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


# ── what a product is ───────────────────────────────────────────────────────────

_WORD = lambda *ws: re.compile(r"\b(?:" + "|".join(ws) + r")\b", re.I)          # noqa: E731
_RECLINER = _WORD(r"recliners?", r"reclining", r"motion sofa", r"power recline")
_SOFA = _WORD(r"sofas?", r"couch(?:es)?", r"sectionals?", r"loveseats?", r"settees?", r"chesterfield", r"l[- ]?shape(?:d)?")
_SOFA_SET = re.compile(r"\b3\s*\+\s*[12]\b|\bsofa\s+set\b|\bset\s+of\s+sofas\b", re.I)
_BED = _WORD(r"beds?", r"cots?", r"bedstead", r"four[- ]poster")
_NOT_BED = _WORD(r"bed\s*side", r"bedside", r"sofa[- ]cum[- ]bed", r"sofa\s*beds?", r"bed\s*sheets?", r"bed\s*linen",
                 r"bed\s*spreads?", r"bed\s*back", r"bed\s*bench", r"day\s*beds?", r"bunk", r"bedroom set")
_DINING = _WORD(r"dining", r"dinette")
_DINING_PART = _WORD(r"chairs?", r"benche?s?", r"stools?", r"sideboards?", r"crockery", r"buffet", r"trolley")
_DINING_WHOLE = _WORD(r"tables?", r"sets?", r"[2-8]\s*[- ]?seat(?:er|s)?", r"suite")
_ACCENT = _WORD(r"accent\s+chairs?", r"lounge\s+chairs?", r"arm\s*chairs?", r"wing\s*chairs?", r"occasional\s+chairs?",
                r"club\s+chairs?", r"lounger", r"accent", r"slipper\s+chairs?", r"rocking\s+chairs?", r"single\s+seater")
_NOT_ACCENT = _WORD(r"office", r"study\s+chairs?", r"dining", r"bar\s+(?:chairs?|stools?)", r"gaming", r"kids?")
_KING = _WORD(r"king(?:\s*size)?", r"72\s*[x×]\s*78", r"76\s*[x×]\s*80", r"6\s*[x×]\s*6(?:\.5)?")
_QUEEN = _WORD(r"queen(?:\s*size)?", r"60\s*[x×]\s*78", r"60\s*[x×]\s*80", r"5\s*[x×]\s*6(?:\.5)?")
_SEATS = re.compile(r"\b([1-8])\s*[- ]?(?:seat(?:er|s)?|str|s)\b", re.I)


def _text(p: dict) -> str:
    return " ".join(str(p.get(k) or "") for k in ("name", "category", "subtitle"))


def classify(p: dict) -> Optional[dict]:
    """{kind, recliner, seats, set, size} for a furniture product, or None when it is none of a combo's kinds.
    Read from the product's own name, category and subtitle (MADIO's words), never the supplier's."""
    t = _text(p)
    seats_m = _SEATS.search(t)
    chairs_m = re.search(r"\b([2-8])\s*chairs?\b", t, re.I)
    seats = int(seats_m.group(1)) if seats_m else (int(chairs_m.group(1)) if chairs_m else None)
    recliner = bool(_RECLINER.search(t))
    name = str(p.get("name") or "")
    dining_name = _DINING.search(name) or (_DINING.search(t) and _DINING_WHOLE.search(name))
    if dining_name and not _DINING_PART.search(re.sub(r"\b[2-8]\s*chairs?\b", "", name, flags=re.I)):
        return {"kind": "dining", "seats": seats, "recliner": False, "set": False, "size": ""}
    if (_SOFA.search(t) or recliner) and not _BED.search(re.sub(r"sofa[- ]cum[- ]bed|sofa\s*beds?", "", t, flags=re.I)):
        is_set = bool(_SOFA_SET.search(t))
        if recliner and seats == 1 and not _SOFA.search(t):
            return {"kind": "accent_chair", "seats": 1, "recliner": True, "set": False, "size": ""}
        return {"kind": "sofa", "seats": seats, "recliner": recliner, "set": is_set, "size": ""}
    if _BED.search(t) and not _NOT_BED.search(t):
        size = "king" if _KING.search(t) else ("queen" if _QUEEN.search(t) else "")
        return {"kind": "bed", "seats": None, "recliner": False, "set": False, "size": size}
    if _ACCENT.search(t) and not _NOT_ACCENT.search(t):
        return {"kind": "accent_chair", "seats": 1, "recliner": recliner, "set": False, "size": ""}
    return None


# ── which products fit a piece ─────────────────────────────────────────────────

def _fits(slot: dict, c: dict, style: str) -> int:
    """How well a classified product fits a template piece: 3 = exactly, 2 = close, 1 = the right kind only."""
    if c["kind"] != slot["kind"]:
        return 0
    score = 1
    if slot["kind"] == "sofa":
        want_rec = style == "recliner"
        if c["recliner"] == want_rec:
            score += 1
        if c["seats"] == slot.get("seats") or (slot.get("seats") == 3 and c["set"]):
            score += 1
    elif slot["kind"] == "bed":
        if c["size"] == slot.get("size"):
            score += 2
        elif not c["size"]:
            score += 1
    elif slot["kind"] == "dining":
        if c["seats"] == slot.get("seats"):
            score += 2
        elif c["seats"] in (None, 4, 8):
            score += 1
    else:
        score += 2
    return score


def candidates(slot: dict, pool: list, style: str) -> tuple:
    """(products that fit the piece best, every product of the piece's kind) — each a list of products with a
    MADIO price. The best group is the highest fit score present."""
    scored = [(_fits(slot, p["_c"], style), p) for p in pool if p.get("_c") and _money(p.get("mrp")) > 0]
    scored = [(s, p) for s, p in scored if s > 0]
    if not scored:
        return [], []
    best = max(s for s, _ in scored)
    return [p for s, p in scored if s == best], [p for _, p in scored]


# ── filling a template ─────────────────────────────────────────────────────────

def _pick_defaults(lists: list, target: float, qty: list) -> list:
    """Index into each slot's price-sorted list so the total comes closest to `target`. Starts every slot at its
    middle product, then moves one slot one step at a time while that brings the total nearer."""
    idx = [len(l) // 2 for l in lists]
    total = lambda: sum(_money(l[i]["mrp"]) * q for l, i, q in zip(lists, idx, qty))     # noqa: E731
    for _ in range(400):
        now = abs(total() - target)
        best = None
        for n, l in enumerate(lists):
            for step in (-1, 1):
                j = idx[n] + step
                if 0 <= j < len(l):
                    idx[n] = j
                    gap = abs(total() - target)
                    idx[n] -= step
                    if gap < now - 0.5 and (best is None or gap < best[0]):
                        best = (gap, n, j)
        if best is None:
            break
        idx[best[1]] = best[2]
    return idx


def fill(template_key: str, pool: Iterable[dict], *, style: str = "static", band: tuple = COMBO_BAND,
         make_id=None, name: str = "", range_: str = "", prefer: Optional[set] = None, prefer_label: str = "") -> dict:
    """A draft kit's fields and slots from a template and a collection of products.

    `pool` is the collection's furniture: dicts with sku, name, category, subtitle and mrp (MADIO's price before
    GST). Returns {fields, slots, gaps, notes, total}: `gaps` names the template pieces no product in the collection
    fits (left out of the kit, to be added by hand), `notes` names pieces filled with a near fit (a bed of unknown
    size, a static sofa where a recliner was asked for).

    `prefer` (skus, e.g. one supplier's collection) is taken first: a piece is filled from it whenever it has a
    product that fits the piece as well as any other does, and from the rest of `pool` otherwise (said in `notes`,
    by `prefer_label`).
    Swap choices list the preferred products first."""
    tpl = TEMPLATES.get(str(template_key or ""))
    if not tpl:
        raise ComboError("Choose a 2BHK or 3BHK combo")
    style = str(style or "static").lower()
    if style not in SOFA_STYLES:
        raise ComboError("Sofa style must be static or recliner")
    lo, hi = _money(band[0]), _money(band[1])
    if lo <= 0 or hi < lo:
        raise ComboError("The combo's price band must run from a lower to a higher figure")
    make_id = make_id or (lambda: "")
    prods = []
    for p in pool or []:
        if not isinstance(p, dict) or not p.get("sku"):
            continue
        c = classify(p)
        if c:
            prods.append({**p, "_c": c})

    prefer = set(prefer or ())
    mine = [p for p in prods if p["sku"] in prefer] if prefer else []
    from_rest: list = []
    picked, gaps, notes = [], [], []
    for slot in tpl["slots"]:
        best, every = candidates(slot, prods, style)
        own_best, own_every = candidates(slot, mine, style) if mine else ([], [])
        # the preferred collection fills the piece when it fits as well as anything else does (its 3-seater never
        # stands in for a 2-seater the rest of the furniture has)
        if own_best and _fits(slot, own_best[0]["_c"], style) >= _fits(slot, best[0]["_c"], style):
            best, every = own_best, own_every + [p for p in every if p["sku"] not in prefer]
        elif best and prefer:
            from_rest.append(slot["label"])
        if not best:
            gaps.append(f"{slot['label']}: no {KIND_NAMES[slot['kind']]} in this collection")
            continue
        if slot["kind"] == "sofa" and style == "recliner" and not any(p["_c"]["recliner"] for p in best):
            notes.append(f"{slot['label']}: no recliner in this collection, so a static sofa is used")
        if slot["kind"] == "bed" and not any(p["_c"]["size"] == slot.get("size") for p in best):
            notes.append(f"{slot['label']}: no bed marked {slot['size']} size, so check the size")
        picked.append((slot, sorted(best, key=lambda p: (_money(p["mrp"]), p["sku"])), every))

    # A 3+2 sofa SET in the 3-seater's place already holds the 2-seater.
    target = (lo + hi) / 2
    required = [(s, b, e) for s, b, e in picked if not s.get("optional")]
    idx = _pick_defaults([b for _, b, _ in required], target, [s["qty"] for s, _, _ in required]) if required else []
    chosen = {s["key"]: b[i] for (s, b, _), i in zip(required, idx)}
    for s, b, _ in picked:
        if s.get("optional"):
            chosen[s["key"]] = b[0] if len(b) < 3 else b[len(b) // 3]     # an accent chair from the lower third
    if chosen.get("sofa3") and chosen["sofa3"]["_c"]["set"] and "sofa2" in chosen:
        chosen.pop("sofa2")
        notes.append("2-seater sofa: the 3-seater chosen is a sofa set, so it is left out")
        picked = [x for x in picked if x[0]["key"] != "sofa2"]
        # the set took both places: settle the rest of the kit again around it
        required = [(s, b, e) for s, b, e in picked if not s.get("optional")]
        rest = [(s, b, e) for s, b, e in required if s["key"] != "sofa3"]
        fixed = _money(chosen["sofa3"]["mrp"]) * 1
        if rest:
            ri = _pick_defaults([b for _, b, _ in rest], target - fixed, [s["qty"] for s, _, _ in rest])
            for (s, b, _), i in zip(rest, ri):
                chosen[s["key"]] = b[i]

    slots, total = [], 0.0
    for s, best, every in picked:
        d = chosen.get(s["key"])
        if not d:
            continue
        price = _money(d["mrp"])
        others = [p for p in every if p["sku"] != d["sku"]]
        if s["key"] == "sofa2":                         # a 3+2 set is never a 2-seater's swap
            others = [p for p in others if not p["_c"]["set"]]
        elif s["key"] == "sofa3":                       # a set swaps only for a set (it takes the 2-seater's place too)
            others = [p for p in others if bool(p["_c"]["set"]) == bool(d["_c"]["set"])]
        if s["kind"] == "sofa":                         # same seats (or unknown) first, either style, nearest price
            rank = lambda p: 0 if p["_c"]["seats"] in (s.get("seats"), None) or p["_c"]["set"] else 1  # noqa: E731
        else:
            rank = lambda p: -_fits(s, p["_c"], style)  # noqa: E731
        others.sort(key=lambda p: (p["sku"] not in prefer if prefer else False, rank(p), abs(_money(p["mrp"]) - price), p["sku"]))
        options = []
        for p in others:
            if p["sku"] not in options:
                options.append(p["sku"])
            if len(options) >= MAX_OPTIONS:
                break
        slots.append({"id": make_id(), "label": s["label"], "room": s["room"], "qty": s["qty"],
                      "optional": bool(s.get("optional")), "default_sku": d["sku"], "options": options, "note": ""})
        if not s.get("optional"):
            total += price * s["qty"]
    if from_rest:
        who = prefer_label or "the chosen collection"
        notes.append(f"{', '.join(from_rest)}: no close fit in {who}, so taken from the rest of the furniture")
    total = round(total, 2)
    status = "within" if lo <= total <= hi else ("below" if total < lo else "above")
    if not slots:
        raise ComboError("No sofas, beds, dining sets or accent chairs with a MADIO price were found in this collection")
    label = {"static": "static sofas", "recliner": "recliner sofas"}[style]
    fields = {"name": (name or f"{tpl['flat_type']} combo, {label}")[:120], "flat_type": tpl["flat_type"],
              "range": range_ if range_ in ("Value", "Premium") else ("Premium" if style == "recliner" else "Value"),
              "description": (f"Ready furniture for a {tpl['label']}: sofas, dining, a bed for each bedroom and "
                              f"{'two accent chairs' if tpl['flat_type'] == '3BHK' else 'an accent chair'}. "
                              "Pieces can be swapped for others in the same collection."),
              "band_min": lo, "band_max": hi, "discount_pct": 0.0, "kit_price": 0.0}
    return {"fields": fields, "slots": slots, "gaps": gaps, "notes": notes, "total": total,
            "band": {"min": lo, "max": hi, "status": status}}


# ── combos that build themselves ────────────────────────────────────────────────
# The four combos the CRM keeps ready on its own (docs/STUDIO_KITS.md "Combos that build themselves").
AUTO_PLANS = (("2BHK-static", "2BHK", "static"), ("2BHK-recliner", "2BHK", "recliner"),
              ("3BHK-static", "3BHK", "static"), ("3BHK-recliner", "3BHK", "recliner"))
# Jags, 16 Dec 2026: "It should also consider the LC collection I shared . Vendor registration name for LC is
# Kraft international VE36". The supplier the combos prefer when no collection has been chosen.
AUTO_VENDOR_WORDS = ("ve36", "kraft")


def match_collection(vendors: Iterable[dict], words: Iterable[str] = AUTO_VENDOR_WORDS) -> Optional[dict]:
    """The vendor whose code or name holds one of `words` (an exact code first), or None."""
    words = [w.lower() for w in words if w]
    rows = [v for v in vendors or [] if isinstance(v, dict) and v.get("id")]
    for v in rows:
        if str(v.get("code") or "").strip().lower() in words:
            return v
    for w in words:
        for v in rows:
            if w in f"{v.get('code') or ''} {v.get('name') or ''}".lower():
                return v
    return None


def fingerprint(pool: Iterable[dict], prefer: Iterable[str] = ()) -> str:
    """A short digest of the products and prices a build reads, so an unchanged catalogue is not rebuilt."""
    import hashlib
    rows = sorted(f"{p.get('sku')}|{_money(p.get('mrp'))}|{p.get('name') or ''}|{p.get('category') or ''}"
                  for p in pool or [] if isinstance(p, dict))
    h = hashlib.sha1("\n".join(rows).encode())
    h.update(("|".join(sorted(str(s) for s in prefer or ()))).encode())
    return h.hexdigest()[:16]


def template_list() -> list:
    return [{"key": k, "label": t["label"], "flat_type": t["flat_type"],
             "pieces": [{"label": s["label"], "room": s["room"], "qty": s["qty"], "optional": bool(s.get("optional"))}
                        for s in t["slots"]]}
            for k, t in TEMPLATES.items()]


# ── swaps and the band ──────────────────────────────────────────────────────────

def swap_effects(card: dict, slots: list, products: dict) -> dict:
    """For each piece with swap choices: what the kit would cost with each choice instead, and whether it would stay
    inside the band. Built from a price card (prices only, never cost), so anyone who sees prices may have it.
    {slot id: [{sku, name, delta, price, band}]}"""
    pct = _money(card.get("discount_pct"))
    lo, hi = _money((card.get("band") or {}).get("min")), _money((card.get("band") or {}).get("max"))
    rows = {r["slot_id"]: r for r in card.get("rows") or []}
    base = _money(card.get("price"))
    out: dict = {}
    for s in slots or []:
        row = rows.get(s["id"])
        if not row:
            continue
        choices = [s["default_sku"], *(s.get("options") or [])]
        effects = []
        for sku in choices:
            if sku == row["sku"]:
                continue
            p = products.get(sku)
            mrp = _money((p or {}).get("mrp"))
            if p is None or mrp <= 0:
                continue
            delta = round((mrp - _money(row["unit_price"])) * s["qty"] * (1 - pct / 100), 2)
            price = round(base + delta, 2)
            effects.append({"sku": sku, "name": (p or {}).get("name") or sku, "delta": delta, "price": price,
                            "band": "within" if lo <= price <= (hi or price) else ("below" if price < lo else "above")})
        if effects:
            out[s["id"]] = effects
    return out
