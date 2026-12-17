"""MADIO-branded product catalogue (PDF) made from virtual-inventory items,
for customers and architects.

A cover (division logo, title, a mosaic of the first products), two products
a page (picture, MADIO code, name, specification, MADIO's own description
and, when chosen, the price) and a back page with the showroom's address and
how to order. Only MADIO's details are ever printed: items carry MADIO codes,
and the vendor's name, code and landing price are never handed in.

Pure rendering (ReportLab, the quotation PDF's fonts and brand presets);
server.py's "Vendor catalogues & virtual inventory" block gathers the items.
See docs/VENDOR_CATALOGUES.md.
"""
from __future__ import annotations

import base64
import re
from datetime import date
from io import BytesIO
from typing import Optional
from xml.sax.saxutils import escape

import quotation_templates as qtpl
import quote_pdf as qpdf

MAX_ITEMS = 200
DEFAULT_NOTE = ("Prices in ₹ are before GST (added at the applicable rate) and are subject to change without notice. Transport and "
                "installation are extra unless stated. Pictures are indicative; finishes may vary slightly.")


# Master Data units as a customer reads them ("per piece", not "per pcs").
UNIT_WORDS = {"pcs": "piece", "pc": "piece", "nos": "piece", "no": "piece", "sqft": "sq. ft", "sft": "sq. ft",
              "rft": "running ft", "sqm": "sq. m", "ltr": "litre", "l": "litre"}


def unit_word(unit: str) -> str:
    u = str(unit or "").strip()
    return UNIT_WORDS.get(u.lower(), u) or "piece"


def _reader(src: str):
    from reportlab.lib.utils import ImageReader

    m = re.match(r"data:image/[a-z+.-]+;base64,(.+)$", str(src or ""), re.S)
    if not m:
        return None
    try:
        r = ImageReader(BytesIO(base64.b64decode(m.group(1))))
        r.getSize()
        return r
    except Exception:
        return None


def _fit(c, reader, x: float, y: float, w: float, h: float) -> tuple:
    """Draw a picture as large as fits in the box, centred; returns where it went (x, y, w, h)."""
    iw, ih = reader.getSize()
    s = min(w / iw, h / ih)
    dw, dh = iw * s, ih * s
    c.drawImage(reader, x + (w - dw) / 2, y + (h - dh) / 2, width=dw, height=dh, mask="auto")
    return x + (w - dw) / 2, y + (h - dh) / 2, dw, dh


def _month(valid_from: str) -> str:
    m = re.match(r"(\d{4})-(\d{2})", str(valid_from or ""))
    d = date(int(m.group(1)), int(m.group(2)), 1) if m else date.today()
    return d.strftime("%B %Y")


WATERMARK_OPACITY = 0.28


def _watermark_reader(logo):
    """The logo made faint (its alpha scaled down) for stamping over pictures; None without a readable logo."""
    if not logo:
        return None
    try:
        from PIL import Image
        from reportlab.lib.utils import ImageReader

        im = Image.open(str(logo)).convert("RGBA")
        alpha = im.getchannel("A").point(lambda a: int(a * WATERMARK_OPACITY))
        im.putalpha(alpha)
        buf = BytesIO()
        im.save(buf, "PNG")
        buf.seek(0)
        return ImageReader(buf)
    except Exception:
        return None


def brand(preset: dict, office: Optional[dict] = None) -> tuple:
    """(company, address, phone) as the catalogue prints them."""
    office = office or {}
    company = preset.get("name") or office.get("name") or "MADIO"
    address = office.get("address") if office.get("address") and office.get("address") != "Hyderabad, Telangana" \
        else preset.get("address", "")
    return company, address or "", preset.get("phone") or office.get("phone") or ""


_INTRO_RANGE = {
    "Furniture": "furniture for living rooms, dining rooms, bedrooms and workspaces, chosen for how it looks, how it "
                 "feels and how long it lasts",
    "MAP": "textures, finishes and paints for walls and surfaces, applied by our own trained teams",
    "D&W": "doors and windows made to the size of each opening, in the profiles, glass and finishes you choose",
}


