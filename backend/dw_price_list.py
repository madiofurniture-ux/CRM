"""Doors & Windows manufacturer price lists (docs/DW_PRICE_LISTS.md).

MADIO Doors & Windows sends each manufacturing partner one Excel template (`template`): the manufacturer's details on
one sheet, and on the "Prices" sheet one row per product with its specification in MADIO's own words (typology,
series, section company, glass, colour) and a rate before GST per sq. ft., per sq. m. or per piece. The dropdowns
are the company's own Master Data lists, so a filled sheet matches the quotation fields exactly.

`read` turns a filled sheet back into rows, each with its problems (errors stop that row, warnings don't), and the
manufacturer's details; nothing is saved here. `cost_for_line` prices one quotation line from a loaded list: the row
whose specification fits the line best gives the line's MFG ₹/sft (the quotation then adds the markup).

Everything here is landing-price data: it stays with people who can see landing prices.
"""
from __future__ import annotations

import io
import re
import uuid
from typing import Any, Optional

import lifecycle as lc

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 2000
TEMPLATE_ROWS = 500           # rows that carry the dropdowns on a blank template
SQFT_PER_SQM = 10.7639

PRICES_SHEET = "Prices"
VENDOR_SHEET = "Manufacturer"
LISTS_SHEET = "Lists"
TEMPLATE_VERSION = "MADIO-DW-PRICES-1"

# Units a rate can be given in, as the template's dropdown shows them, and what each reads as.
UNITS = {"Per Sq.Ft": "sft", "Per Sq.M": "sqm", "Per Piece": "piece"}
_UNIT_WORDS = [
    (re.compile(r"sq\.?\s*m(?:tr|eter|etre)?s?\b|sqm|m2|m²", re.I), "sqm"),
    (re.compile(r"sq\.?\s*f(?:ee)?t|sft|sq\.?\s*ft|ft2|ft²|square\s*f", re.I), "sft"),
    (re.compile(r"piece|pcs?\b|nos?\b|each|unit|set|lumpsum|lump\s*sum", re.I), "piece"),
]
UNIT_LABEL = {v: k for k, v in UNITS.items()}

# The Prices sheet, in order: key, heading, width, the Master Data list behind its dropdown, help.
COLUMNS = [
    ("item_code", "Your item code", 14, None, "Your own code for this product (optional)."),
    ("description", "Product / description *", 42, None,
     "What the product is, e.g. \"2 Track Sliding Window with mosquito mesh\"."),
    ("category", "Category", 26, "dw_categories", "The kind of opening (pick from the list)."),
    ("typology", "Typology code", 13, "typologies",
     "MADIO's design code (T-01 … see the Typologies sheet). Leave blank if the rate is for every design."),
    ("series", "Series *", 24, "dw_series", "The profile series (pick from the list)."),
    ("section", "Section company", 18, "dw_sections", "Whose section / extrusion."),
    ("glass", "Glass", 22, "dw_spec_glass", "Glass the rate includes. Blank = any glass."),
    ("color_type", "Colour type / finish", 22, "dw_color_types", "Coating or finish. Blank = any finish."),
    ("color_name", "Colour name", 16, "dw_color_names", "Only if the colour changes the rate."),
    ("hardware", "Hardware / accessories", 22, None, "Hardware the rate includes (make, mesh, locks …)."),
    ("unit", "Rate unit *", 13, "units_dw", "Per Sq.Ft, Per Sq.M or Per Piece."),
    ("rate", "Rate ₹ (excl. GST) *", 16, None, "Your basic rate BEFORE GST, in rupees. Numbers only."),
    ("min_sft", "Min. billable sq.ft", 14, None,
     "Smallest area you bill per opening (e.g. 15). Blank = actual area."),
    ("max_width_mm", "Max width (mm)", 13, None, "Largest width this rate covers. Blank = no limit."),
    ("max_height_mm", "Max height (mm)", 13, None, "Largest height this rate covers. Blank = no limit."),
    ("lead_time_days", "Lead time (days)", 12, None, "Days from order to delivery."),
    ("remarks", "Remarks", 34, None, "Anything else about this rate."),
]
KEYS = [c[0] for c in COLUMNS]
TEXT_KEYS = ("item_code", "description", "category", "typology", "series", "section", "glass", "color_type",
             "color_name", "hardware", "remarks")
