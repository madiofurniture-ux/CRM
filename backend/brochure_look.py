"""Our own look on a rebranded partner brochure (docs/BROCHURE_REBRAND.md "Our look").

MAP's own catalogues (Cimento, Marmarino, Oyester) share one style, and a
partner's brochure rebranded as MAP's should read as one of them:

* **Cover**: one of the brochure's own room photos, full page, MAP's logo in
  white at the top left, the product's name large in a handwritten script and
  a short line under it in capitals.
* **Back cover**: a deep brand colour (slate blue, cocoa, umber, charcoal,
  olive), one of the brochure's photos framed on it, and along the bottom
  MAP's logo | a QR code to the website | the phone numbers (in a light tint of
  the colour), address and website.
* **Inside pages**: MAP's logo at the top right, grey on light pages and
  white on dark ones, where nothing else is printed, and the thin gold tab MAP's
  pages carry at the bottom outer edge.
* **Shade codes**: codes built on the partner's initials ("ASL 01 + APC":
  Aarka SiLcol, Aarka Protective Coat) take ours ("MSL 01 + MPC").

The partner's cover and back cover are replaced; the inside pages keep their
pictures, layout and fonts (only the logo is added). The fonts here are free
look-alikes of MAP's own (Amsi Pro is a paid face): Barlow Semi Condensed and
Sacramento, SIL Open Font Licence, in assets/fonts/map/.

Pure functions; brochure_rebrand.analyse suggests the look and
brochure_rebrand.build draws it.
"""
from __future__ import annotations

import base64
import colorsys
import io
import re
from pathlib import Path
from typing import Optional

FONT_DIR = Path(__file__).parent / "assets" / "fonts" / "map"
# The colours of MAP's own catalogues (back covers and panels).
PALETTE = {
    "slate": "#425c73",      # Cimento back cover
    "cocoa": "#614939",      # Marmarino back cover
    "umber": "#4d4239",      # Cimento about page
    "charcoal": "#393933",   # Oyester back cover
    "olive": "#87825e",      # Marmarino panel
    "taupe": "#aa937c",      # Oyester about page
}
CREAM = "#f3ead4"
GOLD = "#c9a46a"              # the small tab on MAP's pages
TAB = (14.0, 7.0, 22.0)       # tab width, height, from the bottom
MARK_W = 60.0                 # inside-page logo width (pt)
MARK_MARGIN = (36.0, 22.0)    # from the right, from the top
BIG_PICTURE = 0.25            # a picture covering a quarter of the page can be a cover photo
MAX_PICTURES = 24

_FONTS = {"title": ("MapScript", "Sacramento-Regular.ttf"),
          "light": ("MapLight", "BarlowSemiCondensed-Light.ttf"),
          "regular": ("MapRegular", "BarlowSemiCondensed-Regular.ttf"),
          "medium": ("MapMedium", "BarlowSemiCondensed-Medium.ttf"),
          "semibold": ("MapSemiBold", "BarlowSemiCondensed-SemiBold.ttf")}


