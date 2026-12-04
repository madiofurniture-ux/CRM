"""Doors & Windows: a vendor's estimate turned into the customer quotation (docs/DW_VENDOR_ESTIMATES.md).

MADIO Doors & Windows buys its openings from a manufacturing partner (AlDoor). The vendor sends an estimate: the
opening's size, a product per option and a rate per square foot. MADIO's own quotation (the "Poorna Chandra Rao"
working sheet) then prices each opening as

    Sft        = W (mm) × H (mm) / 90,000            (lifecycle.MM_PER_SFT, the trade's rounding)
    Rate / Sft = MFG ₹/Sft × markup                   (markup 1.4 – 1.8, overall or per line)
    Amount     = Sft × Qty × Rate
    Less : Discount %, + Transport / Handling, GST on both, rounded down to ₹100   (lifecycle.quote_total)

where the MFG ₹/Sft is the vendor's basic rate (before GST). This module reads the vendor's estimate workbook and
works out the markup; the quotation engine does the rest, so a quotation made from an estimate prints and totals
exactly like one typed in. Nothing here is ever sent to the customer: the vendor, its rates and the markup stay with
people who can see landing prices.
"""
from __future__ import annotations

import io
import re
import uuid
from typing import Any, Optional

import lifecycle as lc

# The vendor bills on the true square foot (92,903.04 mm²); MADIO quotes on 90,000 mm² (lifecycle.MM_PER_SFT).
VENDOR_MM2_PER_SFT = 92903.04
MM_PER_UNIT = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "inch": 25.4, "in": 25.4, "inches": 25.4, "ft": 304.8,
               "feet": 304.8}
MAX_ROWS = 200
MAX_BYTES = 5 * 1024 * 1024

_ALTERNATIVE = re.compile(r"\balternatives?\b|select either|not cumulative", re.I)


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def _num(value: Any) -> Optional[float]:
    """A number from a cell: 2150, "2,150", "₹ 2150 /sft"; formulas and words read as nothing."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s or s.startswith("="):
        return None
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", s)
    return float(m.group(0).replace(",", "")) if m else None


# ── markup ─────────────────────────────────────────────────────────────────
def markup_range(preset: dict) -> tuple[float, float] | None:
    """The markups a division may use, (low, high), or None when any is allowed."""
    rng = preset.get("markup_range") or []
    try:
        low, high = float(rng[0]), float(rng[1])
    except (TypeError, ValueError, IndexError):
        return None
    return (low, high) if 0 < low <= high else None


def check_markup(value: Any, preset: dict, *, what: str = "The markup") -> Optional[float]:
    """A markup someone chose, checked: None / "" / 0 = not set (the line or quotation follows the one above it).
    Raises ValueError with a message for the screen when it is outside the division's range."""
    if value in (None, ""):
        return None
    try:
        factor = round(float(value), 3)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a number, e.g. 1.5")
    if factor == 0:
        return None
    rng = markup_range(preset)
    if rng and not rng[0] <= factor <= rng[1]:
        raise ValueError(f"{what} must be between {rng[0]:g} and {rng[1]:g}")
    if not rng and not 0 < factor <= 20:
        raise ValueError(f"{what} must be between 0 and 20")
    return factor


def effective_markup(line: dict, quote_markup: Any, preset: dict) -> float:
    """The markup a line's MFG rate is multiplied by: its own, else the quotation's, else the division's default
    (Master Data → Quotations)."""
    for value in (line.get("markup"), quote_markup, preset.get("markup")):
        if lc.money(value) > 0:
            return lc.money(value)
    return 0.0


# ── reading the vendor's estimate ──────────────────────────────────────────
def _rows(data: bytes) -> list[list]:
    """The first worksheet as a list of rows of cell values (formulas as text when no value was saved)."""
    import openpyxl
    try:
        values = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        formulas = openpyxl.load_workbook(io.BytesIO(data), data_only=False, read_only=True)
    except Exception as exc:                                  # not a workbook, or a damaged one
        raise ValueError("That file isn't an Excel workbook (.xlsx) we can read") from exc
    ws_v, ws_f = values.worksheets[0], formulas.worksheets[0]
    out = []
    for rv, rf in zip(ws_v.iter_rows(values_only=True), ws_f.iter_rows(values_only=True)):
        out.append([v if v is not None else f for v, f in zip(rv, rf)])
        if len(out) > 500:
            break
    values.close()
    formulas.close()
    return out