NUMBER_KEYS = ("rate", "min_sft", "max_width_mm", "max_height_mm", "lead_time_days")
# The quotation-line fields a row is matched on (docs/DW_PRICE_LISTS.md "Pricing a quotation").
MATCH_KEYS = ("typology", "series", "section", "glass", "color_type", "color_name")
# Which Master Data list each field's values are checked against (a value not on it is a warning, not an error).
LIST_FOR = {c[0]: c[3] for c in COLUMNS if c[3] and c[3] != "units_dw"}

# Manufacturer details: key, label (as printed on the sheet), help.
VENDOR_FIELDS = [
    ("vendor_name", "Manufacturer / company name *", "Your registered company name."),
    ("gstin", "GSTIN", "15 characters, e.g. 36ABCDE1234F1Z5."),
    ("contact_person", "Contact person", ""),
    ("phone", "Phone", ""),
    ("email", "Email", ""),
    ("address", "Address", ""),
    ("price_date", "Price list date * (DD-MM-YYYY)", "The date these rates start."),
    ("valid_until", "Valid until (DD-MM-YYYY)", "Leave blank if the rates hold until you send a new list."),
    ("gst_pct", "GST % charged on these rates", "Usually 18. Rates on the Prices sheet must be BEFORE GST."),
    ("transport", "Transport / delivery terms", "e.g. Free delivery within Hyderabad; ₹X per trip beyond."),
    ("installation", "Installation included? (Yes / No)", "If No, say how it is charged in Notes."),
    ("payment_terms", "Payment terms", "e.g. 50% advance, 50% before dispatch."),
    ("warranty", "Warranty", "e.g. 10 years on profile, 1 year on hardware."),
    ("notes", "Other notes", ""),
]
_VENDOR_LABELS = [(k, re.compile(r"^\s*" + re.escape(re.sub(r"\s*[*(].*$", "", label)).replace(r"\ ", r"\s*"), re.I))
                  for k, label, _ in VENDOR_FIELDS]

# Headings a sheet may use for each column (the template's own first). Matched on the heading's start.
_ALIASES = {
    "item_code": ["your item code", "item code", "code", "sku", "item no", "product code"],
    "description": ["product / description", "product", "description", "item", "particulars", "product name"],
    "category": ["category", "opening type", "type of opening", "type"],
    "typology": ["typology", "design code", "design"],
    "series": ["series", "profile series", "system", "profile"],
    "section": ["section company", "section", "extrusion", "make of section"],
    "glass": ["glass", "glazing"],
    "color_type": ["colour type", "color type", "finish", "coating"],
    "color_name": ["colour name", "color name", "colour", "color", "shade"],
    "hardware": ["hardware", "accessories"],
    "unit": ["rate unit", "unit", "uom", "per", "rate basis", "basis"],
    "rate": ["rate", "price", "basic rate", "mfg rate"],
    "min_sft": ["min. billable", "min billable", "minimum area", "min area", "min sft", "minimum sft"],
    "max_width_mm": ["max width", "maximum width"],
    "max_height_mm": ["max height", "maximum height"],
    "lead_time_days": ["lead time", "delivery days", "delivery time"],
    "remarks": ["remarks", "notes", "comments"],
}


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def _key(value: Any) -> str:
    """A value as matched: case, spaces and the usual punctuation don't count ("5mm clear" = "5 MM Clear")."""
    return re.sub(r"[\s\-_.–]+", "", _text(value).lower())