def _font(kind: str) -> str:
    """The registered reportlab name of one of the look's faces (Helvetica if the file is missing)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    name, file = _FONTS[kind]
    if name in pdfmetrics.getRegisteredFontNames():
        return name
    path = FONT_DIR / file
    if not path.exists():
        return "Helvetica-Bold" if kind in ("medium", "semibold") else "Helvetica"
    pdfmetrics.registerFont(TTFont(name, str(path)))
    return name


def colour(value) -> tuple:
    """A palette name or #rrggbb as (r, g, b) 0–1; slate when it can't be read."""
    v = PALETTE.get(str(value or "").strip().lower(), str(value or ""))
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", v.strip())
    v = m.group(1) if m else PALETTE["slate"][1:]
    return tuple(int(v[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def accent(rgb: tuple) -> tuple:
    """A light tint of a dark colour, for the phone numbers on the back cover (light blue on slate, sand on cocoa)."""
    h, l, s = colorsys.rgb_to_hls(*rgb)
    return colorsys.hls_to_rgb(h, 0.82, min(1.0, s * 1.6 + 0.25))


# ── What the look starts with ───────────────────────────────────────────────────────────────────────────────────────

def _brightness(img, box=None) -> float:
    from PIL import ImageStat
    part = img.crop(box) if box else img
    r, g, b = ImageStat.Stat(part.convert("RGB")).mean
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def _thumb(img) -> str:
    small = img.copy()
    small.thumbnail((240, 240))
    buf = io.BytesIO()
    small.save(buf, "JPEG", quality=72)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def pictures(images, sizes, photo) -> list:
    """The brochure's big photos (one per picture, in page order) that can go on the cover or back cover."""
    out, seen = [], set()
    for im in images:
        w, h = sizes[im["page"]]
        b = im["bbox"]
        bw, bh = max(0.0, min(b[2], w) - max(b[0], 0)), max(0.0, min(b[3], h) - max(b[1], 0))
        if im.get("remove") or bw * bh < BIG_PICTURE * w * h or im["hash"] in seen:
            continue
        seen.add(im["hash"])
        try:
            px_w, px_h = int(im["obj"].get("/Width") or 0), int(im["obj"].get("/Height") or 0)
            img = photo(im["obj"], 480)
        except Exception:
            img = None
        if img is None or not px_w or not px_h:
            continue
        out.append({"id": im["id"], "page": im["page"], "thumb": _thumb(img), "aspect": round(px_w / px_h, 3),
                    "bright": round(_brightness(img), 3)})
        if len(out) >= MAX_PICTURES:
            break
    return out


def _title(runs, page: int) -> tuple:
    """(product name, the line under it) from the cover: its largest words, then the next size down."""
    lines: dict = {}
    upright = any(r["page"] == page and r.get("upright") and r["action"] != "remove" for r in runs)
    for r in runs:
        if r["page"] != page or r["action"] == "remove" or (upright and not r.get("upright")):
            continue
        t = re.sub(r"\s+", " ", r["new_text"]).strip()
        if len(re.sub(r"[^A-Za-z]", "", t)) < 2:
            continue
        key = (round(r["size"], 1), round(r["y"]))
        lines[key] = (lines.get(key, "") + " " + t).strip()
    ranked = sorted(lines.items(), key=lambda kv: (-kv[0][0], -kv[0][1]))
    if not ranked:
        return "", ""
    title = ranked[0][1][:40]
    sub = next((t for (sz, _y), t in ranked[1:] if sz < ranked[0][0][0] and title.lower() not in t.lower()
                and len(t) >= 6), "")
    return title, sub[:70]


def mark_spot(size) -> list:
    w, h = size
    right, top = MARK_MARGIN
    return [w - right - MARK_W, h - top - MARK_W / 3.03, w - right, h - top]


def marks(runs, images, sizes, blocks_by_page, photo, skip=()) -> list:
    """Inside pages that take MAP's small logo at the top right: where no text, small picture or logo of ours is
    already printed there. Grey on a light page, white on a dark photo."""
    from brochure_rebrand import _overlap

    out = []
    for n, size in enumerate(sizes):
        if n in skip:
            continue
        spot = mark_spot(size)
        area = size[0] * size[1]
        busy = any(r["page"] == n and r["action"] != "remove" and r["text"].strip() and _overlap(r["bbox"], spot, 6)
                   for r in runs)
        busy = busy or any(im["page"] == n and not im.get("remove") and _overlap(im["bbox"], spot, 6) and
                           (im["bbox"][2] - im["bbox"][0]) * (im["bbox"][3] - im["bbox"][1]) < 0.5 * area for im in images)
        busy = busy or any(_overlap(b.get("spot") or b.get("box") or [0, 0, 0, 0], spot, 6)
                           for b in blocks_by_page.get(n, []) if b.get("kind") == "logo")
        tone = "grey"
        under = [im for im in images if im["page"] == n and not im.get("remove")
                 and im["bbox"][0] <= spot[0] and im["bbox"][2] >= spot[2] and im["bbox"][1] <= spot[1] and im["bbox"][3] >= spot[3]]
        if under:
            im = under[-1]
            try:
                img = photo(im["obj"], 400)
                f = im["bbox"]
                W, H = img.size
                box = (int((spot[0] - f[0]) / (f[2] - f[0]) * W), int((f[3] - spot[3]) / (f[3] - f[1]) * H),
                       max(int((spot[2] - f[0]) / (f[2] - f[0]) * W), 1), max(int((f[3] - spot[1]) / (f[3] - f[1]) * H), 1))
                if box[2] > box[0] and box[3] > box[1] and _brightness(img, box) < 0.5:
                    tone = "light"
            except Exception:
                pass
        out.append({"page": n, "box": [round(v, 2) for v in spot], "tone": tone, "on": not busy})
    return out


def back_lines(company: dict) -> list:
    """Phone, address, website · e-mail: the back cover's contact lines."""
    c = {k: re.sub(r"\s+", " ", str((company or {}).get(k) or "")).strip() for k in ("phone", "address", "email", "website")}
    web = " · ".join(v for v in (c["website"], c["email"]) if v)
    return [v for v in (c["phone"], c["address"] if c["address"] != "Hyderabad, Telangana" else "", web) if v]


CODE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2,4})(?=\s*(?:\d|\+|:|\)|$))")
NOT_CODES = {"MM", "CM", "KG", "KGS", "LTR", "SQ", "FT", "GST", "MRP", "UV", "VOC", "PH", "ISO", "BIS", "NO", "PCS"}