def _label_value(rows: list[list], label: re.Pattern) -> tuple[Optional[float], str]:
    """A "Width | 4832 | mm" row: the number beside the label and its unit."""
    for row in rows:
        cells = list(row) + [None] * 4
        for i, cell in enumerate(cells[:-3]):
            if isinstance(cell, str) and label.fullmatch(_text(cell)):
                n = _num(cells[i + 1])
                if n is not None:
                    unit = _text(cells[i + 2]).lower().rstrip(".")
                    return n, unit if unit in MM_PER_UNIT else "mm"
    return None, "mm"


_HEAD = {
    # Checked in this order for each heading; the first that fits takes the column.
    "basis": re.compile(r".*\bbasis\b.*|\s*(uom|unit of (measure|rate)|per)\s*", re.I),
    "option": re.compile(r"(option|s\.?\s*no\.?|sl\.?\s*no\.?|#|item\s*no\.?)", re.I),
    "location": re.compile(r"\s*(location|room|space|floor)\b.*", re.I),
    "rate": re.compile(r".*\brate\b.*", re.I),
    "area": re.compile(r".*\b(area|sft|sq\.?\s*ft).*", re.I),
    "total": re.compile(r".*(incl\.?|including|with)\s*gst.*|.*\btotal\b.*", re.I),
    "basic": re.compile(r".*\b(basic|amount)\b(?!.*gst).*", re.I),
    "qty": re.compile(r"\s*(qty|quantity|nos\.?|no\.? of units)\b.*", re.I),
    "width": re.compile(r"\s*(w|width)\b.*", re.I),
    "height": re.compile(r"\s*(h|height)\b.*", re.I),
    "description": re.compile(r".*(description|product|item|typology|particulars|window|door|opening).*", re.I),
}
_UNIT_IN_HEAD = re.compile(r"\(\s*(mm|cm|m|in|inch|inches|ft|feet)\s*\)|\b(mm|cm|in|inch|inches|ft|feet)\b", re.I)
_FEET_INCHES = re.compile(r"(\d+(?:\.\d+)?)\s*['’′]\s*(?:(\d+(?:\.\d+)?)\s*(?:\"|”|″|''|in)?)?")
_PER_PIECE = re.compile(r"\s*(per\s*)?(piece|pc|pcs|no|nos|unit|each|set)\.?\s*", re.I)


def _head_unit(text: str) -> str:
    """The unit a size column states in its heading ("Width (ft)"); millimetres when it says none."""
    m = _UNIT_IN_HEAD.search(text or "")
    unit = (m.group(1) or m.group(2)).lower() if m else "mm"
    return unit if unit in MM_PER_UNIT else "mm"


def _header(rows: list[list]) -> tuple[int, dict]:
    """The price table's heading row and which column holds what (plus `width_unit` / `height_unit` and
    `area_each` when the area column is per piece, "Area / Unit"). Of several rate columns ("Rate Basis", "Rate (₹)")
    the first holding numbers is the rate; the basis column says whether a row is priced per sq. ft or per piece."""
    for r, row in enumerate(rows):
        texts = [_text(c) if isinstance(c, str) else "" for c in row]
        if not any(_HEAD["rate"].fullmatch(t) for t in texts) or not any(_HEAD["description"].fullmatch(t) for t in texts):
            continue
        cols: dict = {}
        rate_cols: list = []
        for c, t in enumerate(texts):
            if not t:
                continue
            for key, pat in _HEAD.items():
                if not pat.fullmatch(t):
                    continue
                if key == "rate":
                    rate_cols.append(c)
                elif key == "area" and re.search(r"\b(unit|each|per)\b", t, re.I):
                    cols.setdefault("area_each", c)
                elif key == "description" and "description" in cols and not re.search(r"description", t, re.I):
                    pass
                elif key == "description" and re.search(r"description", t, re.I):
                    cols["description"] = c                     # "Description" wins over "Item" / "Product"
                elif key not in cols:
                    cols[key] = c
                    if key in ("width", "height"):
                        cols[f"{key}_unit"] = _head_unit(t)
                break
        body = [b for b in rows[r + 1:r + 30] if any(x not in (None, "") for x in b)]
        numeric = [c for c in rate_cols if any(c < len(b) and isinstance(b[c], (int, float)) for b in body)]
        if numeric or rate_cols:
            cols["rate"] = (numeric or rate_cols)[0]
        return r, cols
    raise ValueError("No price table found: the sheet needs a heading row with a description and a rate column")