def _num(value: Any) -> Optional[float]:
    """A number from a cell: 2,150 / ₹2150/- / "2150.00" / 2150. None when blank; ValueError when not a number."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("not a number")
    if isinstance(value, (int, float)):
        return float(value)
    s = _text(value)
    s = re.sub(r"(?i)^(rs\.?|inr|₹)\s*", "", s)
    s = re.sub(r"/-\s*$", "", s).replace(",", "").replace("₹", "").strip()
    if not s:
        return None
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        raise ValueError("not a number")
    return float(s)


def unit_of(value: Any) -> str:
    """The rate's unit: "sft" | "sqm" | "piece", or "" when it can't be told."""
    s = _text(value)
    if not s:
        return ""
    for label, unit in UNITS.items():
        if _key(label) == _key(s):
            return unit
    for pattern, unit in _UNIT_WORDS:
        if pattern.search(s):
            return unit
    return ""


def _iso_date(value: Any) -> str:
    """DD-MM-YYYY, DD/MM/YYYY, YYYY-MM-DD or an Excel date → YYYY-MM-DD; "" when blank or unreadable."""
    if value is None or value == "":
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    s = _text(value)
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m:
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    else:
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
        if not m:
            return ""
        d, mo, y = int(m[1]), int(m[2]), int(m[3])
        y = y + 2000 if y < 100 else y
    if not (1 <= mo <= 12 and 1 <= d <= 31 and 2000 <= y <= 2100):
        return ""
    return f"{y:04d}-{mo:02d}-{d:02d}"


# ── the blank template ───────────────────────────────────────────────────────
def template(lists: dict, typologies: list[dict], company: str = "", division_label: str = "Doors & Windows") -> bytes:
    """The blank price-list workbook for manufacturers. `lists` = {picklist key: [values]} (the company's Master
    Data: dw_series, dw_sections, dw_spec_glass, dw_color_types, dw_color_names, dw_categories); `typologies` =
    [{code, name, category}] from Master Data → Quotations."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    brand = company or "MADIO"
    dark, pale, warn = "1F3A5F", "EAF1F8", "FFF4D6"
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=dark)
    thin = Side(style="thin", color="C9D3DF")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")

    wb = Workbook()
    # 1. How to fill
    how = wb.active
    how.title = "How to fill"
    how.column_dimensions["A"].width = 4
    how.column_dimensions["B"].width = 110
    lines = [
        (f"{brand} {division_label} — manufacturer price list", Font(bold=True, size=16, color=dark)),
        (f"Template {TEMPLATE_VERSION}. Please keep the sheet and column names as they are: {brand} loads this file "
         "into its CRM in one step.", Font(italic=True, color="555555")),
        ("", None),
        ("1.  Sheet \"Manufacturer\": fill in your company details, the price list date and your terms.", None),
        ("2.  Sheet \"Prices\": one row per product and specification. Columns marked * are required.", None),
        ("3.  Pick Category, Typology, Series, Section company, Glass, Colour and Rate unit from the dropdowns. "
         "These are the names our quotations use, so your rates land on the right openings. If your product isn't "
         "on a list, type it in and say so in Remarks.", None),
        ("4.  Rates are BEFORE GST, in rupees, numbers only (2150, not \"Rs. 2,150/- + GST\"). Put the GST % on the "
         "Manufacturer sheet.", Font(bold=True, color="9C2B00")),
        ("5.  Rate unit: Per Sq.Ft (most windows and doors), Per Sq.M, or Per Piece (ventilators, fixed items).", None),
        ("6.  Leave a column blank when the rate doesn't depend on it (e.g. blank Glass = the same rate for any "
         "glass). A more exact row wins over a general one.", None),
        ("7.  Min. billable sq.ft: the smallest area you charge for one opening. Max width / height: the largest "
         "size the rate covers.", None),
        ("8.  Send a new file whenever your rates change. Each new file replaces the previous one; we keep the "
         "old ones for reference.", None),
        ("", None),
        ("Example rows (do not type these on the Prices sheet):", Font(bold=True)),
    ]
    for i, (text, font) in enumerate(lines, start=1):
        c = how.cell(row=i, column=2, value=text)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        if font:
            c.font = font
    ex_row = len(lines) + 1
    example_heads = ["Product / description", "Typology", "Series", "Glass", "Colour type", "Rate unit",
                     "Rate ₹ (excl. GST)", "Min. sq.ft"]
    series = (lists.get("dw_series") or ["Series A"])[0]
    glass = (lists.get("dw_spec_glass") or ["5 mm Clear"])[0]
    finish = (lists.get("dw_color_types") or ["Powder Coating"])[0]
    examples = [["2 Track Sliding Window with mesh", "T-01", series, glass, finish, "Per Sq.Ft", 650, 12],
                ["2 Track Sliding Window with mesh", "T-01", series, "", "", "Per Sq.Ft", 600, 12],
                ["Fixed ventilator", "", series, "", "", "Per Piece", 3500, ""]]
    ex = how.cell(row=ex_row, column=2, value=" | ".join(example_heads))
    ex.font = Font(bold=True, color=dark)
    for j, r in enumerate(examples, start=1):
        how.cell(row=ex_row + j, column=2, value=" | ".join(str(v) for v in r)).font = Font(color="555555")
    how.cell(row=ex_row + 4, column=2,
             value="Row 1 is the rate for that series with that glass and finish; row 2 is the same series with any "
                   "other glass or finish.").font = Font(italic=True, color="555555")

    # 2. Manufacturer
    ven = wb.create_sheet(VENDOR_SHEET)
    ven.column_dimensions["A"].width = 38
    ven.column_dimensions["B"].width = 50
    ven.column_dimensions["C"].width = 60
    for col, t in enumerate(["Detail", "Your answer", "Help"], start=1):
        c = ven.cell(row=1, column=col, value=t)
        c.font, c.fill, c.border = head_font, head_fill, box
    for i, (key, label, help_) in enumerate(VENDOR_FIELDS, start=2):
        a = ven.cell(row=i, column=1, value=label)
        a.font, a.border = Font(bold=label.endswith("*") or "*" in label), box
        b = ven.cell(row=i, column=2)
        b.fill, b.border = PatternFill("solid", fgColor=warn), box
        b.number_format = "@"
        h = ven.cell(row=i, column=3, value=help_)
        h.font, h.alignment = Font(color="666666", italic=True), wrap
    yes_no = DataValidation(type="list", formula1='"Yes,No"', allow_blank=True)
    ven.add_data_validation(yes_no)
    yes_no.add(f"B{2 + [k for k, _, _ in VENDOR_FIELDS].index('installation')}")
    ven.freeze_panes = "B2"

    # 3. Lists (hidden): the dropdown sources
    lst = wb.create_sheet(LISTS_SHEET)
    sources = {k: [str(v) for v in (lists.get(k) or []) if _text(v)] for k in
               ("dw_categories", "dw_series", "dw_sections", "dw_spec_glass", "dw_color_types", "dw_color_names")}
    sources["typologies"] = [str(t.get("code")) for t in typologies if _text(t.get("code"))]
    sources["units_dw"] = list(UNITS)
    ranges = {}
    for col, (key, values) in enumerate(sources.items(), start=1):
        letter = get_column_letter(col)
        lst.cell(row=1, column=col, value=key).font = Font(bold=True)
        for r, v in enumerate(values, start=2):
            lst.cell(row=r, column=col, value=v)
        if values:
            ranges[key] = f"{LISTS_SHEET}!${letter}$2:${letter}${len(values) + 1}"
    lst.sheet_state = "hidden"

    # 4. Prices
    ws = wb.create_sheet(PRICES_SHEET, 1)
    for col, (key, heading, width, source, help_) in enumerate(COLUMNS, start=1):
        letter = get_column_letter(col)
        c = ws.cell(row=1, column=col, value=heading)
        c.font, c.fill, c.border = head_font, head_fill, box
        c.alignment = Alignment(wrap_text=True, vertical="center")
        hc = ws.cell(row=2, column=col, value=help_)
        hc.font, hc.fill, hc.alignment, hc.border = Font(italic=True, size=8, color="555555"), \
            PatternFill("solid", fgColor=pale), wrap, box
        ws.column_dimensions[letter].width = width
        cells = f"{letter}3:{letter}{TEMPLATE_ROWS + 2}"
        if source and source in ranges:
            strict = source == "units_dw"
            dv = DataValidation(type="list", formula1=f"={ranges[source]}", allow_blank=True,
                                showErrorMessage=True, errorStyle="stop" if strict else "warning",
                                errorTitle="Not on the list",
                                error=("Pick Per Sq.Ft, Per Sq.M or Per Piece." if strict else
                                       "This isn't one of our names. Keep it only if your product isn't on the list, "
                                       "and explain in Remarks."))
            ws.add_data_validation(dv)
            dv.add(cells)
        if key in NUMBER_KEYS:
            dv = DataValidation(type="decimal", operator="greaterThanOrEqual", formula1="0", allow_blank=True,
                                showErrorMessage=True, errorTitle="Numbers only",
                                error="Type a number only (no ₹, commas or \"+GST\").")
            ws.add_data_validation(dv)
            dv.add(cells)
        if key == "rate":
            for r in range(3, TEMPLATE_ROWS + 3):
                ws.cell(row=r, column=col).number_format = "#,##0.00"
    ws.row_dimensions[1].height = 32
    ws.row_dimensions[2].height = 48
    ws.freeze_panes = "C3"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}1"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:2"

    # 5. Typologies (for reference)
    ty = wb.create_sheet("Typologies")
    for col, (t, w) in enumerate([("Code", 10), ("Design", 50), ("Category", 32)], start=1):
        c = ty.cell(row=1, column=col, value=t)
        c.font, c.fill = head_font, head_fill
        ty.column_dimensions[get_column_letter(col)].width = w
    for r, t in enumerate(typologies, start=2):
        ty.cell(row=r, column=1, value=_text(t.get("code")))
        ty.cell(row=r, column=2, value=_text(t.get("name")))
        ty.cell(row=r, column=3, value=_text(t.get("category")))
    ty.freeze_panes = "A2"

    wb.properties.title = f"{brand} {division_label} manufacturer price list"
    wb.properties.keywords = TEMPLATE_VERSION
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ── reading a filled sheet ───────────────────────────────────────────────────
def _sheet_rows(ws) -> list[list]:
    out = []
    for row in ws.iter_rows(values_only=True):
        out.append(list(row))
        if len(out) > MAX_ROWS + 50:
            break
    return out