def codes(runs, terms, replacement: str) -> list:
    """Shade / product codes built on the partner's initials (ASL 01, APC) and ours in their place
    (the first letter swapped for ours: MSL, MPC). Only short capitals used as codes: before a number, a "+",
    a ":" or at the end, at least twice."""
    from brochure_rebrand import _distinct

    ours = (re.sub(r"[^A-Za-z]", "", replacement or "")[:1] or "").upper()
    initials = {w[0].upper() for w in _distinct(terms)}
    if not ours or not initials:
        return []
    seen: dict = {}
    for r in runs:
        if r.get("action") == "remove":
            continue
        for m in CODE_RE.finditer(r.get("text") or ""):
            code = m.group(1)
            if code[0] in initials and code[0] != ours and code not in NOT_CODES:
                seen[code] = seen.get(code, 0) + 1
    return [{"from": c, "to": ours + c[1:], "count": n} for c, n in sorted(seen.items(), key=lambda kv: -kv[1]) if n >= 2]


def apply_codes(text: str, pairs) -> str:
    """The text with each partner code swapped for ours (whole codes only)."""
    for p in pairs or []:
        a, b = str((p or {}).get("from") or "").strip(), str((p or {}).get("to") or "").strip()
        if a and b and a != b and re.fullmatch(r"[A-Za-z]{1,8}", a) and re.fullmatch(r"[A-Za-z0-9-]{1,12}", b):
            text = re.sub(rf"(?<![A-Za-z0-9]){re.escape(a)}(?![A-Za-z])", b, text)
    return text


def page_tab(page, size, n: int) -> None:
    """MAP's thin gold tab at the bottom outer edge: the left edge on a left-hand page (2, 4, …), else the right."""
    w, h = size
    tw, th, y = TAB

    def draw(c):
        c.setFillColorRGB(*colour(GOLD))
        c.rect(0 if n % 2 else w - tw, y, tw, th, stroke=0, fill=1)
    _merge(page, size, draw)


