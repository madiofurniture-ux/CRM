"""Architect Studio: moodboards (visual product selections) and their branded PDF.

Pure functions only, no database and no FastAPI: server.py's "Architect Studio" block gathers the
records, enforces permissions and calls these. See docs/ARCHITECT_STUDIO.md.

A moodboard is one document. Its items REFER to products by code (`sku`): a virtual-catalogue item
(MV-0001) or a stock item. Nothing is copied into a second product record, so a price, picture or
specification changed in the catalogue shows on every board, and a product can never be duplicated
by being added to a board. Each item also keeps a small snapshot (name, division, category) so a
board still reads when a product is archived.

Money rules, because boards and their PDFs go to architects and customers:
* Only MADIO's own selling price (`mrp`, GST inclusive) can ever appear, and only when the company has
  switched prices on for the Studio and the caller may see prices. Landing cost, vendor name and code,
  markup and margin are not fields of any function here.
* A Doors & Windows selection is a design choice, not an engineering quotation: it is marked so on the
  board and the PDF, and measurements, series, glass and hardware stay with the estimator.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from io import BytesIO
from typing import Optional
from xml.sax.saxutils import escape

import quotation_templates
import studio_catalogue as sc

MAX_ITEMS = 120
NAME_MAX, NOTE_MAX, FIELD_MAX = 120, 600, 60
VARIANT_FIELDS = ("finish", "colour", "material", "size")
BOARD_STATUSES = ("Draft", "Final")
PAGE_SIZE_DEFAULT, PAGE_SIZE_MAX = 24, 48
ESTIMATE_NOTE = ("Indicative selection only. Measurements, series, glass and hardware are confirmed by MADIO's estimator "
                 "before any quotation.")


class StudioError(ValueError):
    """A request the Studio refuses, with a message fit to show the person."""


def text(value, limit: int) -> str:
    return re.sub(r"[ \t]+", " ", str(value or "")).strip()[:limit]


def clean_variant(raw) -> dict:
    """The finish / colour / material / size a person picked for an item. Unknown keys are dropped."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise StudioError("Variant must be a set of choices such as finish and colour.")
    return {k: v for k in VARIANT_FIELDS if (v := text(raw.get(k), FIELD_MAX))}


def dedupe_key(sku: str, variant: dict) -> str:
    """Two items are the same selection when product and every chosen option match."""
    parts = [str(sku).strip().lower()] + [str(variant.get(k, "")).strip().lower() for k in VARIANT_FIELDS]
    return "|".join(parts)


def clean_board_fields(raw: dict, *, partial: bool) -> dict:
    raw = raw or {}
    out: dict = {}
    has = (lambda k: k in raw) if partial else (lambda k: True)
    if has("name"):
        out["name"] = text(raw.get("name"), NAME_MAX)
        if not out["name"]:
            raise StudioError("Give the moodboard a name.")
    if has("notes"):
        out["notes"] = str(raw.get("notes") or "").strip()[:NOTE_MAX * 3]
    if has("status") and "status" in raw:
        if raw["status"] not in BOARD_STATUSES:
            raise StudioError("Status must be Draft or Final.")
        out["status"] = raw["status"]
    return out


def needs_estimate(division: str) -> bool:
    return quotation_templates.division_key(division) == "D&W"


def new_item(item_id: str, product: dict, variant: dict, note: str, user: dict, now: str) -> dict:
    """A board line referring to `product` (a catalogue or stock row)."""
    sku = str(product["sku"])
    return {
        "id": item_id, "sku": sku, "dedupe": dedupe_key(sku, variant),
        "virtual": bool(product.get("virtual")),
        "name": text(product.get("name"), 120), "division": text(product.get("division"), 40),
        "category": text(product.get("category"), 60),
        "variant": variant, "note": text(note, NOTE_MAX),
        "added_at": now, "added_by": user.get("name", ""), "added_by_id": user.get("id", ""),
    }


def thumb_etag(*parts) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:10]


# ── Request Quotation: a board becomes a DRAFT quote ──────────────────────────────

QUOTE_QTY_NOTE = "Quantities are not recorded on a moodboard: every line starts at 1 until sales confirms."
QUOTE_DW_NOTE = ("Doors & Windows selection: sizes, series, glass, hardware and finish are confirmed by the estimator; "
                 "this is not a manufacturing-ready quotation.")


def division_groups(items: list, divisions: dict) -> dict:
    """quote division key -> that division's items. `divisions` maps sku -> the product's live division
    (a withdrawn product falls back to the division the board snapshotted)."""
    out: dict = {}
    for it in items:
        key = quotation_templates.division_key(divisions.get(it["sku"]) or it.get("division"))
        out.setdefault(key, []).append(it)
    return out