def _header(rows: list[list]) -> tuple[int, dict]:
    """The heading row (first 15 rows) and {key: column index}; needs a description and a rate column."""
    for i, row in enumerate(rows[:15]):
        cols: dict = {}
        for j, cell in enumerate(row):
            h = _text(cell).lower().replace("*", "").strip()
            if not h:
                continue
            for key, names in _ALIASES.items():
                if key in cols:
                    continue
                if any(h == n or h.startswith(n) for n in names):
                    # "Rate unit" is the unit, not the rate; "Rate ₹" is the rate.
                    if key == "rate" and ("unit" in h or "basis" in h):
                        continue
                    if key == "unit" and h.startswith("rate") and "unit" not in h and "basis" not in h:
                        continue
                    cols[key] = j
                    break
        if "description" in cols and "rate" in cols:
            return i, cols
    raise ValueError("This sheet has no price table: it needs a \"Product / description\" and a \"Rate\" column "
                     "(use the MADIO price list template)")


def _vendor_details(wb) -> dict:
    """Label / value pairs from the Manufacturer sheet (or the first rows of any sheet, label then value)."""
    names = ([VENDOR_SHEET] if VENDOR_SHEET in wb.sheetnames else []) + [n for n in wb.sheetnames if n != VENDOR_SHEET]
    out: dict = {}
    for name in names:
        ws = wb[name]
        for row in ws.iter_rows(min_row=1, max_row=40, max_col=6, values_only=True):
            cells = list(row)
            for j, cell in enumerate(cells[:-1]):
                label = _text(cell)
                if not label:
                    continue
                for key, pattern in _VENDOR_LABELS:
                    if key in out or not pattern.match(label):
                        continue
                    value = cells[j + 1]            # the answer is the next cell (never the help beside it)
                    if value not in (None, ""):
                        out[key] = value
                    break
        if out.get("vendor_name"):
            break
    clean = {k: _text(v)[:300] for k, v in out.items() if k not in ("price_date", "valid_until", "gst_pct")}
    clean["gstin"] = re.sub(r"\s+", "", clean.get("gstin", "")).upper()[:15]
    clean["price_date"] = _iso_date(out.get("price_date"))
    clean["valid_until"] = _iso_date(out.get("valid_until"))
    try:
        clean["gst_pct"] = _num(out.get("gst_pct"))
    except ValueError:
        clean["gst_pct"] = None
    if clean["gst_pct"] is not None and 0 < clean["gst_pct"] < 1:        # 0.18 typed for 18%
        clean["gst_pct"] = round(clean["gst_pct"] * 100, 2)
    return clean


