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
    # T-18 onward: MADIO's 75-design Typology Library (MADIO Quote Generator with Design Library.xlsx), less the
    # ones above that already draw the same pattern. Server.py's QUOTE_TYPOLOGY_DEFAULTS carries the matching
    # name/pattern/category; this file only needs the elevation.
    "T-18": ("2-Panel Sliding – 3-Track with Mesh", (3.0, 1.55), "row", dict(kinds=["SR", "SL", "M"])),
    "T-19": ("2-Panel Sliding + Top Fixed Fanlight", (2.0, 1.8), "stack", dict(bands=[["F"], ["SR", "SL"]])),
    "T-20": ("2-Panel Sliding + Top-Hung Vent", (2.0, 1.8), "stack", dict(bands=[["TH"], ["SR", "SL"]])),
    "T-21": ("2-Panel Sliding + Bottom Fixed Glass", (2.0, 1.8), "stack", dict(bands=[["SR", "SL"], ["F"]])),
    "T-22": ("2-Panel Sliding – Slim-Line", (2.0, 1.4), "row", dict(kinds=["SR", "SL"])),
    "T-23": ("2-Panel Sliding + Mesh + Top Fixed", (2.4, 1.8), "stack", dict(bands=[["F"], ["SR", "SL", "M"]])),
    "T-24": ("3-Track 2-Sliding Window (Without Mesh)", (3.0, 1.55), "row", dict(kinds=["SR", "SL", "E"])),
    "T-25": ("1 Fixed + 1 Sliding Window", (2.0, 1.55), "row", dict(kinds=["F", "SR"])),
    "T-26": ("3-Track Sliding + Mesh + Top Vent", (3.0, 1.9), "stack", dict(bands=[["TH"], ["SR", "SL", "M"]])),
    "T-27": ("3-Panel Sliding – Fixed Centre", (3.2, 1.55), "row", dict(kinds=["SR", "F", "SL"])),
    "T-28": ("3-Panel Sliding + Mesh (4-Track)", (4.0, 1.55), "row", dict(kinds=["SR", "SB", "SL", "M"])),
    "T-29": ("3-Panel Sliding + Top Fixed Fanlight", (3.0, 1.9), "stack", dict(bands=[["F"], ["SR", "SB", "SL"]])),
    "T-30": ("3-Panel Sliding + Top-Hung Vents", (3.0, 1.9), "stack", dict(bands=[["TH"], ["SR", "SB", "SL"]])),
    "T-31": ("3-Panel Sliding – Slim-Line", (3.0, 1.55), "row", dict(kinds=["SR", "SB", "SL"])),
    "T-32": ("4-Shutter Centre-Opening Sliding Window", (4.0, 1.55), "row", dict(kinds=["SR", "SL", "SR", "SL"])),
    "T-33": ("4-Panel Sliding Window – 2 Fixed + 2 Sliding", (4.0, 1.55), "row", dict(kinds=["F", "SR", "SL", "F"])),
    "T-34": ("Single Casement Window", (1.0, 1.55), "row", dict(kinds=["OR"])),
    "T-35": ("Casement Window with Insect Mesh", (2.0, 1.55), "row", dict(kinds=["OR", "M"])),
    "T-36": ("2-Panel Opening – French Casement", (2.0, 1.55), "row", dict(kinds=["OL", "OR"])),
    "T-37": ("2-Panel Opening + Top Fixed Fanlight", (2.0, 1.9), "stack", dict(bands=[["F"], ["OL", "OR"]])),
    "T-38": ("2-Panel Opening + Top-Hung Vents", (2.0, 1.9), "stack", dict(bands=[["TH", "TH"], ["OL", "OR"]])),
    "T-39": ("2-Panel Opening with Insect Mesh", (2.6, 1.55), "row", dict(kinds=["OL", "OR", "M"])),
    "T-40": ("2-Panel Opening + Bottom Fixed Glass", (2.0, 1.9), "stack", dict(bands=[["OL", "OR"], ["F"]])),
    "T-41": ("2-Panel Opening – Side-Hung + Tilt & Turn", (2.0, 1.55), "row", dict(kinds=["OR", "TT"])),
    "T-42": ("Fixed Centre + Twin Casements", (3.0, 1.55), "row", dict(kinds=["OL", "F", "OR"])),
    "T-43": ("Tilt & Turn Window", (1.0, 1.55), "row", dict(kinds=["TT"])),
    "T-44": ("Floor-to-Ceiling Fixed + Casement", (2.0, 2.3), "row", dict(kinds=["F", "OR"])),
    "T-45": ("Top-Hung + Lower Fixed – Single", (1.1, 1.9), "stack", dict(bands=[["TH"], ["F"]])),
    "T-46": ("Twin Top-Hung + Lower Fixed", (2.2, 1.9), "stack", dict(bands=[["TH", "TH"], ["F"]])),
    "T-47": ("Top-Hung + Fixed + Bottom Vent", (1.2, 2.3), "stack", dict(bands=[["TH"], ["F"], ["HO"]])),
    "T-48": ("Top-Hung + Split Lower Fixed", (2.0, 1.9), "stack", dict(bands=[["TH"], ["F", "F"]])),
    "T-49": ("Top-Hung + Lower Fixed + Side Casement", (1.8, 1.9), "stack", dict(bands=[["TH"], ["F", "OR"]])),
    "T-50": ("Bottom-Hung (Hopper) Top + Lower Fixed", (1.1, 1.9), "stack", dict(bands=[["HO"], ["F"]])),
    "T-51": ("Fixed Window with Top Fixed Fanlight", (1.4, 1.9), "stack", dict(bands=[["F"], ["F"]], weights=[0.3, 0.7])),
    "T-52": ("Ventilator – Top-Hung", (0.9, 0.9), "row", dict(kinds=["TH"])),
    "T-53": ("Ventilator – Louvered", (0.9, 0.9), "row", dict(kinds=["LV"])),
    "T-54": ("Ventilator – Bottom-Hung (Hopper)", (0.9, 0.9), "row", dict(kinds=["HO"])),
    "T-55": ("Ventilator – Top-Hung + Side Fixed", (1.6, 0.9), "row", dict(kinds=["TH", "F"])),
    "T-56": ("Ventilator – 2-Panel Sliding", (1.1, 0.9), "row", dict(kinds=["SR", "SL"])),
    "T-57": ("Ventilator – Louvers + Fixed Glass", (0.9, 1.3), "stack", dict(bands=[["LV"], ["F"]])),
    "T-58": ("Ventilator with Exhaust Fan", (1.1, 1.55), "fan", {}),
    "T-59": ("2-Track 2-Sliding Door", (2.0, 2.3), "door", dict(kinds=["SR", "SL"])),
    "T-60": ("3-Track 2-Sliding Door (Without Mesh)", (3.0, 2.3), "door", dict(kinds=["SR", "SL", "E"])),
    "T-61": ("3-Track 2-Sliding Door + Mesh", (3.0, 2.3), "door", dict(kinds=["SR", "SL", "M"])),
    "T-62": ("3-Track 3-Sliding Door", (3.0, 2.3), "door", dict(kinds=["SR", "SB", "SL"])),
    "T-63": ("2 Fixed + 2 Sliding Door (Centre Opening)", (4.0, 2.3), "door", dict(kinds=["F", "SR", "SL", "F"])),
    "T-64": ("Lift & Slide Door (1 Fixed + 1 Sliding)", (2.0, 2.3), "door", dict(kinds=["F", "LS"])),
    "T-65": ("Lift & Slide Door (4-Panel Centre Opening)", (4.0, 2.3), "door", dict(kinds=["F", "LS", "LS", "F"])),
    "T-66": ("3-Panel Stacking (Telescopic) Sliding Door", (3.0, 2.3), "door", dict(kinds=["F", "SR", "SL"])),
    "T-67": ("Sliding Door + Top Fixed Fanlight", (2.0, 2.8), "stack", dict(bands=[["F"], ["SR", "SL"]])),
    "T-68": ("Slim-Line Minimal Sliding Door", (2.0, 2.5), "door", dict(kinds=["SR", "SL"])),
    "T-69": ("Slide & Fold Door 3+0", (3.0, 2.3), "fold", dict(left=3)),
    "T-70": ("Slide & Fold Door 3+1", (4.0, 2.3), "fold", dict(left=3, extra="OR")),
    "T-71": ("Slide & Fold Door 5+0", (5.0, 2.3), "fold", dict(left=5)),
    "T-72": ("Slide & Fold Door 5+1", (6.0, 2.3), "fold", dict(left=5, extra="OR")),
    "T-73": ("Slide & Fold Door 2+2 (Centre Opening)", (4.0, 2.3), "fold", dict(left=2, right=2)),
    "T-74": ("Slide & Fold Door 3+3", (6.0, 2.3), "fold", dict(left=3, right=3)),
    "T-75": ("Bi-Fold Window 3+0", (3.0, 1.55), "fold", dict(left=3)),
    "T-76": ("Bi-Fold Window 5+0", (5.0, 1.55), "fold", dict(left=5)),
    "T-77": ("Slide & Fold Door 3+1 + Top Fanlight", (4.0, 2.8), "stack", dict(bands=[["F"], ["SR", "SL", "SR", "OR"]])),
    "T-78": ("Single Casement Door", (1.0, 2.3), "door", dict(kinds=["OR"])),
    "T-79": ("French Door (Double Casement)", (2.0, 2.3), "door", dict(kinds=["OL", "OR"])),
    "T-80": ("Casement Door + Side Light", (2.0, 2.3), "door", dict(kinds=["OR", "F"])),
    "T-81": ("French Door + Top Fanlight", (2.0, 2.8), "stack", dict(bands=[["F"], ["OL", "OR"]])),
    "T-82": ("Pivot Entrance Door", (1.2, 2.4), "door", dict(kinds=["OR"], pivot=True)),
    "T-83": ("Casement Door with Mesh Shutter", (2.0, 2.3), "door", dict(kinds=["OR", "M"])),
    "T-84": ("Shopfront: Double Door + Fixed Sides", (4.5, 2.5), "door", dict(kinds=["F", "OR", "OR", "F"])),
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
    """One shutter: its glass and the symbol for how it behaves.

    F fixed, SR/SL/SB sliding right/left/both, OR/OL openable (hinge on the
    right/left), LV louvered, M insect mesh, TH top-hung vent, HO bottom-hung
    (hopper) vent, TT tilt & turn, LS lift & slide, E an empty / free track."""
    x0, y0, x1, y1 = box
    if kind != "M":
        _glass(img, box, reflect=kind not in ("LV", "E"))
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
    elif kind == "LS":                                                  # lift & slide: the slide arrow plus a lift chevron
        _arrow(d, cx, cy, min(w * 0.55, m * 9), 1, max(lw, round(m * 0.2)))
        ch = min(w * 0.18, m * 3)
        d.line([(cx - ch, y1 - m * 1.6), (cx, y1 - m * 2.6), (cx + ch, y1 - m * 1.6)], fill=INK, width=lw, joint="curve")
    elif kind in ("OL", "OR"):
        hinge = x0 if kind == "OL" else x1                              # hinge side: where the triangle points
        free = x1 if kind == "OL" else x0
        for yy in (y0, y1):
            _line(d, (free, yy), (hinge, cy), lw, MARK)
        _handle(d, free + (m * 0.55 if kind == "OL" else -m * 0.55), cy, h * 0.14, max(2, round(m * 0.17)), lever=False)
    elif kind == "TT":                                                  # tilt & turn: a turn triangle plus a tilt mark at top
        hinge, free = x0, x1
        for yy in (y0, y1):
            _line(d, (free, yy), (hinge, cy), lw, MARK)
        _line(d, (x0 + w * 0.5, y0), (x1 - w * 0.12, y0 + h * 0.16), lw, MARK)
        _handle(d, free - m * 0.55, cy, h * 0.14, max(2, round(m * 0.17)))
    elif kind in ("TH", "HO"):                                          # top-hung / bottom-hung (hopper) vent: a hinge triangle
        hinge_y, free_y = (y0, y1) if kind == "TH" else (y1, y0)
        for xx in (x0, x1):
            _line(d, (xx, free_y), (cx, hinge_y), lw, MARK)
        _handle(d, cx, free_y + (m * 0.6 if kind == "TH" else -m * 0.6), w * 0.16, max(2, round(m * 0.17)))
    elif kind == "LV":
        n = max(6, round(h / (m * 1.5)))
        gap = h / n
        d.rectangle([x0, y0, x1, y1], fill=(120, 128, 138, 255))
        for i in range(n):
            yy = y0 + gap * i
            d.rectangle([x0, yy + gap * 0.08, x1, yy + gap * 0.62], fill=(214, 220, 226, 255))        # blade face
            d.rectangle([x0, yy + gap * 0.62, x1, yy + gap * 0.86], fill=(150, 158, 168, 255))        # its underside
            d.line([(x0, yy + gap * 0.08), (x1, yy + gap * 0.08)], fill=(246, 248, 250, 255), width=lw)
    elif kind == "M":                                                   # insect mesh: a fine crosshatch, no glass sheen
        d.rectangle([x0, y0, x1, y1], fill=(222, 226, 222, 255))
        step = max(3, round(m * 0.45))
        for xx in range(round(x0), round(x1), step):
            d.line([(xx, y0), (xx, y1)], fill=(176, 182, 176, 200), width=1)
        for yy in range(round(y0), round(y1), step):
            d.line([(x0, yy), (x1, yy)], fill=(176, 182, 176, 200), width=1)
        d.rectangle([x0, y0, x1, y1], outline=MARK, width=lw)
    elif kind == "E":                                                   # empty / free track: no shutter, just the recess
        d.rectangle([x0, y0, x1, y1], fill=(236, 238, 238, 255))
        d.rectangle([x0, y0, x1, y1], outline=(210, 214, 214, 255), width=max(1, round(m * 0.12)))
        for i in (0.3, 0.5, 0.7):                                       # the empty aluminium track grooves
            d.line([(x0, y0 + h * i), (x1, y0 + h * i)], fill=(210, 214, 214, 255), width=max(1, round(m * 0.08)))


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


