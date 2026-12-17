"""The same MADIO catalogue as catalogue_pdf.render, as a PowerPoint deck (16:9) that staff can present or edit.

Same content and the same rules as the PDF: a cover (logo, title, month, product count) that carries the "About
<company>" introduction and the "In this catalogue" lines when there are any (else the first pictures), one product a
slide (pictures with the logo as a faint
watermark, In stock / Arriving label, code, name, specification, description, price before GST), a shade-card grid
for swatches, and a back slide with how to order and the showroom's address. Only MADIO's fields are handed in;
the vendor's name, code and landing price never are. Pure rendering (python-pptx + Pillow); see
docs/STOCK_CATALOGUE.md "PowerPoint".
"""
from __future__ import annotations

import base64
import re
from io import BytesIO
from typing import Optional

import catalogue_pdf as cpdf
import quote_pdf as qpdf

MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
TONES = {"stock": ("1E7B3A", "E6F4EA"), "incoming": ("8A5A00", "FFF3D6")}
SWATCHES_PER_SLIDE = 6


def _picture(src: str, mark=None, max_px: int = 1000):
    """(PNG/JPEG bytes, width, height) of a data-URL picture, with the faint logo over its middle; None if unreadable."""
    from PIL import Image

    m = re.match(r"data:image/[a-z+.-]+;base64,(.+)$", str(src or ""), re.S)
    if not m:
        return None
    try:
        im = Image.open(BytesIO(base64.b64decode(m.group(1))))
        im.load()
    except Exception:
        return None
    im = im.convert("RGBA") if im.mode in ("RGBA", "LA", "P") else im.convert("RGB")
    im.thumbnail((max_px, max_px))
    if mark is not None and im.width >= 40 and im.height >= 40:
        w = int(min(im.width * 0.62, im.height * 0.62 * mark.width / mark.height))
        if w > 4:
            m2 = mark.resize((w, max(1, int(w * mark.height / mark.width))))
            base = im.convert("RGBA")
            base.alpha_composite(m2, ((base.width - m2.width) // 2, (base.height - m2.height) // 2))
            im = base if im.mode == "RGBA" else base.convert("RGB")
    out = BytesIO()
    if im.mode == "RGBA":
        im.save(out, "PNG", optimize=True)
    else:
        im.save(out, "JPEG", quality=86)
    return out.getvalue(), im.width, im.height


def _mark(logo):
    """The logo with its alpha scaled down (as the PDF's watermark), as a Pillow image; None without a logo."""
    if not logo:
        return None
    try:
        from PIL import Image

        im = Image.open(str(logo)).convert("RGBA")
        im.putalpha(im.getchannel("A").point(lambda a: int(a * cpdf.WATERMARK_OPACITY)))
        return im
    except Exception:
        return None


def render(*, title: str, items: list, preset: dict, tenant_id: str, office: Optional[dict] = None,
           subtitle: str = "", show_prices: bool = True, valid_from: str = "", note: str = "",
           layout: str = "products", steps: Optional[list] = None, count_line: str = "",
           intro: str = "", watermark: bool = True, summary: Optional[list] = None) -> bytes:
    """The arguments of catalogue_pdf.render; returns the .pptx bytes."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Emu, Inches, Pt

    company, address, phone = cpdf.brand(preset, office)
    items = [i for i in items if i][:cpdf.MAX_ITEMS]
    logo = qpdf.logo_path(tenant_id, preset)
    mark = _mark(logo) if watermark else None
    navy, gold, pale = (RGBColor.from_string(x.lstrip("#")) for x in (qpdf.NAVY, qpdf.GOLD, qpdf.PALE))
    ink, grey, cream = RGBColor.from_string("20213D"), RGBColor.from_string("6B6B6B"), RGBColor.from_string("F7F3E8")
    white = RGBColor.from_string("FFFFFF")

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    W, H = prs.slide_width, prs.slide_height
    M = Inches(0.5)
    blank = prs.slide_layouts[6]
    prs.core_properties.title = title or "Catalogue"
    prs.core_properties.author = company
    prs.core_properties.subject = f"{company} product catalogue"

    def box(slide, x, y, w, h, fill, shape=MSO_SHAPE.RECTANGLE):
        s = slide.shapes.add_shape(shape, x, y, w, h)
        s.fill.solid()
        s.fill.fore_color.rgb = fill
        s.line.fill.background()
        s.shadow.inherit = False
        return s

    def text(slide, x, y, w, h, lines, size=12, colour=ink, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
             space=4):
        """lines: str or [str | (str, {size, colour, bold})]."""
        tb = slide.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Emu(0)
        for n, ln in enumerate([lines] if isinstance(lines, str) else lines):
            t, o = (ln, {}) if isinstance(ln, str) else ln
            p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
            p.alignment = align
            p.space_after = Pt(o.get("space", space))
            r = p.add_run()
            r.text = str(t)
            r.font.size = Pt(o.get("size", size))
            r.font.bold = o.get("bold", bold)
            r.font.color.rgb = o.get("colour", colour)
        return tb

    def put_logo(slide, x, y, h, centre=False):
        if logo:
            pic = slide.shapes.add_picture(str(logo), x, y, height=h)
            if centre:
                pic.left = int((W - pic.width) / 2)
            return
        text(slide, 0 if centre else x, y, W if centre else Inches(6), h, company, size=28, colour=navy, bold=True,
             align=PP_ALIGN.CENTER if centre else PP_ALIGN.LEFT)

    def fit(slide, src, x, y, w, h):
        """A picture as large as fits in the box, centred, watermarked; False when there isn't a readable one."""
        got = _picture(src, mark)
        if not got:
            return False
        data, iw, ih = got
        s = min(w / iw, h / ih)
        dw, dh = int(iw * s), int(ih * s)
        slide.shapes.add_picture(BytesIO(data), int(x + (w - dw) / 2), int(y + (h - dh) / 2), dw, dh)
        return True

    def badge(slide, b, x, y, max_w):
        if not b or not b.get("text"):
            return
        fg, bg = TONES.get(b.get("tone"), TONES["stock"])
        lines = [(b["text"], {"size": 12, "bold": True, "colour": RGBColor.from_string(fg), "space": 0})]
        if b.get("detail"):
            lines.append((b["detail"], {"size": 9.5, "colour": RGBColor.from_string(fg), "space": 0}))
        h = Inches(0.42 if len(lines) == 1 else 0.62)
        w = min(max_w, Inches(0.25 + 0.095 * max(len(b["text"]), len(b.get("detail") or "") * 0.8)))
        s = box(slide, x, y, w, h, RGBColor.from_string(bg), MSO_SHAPE.ROUNDED_RECTANGLE)
        s.line.color.rgb = RGBColor.from_string(fg)
        s.line.width = Pt(1)
        tf = s.text_frame
        tf.margin_left = tf.margin_right = Inches(0.1)
        tf.margin_top = tf.margin_bottom = Inches(0.03)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        for n, (t, o) in enumerate(lines):
            p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
            r = p.add_run()
            r.text = t
            r.font.size, r.font.bold, r.font.color.rgb = Pt(o["size"]), o.get("bold", False), o["colour"]

    def head(slide):
        put_logo(slide, M, Inches(0.3), Inches(0.5))
        text(slide, W - M - Inches(6), Inches(0.38), Inches(6), Inches(0.4), title, size=11, colour=grey,
             align=PP_ALIGN.RIGHT)
        ln = slide.shapes.add_connector(1, M, Inches(0.95), W - M, Inches(0.95))
        ln.line.color.rgb = gold
        ln.line.width = Pt(1)

    def foot(slide, n):
        text(slide, M, H - Inches(0.45), Inches(7), Inches(0.3), " · ".join(x for x in (company, phone) if x),
             size=9, colour=grey)
        text(slide, W - M - Inches(5), H - Inches(0.45), Inches(5), Inches(0.3), f"{title} · {n}", size=9,
             colour=grey, align=PP_ALIGN.RIGHT)

    # ── cover ──
    s = prs.slides.add_slide(blank)
    put_logo(s, 0, Inches(0.6), Inches(1.1), centre=True)
    text(s, M, Inches(1.95), W - 2 * M, Inches(0.8), title or "Catalogue", size=34, colour=navy, bold=True,
         align=PP_ALIGN.CENTER)
    sub = " · ".join(x for x in (subtitle, cpdf._month(valid_from), count_line or (
        f"{len(items)} products" if items else "")) if x)
    text(s, M, Inches(2.75), W - 2 * M, Inches(0.4), sub, size=14, colour=grey, align=PP_ALIGN.CENTER)
    paras = [p.strip() for p in re.split(r"\n\s*\n", str(intro or "")) if p.strip()][:6]
    summary = [str(x).strip()[:160] for x in (summary or []) if str(x or "").strip()][:5]
    if paras or summary:
        # The first slide introduces the company and the stock; the product pictures follow.
        if paras:
            text(s, Inches(1), Inches(3.35), Inches(7.2), Inches(0.45), f"About {company}", size=20, colour=navy,
                 bold=True)
            text(s, Inches(1), Inches(3.85), Inches(7.2), Inches(2.4), [(p, {"space": 8}) for p in paras],
                 size=12 if sum(len(p) for p in paras) <= 700 else 10,
                 colour=RGBColor.from_string("33344F"))
        if summary:
            bx = Inches(8.7) if paras else Inches(3.4)
            bw = Inches(3.9) if paras else Inches(6.5)
            b = box(s, bx, Inches(3.35), bw, Inches(2.85), cream, MSO_SHAPE.ROUNDED_RECTANGLE)
            b.adjustments[0] = 0.06
            text(s, bx + Inches(0.25), Inches(3.5), bw - Inches(0.5), Inches(2.6),
                 [("In this catalogue", {"size": 15, "bold": True, "colour": navy, "space": 8})] +
                 [(f"•  {x}", {"size": 12, "space": 4}) for x in summary])
    else:
        tiles = [it for it in items if it.get("images")][:4]
        if tiles:
            gap, th = Inches(0.2), Inches(2.6)
            tw = int((W - 2 * M - gap * (len(tiles) - 1)) / len(tiles)) if len(tiles) > 1 else Inches(4)
            x0 = int((W - (tw * len(tiles) + gap * (len(tiles) - 1))) / 2)
            for k, it in enumerate(tiles):
                x = x0 + k * (tw + gap)
                box(s, x, Inches(3.35), tw, th, pale)
                fit(s, it["images"][0], x + Inches(0.12), Inches(3.47), tw - Inches(0.24), th - Inches(0.24))
    box(s, 0, H - Inches(1.05), W, Inches(1.05), navy)
    text(s, M, H - Inches(0.95), W - 2 * M, Inches(0.9),
         [(company, {"size": 14, "bold": True, "colour": RGBColor.from_string("E9D9A6"), "space": 2})] +
         [(x, {"size": 11, "colour": white, "space": 0}) for x in (address, phone) if x], align=PP_ALIGN.CENTER)
    page = 2

    # ── products ──
    if layout == "swatches" and items:
        shared = cpdf.common_features(items)
        cols, rows = 3, 2
        for start in range(0, len(items), SWATCHES_PER_SLIDE):
            s = prs.slides.add_slide(blank)
            head(s)
            top = Inches(1.1)
            if shared:
                text(s, M, top, W - 2 * M, Inches(0.35), "  ·  ".join(shared), size=11, colour=grey)
                top += Inches(0.4)
            gap = Inches(0.25)
            cw = int((W - 2 * M - gap * (cols - 1)) / cols)
            ch = int((H - Inches(0.6) - top - gap * (rows - 1)) / rows)
            for k, it in enumerate(items[start:start + SWATCHES_PER_SLIDE]):
                x = M + (k % cols) * (cw + gap)
                y = top + (k // cols) * (ch + gap)
                pic_h = ch - Inches(0.75)
                box(s, x, y, cw, pic_h, pale)
                if it.get("images"):
                    fit(s, it["images"][0], x, y, cw, pic_h)
                badge(s, it.get("badge"), x + Inches(0.08), y + Inches(0.08), cw - Inches(0.16))
                price = float(it.get("price") or 0)
                lines = [(it.get("name") or "", {"size": 13, "bold": True, "colour": navy, "space": 0}),
                         (" · ".join(x for x in (it.get("code"), qpdf.inr(price) if show_prices and price > 0 else "")
                                     if x), {"size": 10, "colour": grey, "space": 0})]
                text(s, x, y + pic_h + Inches(0.06), cw, Inches(0.7), lines)
            foot(s, page)
            page += 1
    else:
        for it in items:
            s = prs.slides.add_slide(blank)
            head(s)
            top, bottom = Inches(1.15), H - Inches(0.6)
            pic_w = int((W - 2 * M) * 0.55)
            box(s, M, top, pic_w, bottom - top, pale)
            imgs = list(it.get("images") or [])[:3]
            thumbs = imgs[1:3]
            main_h = int((bottom - top) * (0.74 if thumbs else 1))
            pad = Inches(0.15)
            if not imgs or not fit(s, imgs[0], M + pad, top + pad, pic_w - 2 * pad, main_h - 2 * pad):
                text(s, M, top, pic_w, main_h, "Picture on request", size=12, colour=grey, align=PP_ALIGN.CENTER,
                     anchor=MSO_ANCHOR.MIDDLE)
            if thumbs:
                tw = int((pic_w - 2 * pad - Inches(0.12)) / 2)
                th = bottom - top - main_h - pad
                for t, src in enumerate(thumbs):
                    tx = M + pad + t * (tw + Inches(0.12))
                    box(s, tx, top + main_h, tw, th, white)
                    fit(s, src, tx + Inches(0.06), top + main_h + Inches(0.06), tw - Inches(0.12), th - Inches(0.12))
            badge(s, it.get("badge"), M + Inches(0.12), top + Inches(0.12), pic_w - Inches(0.24))
            x = M + pic_w + Inches(0.4)
            w = W - M - x
            lines = []
            kicker = "  ·  ".join(v for v in (it.get("code"), it.get("category")) if v)
            if kicker:
                lines.append((kicker, {"size": 11, "bold": True, "colour": RGBColor.from_string("8A6D1A"), "space": 6}))
            lines.append((it.get("name") or "", {"size": 26, "bold": True, "colour": navy, "space": 4}))
            if it.get("subtitle"):
                lines.append((it["subtitle"], {"size": 13, "colour": grey, "space": 6}))
            lines += [(f"•  {f}", {"size": 13, "space": 3}) for f in (it.get("features") or [])[:10]]
            if it.get("description"):
                lines.append((it["description"], {"size": 12, "colour": RGBColor.from_string("3A3A3A"), "space": 0}))
            text(s, x, top, w, bottom - top - Inches(1.1), lines)
            if show_prices:
                b = box(s, x, bottom - Inches(0.85), w, Inches(0.85), cream, MSO_SHAPE.ROUNDED_RECTANGLE)
                b.adjustments[0] = 0.12
                price = float(it.get("price") or 0)
                text(s, x + Inches(0.25), bottom - Inches(0.85), w - Inches(0.5), Inches(0.85),
                     qpdf.inr(price) if price > 0 else "Price on request", size=22 if price > 0 else 16,
                     colour=navy, bold=True, anchor=MSO_ANCHOR.MIDDLE)
                if price > 0:
                    text(s, x + Inches(0.25), bottom - Inches(0.85), w - Inches(0.5), Inches(0.85),
                         f"per {cpdf.unit_word(it.get('unit'))} · before GST", size=11, colour=grey,
                         align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
            foot(s, page)
            page += 1

    # ── back ──
    s = prs.slides.add_slide(blank)
    put_logo(s, 0, Inches(0.5), Inches(0.9), centre=True)
    steps = list(steps) if steps else [
        f"Quote the code printed beside each product (for example {(items[0] or {}).get('code') if items else 'MV-0001'})"
        " when you call or visit us.",
        "Every product is made to order; your quotation confirms the size, finish and delivery time.",
        "Architects and designers: ask us for the render kit: each product cut out on a transparent background, with "
        "room mockups and sizes, for your renders and presentations."]
    note = str(note or "").strip() or (cpdf.DEFAULT_NOTE if show_prices else
                                        "Pictures are indicative; finishes may vary slightly.")
    text(s, Inches(1.5), Inches(1.6), W - Inches(3), Inches(3.6),
         [("How to order", {"size": 24, "bold": True, "colour": navy, "space": 12})] +
         [(f"•  {x}", {"size": 15, "space": 8}) for x in steps] + [(note, {"size": 11, "colour": grey, "space": 0})])
    box(s, 0, H - Inches(1.5), W, Inches(1.5), navy)
    text(s, M, H - Inches(1.35), W - 2 * M, Inches(1.3),
         [(f"Visit {company}", {"size": 18, "bold": True, "colour": RGBColor.from_string("E9D9A6"), "space": 4})] +
         [(x, {"size": 12, "colour": white, "space": 0}) for x in (address, phone, preset.get("contact") or "") if x],
         align=PP_ALIGN.CENTER)

    out = BytesIO()
    prs.save(out)
    return out.getvalue()