def _same_opening_twice(rows: list[dict]) -> bool:
    """True when one opening (same place and size) is priced under two option numbers: the options are alternatives."""
    seen: dict = {}
    for r in rows:
        key = (r.get("location", ""), r.get("w"), r.get("h"))
        seen.setdefault(key, set()).add(r.get("option"))
    return any(len(v) > 1 for v in seen.values())


def read_estimate(data: bytes, file_name: str = "") -> dict:
    """The vendor's estimate workbook (AlDoor's "Estimate Quotation" layout, or any sheet with a description and a
    rate per sq. ft. column) as rows MADIO can quote from.

    Each row: option, description, w / h in mm (the row's own, else the estimate's overall width and height),
    qty, the vendor's rate per sq. ft. before GST, the vendor's own area (W × H / 92,903.04 × qty) and basic amount.
    The estimate's terms come back as notes; `alternatives` is set when the estimate says its options are
    alternatives (pick one, they don't add up)."""
    if not data:
        raise ValueError("The file is empty")
    if len(data) > MAX_BYTES:
        raise ValueError("The file is too large (5 MB at most)")
    rows = _rows(data)
    width, wu = _label_value(rows, re.compile(r"(overall\s+)?width", re.I))
    height, hu = _label_value(rows, re.compile(r"(overall\s+)?height", re.I))
    width_mm = round(width * MM_PER_UNIT[wu], 1) if width else 0.0
    height_mm = round(height * MM_PER_UNIT[hu], 1) if height else 0.0
    try:
        head, cols = _header(rows)
    except ValueError:
        # No price table: perhaps one sizes table priced by option blocks ("OPTION 1 – … | Rate (₹/sq.ft.) | 2650").
        blocks = _option_estimate(rows, file_name, width_mm, height_mm)
        if blocks:
            return blocks
        raise
    if "description" not in cols or "rate" not in cols:
        raise ValueError("No price table found: the sheet needs a description and a rate column")

    def cell(row, key):
        c = cols.get(key)
        return row[c] if c is not None and c < len(row) else None

    def size_mm(row, key, overall):
        raw = cell(row, key)
        # 6'11" (feet and inches written in one cell) is unambiguous whatever the heading says.
        m = _FEET_INCHES.fullmatch(_text(raw)) if isinstance(raw, str) else None
        if m:
            return round((float(m.group(1)) * 12 + float(m.group(2) or 0)) * 25.4)
        n = _num(raw)
        unit = cols.get(f"{key}_unit", "mm")
        # Feet / inches become whole millimetres, as sizes are written on a quotation (6'11" = 2108 mm).
        return (n if unit == "mm" else round(n * MM_PER_UNIT[unit])) if n else overall

    out_rows = []
    for row in rows[head + 1:]:
        desc = _text(cell(row, "description"))
        rate = _num(cell(row, "rate"))
        if not desc and rate is None:
            if out_rows:
                break                                       # the table ends at the first empty row
            continue
        if not desc or rate is None or rate <= 0:
            continue
        w = size_mm(row, "width", width_mm)
        h = size_mm(row, "height", height_mm)
        qty = _num(cell(row, "qty")) or 1.0
        location = _text(cell(row, "location"))[:80]
        per_piece = bool(_PER_PIECE.fullmatch(_text(cell(row, "basis"))))
        area = _num(cell(row, "area"))
        each = _num(cell(row, "area_each"))
        if not (area and area > 0) and each and each > 0:
            area = each * qty
        vendor_sft = round(area if area and area > 0 else (w * h / VENDOR_MM2_PER_SFT * qty if w and h else 0), 2)
        option = _text(cell(row, "option")) or str(len(out_rows) + 1)
        item = {
            "id": uuid.uuid4().hex[:10], "option": option[:20], "description": desc[:600],
            "w": round(w or 0, 1), "h": round(h or 0, 1), "qty": round(qty, 3),
            "rate": round(rate, 2), "vendor_sft": vendor_sft,
            "basic": round(rate * qty, 2) if per_piece else
            (round(vendor_sft * rate, 2) if vendor_sft else round(rate * qty, 2)),
        }
        if location:
            item["location"] = location
        if per_piece:
            # Priced per piece: the line still bills by MADIO's sft (W × H / 90,000), so the piece price becomes the
            # MFG rate per sft of one opening, and MFG × markup × sft gives back the piece price × markup.
            item["piece_rate"] = item["rate"]
            sft_each = (w * h / lc.MM_PER_SFT) if w and h else 0
            item["rate"] = round(rate / sft_each, 4) if sft_each else 0.0
        out_rows.append(item)
        if len(out_rows) >= MAX_ROWS:
            break
    if not out_rows:
        raise ValueError("The price table has no rows with a rate")

    texts = [_text(c) for row in rows for c in row if isinstance(c, str) and not str(c).startswith("=")]
    gst = None
    for row in rows:
        cells = [c for c in row if c is not None]
        if cells and isinstance(cells[0], str) and re.fullmatch(r"gst.*", _text(cells[0]), re.I):
            # "GST 18% (₹) | 4,76,009": the rate is in the label and the cell beside it is the GST amount.
            in_label = re.search(r"(\d+(?:\.\d+)?)\s*%", _text(cells[0]))
            if in_label:
                gst = float(in_label.group(1))
                break
            for c in cells[1:]:
                n = _num(c)
                if n is not None:
                    n = n * 100 if 0 < n < 1 else n
                    gst = n if 0 <= n <= 28 else None      # a GST amount, not a rate
                    break
            if gst is not None:
                break
    notes = [t for t in texts if re.match(r"^\d+\s*[.)]\s+\S", t)]
    # Transport / lifting lines from the commercial summary ("Transportation | Included | …").
    for row in rows:
        cells = [_text(c) for c in row if c is not None and not str(c).startswith("=")]
        if cells and re.match(r"(transport|lifting|loading|unloading|installation)", cells[0], re.I):
            notes.append(" — ".join(c for c in cells if c))
    above = [_text(c) for row in rows[:head] for c in row if isinstance(c, str) and not str(c).startswith("=")]
    first = next((t for t in above if t), "")
    vendor = re.sub(r"[™®©]", "", first).split("|")[0].strip()[:80]
    # "Specification | 25 MM Economy Series …" under the table: it describes every opening.
    spec = ""
    for row in rows[head + 1:]:
        cells = [c for c in row if c not in (None, "")]
        if len(cells) >= 2 and isinstance(cells[0], str) and re.fullmatch(r"specifications?\s*:?", _text(cells[0]), re.I):
            spec = _text(cells[1])[:300]
            break
    return {
        "vendor_name": vendor, "file_name": str(file_name or "")[:200],
        "width_mm": width_mm, "height_mm": height_mm,
        "gst_pct": round(gst, 2) if gst is not None else 18.0,
        "alternatives": any(_ALTERNATIVE.search(t) for t in texts) or _same_opening_twice(out_rows),
        "rows": out_rows, "notes": notes[:30], "specification": spec,
    }


