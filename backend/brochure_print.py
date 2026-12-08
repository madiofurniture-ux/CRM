"""The print copy of a rebranded brochure (docs/BROCHURE_REBRAND.md "Printing it").

A printer cuts the sheets after printing, so a page whose photo runs to the edge needs the picture to go a little
past the cut (bleed, 3 mm) or a hairline of white paper shows. The screen copy has none, so the print copy enlarges
each page about its centre just enough to fill the bleed (about 2 % on A4), sets the PDF's TrimBox / BleedBox, and
draws crop marks in a margin outside the bleed. Nothing inside the page changes.

`checks` lists what can spoil a print: photos printed below ~150 dots per inch (visibly soft on paper), and a page count a
stapled booklet can't take (not a multiple of 4). Pure functions.
"""
from __future__ import annotations

import io

MM = 72 / 25.4
BLEED = 3 * MM            # past the cut
SLUG = 9 * MM             # outside the bleed, for the crop marks
MARK = 6 * MM             # crop mark length
SOFT_DPI = 150            # below this a photo prints visibly soft (300 is ideal, 150–300 fine on paper)
MIN_PHOTO = 0.04          # only pictures covering 4 % of the page are judged


def print_ready(pdf: bytes, bleed: float = BLEED, slug: float = SLUG) -> bytes:
    """The PDF with bleed (pages enlarged about their centre to fill it), TrimBox / BleedBox and crop marks."""
    from pypdf import PdfReader, PdfWriter, Transformation
    from pypdf.generic import RectangleObject

    reader = PdfReader(io.BytesIO(pdf))
    writer = PdfWriter()
    for src in reader.pages:
        box = src.mediabox
        x0, y0, w, h = float(box.left), float(box.bottom), float(box.width), float(box.height)
        k = max((w + 2 * bleed) / w, (h + 2 * bleed) / h)
        W, H = w + 2 * (bleed + slug), h + 2 * (bleed + slug)
        page = writer.add_blank_page(width=W, height=H)
        page = writer.pages[len(writer.pages) - 1]
        # The page's centre onto the new page's centre, enlarged by k.
        cx, cy = x0 + w / 2, y0 + h / 2
        t = Transformation().translate(-cx, -cy).scale(k, k).translate(W / 2, H / 2)
        page.merge_transformed_page(src, t)
        trim = (bleed + slug, bleed + slug, bleed + slug + w, bleed + slug + h)
        page.trimbox = RectangleObject(trim)
        page.bleedbox = RectangleObject((slug, slug, W - slug, H - slug))
        _marks(page, (W, H), trim, bleed)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _marks(page, size, trim, bleed) -> None:
    """Crop marks at the four corners, in registration black, kept outside the bleed."""
    from pypdf import PdfReader
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    c.setLineWidth(0.25)
    c.setStrokeColorCMYK(1, 1, 1, 1)
    x0, y0, x1, y1 = trim
    gap = bleed + 1 * MM
    for x, y, sx, sy in ((x0, y0, -1, -1), (x1, y0, 1, -1), (x0, y1, -1, 1), (x1, y1, 1, 1)):
        c.line(x + sx * gap, y, x + sx * (gap + MARK), y)          # along the bottom / top edge's line
        c.line(x, y + sy * gap, x, y + sy * (gap + MARK))          # along the side edge's line
    c.showPage()
    c.save()
    page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])


def checks(images: list, sizes: list, pages_out: int, skip_ids=()) -> dict:
    """{"soft": [{page, dpi}], "pages": n, "booklet": bool}: photos that print soft, and whether the page count
    suits a stapled booklet. `images` as brochure_rebrand._walk gives them (page, bbox, obj)."""
    soft = {}
    for im in images:
        if im.get("remove") or im.get("id") in skip_ids:
            continue
        b, (pw, ph) = im["bbox"], sizes[im["page"]]
        bw, bh = b[2] - b[0], b[3] - b[1]
        if bw * bh < MIN_PHOTO * pw * ph or bw <= 0:
            continue
        try:
            px = int(im["obj"].get("/Width") or 0)
        except Exception:
            px = 0
        if not px:
            continue
        dpi = round(px / (bw / 72))
        if dpi < SOFT_DPI:
            n = im["page"]
            soft[n] = min(soft.get(n, dpi), dpi)
    return {"soft": [{"page": n, "dpi": d} for n, d in sorted(soft.items())], "pages": pages_out,
            "booklet": pages_out % 4 == 0}