def default_intro(company: str, address: str = "", division: str = "", stock: bool = False) -> str:
    """A short "About us" for the page after the cover, in the company's own name and division. Staff can edit it
    before making the catalogue; it makes no claim (years, awards, numbers) the company has not made itself."""
    company = str(company or "").strip() or "Our company"
    key = qtpl.division_key(division) if division else ""
    offer = _INTRO_RANGE.get(key, "products for homes and workplaces, chosen for how they look and how long they last")
    where = " Visit our showroom to see them for yourself." if str(address or "").strip() else ""
    stock_line = (" Some pieces are ready in our store today; others are on their way to us and can be booked now."
                  if stock else "")
    return (f"{company} brings together {offer}.\n\n"
            f"Every product in this catalogue carries our own code and price, so you can ask for it by name.{stock_line}"
            f"{where}\n\n"
            "Our team will help you with sizes, finishes and delivery, and confirm availability and price on your "
            "quotation.")


INTRO_MAX = 1500


def clean_intro(text) -> str:
    """Staff's own introduction: plain text, at most INTRO_MAX characters, blank lines between paragraphs kept."""
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in str(text or "").replace("\r", "").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()[:INTRO_MAX]


LAYOUTS = ("products", "swatches")   # two products a page | a shade card, twelve a page
SWATCH_COLS, SWATCH_ROWS = 3, 4


def common_features(items: list) -> list:
    """Specification lines every item shares (a shade card's coverage, pack
    sizes, …), in the first item's order."""
    lists = [i.get("features") or [] for i in items if i]
    if not lists:
        return []
    return [f for f in lists[0] if all(f in other for other in lists[1:])]