def suggest(runs, images, sizes, plan, company, photo) -> dict:
    """The look a rebrand starts with: our cover and back cover in place of theirs, our mark on the pages between."""
    pics = pictures(images, sizes, photo)
    last = len(sizes) - 1
    inner = [p for p in pics if 0 < p["page"] < last] or pics
    portrait = [p for p in inner if p["aspect"] <= 1.0] or inner
    cover = portrait[0]["id"] if portrait else ""
    rest = [p for p in inner if p["id"] != cover]
    back = (rest[-1]["id"] if rest else cover)
    title, sub = _title(runs, 0)
    by_page = {p["n"]: p["blocks"] for p in plan["pages"]}
    skip = {0, last} if len(sizes) > 2 else set()
    company = company or {}
    return {"cover": {"on": bool(cover), "picture": cover, "title": title, "subtitle": sub, "replace": True},
            "back": {"on": bool(back), "picture": back, "color": "slate", "lines": back_lines(company),
                     "link": company.get("website") or "", "replace": len(sizes) > 1},
            "marks": {"on": True, "tab": True, "pages": marks(runs, images, sizes, by_page, photo, skip)},
            "codes": {"on": True, "pairs": codes(runs, plan.get("terms") or [], plan.get("replacement") or "")},
            "pictures": pics, "palette": PALETTE}


# ── Drawing it ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _fit(px_w: int, px_h: int, box) -> tuple:
    """(w, h, x, y) to draw a picture filling the box (cut at the box's edges, centred)."""
    x0, y0, x1, y1 = box
    s = max((x1 - x0) / px_w, (y1 - y0) / px_h)
    w, h = px_w * s, px_h * s
    return w, h, x0 + ((x1 - x0) - w) / 2, y0 + ((y1 - y0) - h) / 2


def _new_page(writer, size, index: Optional[int], image, box, background=None):
    """A page drawing one of the brochure's own pictures (by reference: not copied or re-encoded) in a box."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, IndirectObject, NameObject

    w, h = size
    if index is not None:
        writer.insert_blank_page(width=w, height=h, index=index)
        page = writer.pages[index]                  # the page as the writer holds it (it may have been copied in)
    else:
        writer.add_blank_page(width=w, height=h)
        page = writer.pages[len(writer.pages) - 1]
    ops = []
    if background:
        ops.append("%.4f %.4f %.4f rg 0 0 %.2f %.2f re f" % (*background, w, h))
    if image is not None:
        px_w, px_h = int(image["obj"].get("/Width") or 1), int(image["obj"].get("/Height") or 1)
        dw, dh, dx, dy = _fit(px_w, px_h, box)
        ops.append("q %.2f %.2f %.2f %.2f re W n %.3f 0 0 %.3f %.3f %.3f cm /MapPhoto Do Q"
                   % (box[0], box[1], box[2] - box[0], box[3] - box[1], dw, dh, dx, dy))
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject(
            {NameObject("/MapPhoto"): IndirectObject(image["idnum"], 0, writer)})})
    stream = DecodedStreamObject()
    stream.set_data(" ".join(ops).encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    return page


def _merge(page, size, draw) -> None:
    from pypdf import PdfReader
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    draw(c)
    c.showPage()
    c.save()
    page.merge_page(PdfReader(io.BytesIO(buf.getvalue())).pages[0])


def _shade(c, x0, y0, x1, y1, alpha_from: float, alpha_to: float) -> None:
    """A soft black shade, alpha going from bottom (from) to top (to), so white type reads on a photo: one
    smooth picture (no banding), stretched over the box."""
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    steps = 256
    a = Image.new("LA", (1, steps))
    for i in range(steps):
        t = 1 - (i + 0.5) / steps                     # row 0 is the top
        v = alpha_from + (alpha_to - alpha_from) * t
        a.putpixel((0, i), (0, int(round(max(0.0, min(1.0, v * v / max(alpha_from, alpha_to, 1e-6))) * 255))))
    buf = io.BytesIO()
    a.convert("RGBA").save(buf, "PNG")
    c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), x0, y0, x1 - x0, y1 - y0, mask="auto")


def _draw_logo(c, raw: bytes, x: float, top: float, width: float) -> float:
    """Our logo at (x, top) `width` wide; returns its height."""
    from reportlab.lib.utils import ImageReader
    if not raw:
        return 0.0
    img = ImageReader(io.BytesIO(raw))
    iw, ih = img.getSize()
    h = width * ih / iw
    c.drawImage(img, x, top - h, width, h, mask="auto")
    return h


def _fit_size(text: str, face: str, size: float, width: float, floor: float = 10) -> float:
    from reportlab.pdfbase.pdfmetrics import stringWidth
    while size > floor and stringWidth(text, face, size) > width:
        size -= 1
    return size


def _wrap(text: str, face: str, size: float, width: float) -> list:
    """Lines that fit `width`; a line that needs two breaks at the comma nearest its middle (an address)."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    if stringWidth(text, face, size) <= width:
        return [text]
    # Phone numbers ("040-3520 9199 • +91 99486 01899 • …") break between numbers, never inside one.
    parts = [p.strip() for p in re.split(r"\s+(?:•|/|\|)\s+", text) if p.strip()]
    if len(parts) > 1 and all(stringWidth(p, face, size) <= width for p in parts):
        sep = next(m.group(0).strip() for m in re.finditer(r"\s+(?:•|/|\|)\s+", text))
        out, line = [], ""
        for p in parts:
            cand = f"{line} {sep} {p}" if line else p
            if line and stringWidth(cand, face, size) > width:
                out.append(line)
                line = p
            else:
                line = cand
        return out + [line]
    commas = [m.end() for m in re.finditer(r",\s*", text)]
    if commas:
        mid = len(text) / 2
        cut = min(commas, key=lambda k: abs(k - mid))
        a, b = text[:cut].strip(), text[cut:].strip()
        if stringWidth(a, face, size) <= width and stringWidth(b, face, size) <= width:
            return [a, b]
    out, line = [], ""
    for word in text.split():
        cand = f"{line} {word}".strip()
        if line and stringWidth(cand, face, size) > width:
            out.append(line)
            line = word
        else:
            line = cand
    return out + ([line] if line else [])