def _list_check(lists: dict, typologies: list[dict]) -> dict:
    """{field: {matching key: the company's own spelling}} for the fields with a Master Data list."""
    out = {}
    for field, source in LIST_FOR.items():
        values = [t.get("code") for t in typologies] if source == "typologies" else (lists.get(source) or [])
        if values:
            out[field] = {_key(v): _text(v) for v in values if _text(v)}
    return out


def read(data: bytes, file_name: str = "", *, lists: dict | None = None, typologies: list | None = None) -> dict:
    """A filled price list → {vendor, rows, summary, file_name, template}. Each row: the fields, `errors` (the row
    can't be loaded) and `warnings` (it loads, but may not price a quotation). Values on a Master Data list are put
    in the company's own spelling. Nothing is saved."""
    if not data:
        raise ValueError("The file is empty")
    if len(data) > MAX_BYTES:
        raise ValueError("The file is larger than 5 MB")
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=False)
    except Exception:
        raise ValueError("This isn't an Excel workbook (.xlsx). Save the price list as .xlsx and try again")
    ws = wb[PRICES_SHEET] if PRICES_SHEET in wb.sheetnames else None
    if ws is None:
        for name in wb.sheetnames:
            try:
                _header(_sheet_rows(wb[name]))
                ws = wb[name]
                break
            except ValueError:
                continue
    if ws is None:
        raise ValueError("No sheet in this file has a price table (use the MADIO price list template)")
    rows = _sheet_rows(ws)
    head, cols = _header(rows)
    known = _list_check(lists or {}, typologies or [])
    vendor = _vendor_details(wb)

    out, seen = [], {}
    for i, raw in enumerate(rows[head + 1:], start=head + 2):
        cell = {k: (raw[j] if j < len(raw) else None) for k, j in cols.items()}
        if all(v in (None, "") for v in cell.values()):
            continue
        desc = _text(cell.get("description"))
        # The template's help row (row 2) under the headings.
        if i == head + 2 and desc.lower().startswith("what the product is"):
            continue
        row: dict = {"id": uuid.uuid4().hex[:12], "row": i, "errors": [], "warnings": []}
        for k in TEXT_KEYS:
            row[k] = _text(cell.get(k))[:200 if k in ("description", "remarks") else 80]
        for k in NUMBER_KEYS:
            try:
                value = _num(cell.get(k))
            except ValueError:
                value = None
                (row["errors"] if k == "rate" else row["warnings"]).append(
                    f"{dict((c[0], c[1]) for c in COLUMNS)[k].rstrip(' *')} isn't a number: "
                    f"\"{_text(cell.get(k))[:30]}\"")
            row[k] = value
        unit_text = _text(cell.get("unit"))
        row["unit"] = unit_of(unit_text) if unit_text else "sft"
        if unit_text and not row["unit"]:
            row["errors"].append(f"Rate unit \"{unit_text[:30]}\" isn't Per Sq.Ft, Per Sq.M or Per Piece")
        if not desc:
            row["errors"].append("No product / description")
        if row["rate"] is None and not any("Rate" in e for e in row["errors"]):
            row["errors"].append("No rate")
        elif row["rate"] is not None and row["rate"] <= 0:
            row["errors"].append("The rate must be more than ₹0")
        if not row["series"]:
            row["warnings"].append("No series: this rate applies to every series")
        for k in ("min_sft", "max_width_mm", "max_height_mm", "lead_time_days"):
            if row[k] is not None and row[k] < 0:
                row["warnings"].append(f"{k.replace('_', ' ')} below 0 was left out")
                row[k] = None
        if row["unit"] == "piece" and row["min_sft"]:
            row["warnings"].append("Min. billable sq.ft doesn't apply to a per-piece rate")
            row["min_sft"] = None
        for field, allowed in known.items():
            value = row.get(field)
            if not value:
                continue
            own = allowed.get(_key(value))
            if own:
                row[field] = own
            else:
                row["warnings"].append(f"{field.replace('_', ' ').capitalize()} \"{value}\" isn't on the company's "
                                       f"list, so quotations won't match it")
        spec = tuple(_key(row.get(k)) for k in MATCH_KEYS + ("category",)) + (row["unit"],
                                                                                row["max_width_mm"],
                                                                                row["max_height_mm"])
        if not row["errors"]:
            if spec in seen:
                row["warnings"].append(f"Same specification as row {seen[spec]}: quotations use row {seen[spec]}")
            else:
                seen[spec] = i
        out.append(row)
        if len(out) >= MAX_ROWS:
            break
    if not out:
        raise ValueError("The Prices sheet has no rows filled in")
    ok = sum(1 for r in out if not r["errors"])
    return {"vendor": vendor, "rows": out, "file_name": _text(file_name)[:200],
            "template": TEMPLATE_VERSION if PRICES_SHEET in wb.sheetnames and VENDOR_SHEET in wb.sheetnames else "",
            "summary": {"rows": len(out), "ok": ok, "errors": len(out) - ok,
                        "warnings": sum(1 for r in out if r["warnings"] and not r["errors"])}}


