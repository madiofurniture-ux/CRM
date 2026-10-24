"""Draws the Doors & Windows typology library (backend/assets/brand/madio/typologies/<code>.png).

    python backend/tools/gen_typologies.py

Elevation drawings in the conventions the trade reads: a fixed pane carries diagonals, a sliding shutter an arrow,
an opening shutter the hinge triangle (its point on the hinge side) and a lever handle. Charcoal powder-coated
frame, tinted toughened glass with a soft reflection, a hairline ground shadow, transparent background, no text
(the quotation prints the typology's name beside the picture). Pure Pillow, deterministic: run it again and the
same files come out, so a change to a drawing is a change to this file.
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "assets" / "brand" / "madio" / "typologies"
SS = 4                      # drawn at 4x and reduced: smooth edges
LONG = 460                  # longest side of the finished picture, px
PAD = 18                    # room around the frame for the ground shadow

FRAME = (46, 51, 56, 255)
FRAME_HI = (92, 99, 107, 255)
GLASS_TOP = (214, 238, 247)
GLASS_BOT = (150, 198, 222)
MARK = (70, 98, 114, 150)
INK = (46, 51, 56, 255)
SILVER = (205, 210, 216, 255)
SILVER_EDGE = (120, 126, 134, 255)

# code: (name used in the library, width : height, builder key, builder arguments)
SPECS = {
    "T-01": ("Sliding Window – 3 Track", (3.0, 1.55), "row", dict(kinds=["SR", "SB", "SL"], thick=1.0)),
    "T-02": ("Openable / Casement Window", (1.0, 1.55), "row", dict(kinds=["OR"])),
    "T-03": ("Fixed Window – Single Panel", (1.0, 1.55), "row", dict(kinds=["F"])),
    "T-04": ("Fixed Window – 2 Panel", (2.0, 1.55), "row", dict(kinds=["F", "F"])),
    "T-05": ("Fixed Window – 3 Panel", (3.0, 1.55), "row", dict(kinds=["F", "F", "F"])),
    "T-06": ("Fixed Window – 3 Panel (Variant)", (3.4, 1.4), "row", dict(kinds=["F", "F", "F"])),
    "T-07": ("Louvered Ventilator", (1.0, 1.1), "row", dict(kinds=["LV"])),
    "T-08": ("Aluminium Openable Door", (1.0, 2.3), "door", dict(kinds=["OR"])),
    "T-09": ("Openable + Fixed Window", (2.0, 1.55), "row", dict(kinds=["F", "OR"])),
    "T-10": ("Sliding Window – 2 Track", (2.0, 1.4), "row", dict(kinds=["SR", "SL"], thick=1.0)),
    "T-11": ("Sliding Window – 3 Track (2 + 1 Fixed)", (3.0, 1.55), "row", dict(kinds=["SR", "SL", "F"], thick=1.0)),
    "T-12": ("Sliding Window – 4 Track (3 + 1 Fixed)", (4.0, 1.55), "row", dict(kinds=["SR", "SB", "SL", "F"], thick=1.0)),
    "T-13": ("Sliding Door – 2 Track", (2.0, 2.3), "door", dict(kinds=["SR", "SL"], thick=1.0)),
    "T-14": ("Fixed Window with Exhaust Fan Gap", (1.1, 1.55), "fan", {}),
    "T-15": ("L-Corner Fixed Window", (2.6, 1.55), "corner", {}),
    "T-16": ("Fixed Glass with U-Profile (Railing)", (2.4, 1.2), "railing", {}),
    "T-17": ("French Door – 2 Shutter", (2.0, 2.3), "door", dict(kinds=["OL", "OR"])),
}


# ── drawing helpers (all coordinates are in the supersampled canvas) ────────────────────────────────────────
def _gradient(w: int, h: int) -> Image.Image:
    """Tinted glass: light at the top, a little deeper at the bottom."""
    col = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(h - 1, 1)
        col.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(GLASS_TOP, GLASS_BOT)))
    return col.resize((w, h))


def _glass(img: Image.Image, box, reflect: bool = True) -> None:
    x0, y0, x1, y1 = [round(v) for v in box]
    w, h = x1 - x0, y1 - y0
    if w < 2 or h < 2:
        return
    img.paste(_gradient(w, h), (x0, y0))
    if reflect:                                   # two soft diagonal streaks, clipped to the pane
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for a, b, alpha in ((0.18, 0.34, 70), (0.42, 0.50, 45)):
            d.polygon([(w * a, 0), (w * b, 0), (w * (b - 0.28), h), (w * (a - 0.28), h)], fill=(255, 255, 255, alpha))
        img.paste(layer, (x0, y0), layer)


def _line(d, p, q, width, fill):
    d.line([p, q], fill=fill, width=width)


def _arrow(d, cx, cy, length, direction, width):
    """direction: -1 left, +1 right, 0 both."""
    half = length / 2
    head = width * 4
    def tip(x, sign):
        d.polygon([(x, cy), (x - sign * head, cy - head * 0.6), (x - sign * head, cy + head * 0.6)], fill=INK)
    d.line([(cx - half, cy), (cx + half, cy)], fill=INK, width=width)
    if direction >= 0:
        tip(cx + half, 1)
    if direction <= 0:
        tip(cx - half, -1)


def _handle(d, x, y, vertical_len, width, lever=False):
    """A lever / pull on a stile, drawn in brushed silver."""
    d.rounded_rectangle([x - width, y - vertical_len / 2, x + width, y + vertical_len / 2], radius=width, fill=SILVER,
                        outline=SILVER_EDGE, width=max(1, width // 3))
    if lever:
        d.rounded_rectangle([x - width * 5, y + vertical_len / 2 - width * 2, x + width, y + vertical_len / 2],
                            radius=width, fill=SILVER, outline=SILVER_EDGE, width=max(1, width // 3))


def _pane(img, d, box, kind, m, thick=0.0):
    """One shutter: its glass and the symbol for how it behaves."""
    x0, y0, x1, y1 = box
    _glass(img, box, reflect=kind != "LV")
    w, h = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    lw = max(2, round(m * 0.14))
    if kind == "F":
        _line(d, (x0, y0), (x1, y1), lw, MARK)
        _line(d, (x0, y1), (x1, y0), lw, MARK)
    elif kind in ("SR", "SL", "SB"):
        _arrow(d, cx, cy, min(w * 0.55, m * 9), {"SR": 1, "SL": -1, "SB": 0}[kind], max(lw, round(m * 0.2)))
        side = x1 if kind == "SR" else x0                               # the interlock stile carries the pull
        _handle(d, side + (-m * 0.6 if kind == "SR" else m * 0.6), cy, h * 0.2, max(3, round(m * 0.24)))
    elif kind in ("OL", "OR"):
        hinge = x0 if kind == "OL" else x1                              # hinge side: where the triangle points
        free = x1 if kind == "OL" else x0
        for yy in (y0, y1):
            _line(d, (free, yy), (hinge, cy), lw, MARK)
        _handle(d, free + (m * 0.55 if kind == "OL" else -m * 0.55), cy, h * 0.14, max(2, round(m * 0.17)), lever=False)
    elif kind == "LV":
        n = max(6, round(h / (m * 1.5)))
        gap = h / n
        d.rectangle([x0, y0, x1, y1], fill=(120, 128, 138, 255))
        for i in range(n):
            yy = y0 + gap * i
            d.rectangle([x0, yy + gap * 0.08, x1, yy + gap * 0.62], fill=(214, 220, 226, 255))        # blade face
            d.rectangle([x0, yy + gap * 0.62, x1, yy + gap * 0.86], fill=(150, 158, 168, 255))        # its underside
            d.line([(x0, yy + gap * 0.08), (x1, yy + gap * 0.08)], fill=(246, 248, 250, 255), width=lw)


def _frame(d, box, m):
    """Outer frame: charcoal with a lighter inner bevel."""
    x0, y0, x1, y1 = box
    d.rectangle([x0, y0, x1, y1], fill=FRAME)
    d.rectangle([x0 + m * 0.18, y0 + m * 0.18, x1 - m * 0.18, y1 - m * 0.18], outline=FRAME_HI, width=max(1, round(m * 0.1)))


def _row(img, d, box, kinds, m, thick=0.0, widths=None):
    """Shutters side by side inside the frame; `thick` makes the dividers wider (sliding interlocks)."""
    x0, y0, x1, y1 = box
    n = len(kinds)
    inner0, inner1 = x0 + m, x1 - m
    div = m * (1.25 if thick else 0.85)
    avail = inner1 - inner0 - div * (n - 1)
    ws = widths or [1] * n
    unit = avail / sum(ws)
    x = inner0
    for i, k in enumerate(kinds):
        w = unit * ws[i]
        _pane(img, d, (x, y0 + m, x + w, y1 - m), k, m)
        x += w
        if i < n - 1:
            d.rectangle([x, y0 + m, x + div, y1 - m], fill=FRAME)
            d.line([(x + div / 2, y0 + m), (x + div / 2, y1 - m)], fill=FRAME_HI, width=max(1, round(m * 0.08)))
            x += div


# ── typology builders ─────────────────────────────────────────────────────────────────────────────────────
def _build_row(img, d, box, m, kinds, thick=0.0):
    _frame(d, box, m)
    _row(img, d, box, kinds, m, thick)


def _build_door(img, d, box, m, kinds, thick=0.0):
    x0, y0, x1, y1 = box
    _frame(d, box, m * 1.25)
    _row(img, d, (x0, y0, x1, y1), kinds, m * 1.25, thick)
    d.rectangle([x0 + m * 1.25, y1 - m * 4.4, x1 - m * 1.25, y1 - m * 1.25], fill=(58, 64, 70, 255))   # kick plate
    d.rectangle([x0, y1 - m * 0.55, x1, y1], fill=(150, 156, 162, 255))                                # threshold


def _build_fan(img, d, box, m):
    x0, y0, x1, y1 = box
    _frame(d, box, m)
    top_h = (y1 - y0) * 0.36
    fan = (x0 + m, y0 + m, x1 - m, y0 + top_h)
    d.rectangle(fan, fill=(226, 230, 234, 255))
    cx, cy = (fan[0] + fan[2]) / 2, (fan[1] + fan[3]) / 2
    r = min(fan[2] - fan[0], fan[3] - fan[1]) * 0.42
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(246, 248, 250, 255), outline=SILVER_EDGE, width=max(2, round(m * 0.14)))
    for k in range(4):                                                 # exhaust-fan blades
        a = k * math.pi / 2 + 0.35
        d.polygon([(cx, cy), (cx + r * 0.9 * math.cos(a - 0.5), cy + r * 0.9 * math.sin(a - 0.5)),
                   (cx + r * 0.9 * math.cos(a + 0.45), cy + r * 0.9 * math.sin(a + 0.45))], fill=(120, 128, 138, 255))
    d.ellipse([cx - r * 0.14, cy - r * 0.14, cx + r * 0.14, cy + r * 0.14], fill=INK)
    d.rectangle([x0 + m, y0 + top_h, x1 - m, y0 + top_h + m * 0.85], fill=FRAME)
    _pane(img, d, (x0 + m, y0 + top_h + m * 0.85, x1 - m, y1 - m), "F", m)


def _build_corner(img, d, box, m):
    """Two fixed panes meeting at a corner post, the right one foreshortened as seen from the front."""
    x0, y0, x1, y1 = box
    h = y1 - y0
    xc = x0 + (x1 - x0) * 0.58
    skew = h * 0.015
    left = (x0, y0, xc, y1)
    d.rectangle(left, fill=FRAME)
    _pane(img, d, (x0 + m, y0 + m, xc - m * 0.4, y1 - m), "F", m)
    right = Image.new("RGBA", img.size, (0, 0, 0, 0))
    rd = ImageDraw.Draw(right)
    rd.polygon([(xc, y0 + skew), (x1, y0), (x1, y1), (xc, y1 - skew)], fill=FRAME)
    pane = Image.new("RGBA", img.size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(pane)
    pd.polygon([(xc + m * 0.4, y0 + skew + m), (x1 - m, y0 + m), (x1 - m, y1 - m), (xc + m * 0.4, y1 - skew - m)], fill=(255, 255, 255, 255))
    mask = pane.split()[3]
    glass = Image.new("RGBA", img.size)
    glass.paste(_gradient(img.size[0], img.size[1]), (0, 0))
    img.paste(right, (0, 0), right)
    img.paste(glass, (0, 0), mask)
    for p, q in (((xc + m * 0.4, y0 + skew + m), (x1 - m, y1 - m)), ((xc + m * 0.4, y1 - skew - m), (x1 - m, y0 + m))):
        _line(d, p, q, max(2, round(m * 0.14)), MARK)
    d.rectangle([xc - m * 0.7, y0 + skew * 0.4, xc + m * 0.7, y1 - skew * 0.4], fill=FRAME)         # corner post
    d.line([(xc, y0 + skew * 0.4), (xc, y1 - skew * 0.4)], fill=FRAME_HI, width=max(1, round(m * 0.1)))


def _build_railing(img, d, box, m):
    """Frameless toughened glass held in a U-channel at the foot, with a slim top rail."""
    x0, y0, x1, y1 = box
    rail_h, base_h = m * 0.9, m * 1.9
    n = 3
    gap = m * 0.5
    pw = ((x1 - x0) - gap * (n - 1)) / n
    for i in range(n):
        px = x0 + i * (pw + gap)
        _glass(img, (px, y0 + rail_h, px + pw, y1 - base_h))
        _line(d, (px, y0 + rail_h), (px + pw, y1 - base_h), max(2, round(m * 0.14)), MARK)
        _line(d, (px, y1 - base_h), (px + pw, y0 + rail_h), max(2, round(m * 0.14)), MARK)
    d.rounded_rectangle([x0 - m * 0.4, y0, x1 + m * 0.4, y0 + rail_h], radius=rail_h / 2, fill=SILVER, outline=SILVER_EDGE, width=2)
    d.rectangle([x0 - m * 0.4, y1 - base_h, x1 + m * 0.4, y1], fill=FRAME)                         # the 19 mm "U"
    d.rectangle([x0 - m * 0.4 + m * 0.3, y1 - base_h + m * 0.3, x1 + m * 0.4 - m * 0.3, y1 - m * 0.3], outline=FRAME_HI, width=2)


BUILDERS = {"row": _build_row, "door": _build_door, "fan": _build_fan, "corner": _build_corner, "railing": _build_railing}


def draw(code: str) -> Image.Image:
    _name, (aw, ah), kind, args = SPECS[code]
    scale = (LONG - 2 * PAD) / max(aw, ah)
    fw, fh = round(aw * scale), round(ah * scale)
    cw, ch = fw + 2 * PAD, fh + 2 * PAD
    big = Image.new("RGBA", (cw * SS, ch * SS), (0, 0, 0, 0))
    box = (PAD * SS, PAD * SS, (PAD + fw) * SS, (PAD + fh) * SS)
    m = min(fw, fh) * SS * 0.052                                        # profile width, proportional to the opening
    shadow = Image.new("RGBA", big.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([box[0] + 4 * SS, box[1] + 7 * SS, box[2] + 4 * SS, box[3] + 7 * SS], radius=4 * SS,
                                             fill=(20, 30, 40, 70))
    big.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(5 * SS)))
    layer = Image.new("RGBA", big.size, (0, 0, 0, 0))
    BUILDERS[kind](layer, ImageDraw.Draw(layer), box, m, **args)
    big.alpha_composite(layer)
    return big.resize((cw, ch), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for code in SPECS:
        img = draw(code)
        img.save(OUT / f"{code}.png", optimize=True)
        print(code, img.size, (OUT / f"{code}.png").stat().st_size, "bytes")


if __name__ == "__main__":
    main()