def _build_door(img, d, box, m, kinds, thick=0.0, pivot=False):
    x0, y0, x1, y1 = box
    _frame(d, box, m * 1.25)
    _row(img, d, (x0, y0, x1, y1), kinds, m * 1.25, thick)
    d.rectangle([x0 + m * 1.25, y1 - m * 4.4, x1 - m * 1.25, y1 - m * 1.25], fill=(58, 64, 70, 255))   # kick plate
    d.rectangle([x0, y1 - m * 0.55, x1, y1], fill=(150, 156, 162, 255))                                # threshold
    if pivot:                                                          # an offset floor pivot, not a hinge at the jamb
        px, py, r = x0 + (x1 - x0) * 0.3, y1 - m * 2, m * 0.22
        d.ellipse([px - r, py - r, px + r, py + r], fill=SILVER, outline=SILVER_EDGE, width=2)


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


def _chevron(d, cx, cy, size, sign, width):
    """A small ‹ / › mark pointing the way panels fold and stack."""
    d.line([(cx + sign * size, cy - size), (cx, cy), (cx + sign * size, cy + size)], fill=INK, width=width, joint="curve")


def _stack_row(img, d, box, kinds, m, inset=0.0):
    """One band of a stack: panes side by side, insetting the band's own edges only lightly (the outer frame
    already carries the full profile width around the whole typology)."""
    x0, y0, x1, y1 = box
    n = len(kinds)
    div = m * 0.7
    avail = (x1 - x0) - div * (n - 1)
    w = avail / n
    x = x0
    for i, k in enumerate(kinds):
        _pane(img, d, (x, y0 + inset, x + w, y1 - inset), k, m)
        x += w
        if i < n - 1:
            d.rectangle([x, y0 + inset, x + div, y1 - inset], fill=FRAME)
            x += div