def stored_row(row: dict) -> dict:
    """A row as kept on a loaded price list (checked again on the server, never trusted from the screen)."""
    out = {"id": _text(row.get("id"))[:20] or uuid.uuid4().hex[:12], "row": int(lc.money(row.get("row")))}
    for k in TEXT_KEYS:
        out[k] = _text(row.get(k))[:200 if k in ("description", "remarks") else 80]
    for k in NUMBER_KEYS:
        try:
            v = _num(row.get(k))
        except ValueError:
            v = None
        out[k] = v if v is not None and v >= 0 else None
    out["unit"] = row.get("unit") if row.get("unit") in UNIT_LABEL else "sft"
    return out


# ── pricing a quotation line ─────────────────────────────────────────────────
def _line_values(line: dict) -> dict:
    specs = line.get("specs") or {}
    vals = {"typology": line.get("typology")}
    for k in ("series", "section", "glass", "color_type", "color_name"):
        vals[k] = specs.get(k)
    return {k: _key(v) for k, v in vals.items()}


def best_row(line: dict, rows: list[dict], typology_category: dict | None = None) -> tuple[Optional[dict], str]:
    """The price-list row for a quotation line: every field the row fills must equal the line's (a blank one
    matches anything), the size within the row's limits; the row that fills the most fields wins. Two different
    rates equally exact → none (ambiguous). Returns (row, reason when none)."""
    vals = _line_values(line)
    cat = _key((typology_category or {}).get(line.get("typology") or "", ""))
    w, h = lc.money(line.get("w")), lc.money(line.get("h"))
    best, score, tied = None, -1, False
    for r in rows:
        if lc.money(r.get("rate")) <= 0:
            continue
        s = 0
        fits = True
        for k in MATCH_KEYS:
            want = _key(r.get(k))
            if not want:
                continue
            if vals.get(k) != want:
                fits = False
                break
            s += 1
        if fits and _key(r.get("category")):
            if cat != _key(r.get("category")):
                fits = False
            else:
                s += 1
        if fits and ((r.get("max_width_mm") and w > lc.money(r["max_width_mm"])) or
                     (r.get("max_height_mm") and h > lc.money(r["max_height_mm"]))):
            fits = False
        if not fits:
            continue
        if s > score:
            best, score, tied = r, s, False
        elif s == score and best is not None and (lc.money(r.get("rate")), r.get("unit")) != \
                (lc.money(best.get("rate")), best.get("unit")):
            tied = True
    if best is None:
        return None, "No row of the price list fits this opening's specification"
    if tied:
        return None, "Two rows of the price list fit equally well with different rates"
    return best, ""