def cover_page(writer, size, image, logos: dict, title: str, subtitle: str) -> None:
    """MAP's cover (as Cimento's): the photo full page, white logo top left, the name in script, a line in caps."""
    w, h = size
    page = _new_page(writer, size, 0, image, [0, 0, w, h], background=colour(CREAM))
    script, light = _font("title"), _font("light")
    title = re.sub(r"\s+", " ", title or "").strip()[:40]
    subtitle = re.sub(r"\s+", " ", subtitle or "").strip()[:70].upper()

    def draw(c):
        _shade(c, 0, h * 0.62, w, h, 0.0, 0.42)               # top: the logo reads on any photo
        _shade(c, 0, 0, w, h * 0.42, 0.5, 0.0)                # bottom: the name reads too
        margin = w * 0.1
        _draw_logo(c, logos.get("light") or logos.get("dark") or b"", margin, h - h * 0.085, w * 0.36)
        c.setFillColorRGB(1, 1, 1)
        if title:
            size_ = _fit_size(title, script, 150, w - 2 * margin + 10, 40)
            t = c.beginText()
            t.setTextRenderMode(2)                            # fill and a thin stroke: a fuller script line
            c.setStrokeColorRGB(1, 1, 1)
            c.setLineWidth(size_ / 70)
            t.setFont(script, size_)
            t.setTextOrigin(margin - 4, h * 0.2)
            t.textLine(title)
            c.drawText(t)
        if subtitle:
            t = c.beginText()
            t.setTextRenderMode(0)
            t.setFont(light, _fit_size(subtitle, light, 13, w - 2 * margin, 8))
            t.setCharSpace(2.2)
            t.setTextOrigin(margin, h * 0.2 - 32)
            t.textLine(subtitle)
            c.setFillColorRGB(1, 1, 1)
            c.drawText(t)
        # The thin gold tab of MAP's pages.
        c.setFillColorRGB(*colour(GOLD))
        c.rect(margin, h * 0.2 - 46, 46, 2.2, stroke=0, fill=1)
    _merge(page, size, draw)


