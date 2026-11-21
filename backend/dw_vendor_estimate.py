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


def _header(rows: list[list]) -> tuple[int, dict]:
    """The price table's heading row and which column holds what."""
    want = {
        "option": re.compile(r"(option|s\.?\s*no\.?|sl\.?\s*no\.?|#|item\s*no\.?)", re.I),
        "description": re.compile(r".*(description|product|item|typology|particulars).*", re.I),
        "width": re.compile(r"\s*(w|width)\b.*", re.I),
        "height": re.compile(r"\s*(h|height)\b.*", re.I),
        "qty": re.compile(r"\s*(qty|quantity|nos\.?|no\.? of units)\b.*", re.I),
        "area": re.compile(r".*\b(area|sft|sq\.?\s*ft).*", re.I),
        "rate": re.compile(r".*\brate\b.*", re.I),
        "basic": re.compile(r".*\b(basic|amount)\b(?!.*gst).*", re.I),
        "total": re.compile(r".*(incl\.?|including|with)\s*gst.*|.*\btotal\b.*", re.I),
    }
    for r, row in enumerate(rows):
        texts = [_text(c) if isinstance(c, str) else "" for c in row]
        if not any(want["rate"].fullmatch(t) for t in texts) or not any(want["description"].fullmatch(t) for t in texts):
            continue
        cols: dict = {}
        for c, t in enumerate(texts):
            if not t:
                continue
            for key in ("rate", "total", "area", "basic", "qty", "width", "height", "option", "description"):
                if key not in cols and want[key].fullmatch(t):
                    if key == "description" and want["rate"].fullmatch(t):
                        continue
                    cols[key] = c
                    break
        return r, cols
    raise ValueError("No price table found: the sheet needs a heading row with a description and a rate column")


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
    head, cols = _header(rows)
    if "description" not in cols or "rate" not in cols:
        raise ValueError("No price table found: the sheet needs a description and a rate column")

    def cell(row, key):
        c = cols.get(key)
        return row[c] if c is not None and c < len(row) else None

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
        w = _num(cell(row, "width")) or width_mm
        h = _num(cell(row, "height")) or height_mm
        qty = _num(cell(row, "qty")) or 1.0
        area = _num(cell(row, "area"))
        vendor_sft = round(area if area and area > 0 else (w * h / VENDOR_MM2_PER_SFT * qty if w and h else 0), 2)
        option = _text(cell(row, "option")) or str(len(out_rows) + 1)
        out_rows.append({
            "id": uuid.uuid4().hex[:10], "option": option[:20], "description": desc[:600],
            "w": round(w or 0, 1), "h": round(h or 0, 1), "qty": round(qty, 3),
            "rate": round(rate, 2), "vendor_sft": vendor_sft,
            "basic": round(vendor_sft * rate, 2) if vendor_sft else round(rate * qty, 2),
        })
        if len(out_rows) >= MAX_ROWS:
            break
    if not out_rows:
        raise ValueError("The price table has no rows with a rate")

    texts = [_text(c) for row in rows for c in row if isinstance(c, str) and not str(c).startswith("=")]
    gst = None
    for row in rows:
        cells = [c for c in row if c is not None]
        if cells and isinstance(cells[0], str) and re.fullmatch(r"gst.*", _text(cells[0]), re.I):
            for c in cells[1:]:
                n = _num(c)
                if n is not None:
                    gst = n * 100 if 0 < n < 1 else n
                    break
            if gst is not None:
                break
    notes = [t for t in texts if re.match(r"^\d+\s*[.)]\s+\S", t)]
    # Transport / lifting lines from the commercial summary ("Transportation | Included | …").
    for row in rows:
        cells = [_text(c) for c in row if c is not None and not str(c).startswith("=")]
        if cells and re.match(r"(transport|lifting|loading|unloading|installation)", cells[0], re.I):
            notes.append(" — ".join(c for c in cells if c))
    first = next((t for t in texts if t), "")
    vendor = re.sub(r"[™®©]", "", first).split("|")[0].strip()[:80]
    return {
        "vendor_name": vendor, "file_name": str(file_name or "")[:200],
        "width_mm": width_mm, "height_mm": height_mm,
        "gst_pct": round(gst, 2) if gst is not None else 18.0,
        "alternatives": any(_ALTERNATIVE.search(t) for t in texts),
        "rows": out_rows, "notes": notes[:30],
    }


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
                group: str = "", estimate_id: str = "", groups_by_option: bool = False) -> list[dict]:
    """New quotation lines from the estimate rows someone ticked: millimetre lines with the vendor's rate as the
    MFG ₹/sft (`cost_rate`), priced at MFG × markup (a row's own `markup` first) by the server (`rate_auto`)."""
    lines = []
    for r in rows:
        cost = round(lc.money(r.get("rate")), 2)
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
            "group": (f"Option {r.get('option')}" if groups_by_option else group or ""),
            "estimate_id": estimate_id, "specs": {},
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
