"""Studio kits: a ready furniture package for one flat (docs/STUDIO_KITS.md).

A kit is a list of SLOTS (master bed, 3+2 sofa, six-seater dining, three mattresses ...). Each slot has a room, a
quantity, a default product and the products it may be swapped for, and may be optional (accent chairs, a third bed).
Products are referred to by code, from the Virtual Catalogue (MV-0001) or stock, never copied, exactly as moodboards do.

How the two big CRMs do it, and what is taken:
* Dynamics 365 Sales "product bundles": each component required or optional with a quantity; an active bundle is not
  edited in place but copied to a new version.  -> required / optional slots with quantities; Published kits are locked
  and changed through "New version", so a quotation always points at the version it was made from.
* Salesforce Revenue Cloud: a configuration screen with swap choices and a price that updates as options are picked.
  -> each slot's swap list, and `price_card` recomputed for any selection.

Money: the kit's price is its pieces' MADIO prices (`mrp`, before GST) less one kit discount, typed either as a % or as
a target price for the default kit (turned into the same %, so a swap moves the price the way the pieces do). Landing
cost and margin are worked out here only when the caller hands costs in, which server.py does only for people who may
see landing prices. GST stays with the quotation engine.

Pure functions only: no database, no FastAPI. server.py's "Studio kits" block does access and storage."""
from __future__ import annotations

import re
from datetime import date
from typing import Iterable, Optional
from xml.sax.saxutils import escape

FLAT_TYPES = ("1BHK", "2BHK", "3BHK", "4BHK", "Villa")
RANGES = ("Value", "Premium")
STATUSES = ("Draft", "Published", "Retired")
ROOMS = ("Living room", "Dining", "Master bedroom", "Bedroom 2", "Bedroom 3", "Kids' bedroom", "Study", "Balcony")
MAX_SLOTS, MAX_OPTIONS, MAX_QTY = 30, 8, 20
NAME_MAX, LABEL_MAX, ROOM_MAX, NOTE_MAX, DESC_MAX = 120, 60, 40, 300, 1000
MAX_DISCOUNT_PCT = 60.0
DEFAULT_BAND = (500000.0, 700000.0)            # Jags' target for a flat's kit, before GST (Dec 15)
CODE_PREFIX = "KIT"


class KitError(ValueError):
    """A request refused with a message fit to show the person."""