def variant_text(variant: dict) -> str:
    return " · ".join(f"{k.capitalize()}: {variant[k]}" for k in VARIANT_FIELDS if (variant or {}).get(k))


def quote_plan(items: list, products: dict, division: str) -> dict:
    """What a draft quote for one division carries, from the board's items and the live catalogue rows.

    Only fields the quote engine already has are filled: the line's description, code, unit, picture and
    list price. A catalogue item with a selling price is flagged `price_auto` so the ENGINE prices it (price
    breaks and GST rules included); this module never computes a rate. Doors & Windows lines get no price,
    size or specification at all. Nothing is invented: what is missing goes in `reasons` for the sales or
    estimating team. Landing cost, vendor and margin are not read."""
    estimator = division == "D&W"
    lines, reasons, notes, unpriced, refs = [], [QUOTE_QTY_NOTE], [], [], []
    for it in items:
        p = products.get(it["sku"]) or {}
        name = it.get("name") or p.get("name") or it["sku"]
        parts = [name]
        if p.get("dimensions"):
            parts.append(f"Size: {p['dimensions']}")
        if variant_text(it.get("variant") or {}):
            parts.append(variant_text(it["variant"]))
        # Catalogue attributes reach the printed line only for Furniture and MAP, and only the ones that describe the
        # product. Doors & Windows details stay off the line (and off `specs`, which the estimator owns): they go to the
        # internal timeline as an unconfirmed reference.
        details = sc.display_pairs(division, p.get("attributes"), it.get("variant"), sc.QUOTE_LINE_KEYS.get(division))
        if details and not estimator:
            parts.append("; ".join(f"{k}: {v}" for k, v in details))
        if estimator:
            ref = sc.display_pairs(division, p.get("attributes"), it.get("variant"))
            if ref:
                refs.append(f"{it['sku']}: " + "; ".join(f"{k}: {v}" for k, v in ref))
        line = {"description": text(" — ".join(parts), 600), "sku": it["sku"], "qty": 1, "version": 1,
                "unit": p.get("unit") or "", "image_url": p.get("image_url") or ""}
        if p.get("model_no"):
            line["model_no"] = p["model_no"]
        mrp = float(p.get("mrp") or 0)
        if estimator:
            pass                                  # the estimator measures and prices it
        elif mrp > 0:
            line.update(mrp=mrp, price_auto=True)
        else:
            unpriced.append(it["sku"])
        if it.get("note"):
            notes.append(f"{it['sku']}: {it['note']}")
        lines.append(line)
    if estimator:
        reasons.append(QUOTE_DW_NOTE)
    if unpriced:
        reasons.append("No catalogue price for " + ", ".join(unpriced) + ": price these lines.")
    return {"lines": lines, "reasons": reasons, "notes": notes, "reference": refs, "needs_estimator": estimator,
            "needs_pricing": bool(unpriced) or estimator}


# ── product shaping ───────────────────────────────────────────────────────────

def card(p: dict, *, price_ok: bool, thumb: str = "") -> dict:
    """The fields of a product card: nothing private is ever copied across."""
    out = {
        "sku": p.get("sku", ""), "name": p.get("name", ""), "subtitle": p.get("subtitle", ""),
        "division": p.get("division", ""), "category": p.get("category", ""),
        "dimensions": p.get("dimensions", ""), "virtual": bool(p.get("virtual")),
        "thumb": thumb, "needs_estimate": needs_estimate(p.get("division", "")),
    }
    if price_ok and p.get("mrp"):
        out["price"] = float(p["mrp"])
        out["unit"] = p.get("unit") or ""
    return out


def detail(p: dict, images: list, *, price_ok: bool) -> dict:
    out = card(p, price_ok=price_ok, thumb=images[0] if images else "")
    out.update({
        "description": p.get("description", ""), "features": list(p.get("features") or []),
        "lead_time": p.get("lead_time", ""), "moq": p.get("moq", ""), "images": images,
        "model_no": p.get("model_no", ""),
    })
    return out


# ── the branded PDF ──────────────────────────────────────────────────────────