# ── "sizes table + option blocks" layout ───────────────────────────────────
# A window / door estimate that lists the opening's panels once (Description | Width (mm) | Height (mm) | … | Qty) and
# then prices the same opening in several ways, each in a block of its own:
#     OPTION 1 – 5 MM CLEAR TOUGHENED GLASS | 2 SIDE FIXED + CENTRE DOUBLE OPENABLE DOOR
#     Total Area (sq.ft.) | 63.98 | Rate (₹/sq.ft.) | 2650 | Basic Amount (₹) | … | GST 18% (₹) | …
# Each option becomes one row (the whole opening at that option's rate) and the options are alternatives.
_OPTION_HEAD = re.compile(r"\s*option\s*[-#:.]?\s*(\w{1,4})\b\s*[–—\-:.|)]*\s*(.*)", re.I)
_SAME_MM = 3.0


def _labelled_number(row: list, label: re.Pattern) -> Optional[float]:
    """The number in the next filled cell after a cell whose text fits `label` ("Rate (₹/sq.ft.) | 2650")."""
    for i, cell in enumerate(row):
        if isinstance(cell, str) and not cell.startswith("=") and label.fullmatch(_text(cell)):
            for nxt in row[i + 1:]:
                if nxt not in (None, ""):
                    return _num(nxt)
    return None