def render(*, title: str, items: list, preset: dict, tenant_id: str, office: Optional[dict] = None,
           subtitle: str = "", show_prices: bool = True, valid_from: str = "", note: str = "",
           layout: str = "products", steps: Optional[list] = None, count_line: str = "",
           intro: str = "", watermark: bool = True, summary: Optional[list] = None) -> bytes:
    """items: [{code, name, subtitle, category, features[], description,
    price, unit, images[data URL], badge?}] — MADIO's fields only. layout
    "swatches" prints a shade card: twelve to a page, with the
    specification they share printed once. An item's optional `badge`
    {text, detail, tone: stock | incoming} is printed over its picture (the
    stock & incoming catalogue, stock_catalogue.py); `steps` replaces the
    back page's "How to order" lines and `count_line` the cover's product
    count. `intro` (a few short paragraphs, blank lines between them) is
    printed on the first page under the title, with `summary` (a few short
    lines about what is in the catalogue: what is ready, what is arriving,
    the kinds of products) in a box below it; with either one the first page
    carries no product pictures, so the catalogue opens with the company and
    the stock and the pictures follow. With neither, the cover shows the
    first pictures. `watermark` puts the company's logo, faint, over every
    product picture."""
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
    company, address, phone = brand(preset, office)
    items = [i for i in items if i][:MAX_ITEMS]
    e = lambda t: escape(str(t or ""))  # noqa: E731

    W, H = A4
    M = 14 * mm
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(title or "Catalogue")
    c.setAuthor(company)
    c.setSubject(f"{company} product catalogue")
    c.setCreator(company)
    logo = qpdf.logo_path(tenant_id, preset)

    def para(text, size=9, leading=None, face=None, colour=ink, align=0):
        return Paragraph(text, ParagraphStyle("p", fontName=face or font, fontSize=size,
                                              leading=leading or size * 1.3, textColor=colour, alignment=align))

    def put(p, x, top, w) -> float:
        _, h = p.wrapOn(c, w, H)
        p.drawOn(c, x, top - h)
        return h

    def draw_logo(x, y, h, centre=False) -> None:
        if logo:
            from reportlab.lib.utils import ImageReader
            r = ImageReader(str(logo))
            iw, ih = r.getSize()
            w = min(iw * h / ih, W - 2 * M)
            h2 = ih * w / iw
            c.drawImage(r, (W - w) / 2 if centre else x, y, width=w, height=h2, mask="auto")
        else:
            c.setFont(bold, h * 0.6)
            c.setFillColor(navy)
            (c.drawCentredString(W / 2, y + h * 0.2, company) if centre else c.drawString(x, y + h * 0.2, company))

    mark = _watermark_reader(logo) if watermark else None
    mark_text = (company.split() or ["MADIO"])[0].upper()[:20]

    def stamp(x, y, w, h) -> None:
        """The company's logo, faint, across the middle of a picture box (its own name, when it has no logo)."""
        if not watermark or w < 20 or h < 20:
            return
        if mark is not None:
            iw, ih = mark.getSize()
            sw = min(w * 0.62, h * 0.62 * iw / ih)
            sh = sw * ih / iw
            c.drawImage(mark, x + (w - sw) / 2, y + (h - sh) / 2, width=sw, height=sh, mask="auto")
            return
        c.saveState()
        c.setFillColor(colors.HexColor("#FFFFFF"))
        c.setFillAlpha(0.35)
        size = max(8.0, min(w, h) * 0.16)
        c.setFont(bold, size)
        c.translate(x + w / 2, y + h / 2)
        c.rotate(30)
        c.drawCentredString(0, -size / 3, mark_text)
        c.restoreState()

    def footer(n: int) -> None:
        c.setStrokeColor(gold)
        c.setLineWidth(0.6)
        c.line(M, 13 * mm, W - M, 13 * mm)
        c.setFont(font, 7)
        c.setFillColor(grey)
        c.drawString(M, 8.5 * mm, " · ".join(x for x in (company, phone) if x)[:120])
        c.drawRightString(W - M, 8.5 * mm, f"{title} · page {n}"[:90])

    # ── cover ──
    c.setFillColor(colors.white)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    draw_logo(M, H - 42 * mm, 24 * mm, centre=True)
    c.setStrokeColor(gold)
    c.setLineWidth(1.2)
    c.line(W / 2 - 40 * mm, H - 50 * mm, W / 2 + 40 * mm, H - 50 * mm)
    top = H - 58 * mm
    top -= put(para(f"<b>{e(title)}</b>", 26, 31, bold, navy, TA_CENTER), M, top, W - 2 * M) + 3 * mm
    if subtitle:
        top -= put(para(e(subtitle), 13, 17, font, grey, TA_CENTER), M, top, W - 2 * M) + 2 * mm
    top -= put(para(f"{e(_month(valid_from))} · " + (e(count_line) if count_line else
                    f"{len(items)} product{'s' if len(items) != 1 else ''}"),
                    10, 13, font, grey, TA_CENTER), M, top, W - 2 * M)
    paras = [p.strip() for p in re.split(r"\n\s*\n", str(intro or "")) if p.strip()][:6]
    summary = [str(x).strip()[:160] for x in (summary or []) if str(x or "").strip()][:5]
    if paras or summary:
        # ── the first page introduces the company and the stock; the pictures follow ──
        text_w = W - 2 * M - 20 * mm
        x0 = M + 10 * mm
        top -= 12 * mm
        sum_h = 0.0
        if summary:
            sp = para("<br/>".join(f"•&nbsp;&nbsp;{e(t)}" for t in summary), 10.5, 15.5, font, ink)
            _, sh = sp.wrapOn(c, text_w - 12 * mm, H)
            sum_h = sh + 17 * mm
        floor = 30 * mm + 8 * mm + (sum_h + 6 * mm if summary else 0)
        if paras:
            top -= put(para(f"<b>About {e(company)}</b>", 17, 22, bold, navy), x0, top, text_w) + 2.5 * mm
            c.setStrokeColor(gold)
            c.setLineWidth(1)
            c.line(x0, top, x0 + 30 * mm, top)
            top -= 6 * mm
            for ptxt in paras:
                p = para(e(ptxt).replace("\n", "<br/>"), 10.5, 15.5, font, colors.HexColor("#33344F"))
                _, h = p.wrapOn(c, text_w, H)
                if top - h < floor:
                    break
                p.drawOn(c, x0, top - h)
                top -= h + 4 * mm
        if summary:
            box_top = max(top - 4 * mm, 30 * mm + 8 * mm + sum_h)
            c.setFillColor(colors.HexColor("#F7F3E8"))
            c.roundRect(x0, box_top - sum_h, text_w, sum_h, 2 * mm, stroke=0, fill=1)
            put(para("<b>In this catalogue</b>", 11.5, 15, bold, navy), x0 + 6 * mm, box_top - 5 * mm, text_w)
            sp.drawOn(c, x0 + 6 * mm, box_top - 12 * mm - sh)
    else:
        pics = [r for r in (_reader((i.get("images") or [""])[0]) for i in items[:12]) if r][:4]
        box_top, box_bottom = top - 10 * mm, 42 * mm
        if pics:
            cols = 1 if len(pics) == 1 else 2
            rows = 1 if len(pics) <= 2 else 2
            gap = 5 * mm
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            ch = (box_top - box_bottom - gap * (rows - 1)) / rows
            for k, r in enumerate(pics):
                col, row = k % cols, k // cols
                x, y = M + col * (cw + gap), box_top - (row + 1) * ch - row * gap
                c.setFillColor(pale)
                c.rect(x, y, cw, ch, stroke=0, fill=1)
                if layout == "swatches":                    # textures fill their tile
                    iw, ih = r.getSize()
                    sc = max(cw / iw, ch / ih)
                    c.saveState()
                    clip = c.beginPath()
                    clip.rect(x, y, cw, ch)
                    c.clipPath(clip, stroke=0, fill=0)
                    c.drawImage(r, x + (cw - iw * sc) / 2, y + (ch - ih * sc) / 2, width=iw * sc, height=ih * sc, mask="auto")
                    c.restoreState()
                    stamp(x, y, cw, ch)
                else:
                    stamp(*_fit(c, r, x + 4 * mm, y + 4 * mm, cw - 8 * mm, ch - 8 * mm))
    c.setFillColor(navy)
    c.rect(0, 0, W, 30 * mm, stroke=0, fill=1)
    strip = [x for x in (preset.get("tagline"), address, phone) if x]
    y = 30 * mm - 9 * mm
    for k, line in enumerate(strip[:3]):
        c.setFont(bold if k == 0 else font, 10 if k == 0 else 8)
        c.setFillColor(colors.HexColor("#E9D9A6") if k == 0 else colors.white)
        c.drawCentredString(W / 2, y, str(line)[:140])
        y -= 6 * mm
    c.showPage()

    def page_head() -> None:
        draw_logo(M, H - 16 * mm, 9 * mm)
        c.setFont(font, 8)
        c.setFillColor(grey)
        c.drawRightString(W - M, H - 12 * mm, str(title)[:80])
        c.setStrokeColor(gold)
        c.setLineWidth(0.8)
        c.line(M, H - 19 * mm, W - M, H - 19 * mm)

    def cover_fit(reader, x, y, w, h) -> None:
        """A picture filling the box, cropped to it (a swatch)."""
        iw, ih = reader.getSize()
        s = max(w / iw, h / ih)
        c.saveState()
        path = c.beginPath()
        path.rect(x, y, w, h)
        c.clipPath(path, stroke=0, fill=0)
        c.drawImage(reader, x + (w - iw * s) / 2, y + (h - ih * s) / 2, width=iw * s, height=ih * s, mask="auto")
        c.restoreState()

    tones = {"stock": ("#1E7B3A", "#E6F4EA"), "incoming": ("#8A5A00", "#FFF3D6")}

    def draw_badge(b, x, top_y, max_w) -> None:
        """An availability pill (In stock / Arriving by 12 Dec) at the top-left of a picture box."""
        if not b or not b.get("text"):
            return
        ink_c, fill_c = tones.get(b.get("tone"), tones["stock"])
        text = str(b["text"])[:40]
        detail = str(b.get("detail") or "")[:48]
        c.setFont(bold, 8.5)
        w = c.stringWidth(text, bold, 8.5)
        if detail:
            w = max(w, c.stringWidth(detail, font, 7))
        w = min(w + 6 * mm, max_w)
        h = 10.5 * mm if detail else 6.5 * mm
        c.setFillColor(colors.HexColor(fill_c))
        c.setStrokeColor(colors.HexColor(ink_c))
        c.setLineWidth(0.6)
        c.roundRect(x, top_y - h, w, h, 1.6 * mm, stroke=1, fill=1)
        c.setFillColor(colors.HexColor(ink_c))
        c.setFont(bold, 8.5)
        c.drawString(x + 3 * mm, top_y - 4.5 * mm, text)
        if detail:
            c.setFont(font, 7)
            c.drawString(x + 3 * mm, top_y - 8.5 * mm, detail)

    head_h, foot_h = 22 * mm, 16 * mm
    page = 2
    if layout == "swatches" and items:
        # ── a shade card: the shared specification once, then the shades ──
        shared = common_features(items)
        per_page = SWATCH_COLS * SWATCH_ROWS
        gap = 5 * mm
        cell_w = (W - 2 * M - gap * (SWATCH_COLS - 1)) / SWATCH_COLS
        for start in range(0, len(items), per_page):
            if start:
                footer(page)
                c.showPage()
                page += 1
            page_head()
            top = H - head_h - 2 * mm
            if start == 0 and shared:
                c.setFillColor(colors.HexColor("#F7F3E8"))
                p = para("<br/>".join(f"•&nbsp;&nbsp;{e(f)}" for f in shared[:8]), 8.5, 12)
                _, bh = p.wrapOn(c, W - 2 * M - 8 * mm, H)
                c.roundRect(M, top - bh - 12 * mm, W - 2 * M, bh + 12 * mm, 2 * mm, stroke=0, fill=1)
                put(para("<b>Specification</b>", 10, 13, bold, navy), M + 4 * mm, top - 2.5 * mm, W - 2 * M)
                p.drawOn(c, M + 4 * mm, top - 9 * mm - bh)
                top -= bh + 16 * mm
            label_h = 13 * mm if show_prices else 9 * mm
            rows = SWATCH_ROWS
            cell_h = (top - foot_h - 2 * mm - gap * (rows - 1)) / rows
            pic_h = cell_h - label_h
            for k, it in enumerate(items[start:start + per_page]):
                col, row = k % SWATCH_COLS, k // SWATCH_COLS
                if row >= rows:
                    break
                x = M + col * (cell_w + gap)
                y = top - (row + 1) * cell_h - row * gap
                c.setFillColor(pale)
                c.rect(x, y + label_h, cell_w, pic_h, stroke=0, fill=1)
                r = _reader((it.get("images") or [""])[0])
                if r:
                    cover_fit(r, x, y + label_h, cell_w, pic_h)
                    stamp(x, y + label_h, cell_w, pic_h)
                draw_badge(it.get("badge"), x + 1.5 * mm, y + label_h + pic_h - 1.5 * mm, cell_w - 3 * mm)
                c.setFillColor(navy)
                c.setFont(bold, 8.5)
                c.drawString(x, y + label_h - 4.5 * mm, str(it.get("name") or "")[:34])
                c.setFillColor(colors.HexColor("#8A6D1A"))
                c.setFont(bold, 7)
                c.drawString(x, y + label_h - 8 * mm, str(it.get("code") or ""))
                if show_prices:
                    price = float(it.get("price") or 0)
                    c.setFillColor(ink)
                    c.setFont(font, 7.5)
                    c.drawRightString(x + cell_w, y + label_h - 8 * mm,
                                      f"{qpdf.inr(price)} / {unit_word(it.get('unit'))}" if price > 0 else "Price on request")
            # (a whole page of twelve, or what's left on the last one)
    slot_h = (H - head_h - foot_h - 6 * mm) / 2
    for k, it in enumerate(items if layout != "swatches" else []):
        if k % 2 == 0:
            if k:
                footer(page)
                c.showPage()
                page += 1
            page_head()
        slot_top = H - head_h - (k % 2) * (slot_h + 6 * mm)
        slot_bottom = slot_top - slot_h
        if k % 2:
            c.setStrokeColor(colors.HexColor("#E4DCC8"))
            c.setLineWidth(0.5)
            c.line(M, slot_top + 3 * mm, W - M, slot_top + 3 * mm)
        pic_w = (W - 2 * M) * 0.54
        imgs = [r for r in (_reader(s) for s in (it.get("images") or [])[:3]) if r]
        c.setFillColor(pale)
        c.rect(M, slot_bottom, pic_w, slot_h, stroke=0, fill=1)
        if imgs:
            thumbs = imgs[1:3]
            main_h = slot_h * (0.74 if thumbs else 1)
            stamp(*_fit(c, imgs[0], M + 4 * mm, slot_top - main_h + 4 * mm, pic_w - 8 * mm, main_h - 8 * mm))
            if thumbs:
                tw = (pic_w - 8 * mm - 3 * mm) / 2
                th = slot_h - main_h - 6 * mm
                for t, r in enumerate(thumbs):
                    c.setFillColor(colors.white)
                    c.rect(M + 4 * mm + t * (tw + 3 * mm), slot_bottom + 3 * mm, tw, th, stroke=0, fill=1)
                    stamp(*_fit(c, r, M + 4 * mm + t * (tw + 3 * mm) + 1.5 * mm, slot_bottom + 4.5 * mm, tw - 3 * mm,
                                th - 3 * mm))
        else:
            c.setFont(font, 9)
            c.setFillColor(grey)
            c.drawCentredString(M + pic_w / 2, slot_bottom + slot_h / 2, "Picture on request")
        draw_badge(it.get("badge"), M + 3 * mm, slot_top - 3 * mm, pic_w - 6 * mm)
        x = M + pic_w + 7 * mm
        w = W - M - x
        top = slot_top - 1 * mm
        top -= put(para("  ·  ".join(x for x in (f"<b>{e(it.get('code'))}</b>" if it.get("code") else "",
                                                 e(it.get("category"))) if x),
                        8, 10, bold, colors.HexColor("#8A6D1A")), x, top, w) + 2 * mm
        top -= put(para(f"<b>{e(it.get('name'))}</b>", 15, 18, bold, navy), x, top, w) + 1 * mm
        if it.get("subtitle"):
            top -= put(para(e(it["subtitle"]), 9.5, 12, font, grey), x, top, w) + 1 * mm
        top -= 2 * mm
        price_room = 18 * mm if show_prices else 4 * mm
        for f in (it.get("features") or [])[:10]:
            p = para(f"•&nbsp;&nbsp;{e(f)}", 8.5, 11)
            _, h = p.wrapOn(c, w, H)
            if top - h < slot_bottom + price_room:
                break
            p.drawOn(c, x, top - h)
            top -= h + 0.8 * mm
        if it.get("description"):
            p = para(e(it["description"]), 8.5, 11, font, colors.HexColor("#3A3A3A"))
            _, h = p.wrapOn(c, w, H)
            if top - 2 * mm - h >= slot_bottom + price_room:
                p.drawOn(c, x, top - 2 * mm - h)
        if show_prices:
            c.setFillColor(colors.HexColor("#F7F3E8"))
            c.roundRect(x, slot_bottom, w, 14 * mm, 2 * mm, stroke=0, fill=1)
            price = float(it.get("price") or 0)
            c.setFillColor(navy)
            if price > 0:
                c.setFont(bold, 13)
                c.drawString(x + 4 * mm, slot_bottom + 5 * mm, qpdf.inr(price))
                c.setFont(font, 7.5)
                c.setFillColor(grey)
                c.drawRightString(x + w - 4 * mm, slot_bottom + 5.5 * mm, f"per {unit_word(it.get('unit'))}")
            else:
                c.setFont(bold, 10)
                c.drawString(x + 4 * mm, slot_bottom + 5 * mm, "Price on request")
    if items:
        footer(page)
        c.showPage()
        page += 1

    # ── back page ──
    draw_logo(M, H - 48 * mm, 20 * mm, centre=True)
    top = H - 62 * mm
    top -= put(para("<b>How to order</b>", 14, 18, bold, navy, TA_CENTER), M, top, W - 2 * M) + 4 * mm
    steps = [e(x) for x in steps] if steps else ["Quote the code printed beside each product (for example "
             f"{e((items[0] or {}).get('code') if items else 'MV-0001')}) when you call or visit us.",
             "Every product is made to order; your quotation confirms the size, finish and delivery time.",
             "Architects and designers: ask us for the render kit — each product cut out on a transparent "
             "background, with room mockups and sizes, for your renders and presentations."]
    for s in steps:
        top -= put(para(f"•&nbsp;&nbsp;{s}", 10, 14), M + 18 * mm, top, W - 2 * M - 36 * mm) + 2 * mm
    note = str(note or "").strip() or (DEFAULT_NOTE if show_prices else
                                        "Pictures are indicative; finishes may vary slightly.")
    top -= 6 * mm
    top -= put(para(e(note), 8.5, 11.5, font, grey, TA_CENTER), M + 18 * mm, top, W - 2 * M - 36 * mm)
    c.setFillColor(navy)
    c.rect(0, 0, W, 46 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#E9D9A6"))
    c.setFont(bold, 13)
    c.drawCentredString(W / 2, 34 * mm, f"Visit {company}")
    c.setFillColor(colors.white)
    y = 26 * mm
    for line in [address, phone, preset.get("contact") or ""]:
        if line:
            c.setFont(font, 9)
            c.drawCentredString(W / 2, y, str(line)[:140])
            y -= 6 * mm
    c.showPage()
    c.save()
    return buf.getvalue()
