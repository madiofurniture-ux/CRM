"""Showroom price tags (docs/PRICE_TAGS.md): an A4 sheet of six tags, three across and two down, each with the item's
picture, Product Code (our stock code), Model No, Product Type, Material, Dimensions and Price, in the layout MADIO's showroom already prints.

Pure rendering: the caller passes stock items (already scoped to the company). Pictures are the item's own stored
data: URL, never fetched from an address."""
from __future__ import annotations

import base64
import re
from io import BytesIO
from typing import Iterable

PER_PAGE = 6
MAX_TAGS = 300


def inr(amount) -> str:
    """4,80,000 (Indian grouping, no paise)."""
    try:
        n = int(round(float(amount or 0)))
    except (TypeError, ValueError):
        n = 0
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        s = f"{head},{tail}"
    return ("-" if n < 0 else "") + s


def dimensions_text(item: dict) -> str:
    """The size as typed for the tag ("L-8.9*W-3.2*H-1.7"), else worked out from the measured width, depth and height."""
    typed = re.sub(r"\s+", " ", str(item.get("dimensions") or "")).strip()
    if typed:
        return typed
    dims = [item.get(k) for k in ("width_mm", "depth_mm", "height_mm")]
    dims = [float(d) for d in dims if d not in (None, "", 0)]
    if not dims:
        return ""
    if str(item.get("dimension_unit") or "mm") == "in":
        return " x ".join(f"{d / 25.4:g}" for d in [round(x / 25.4 * 2) / 2 * 25.4 for x in dims]) + " in"
    return " x ".join(f"{d / 10:g}" for d in dims) + " cm"


def tag_fields(item: dict) -> dict:
    """What one tag prints. Product Code is always our own stock code (what Store Walk, the quotation picker and Stock
    show, so a tag can be typed straight into a search); the vendor's model number, where the item has one and it
    differs, is printed beneath it as Model No."""
    sku = str(item.get("sku") or "").strip()
    model = str(item.get("model_no") or "").strip()
    return {"code": sku or model,
            "model": model if sku and model and model.lower() != sku.lower() else "",
            "type": str(item.get("name") or "").strip(),
            "material": str(item.get("material_finish") or "").strip(),
            "dimensions": dimensions_text(item),
            "price": inr(item.get("mrp"))}


def _picture(item: dict):
    from reportlab.lib.utils import ImageReader
    urls = [u for u in (item.get("images") or []) if str(u or "").startswith("data:image/")] or [item.get("image_url")]
    m = re.match(r"data:image/[a-zA-Z0-9.+-]+;base64,(.+)", str(urls[0] or ""), re.S) if urls else None
    if not m:
        return None
    try:
        return ImageReader(BytesIO(base64.b64decode(m.group(1))))
    except Exception:
        return None


def render(items: Iterable[dict]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen import canvas
    from xml.sax.saxutils import escape
    from reportlab.platypus import Paragraph
    from reportlab.lib.styles import ParagraphStyle

    items = list(items)[:MAX_TAGS]
    page_w, page_h = A4
    cols, rows = 3, 2
    margin_x, margin_y, gap_x, gap_y = 9.5 * mm, 11 * mm, 7.5 * mm, 8.5 * mm
    tag_w = (page_w - 2 * margin_x - (cols - 1) * gap_x) / cols
    tag_h = (page_h - 2 * margin_y - (rows - 1) * gap_y) / rows
    pic_h = tag_h * 0.375
    pad = 4 * mm
    body = ParagraphStyle("tag", fontName="Helvetica", fontSize=10.5, leading=14.5)
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle("Price tags")
    for n, item in enumerate(items):
        if n and n % PER_PAGE == 0:
            c.showPage()
        k = n % PER_PAGE
        x = margin_x + (k % cols) * (tag_w + gap_x)
        top = page_h - margin_y - (k // cols) * (tag_h + gap_y)
        y = top - tag_h
        c.setLineWidth(0.8)
        c.setDash()
        c.rect(x, y, tag_w, tag_h)
        c.line(x, top - pic_h, x + tag_w, top - pic_h)
        img = _picture(item)
        if img:
            iw, ih = img.getSize()
            box_w, box_h = tag_w - 3 * mm, pic_h - 3 * mm
            s = min(box_w / iw, box_h / ih)
            c.drawImage(img, x + (tag_w - iw * s) / 2, top - pic_h + (pic_h - ih * s) / 2, iw * s, ih * s, mask="auto")
        f = tag_fields(item)
        cursor = top - pic_h - 3.5 * mm
        price_band = 21 * mm
        for label, value in (("Product Code:", f["code"]), ("Model No:", f["model"]), ("Product Type:", f["type"]),
                             ("Material:", f["material"]), ("DIMENSIONS:", f["dimensions"])):
            if not value:
                continue
            p = Paragraph(f"<b>{label}</b> {escape(value[:140])}", body)
            _w, h = p.wrap(tag_w - 2 * pad, tag_h)
            if cursor - h < y + price_band:
                break
            p.drawOn(c, x + pad, cursor - h)
            cursor -= h + 3.2 * mm
        line_y = y + price_band - 1 * mm
        c.setLineWidth(0.6)
        c.setDash(2, 1.6)
        c.line(x + pad, line_y, x + tag_w - pad, line_y)
        c.setDash()
        text = f"PRICE:  {f['price']}/-"
        size = 14
        while size > 9 and stringWidth(text, "Helvetica-Bold", size) > tag_w - 2 * pad:
            size -= 0.5
        c.setFont("Helvetica-Bold", size)
        c.drawCentredString(x + tag_w / 2, y + 8.5 * mm, text)
    if not items:
        c.setFont("Helvetica", 11)
        c.drawString(margin_x, page_h - margin_y - 12, "No stock items were chosen.")
    c.save()
    return buf.getvalue()