def _qr(c, text: str, x: float, y: float, side: float, rgb) -> None:
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib.colors import Color

    widget = QrCodeWidget(text, barLevel="M")
    widget.barFillColor = Color(*rgb)
    widget.barStrokeColor = Color(*rgb)
    x0, y0, x1, y1 = widget.getBounds()
    d = Drawing(side, side, transform=[side / (x1 - x0), 0, 0, side / (y1 - y0), 0, 0])
    d.add(widget)
    renderPDF.draw(d, c, x, y)


def back_page(writer, size, image, logos: dict, color, lines: list, link: str) -> None:
    """MAP's back cover (as Cimento's / Marmarino's): a brand colour, a framed photo, and along the bottom our
    logo | a QR code to the website | phone, address, website."""
    w, h = size
    bg = colour(color)
    frame = [w * 0.118, h * 0.275, w * 0.882, h * 0.94]
    page = _new_page(writer, size, None, image, frame, background=bg)
    regular, semibold = _font("regular"), _font("semibold")
    lines = [re.sub(r"\s+", " ", str(v)).strip()[:160] for v in (lines or []) if str(v or "").strip()][:5]
    link = re.sub(r"\s+", "", str(link or ""))[:200]

    def draw(c):
        left = frame[0]
        base = h * 0.155
        _draw_logo(c, logos.get("light") or b"", left, base + 34, w * 0.25)
        x = left + w * 0.25 + 18
        c.setStrokeColorRGB(1, 1, 1)
        c.setStrokeAlpha(0.7)
        c.setLineWidth(0.8)
        c.line(x, base - 18, x, base + 40)
        c.setStrokeAlpha(1)
        x += 14
        if link:
            target = link if re.match(r"^[a-z]+:", link, re.I) else f"https://{link.lstrip('/')}"
            _qr(c, target, x, base - 2, 40, (1, 1, 1))
            c.setFillColorRGB(1, 1, 1)
            c.setFont(regular, 6.5)                 # 6.5 pt: the smallest that prints clean
            c.drawString(x, base - 10, "SCAN TO")
            c.drawString(x, base - 18, "CONNECT")
            x += 50
        width = frame[2] - x
        y = base + 30
        for i, line in enumerate(lines):
            face, size_ = (semibold, 11.5) if i == 0 else (regular, 8.6)
            c.setFillColorRGB(*(accent(bg) if i == 0 else (1, 1, 1)))
            for part in _wrap(line, face, size_, width)[:3]:
                c.setFont(face, size_)
                c.drawString(x, y, part)
                y -= size_ * 1.32
            y -= 2
        c.setFillColorRGB(*colour(GOLD))
        c.rect(w - 14, 22, 14, 7, stroke=0, fill=1)
    _merge(page, size, draw)


def apply(writer, look: dict, images: list, sizes: list, logos: dict) -> tuple:
    """Our cover and back cover (after the partner's are dropped). Returns (cover made, back cover made)."""
    look = look or {}
    by_id = {im["id"]: im for im in images if im.get("idnum")}
    made = [False, False]
    cover, back = look.get("cover") or {}, look.get("back") or {}
    size = sizes[0] if sizes else (595.28, 841.89)
    if cover.get("on") and by_id.get(cover.get("picture")):
        cover_page(writer, size, by_id[cover["picture"]], logos, str(cover.get("title") or ""), str(cover.get("subtitle") or ""))
        made[0] = True
    if back.get("on") and by_id.get(back.get("picture")):
        back_page(writer, sizes[-1] if sizes else size, by_id[back["picture"]], logos, back.get("color") or "slate",
                  list(back.get("lines") or []), str(back.get("link") or ""))
        made[1] = True
    return tuple(made)