def _panels(rows: list[list]) -> list[dict]:
    """The sizes table's rows (description, w / h in mm, qty) up to its TOTAL or first empty row."""
    for r, row in enumerate(rows):
        texts = [_text(c) if isinstance(c, str) else "" for c in row]
        w = next((c for c, t in enumerate(texts) if t and _HEAD["width"].fullmatch(t)), None)
        h = next((c for c, t in enumerate(texts) if t and _HEAD["height"].fullmatch(t)), None)
        d = next((c for c, t in enumerate(texts) if t and re.search(r"description|particulars|panel|item", t, re.I)),
                 None)
        if w is None or h is None:
            continue
        q = next((c for c, t in enumerate(texts) if t and _HEAD["qty"].fullmatch(t)), None)
        wu, hu = _head_unit(texts[w]), _head_unit(texts[h])
        out = []
        for body in rows[r + 1:]:
            cells = list(body) + [None] * (len(row) - len(body))
            first = _text(next((c for c in cells if c not in (None, "")), ""))
            if not first or re.fullmatch(r"(grand\s+)?total.*", first, re.I) or _OPTION_HEAD.fullmatch(first):
                break
            bw, bh = _num(cells[w]), _num(cells[h])
            if not bw or not bh:
                continue
            out.append({"description": _text(cells[d]) if d is not None else "",
                        "w": round(bw * MM_PER_UNIT[wu], 1), "h": round(bh * MM_PER_UNIT[hu], 1),
                        "qty": (_num(cells[q]) if q is not None else None) or 1.0})
        if out:
            return out
    return []


def _option_estimate(rows: list[list], file_name: str, width_mm: float, height_mm: float) -> Optional[dict]:
    """The estimate read as option blocks over one sizes table, or None when the sheet isn't laid out that way."""
    rate_label = re.compile(r".*\brate\b.*", re.I)
    area_label = re.compile(r".*\b(area|sft|sq\.?\s*ft).*", re.I)
    blocks = []
    for r, row in enumerate(rows):
        first = next((c for c in row if c not in (None, "")), None)
        m = _OPTION_HEAD.fullmatch(_text(first)) if isinstance(first, str) else None
        if not m:
            continue
        rate = area = None
        for body in rows[r + 1:r + 6]:
            lead = next((c for c in body if c not in (None, "")), None)
            if isinstance(lead, str) and _OPTION_HEAD.fullmatch(_text(lead)):
                break
            rate = rate if rate is not None else _labelled_number(list(body), rate_label)
            area = area if area is not None else _labelled_number(list(body), area_label)
        if rate and rate > 0:
            blocks.append({"option": m.group(1), "text": _text(m.group(2)).strip(" -–|:"), "rate": rate,
                           "area": area if area and area > 0 else None})
    if not blocks:
        return None
    panels = _panels(rows)
    # Panels of one opening read like "Left Fixed", "Right Door", "Centre Shutter"; rooms or opening codes don't.
    looks_like_panels = panels and all(
        re.search(r"\b(left|right|centre|center|middle|top|bottom|fixed|door|shutter|panel|sash|openable|sliding|"
                  r"vent|transom)\b", p["description"] or "panel", re.I) for p in panels)
    if panels and not looks_like_panels:
        openings = panels
    elif panels:
        heights = [p["h"] for p in panels]
        widths = [p["w"] for p in panels]
        if max(heights) - min(heights) <= _SAME_MM:          # side by side: widths add up
            openings = [{"w": round(sum(p["w"] * p["qty"] for p in panels), 1), "h": max(heights), "qty": 1.0}]
        elif max(widths) - min(widths) <= _SAME_MM:          # one above the other: heights add up
            openings = [{"w": max(widths), "h": round(sum(p["h"] * p["qty"] for p in panels), 1), "qty": 1.0}]
        else:                                                # separate openings: one row each per option
            openings = panels
    elif width_mm and height_mm:
        openings = [{"w": width_mm, "h": height_mm, "qty": 1.0}]
    else:
        raise ValueError("The estimate's options have rates but no sizes: it needs a table with Width and Height")
    out_rows = []
    for b in blocks:
        for o in openings:
            desc = b["text"] or f"Option {b['option']}"
            if len(openings) > 1 and o.get("description"):
                desc = f"{o['description']} — {desc}"
            sft = round(o["w"] * o["h"] / VENDOR_MM2_PER_SFT * o["qty"], 2)
            if len(openings) == 1 and b["area"]:
                sft = round(b["area"], 2)                    # the vendor's own figure, as it bills it
            out_rows.append({"id": uuid.uuid4().hex[:10], "option": str(b["option"])[:20], "description": desc[:600],
                             "w": round(o["w"], 1), "h": round(o["h"], 1), "qty": round(o["qty"], 3),
                             "rate": round(b["rate"], 2), "vendor_sft": sft, "basic": round(sft * b["rate"], 2)})
    texts = [_text(c) for row in rows for c in row if isinstance(c, str) and not str(c).startswith("=")]
    gst = next((float(m.group(1)) for t in texts for m in [re.search(r"\bgst\D{0,6}?(\d+(?:\.\d+)?)\s*%", t, re.I)]
                if m and 0 <= float(m.group(1)) <= 28), 18.0)
    notes = [t for t in texts if re.match(r"^\d+\s*[.)]\s+\S", t)]
    return {"vendor_name": "", "file_name": str(file_name or "")[:200],
            "width_mm": openings[0]["w"] if len(openings) == 1 else width_mm,
            "height_mm": openings[0]["h"] if len(openings) == 1 else height_mm,
            "gst_pct": gst, "alternatives": len(blocks) > 1, "rows": out_rows[:MAX_ROWS], "notes": notes[:30],
            "specification": ""}