def cost_rate(row: dict, line: dict) -> Optional[float]:
    """The MFG ₹ per MADIO sft (W × H / 90,000) for a millimetre line from a price-list row: per sq.ft as it is,
    per sq.m ÷ 10.7639, per piece ÷ one opening's sft; a minimum billable area lifts the rate of a smaller opening
    so one opening costs at least rate × minimum."""
    rate = lc.money(row.get("rate"))
    w, h = lc.money(line.get("w")), lc.money(line.get("h"))
    if rate <= 0 or w <= 0 or h <= 0:
        return None
    sft_each = w * h / lc.MM_PER_SFT
    unit = row.get("unit") or "sft"
    if unit == "piece":
        return round(rate / sft_each, 2)
    per_sft = rate / SQFT_PER_SQM if unit == "sqm" else rate
    minimum = lc.money(row.get("min_sft"))
    if minimum > 0 and sft_each < minimum:
        per_sft = per_sft * minimum / sft_each
    return round(per_sft, 2)


def price_lines(lines: list[dict], rows: list[dict], typology_category: dict | None = None,
                *, replace: bool = False) -> tuple[list[dict], list[dict]]:
    """([{line_id, cost_rate, row_id}], [{line_id, description, reason}]) for a quotation's lines. Only millimetre
    lines with a size; a line that already has an MFG rate keeps it unless `replace`."""
    priced, missed = [], []
    for line in lines:
        label = _text(line.get("description"))[:80] or _text(line.get("typology")) or "Line"
        if line.get("dim_unit") != "mm" or lc.money(line.get("w")) <= 0 or lc.money(line.get("h")) <= 0:
            continue
        if lc.money(line.get("cost_rate")) > 0 and not replace:
            missed.append({"line_id": line.get("id"), "description": label, "reason": "Already has an MFG rate"})
            continue
        row, why = best_row(line, rows, typology_category)
        rate = cost_rate(row, line) if row else None
        if not rate:
            missed.append({"line_id": line.get("id"), "description": label, "reason": why or "No size"})
            continue
        priced.append({"line_id": line.get("id"), "cost_rate": rate, "row_id": row.get("id")})
    return priced, missed