def _build_stack(img, d, box, m, bands, weights=None):
    """Horizontal bands stacked vertically — a vent or a fixed fanlight above (or a fixed pane below) a row of
    shutters — each its own row of panes, separated by a frame divider. `bands`: a list of kind-lists, top to
    bottom. `weights`: their relative heights (vent/fanlight bands default thinner than the main row)."""
    x0, y0, x1, y1 = box
    _frame(d, box, m)
    n = len(bands)
    if weights is None:
        weights = [0.32, 0.68] if n == 2 else [0.24, 0.52, 0.24] if n == 3 else [1] * n
    total = sum(weights)
    inner_x0, inner_x1 = x0 + m, x1 - m
    div = m * 0.85
    avail_h = (y1 - m) - (y0 + m) - div * (n - 1)
    y = y0 + m
    for i, (kinds, wgt) in enumerate(zip(bands, weights)):
        band_h = avail_h * (wgt / total)
        _stack_row(img, d, (inner_x0, y, inner_x1, y + band_h), kinds, m, inset=m * 0.12)
        y += band_h
        if i < n - 1:
            d.rectangle([inner_x0, y, inner_x1, y + div], fill=FRAME)
            d.line([(inner_x0, y + div / 2), (inner_x1, y + div / 2)], fill=FRAME_HI, width=max(1, round(m * 0.08)))
            y += div