# ── the customer quotation's lines ─────────────────────────────────────────
def customer_description(text: str, vendor_name: str = "") -> str:
    """The vendor's product text as MADIO quotes it: the vendor's own name (AlDoor, ALDOOR™) never reaches the
    customer — MADIO's quotations say the openings are made by MADIO DOORS & WINDOWS."""
    out = re.sub(r"[™®]", "", str(text or ""))
    names = {n for n in {vendor_name, re.sub(r"[^A-Za-z0-9 ]", "", vendor_name or "")} if n and len(n) >= 3}
    for name in sorted(names, key=len, reverse=True):
        out = re.sub(re.escape(name), "", out, flags=re.I)
    return re.sub(r"\s{2,}", " ", out).strip(" -–|,")


def quote_lines(rows: list[dict], *, quote_id: str, version: int, markup: float, vendor_name: str = "",
                group: str = "", estimate_id: str = "", groups_by_option: bool = False,
                specification: str = "") -> list[dict]:
    """New quotation lines from the estimate rows someone ticked: millimetre lines with the vendor's rate as the
    MFG ₹/sft (`cost_rate`), priced at MFG × markup (a row's own `markup` first) by the server (`rate_auto`).
    A row's `location` (the sheet's room column) is its group unless a group is given; the sheet's specification
    goes in each line's pattern."""
    lines = []
    for r in rows:
        cost = round(lc.money(r.get("rate")), 4 if r.get("piece_rate") else 2)
        if cost <= 0:
            continue
        own = lc.money(r.get("markup"))
        factor = own or lc.money(markup)
        line = {
            "quote_id": quote_id, "version": int(version or 1),
            "description": customer_description(r.get("description"), vendor_name) or "Opening",
            "dim_unit": "mm", "w": lc.money(r.get("w")), "h": lc.money(r.get("h")),
            "qty": lc.money(r.get("qty")) or 1, "cost_rate": cost, "rate_auto": True,
            "markup": own or None, "rate": lc.markup_rate(cost, factor),
            "group": (f"Option {r.get('option')}" if groups_by_option else group or str(r.get("location") or "")[:80]),
            "estimate_id": estimate_id,
            "specs": {"pattern": customer_description(specification, vendor_name)[:200]} if specification else {},
        }
        lines.append(line)
    return lines


def rfq_costs(rfq_lines: list[dict], rates: dict, quote_lines_: list[dict]) -> list[dict]:
    """A chosen vendor quote (Procurement, docs/VENDOR_RFQ.md) priced per item, as MFG rates on the quotation lines
    it was asked for: a millimetre line's MFG ₹/sft = the vendor's price for one opening ÷ its sft (W × H / 90,000);
    any other line takes the price as it is. Returns [{line_id, cost_rate}] for lines the vendor priced."""
    by_id = {l.get("id"): l for l in quote_lines_}
    out = []
    for rl in rfq_lines or []:
        ql = by_id.get(rl.get("quote_line_id"))
        rate = lc.money((rates or {}).get(rl.get("id")))
        if not ql or rate <= 0:
            continue
        if ql.get("dim_unit") == "mm" and lc.money(ql.get("w")) > 0 and lc.money(ql.get("h")) > 0:
            sft_each = lc.money(ql["w"]) * lc.money(ql["h"]) / lc.MM_PER_SFT
            cost = round(rate / sft_each, 2)
        else:
            cost = round(rate, 2)
        out.append({"line_id": ql["id"], "cost_rate": cost})
    return out