def text(value, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def money(v) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _num(raw, what: str, lo: float, hi: float, *, blank_ok: bool = True) -> Optional[float]:
    if raw is None or raw == "":
        if blank_ok:
            return None
        raise KitError(f"{what} is needed")
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise KitError(f"{what} must be a number")
    if v != v or v < lo or v > hi:
        raise KitError(f"{what} must be between {lo:g} and {hi:g}")
    return round(v, 2)


# ── settings ─────────────────────────────────────────────────────────────────────

def clean_settings(raw: dict | None) -> dict:
    """The company's kit rules. `margin_floor_pct` is the lowest margin a kit may run at after architect commission
    (OC) and delivery; blank = not decided yet, so nothing is flagged against it."""
    raw = raw or {}
    band_min = _num(raw.get("band_min"), "Target band from", 0, 1e8)
    band_max = _num(raw.get("band_max"), "Target band to", 0, 1e8)
    band_min = DEFAULT_BAND[0] if band_min is None else band_min
    band_max = DEFAULT_BAND[1] if band_max is None else band_max
    if band_max and band_min > band_max:
        raise KitError("The target band's lower figure is above its upper figure")
    return {"margin_floor_pct": _num(raw.get("margin_floor_pct"), "Lowest margin %", 0, 90),
            "oc_pct": _num(raw.get("oc_pct"), "Architect commission %", 0, 40) or 0.0,
            "delivery_pct": _num(raw.get("delivery_pct"), "Delivery and installation %", 0, 40) or 0.0,
            "band_min": band_min, "band_max": band_max}


# ── kit fields and slots ─────────────────────────────────────────────────────────

def clean_fields(raw: dict, *, partial: bool) -> dict:
    raw = raw or {}
    has = (lambda k: k in raw) if partial else (lambda k: True)
    out: dict = {}
    if has("name"):
        out["name"] = text(raw.get("name"), NAME_MAX)
        if not out["name"]:
            raise KitError("Give the kit a name")
    if has("flat_type"):
        ft = text(raw.get("flat_type"), 20)
        if ft and ft not in FLAT_TYPES:
            raise KitError("Flat type must be one of " + ", ".join(FLAT_TYPES))
        out["flat_type"] = ft
    if has("range"):
        rg = text(raw.get("range"), 20) or ("" if partial else "Value")
        if rg and rg not in RANGES:
            raise KitError("Range must be Value or Premium")
        if rg or not partial:
            out["range"] = rg or "Value"
    if has("description"):
        out["description"] = str(raw.get("description") or "").strip()[:DESC_MAX]
    if has("discount_pct"):
        out["discount_pct"] = _num(raw.get("discount_pct"), "Kit discount %", 0, MAX_DISCOUNT_PCT) or 0.0
    if has("kit_price"):
        out["kit_price"] = _num(raw.get("kit_price"), "Kit price", 0, 1e8) or 0.0
    for k, what in (("band_min", "Target band from"), ("band_max", "Target band to")):
        if has(k):
            out[k] = _num(raw.get(k), what, 0, 1e8)
    if out.get("band_min") and out.get("band_max") and out["band_min"] > out["band_max"]:
        raise KitError("The target band's lower figure is above its upper figure")
    return out


def clean_slots(rows: Iterable, make_id) -> list:
    """[{id, label, room, qty, optional, default_sku, options[], note}]. A slot keeps its id when it has one (so a
    selection made against it still means the same slot); its default is always the first choice and never repeated
    in `options`."""
    out, seen = [], set()
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        default = text(r.get("default_sku"), 40)
        label = text(r.get("label"), LABEL_MAX)
        if not default and not label:
            continue
        if not default:
            raise KitError(f"Choose a product for “{label}”")
        try:
            qty = float(1 if r.get("qty") in (None, "") else r.get("qty"))
        except (TypeError, ValueError):
            raise KitError(f"{label or default}: quantity must be a whole number")
        if qty != int(qty) or not 1 <= qty <= MAX_QTY:
            raise KitError(f"{label or default}: quantity must be a whole number from 1 to {MAX_QTY}")
        opts = []
        for o in r.get("options") or []:
            o = text(o, 40)
            if o and o != default and o not in opts:
                opts.append(o)
        if len(opts) > MAX_OPTIONS:
            raise KitError(f"{label or default}: at most {MAX_OPTIONS} swap choices")
        sid = text(r.get("id"), 40) or make_id()
        if sid in seen:
            sid = make_id()
        seen.add(sid)
        out.append({"id": sid, "label": label or default, "room": text(r.get("room"), ROOM_MAX) or "Living room",
                    "qty": int(qty), "optional": bool(r.get("optional")), "default_sku": default, "options": opts,
                    "note": text(r.get("note"), NOTE_MAX)})
    if len(out) > MAX_SLOTS:
        raise KitError(f"A kit holds at most {MAX_SLOTS} slots")
    return out


def skus_of(slots: list) -> list:
    out: list = []
    for s in slots or []:
        for sku in [s.get("default_sku"), *(s.get("options") or [])]:
            if sku and sku not in out:
                out.append(sku)
    return out


def room_order(slots: list) -> list:
    """Rooms in the order a kit is read: the usual rooms first, then any others as they first appear."""
    seen = []
    for s in slots or []:
        if s.get("room") and s["room"] not in seen:
            seen.append(s["room"])
    known = [r for r in ROOMS if r in seen]
    return known + [r for r in seen if r not in known]


# ── a selection: which products, which optional slots ────────────────────────────

def choose(slots: list, selections: dict | None = None, exclude: Iterable | None = None) -> list:
    """[(slot, sku)] for one configuration. `selections` {slot id: sku} must name the slot's default or one of its
    swap choices; `exclude` may only leave out optional slots."""
    selections = selections if isinstance(selections, dict) else {}
    exclude = {str(x) for x in (exclude or [])}
    by_id = {s["id"]: s for s in slots or []}
    for sid in selections:
        if sid not in by_id:
            raise KitError("A choice names a slot this kit doesn't have")
    for sid in exclude:
        s = by_id.get(sid)
        if not s:
            raise KitError("A slot to leave out isn't in this kit")
        if not s.get("optional"):
            raise KitError(f"“{s['label']}” is part of every kit and can't be left out")
    out = []
    for s in slots or []:
        if s["id"] in exclude:
            continue
        sku = str(selections.get(s["id"]) or s["default_sku"])
        if sku != s["default_sku"] and sku not in (s.get("options") or []):
            raise KitError(f"“{s['label']}” can't be swapped for {sku}")
        out.append((s, sku))
    return out


def list_total(chosen: list, products: dict) -> float:
    return round(sum(money((products.get(sku) or {}).get("mrp")) * s["qty"] for s, sku in chosen), 2)


def effective_discount(kit: dict, products: dict) -> float:
    """The kit discount as a %. A typed kit price is the price of the DEFAULT kit (every slot, default products) and is
    turned into the % that reaches it; a price above the pieces' own prices gives no discount (lines can't go up)."""
    target = money(kit.get("kit_price"))
    if target > 0:
        base = list_total(choose(kit.get("slots") or []), products)
        if base <= 0:
            return 0.0
        return min(MAX_DISCOUNT_PCT, max(0.0, (1 - target / base) * 100))      # unrounded: the default kit comes to the typed price
    return min(MAX_DISCOUNT_PCT, max(0.0, money(kit.get("discount_pct"))))


def band_of(kit: dict, settings: dict) -> tuple:
    lo = kit.get("band_min") if kit.get("band_min") not in (None, "") else settings.get("band_min", DEFAULT_BAND[0])
    hi = kit.get("band_max") if kit.get("band_max") not in (None, "") else settings.get("band_max", DEFAULT_BAND[1])
    return money(lo), money(hi)


def price_card(kit: dict, chosen: list, products: dict, settings: dict, costs: Optional[dict] = None) -> dict:
    """What one configuration of the kit comes to. `costs` {sku: landing cost} is given only for people who may see
    landing prices; without it the card carries no cost, margin or floor at all.

    Margin is on the selling price (before GST): gross = price − landing cost; net = gross − architect commission −
    delivery and installation, each a % of the price from the company's kit settings."""
    pct = effective_discount(kit, products)
    rows, unpriced, missing = [], [], []
    for s, sku in chosen:
        p = products.get(sku)
        mrp = money((p or {}).get("mrp"))
        if p is None:
            missing.append(sku)
        elif mrp <= 0:
            unpriced.append(sku)
        row = {"slot_id": s["id"], "label": s["label"], "room": s["room"], "qty": s["qty"], "optional": s["optional"],
               "sku": sku, "swapped": sku != s["default_sku"], "name": (p or {}).get("name", "") or sku,
               "unit_price": mrp, "amount": round(mrp * s["qty"], 2)}
        rows.append(row)
    listed = round(sum(r["amount"] for r in rows), 2)
    price = round(listed * (1 - pct / 100), 2)
    lo, hi = band_of(kit, settings)
    band = "within" if lo <= price <= (hi or price) else ("below" if price < lo else "above")
    out = {"rows": rows, "list_total": listed, "discount_pct": round(pct, 2), "discount": round(listed - price, 2),
           "price": price, "pieces": sum(r["qty"] for r in rows), "band": {"min": lo, "max": hi, "status": band},
           "unpriced": unpriced, "missing": missing, "gst_note": "Before GST; GST is added on the quotation."}
    if costs is None:
        return out
    no_cost, cost_total = [], 0.0
    for r in rows:
        c = money(costs.get(r["sku"]))
        if c <= 0:
            no_cost.append(r["sku"])
        r["unit_cost"] = c
        r["cost_amount"] = round(c * r["qty"], 2)
        cost_total += r["cost_amount"]
    cost_total = round(cost_total, 2)
    oc = round(price * money(settings.get("oc_pct")) / 100, 2)
    delivery = round(price * money(settings.get("delivery_pct")) / 100, 2)
    gross = round(price - cost_total, 2)
    net = round(gross - oc - delivery, 2)
    floor = settings.get("margin_floor_pct")
    net_pct = round(net / price * 100, 2) if price > 0 else 0.0
    if no_cost:
        status = "incomplete"
    elif floor in (None, ""):
        status = "not_set"
    else:
        status = "ok" if net_pct >= float(floor) else "below"
    out["margin"] = {"cost": cost_total, "gross": gross, "gross_pct": round(gross / price * 100, 2) if price > 0 else 0.0,
                     "oc_pct": money(settings.get("oc_pct")), "oc": oc,
                     "delivery_pct": money(settings.get("delivery_pct")), "delivery": delivery,
                     "net": net, "net_pct": net_pct, "floor_pct": floor, "status": status, "no_cost": no_cost}
    return out


def strip_cost(card: dict) -> dict:
    out = {k: v for k, v in card.items() if k != "margin"}
    out["rows"] = [{k: v for k, v in r.items() if k not in ("unit_cost", "cost_amount")} for r in card.get("rows") or []]
    return out


# ── kit → quotation ──────────────────────────────────────────────────────────────

def quote_plan(kit: dict, chosen: list, products: dict, discount_pct: float) -> dict:
    """The draft quotation's lines: real quantities, grouped by room (quote line `group`), each line the product's
    MADIO price. With a kit discount each line carries it as its own discount %, so the quotation adds up to the kit
    price and the engine's GST and totals apply as usual; with none the engine prices the line (`price_auto`).
    Nothing is invented: a product with no price is left for sales to price and named in `reasons`."""
    rooms = room_order([s for s, _ in chosen])
    order = {r: i for i, r in enumerate(rooms)}
    lines, reasons, unpriced = [], [], []
    for s, sku in sorted(chosen, key=lambda c: order.get(c[0]["room"], 99)):
        p = products.get(sku) or {}
        parts = [f"{s['label']}: {p.get('name') or sku}" if s["label"] and s["label"] != (p.get("name") or sku)
                 else (p.get("name") or sku)]
        if p.get("dimensions"):
            parts.append(f"Size: {p['dimensions']}")
        if s.get("note"):
            parts.append(s["note"])
        line = {"description": text(" — ".join(parts), 600), "sku": sku, "qty": s["qty"], "version": 1,
                "unit": p.get("unit") or "", "image_url": p.get("image_url") or "", "group": s["room"][:60]}
        if p.get("model_no"):
            line["model_no"] = p["model_no"]
        mrp = money(p.get("mrp"))
        if mrp <= 0:
            unpriced.append(sku)
        elif discount_pct > 0:
            line.update(mrp=mrp, discount_pct=round(discount_pct, 2))
        else:
            line.update(mrp=mrp, price_auto=True)
        lines.append(line)
    if unpriced:
        reasons.append("No catalogue price for " + ", ".join(unpriced) + ": price these lines.")
    return {"lines": lines, "reasons": reasons, "needs_pricing": bool(unpriced)}


# ── versions and codes ───────────────────────────────────────────────────────────

def next_code(existing: Iterable[str]) -> str:
    n = 0
    for code in existing or []:
        m = re.fullmatch(rf"{CODE_PREFIX}-(\d+)", str(code or ""))
        if m:
            n = max(n, int(m.group(1)))
    return f"{CODE_PREFIX}-{n + 1:04d}"


def publish_problems(kit: dict, products: dict, division_of) -> list:
    """Why a kit can't be published (empty list = it can). `division_of(product)` is the quote division of a product."""
    problems = []
    slots = kit.get("slots") or []
    if not slots:
        problems.append("Add at least one slot")
    for sku in skus_of(slots):
        p = products.get(sku)
        if p is None or p.get("status") == "Archived":
            problems.append(f"{sku} is no longer in the catalogue")
        elif division_of(p) != "Furniture":
            problems.append(f"{sku} is a {division_of(p)} product; a kit holds furniture only")
    for s in slots:
        p = products.get(s["default_sku"])
        if p is not None and money(p.get("mrp")) <= 0:
            problems.append(f"{s['default_sku']} ({s['label']}) has no MADIO price")
    return problems


# ── the kit PDF ─────────────────────────────────────────────────────────────────

def render_pdf(*, kit: dict, card: dict, pictures: dict, sizes: dict, options: dict, preset: dict, tenant_id: str,
               office: Optional[dict] = None, include_prices: bool = False, generated_on: Optional[str] = None) -> bytes:
    """A4, MADIO-branded. A navy band with the kit's name, flat type, range, piece count and (when asked) its price,
    then the kit room by room: picture, slot, product, size, quantity, swap choices and, with prices, each line's
    amount. Never a cost, vendor or margin: `card` must already have been through `strip_cost`. `pictures` and
    `sizes` are {sku: data URL / dimensions}; `options` is {slot id: [product names it can be swapped for]}."""
    from io import BytesIO

    import quote_pdf as qpdf
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    if card.get("margin") or any("unit_cost" in r for r in card.get("rows") or []):
        raise ValueError("a kit PDF never carries landing cost or margin")
    font, bold = qpdf._fonts()
    navy, gold, pale = colors.HexColor(qpdf.NAVY), colors.HexColor(qpdf.GOLD), colors.HexColor(qpdf.PALE)
    grey = colors.HexColor("#6B6B6B")
    office = office or {}
    company = preset.get("name") or office.get("name") or "MADIO"
    phone = preset.get("phone") or office.get("phone") or ""
    email = preset.get("email") or office.get("email") or ""
    when = generated_on or date.today().strftime("%d %b %Y")
    e = lambda t: escape(str(t or ""))                                              # noqa: E731
    inr = lambda v: "Rs " + f"{money(v):,.0f}"                                      # noqa: E731
    st = {
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=19, leading=23, textColor=colors.white),
        "price": ParagraphStyle("price", fontName=bold, fontSize=15, leading=19, textColor=gold),
        "sub": ParagraphStyle("sub", fontName=font, fontSize=9.5, leading=12.5, textColor=colors.white),
        "room": ParagraphStyle("room", fontName=bold, fontSize=12, leading=15, textColor=navy, spaceBefore=8,
                               spaceAfter=3),
        "b": ParagraphStyle("b", fontName=font, fontSize=9, leading=12),
        "bb": ParagraphStyle("bb", fontName=bold, fontSize=9.5, leading=12, textColor=navy),
        "s": ParagraphStyle("s", fontName=font, fontSize=8, leading=10.5, textColor=grey),
        "r": ParagraphStyle("r", fontName=font, fontSize=9, leading=12, alignment=2),
        "head": ParagraphStyle("head", fontName=font, fontSize=8.5, leading=11, textColor=grey, alignment=2),
    }
    W, H = A4
    M = 14 * mm
    inner = W - 2 * M
    title = kit.get("name") or "Furniture kit"
    buf = BytesIO()

    def footer(canv, doc):
        canv.saveState()
        canv.setStrokeColor(gold)
        canv.setLineWidth(0.6)
        canv.line(M, 13 * mm, W - M, 13 * mm)
        canv.setFont(font, 7)
        canv.setFillColor(grey)
        canv.drawString(M, 8.5 * mm, " · ".join(x for x in (company, phone, email) if x)[:120])
        canv.drawRightString(W - M, 8.5 * mm, f"{kit.get('code', '')} version {kit.get('version', 1)} · page {doc.page}")
        canv.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=M, rightMargin=M, topMargin=M, bottomMargin=18 * mm,
                            title=f"{title} - {company}", author=company, subject=f"{company} furniture kit",
                            creator=company)
    story = []
    logo = qpdf.logo_path(tenant_id, preset)
    if logo:
        try:
            iw, ih = ImageReader(str(logo)).getSize()
            k = min(48 * mm / iw, 18 * mm / ih)
            left = Image(str(logo), width=iw * k, height=ih * k)
        except Exception:                                                          # noqa: BLE001
            left = Paragraph(f"<b>{e(company)}</b>", st["bb"])
    else:
        left = Paragraph(f"<b>{e(company)}</b>", st["bb"])
    head = Table([[left, Paragraph(e(when), st["head"])]], colWidths=[inner * 0.6, inner * 0.4])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [head, Spacer(1, 6)]
    facts = " · ".join(x for x in (kit.get("flat_type") or "", f"{kit['range']} range" if kit.get("range") else "",
                                    f"{card.get('pieces', 0)} pieces") if x)
    cover = [Paragraph(e(title), st["h1"]), Spacer(1, 3), Paragraph(e(facts), st["sub"])]
    if kit.get("description"):
        cover += [Spacer(1, 5), Paragraph(e(kit["description"]).replace("\n", "<br/>"), st["sub"])]
    if include_prices and card.get("price"):
        cover += [Spacer(1, 8), Paragraph(f"Kit price {e(inr(card['price']))} + GST", st["price"])]
        if card.get("discount", 0) > 0:
            cover.append(Paragraph(f"The same pieces bought one by one: {e(inr(card.get('list_total')))}", st["sub"]))
    band = Table([[cover]], colWidths=[inner])
    band.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), navy), ("LEFTPADDING", (0, 0), (-1, -1), 12),
                              ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("TOPPADDING", (0, 0), (-1, -1), 12),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 12), ("LINEBELOW", (0, 0), (-1, -1), 2.5, gold)]))
    story += [band, Spacer(1, 6)]

    by_room: dict = {}
    for r in card.get("rows") or []:
        by_room.setdefault(r["room"], []).append(r)
    pic_w, pic_h = 34 * mm, 26 * mm
    right_w = 30 * mm if include_prices else 16 * mm
    widths = [pic_w + 6, inner - pic_w - 6 - right_w, right_w]
    for room in room_order([{"room": k} for k in by_room]):
        story.append(Paragraph(e(room), st["room"]))
        data = []
        for r in by_room[room]:
            cell = [Paragraph(e(r["label"]), st["bb"]),
                    Paragraph(f"{e(r.get('name'))} <font color='#6B6B6B'>({e(r['sku'])})</font>", st["b"])]
            if sizes.get(r["sku"]):
                cell.append(Paragraph("Size: " + e(sizes[r["sku"]]), st["s"]))
            if r.get("optional"):
                cell.append(Paragraph("Optional piece", st["s"]))
            alts = options.get(r["slot_id"]) or []
            if alts:
                cell.append(Paragraph("Can be swapped for: " + e(", ".join(alts)), st["s"]))
            right = f"x {r['qty']}"
            if include_prices and r.get("unit_price"):
                right += f"<br/>{e(inr(r['amount']))}"
            pic = qpdf._image(pictures.get(r["sku"]) or "", pic_w, pic_h) or Paragraph("No picture", st["s"])
            data.append([pic, cell, Paragraph(right, st["r"])])
        t = Table(data, colWidths=widths)
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.5, pale),
                               ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                               ("LEFTPADDING", (0, 0), (0, -1), 0)]))
        story.append(t)
    note = ("Prices are before GST. Pieces can be swapped for the choices shown; the price moves with the pieces."
            if include_prices else "Prices on request. Pieces can be swapped for the choices shown.")
    story += [Spacer(1, 10), Paragraph(e(note), st["s"])]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