def _build_fold(img, d, box, m, left=0, right=0, extra=None):
    """Bi-fold / slide & fold: equal panels, each carrying a piano-hinge centre line and a small chevron
    pointing to the side it stacks toward; an optional extra plain pane (the hinged traffic door) sits at the
    open end. `left`/`right`: panel counts stacking to that side (both set means a centre-opening door)."""
    x0, y0, x1, y1 = box
    _frame(d, box, m)
    order = (["L"] * left) + (["R"] * right) + ([extra] if extra else [])
    n = len(order)
    inner0, inner1 = x0 + m, x1 - m
    div = m * 0.5
    w = ((inner1 - inner0) - div * (n - 1)) / n
    x = inner0
    for i, tag in enumerate(order):
        pane = (x, y0 + m, x + w, y1 - m)
        if tag in ("L", "R"):
            _glass(img, pane)
            cx, cy = (pane[0] + pane[2]) / 2, pane[1] + (pane[3] - pane[1]) * 0.22
            d.line([(cx, pane[1]), (cx, pane[3])], fill=MARK, width=max(1, round(m * 0.1)))       # piano hinge
            _chevron(d, cx, cy, w * 0.14, -1 if tag == "L" else 1, max(2, round(m * 0.16)))
        else:
            _pane(img, d, pane, tag, m)
        x += w
        if i < n - 1:
            d.rectangle([x, y0 + m, x + div, y1 - m], fill=FRAME)
            x += div


BUILDERS = {"row": _build_row, "door": _build_door, "fan": _build_fan, "corner": _build_corner, "railing": _build_railing,
            "stack": _build_stack, "fold": _build_fold}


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