def render_pdf(*, board: dict, items: list, preset: dict, tenant_id: str, office: Optional[dict] = None,
               include_prices: bool = False, customer_line: str = "", project_line: str = "",
               generated_on: Optional[str] = None) -> bytes:
    """items: [{sku, name, division, category, dimensions, features[], variant{}, note, price?, image (data URL), missing}].

    Four selections a page in two columns, each picture fitted (never stretched) in its box. Page
    numbers read "n of N". Only fields handed in are printed."""
    import catalogue_pdf as cpdf
    import quote_pdf as qpdf
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph

    font, bold = qpdf._fonts()
    navy, gold, pale = colors.HexColor(qpdf.NAVY), colors.HexColor(qpdf.GOLD), colors.HexColor(qpdf.PALE)
    grey, ink = colors.HexColor("#6B6B6B"), colors.HexColor("#20213D")
    office = office or {}
    company = preset.get("name") or office.get("name") or "MADIO"
    phone = preset.get("phone") or office.get("phone") or ""
    address = office.get("address") if office.get("address") and office.get("address") != "Hyderabad, Telangana" \
        else preset.get("address", "")
    email = preset.get("email") or office.get("email") or ""
    when = generated_on or date.today().strftime("%d %b %Y")
    title = board.get("name") or "Moodboard"
    rev = int(board.get("revision") or 1)
    e = lambda t: escape(str(t or ""))                                          # noqa: E731
    W, H = A4
    M = 14 * mm
    per_page = 4
    pages_total = 1 + max(1, -(-len(items) // per_page))
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(f"{title} - {company}")
    c.setAuthor(company)
    c.setSubject(f"{company} architect selection")
    c.setCreator(company)
    logo = qpdf.logo_path(tenant_id, preset)

    def para(t, size=9, leading=None, face=None, colour=ink, align=0):
        return Paragraph(t, ParagraphStyle("p", fontName=face or font, fontSize=size, leading=leading or size * 1.3,
                                           textColor=colour, alignment=align))

    def put(p, x, top, w, max_h=None) -> float:
        _, h = p.wrapOn(c, w, H)
        if max_h is not None and h > max_h:
            return 0
        p.drawOn(c, x, top - h)
        return h

    def draw_logo(x, y, h, centre=False) -> None:
        if logo:
            from reportlab.lib.utils import ImageReader
            r = ImageReader(str(logo))
            iw, ih = r.getSize()
            w = min(iw * h / ih, W - 2 * M)           # keep the logo's own proportions
            hh = ih * w / iw
            c.drawImage(r, (W - w) / 2 if centre else x, y, width=w, height=hh, mask="auto")
        else:
            c.setFont(bold, h * 0.6)
            c.setFillColor(navy)
            (c.drawCentredString(W / 2, y + h * 0.2, company) if centre else c.drawString(x, y + h * 0.2, company))

    def footer(n: int) -> None:
        c.setStrokeColor(gold)
        c.setLineWidth(0.6)
        c.line(M, 13 * mm, W - M, 13 * mm)
        c.setFont(font, 7)
        c.setFillColor(grey)
        c.drawString(M, 8.5 * mm, " · ".join(x for x in (company, phone, email) if x)[:130])
        c.drawRightString(W - M, 8.5 * mm, f"{title[:50]} · revision {rev} · page {n} of {pages_total}")

    # cover
    c.setFillColor(colors.white)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    draw_logo(M, H - 44 * mm, 24 * mm, centre=True)
    c.setStrokeColor(gold)
    c.setLineWidth(1.2)
    c.line(W / 2 - 40 * mm, H - 52 * mm, W / 2 + 40 * mm, H - 52 * mm)
    top = H - 62 * mm
    top -= put(para(f"<b>{e(title)}</b>", 26, 31, bold, navy, TA_CENTER), M, top, W - 2 * M) + 4 * mm
    top -= put(para("Architect selection", 13, 17, font, grey, TA_CENTER), M, top, W - 2 * M) + 8 * mm
    for line in (project_line, customer_line):
        if line:
            top -= put(para(e(line), 12, 16, font, ink, TA_CENTER), M, top, W - 2 * M) + 2 * mm
    top -= put(para(f"{len(items)} selection{'s' if len(items) != 1 else ''} · revision {rev} · {e(when)}",
                    10, 13, font, grey, TA_CENTER), M, top - 2 * mm, W - 2 * M)
    notes = str(board.get("notes") or "").strip()
    if notes:
        c.setFillColor(pale)
        box_h = 48 * mm
        c.rect(M, 52 * mm, W - 2 * M, box_h, stroke=0, fill=1)
        put(para("<b>Notes</b>", 9, 12, bold, navy), M + 5 * mm, 52 * mm + box_h - 4 * mm, W - 2 * M - 10 * mm)
        put(para(e(notes).replace("\n", "<br/>"), 9.5, 13), M + 5 * mm, 52 * mm + box_h - 11 * mm, W - 2 * M - 10 * mm, box_h - 14 * mm)
    c.setFont(font, 8)
    c.setFillColor(grey)
    c.drawCentredString(W / 2, 30 * mm, " · ".join(x for x in (address, phone, email) if x)[:140])
    footer(1)
    c.showPage()

    # selections
    gap = 6 * mm
    cw = (W - 2 * M - gap) / 2
    ch = (H - 2 * M - 22 * mm - gap) / 2
    page = 1
    if not items:
        page += 1
        put(para("This moodboard has no selections yet.", 12, 16, font, grey, TA_CENTER), M, H / 2, W - 2 * M)
        footer(page)
        c.showPage()
    for start in range(0, len(items), per_page):
        page += 1
        c.setFont(bold, 9)
        c.setFillColor(navy)
        c.drawString(M, H - M - 2 * mm, title[:70])
        c.setFont(font, 8)
        c.setFillColor(grey)
        c.drawRightString(W - M, H - M - 2 * mm, company)
        for k, it in enumerate(items[start:start + per_page]):
            col, row = k % 2, k // 2
            x = M + col * (cw + gap)
            y = H - M - 10 * mm - (row + 1) * ch - row * gap
            c.setFillColor(pale)
            c.rect(x, y, cw, ch, stroke=0, fill=1)
            img_h = ch * 0.52
            reader = cpdf._reader(it.get("image", ""))
            if reader:
                cpdf._fit(c, reader, x + 3 * mm, y + ch - img_h - 3 * mm, cw - 6 * mm, img_h)
            else:
                c.setFillColor(colors.white)
                c.rect(x + 3 * mm, y + ch - img_h - 3 * mm, cw - 6 * mm, img_h, stroke=0, fill=1)
                c.setFont(font, 8)
                c.setFillColor(grey)
                c.drawCentredString(x + cw / 2, y + ch - img_h / 2 - 3 * mm,
                                    "Product no longer in the catalogue" if it.get("missing") else "Picture not available")
            ty = y + ch - img_h - 6 * mm
            inner = cw - 8 * mm
            if it.get("caption"):
                c.setFont(font, 6.5)
                c.setFillColor(grey)
                c.drawString(x + 4 * mm, y + ch - img_h - 6.2 * mm, str(it["caption"])[:110])
                ty -= 2.5 * mm
            ty -= put(para(f"<b>{e(it.get('name'))}</b>", 10, 12.5, bold, navy), x + 4 * mm, ty, inner)
            ty -= put(para(e(" · ".join(v for v in (it.get("sku"), it.get("division"), it.get("category")) if v)), 7.5, 10, font, grey),
                      x + 4 * mm, ty - 0.5 * mm, inner) + 1 * mm
            lines = []
            if it.get("dimensions"):
                lines.append(f"Size: {e(it['dimensions'])}")
            v = it.get("variant") or {}
            for lab, key in (("Finish", "finish"), ("Colour", "colour"), ("Material", "material")):
                if v.get(key):
                    lines.append(f"{lab}: {e(v[key])}")
            if v.get("size") and v.get("size") != it.get("dimensions"):
                lines.append(f"Size chosen: {e(v['size'])}")
            if include_prices and it.get("price"):
                lines.append(f"Indicative price: ₹{it['price']:,.0f} incl. GST")
            if lines:
                ty -= put(para("<br/>".join(lines), 8, 10.5), x + 4 * mm, ty - 0.5 * mm, inner, ty - y - 4 * mm) + 1 * mm
            if it.get("note"):
                ty -= put(para(f"<i>{e(it['note'])}</i>", 8, 10.5, font, ink), x + 4 * mm, ty - 0.5 * mm, inner, ty - y - 4 * mm) + 1 * mm
            # product details and documents go last and shrink to what is left, so they can never push a note off the card
            for label, entries, size in (("", it.get("details") or [], 7.5), ("Documents: ", it.get("documents") or [], 7)):
                for n in range(len(entries), 0, -1):
                    body = ("; " if label == "" else ", ").join(str(x) for x in entries[:n])
                    more = "…" if n < len(entries) else ""
                    h = put(para(f"{e(label + body)}{more}", size, size + 2.3, font, grey), x + 4 * mm, ty - 0.5 * mm, inner,
                            ty - y - 7 * mm)
                    if h:
                        ty -= h + 1 * mm
                        break
            if it.get("needs_estimate"):
                c.setFont(font, 6.5)
                c.setFillColor(grey)
                c.drawString(x + 4 * mm, y + 2.5 * mm, "Indicative: dimensions and specification confirmed by MADIO's estimator.")
        footer(page)
        c.showPage()
    c.save()
    return buf.getvalue()
