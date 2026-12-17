"""Order sheets (docs/ORDER_SHEETS.md): the MAP team's material order to a vendor, entered like their Excel sheet.

One sheet = one vendor, a date, rows of S no | Finish | Colour | Material Quantity | PO no and a note printed at the
foot ("Please send stainer separately"). Every row is a line of a purchase order: rows with the same PO no are lines
of that PO, rows with no PO no go on one new Draft PO, so the purchase order stays the record that receiving, vendor
bills, payments and the P&L read (the sheet is a way of entering and printing them, as Dynamics 365 releases
purchase requisition lines into purchase orders by vendor).

Pure: cleaning, the material quantity text, grouping rows by PO, the PO lines a sheet writes and the Excel file.
The routes are the "Order sheets" block of server.py.
"""
from __future__ import annotations

import re
import uuid
from io import BytesIO
from typing import Any, Iterable, Optional

import lifecycle as lc
import po_import

STATUSES = ("Draft", "Sent")
EDITABLE_PO = ("Draft", "Issued")          # a PO whose lines a sheet may still change (and nothing received yet)
MAX_ROWS = 300
MAX_LINES = 15                             # lines in one Finish / Material Quantity cell
_ID_OK = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_NUMBERING = re.compile(r"^\s*(?:\(?\d{1,2}[).:-]|[-*•])\s*")
_QTY_UNIT = re.compile(r"(?:^|(?<=[\s(]))(\d+(?:[.,]\d+)?)\s*([A-Za-z][A-Za-z.]{0,9})?\s*$")
# Fields of a PO line a sheet never writes: what the purchaser set on the PO (rate, GST, codes) is kept on a re-save.
KEEP_FROM_PO = ("sku", "hsn", "sac", "rate", "discount_pct", "tax_pct", "picture_id", "thumb", "is_charge",
                "price_auto", "sales_order_item_id", "sale_line_id", "actual_unit_cost")


def next_sheet_no(sheets: Iterable[dict]) -> str:
    """OS-YYMM-NNN, like every other dated series."""
    return lc._next_dated_id(sheets, "sheet_no", "OS")


def _text(value: Any, limit: int) -> str:
    return str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:limit]


def _lines(value: Any, limit: int = 120) -> list:
    """A cell's lines, each tidied, blank ones dropped."""
    out = [re.sub(r"[ \t]+", " ", ln).strip()[:limit] for ln in _text(value, 4000).split("\n")]
    return [ln for ln in out if ln][:MAX_LINES]


def _num(value: Any) -> float:
    return round(max(0.0, lc.money(str(value).replace(",", ".") if isinstance(value, str) else value)), 3)


def tidy_po_no(value: Any) -> str:
    """"AF / 26-27 / 236" -> "AF/26-27/236" (how normalize_purchase_order tidies a typed number)."""
    return re.sub(r"\s*/\s*", "/", _text(value, 40)).upper()


def parse_material(line: str) -> dict:
    """One Material Quantity line: "1) Pearl polo 4kg" -> {name: "Pearl polo", qty: 4, unit: "kg"};
    "80sft" -> {name: "", qty: 80, unit: "sft"}; text with no quantity keeps it all as the name."""
    text = _NUMBERING.sub("", str(line or "")).strip()
    m = _QTY_UNIT.search(text)
    name = text[:m.start()].strip(" -:=x×")[:120] if m else text
    if not m or (name and not m.group(2)):     # "ABC22DS 24012713": a code, not 24 million of something
        return {"name": text[:120], "qty": 0.0, "unit": ""}
    return {"name": name, "qty": _num(m.group(1)), "unit": (m.group(2) or "").strip(".").lower()[:10]}


def clean_materials(value: Any) -> list:
    """Materials from the screen: a list of {name, qty, unit} or the cell's text, one material a line."""
    if isinstance(value, list):
        out = []
        for m in value[:MAX_LINES]:
            if isinstance(m, dict):
                row = {"name": _text(m.get("name"), 120), "qty": _num(m.get("qty")),
                       "unit": _text(m.get("unit"), 10).lower()}
            else:
                row = parse_material(str(m))
            if row["name"] or row["qty"]:
                out.append(row)
        return out
    return [m for m in (parse_material(ln) for ln in _lines(value)) if m["name"] or m["qty"]]


def _qty_text(qty: float) -> str:
    return f"{qty:g}" if qty else ""


def material_line(m: dict) -> str:
    """"Pearl polo 4kg", "80sft": the way the sheet writes it."""
    amount = f"{_qty_text(m.get('qty') or 0)}{m.get('unit') or ''}"
    return " ".join(x for x in (m.get("name") or "", amount) if x)


def materials_text(materials: list, numbered: bool = True) -> str:
    """The cell as printed: "1) Pearl polo 4kg\\n2) ABC 2kg"; one material is not numbered."""
    lines = [material_line(m) for m in materials or []]
    if numbered and len(lines) > 1:
        return "\n".join(f"{i}) {ln}" for i, ln in enumerate(lines, start=1))
    return "\n".join(lines)


def clean_rows(rows: Any) -> list:
    """The sheet's rows as saved. A row's id is kept when it is a plain id (so a re-save finds its PO line), else a
    new one is given. Rows with nothing in them are dropped."""
    out, seen = [], set()
    for raw in (rows if isinstance(rows, list) else [])[:MAX_ROWS]:
        if not isinstance(raw, dict):
            continue
        materials = clean_materials(raw.get("materials") if "materials_text" not in raw else raw.get("materials_text"))
        row = {"finish": "\n".join(_lines(raw.get("finish"), 160)), "colour": "\n".join(_lines(raw.get("colour"), 120)),
               "materials": materials, "po_no": tidy_po_no(raw.get("po_no")), "remarks": _text(raw.get("remarks"), 300)}
        if not (row["finish"] or row["colour"] or row["materials"] or row["po_no"] or row["remarks"]):
            continue
        rid = str(raw.get("id") or "")
        if not _ID_OK.match(rid) or rid in seen:
            rid = uuid.uuid4().hex[:12]
        seen.add(rid)
        row["id"] = rid
        row["materials_text"] = materials_text(materials)
        out.append(row)
    return out


def po_groups(rows: list) -> list:
    """[(key, typed number, rows)] in the order the PO numbers first appear. key "" = rows with no PO no: they go on
    one new purchase order. Numbers are compared without spaces or case ("af/26-27/236" is AF/26-27/236)."""
    groups: dict = {}
    for row in rows:
        key = po_import.po_key(row.get("po_no"))
        groups.setdefault(key, (row.get("po_no") or "", []))[1].append(row)
    return [(k, v[0], v[1]) for k, v in groups.items()]


def line_description(row: dict) -> str:
    """What the PO line (and its PDF, goods receipt and stock item) calls the row: the finish, with the colour, then the
    materials as typed ("Pearl polo (Same as Pannel): Pearl polo 4 kg; ABC 2 kg"), so the vendor reads the whole row."""
    finish = " / ".join(_lines(row.get("finish"), 160)) or "Material"
    colour = " / ".join(_lines(row.get("colour"), 120))
    head = f"{finish} ({colour})" if colour else finish
    mats = "; ".join(material_line(m) for m in row.get("materials") or [])
    return f"{head}: {mats}" if mats else head


def line_qty(materials: list) -> tuple:
    """(qty, unit) of the PO line: the materials added up when they share a unit ("4kg + 2kg" = 6 kg), else one lot."""
    counted = [m for m in materials or [] if m.get("qty")]
    if not counted:
        return 1.0, ""
    units = {m.get("unit") or "" for m in counted}
    if len(units) == 1:
        return round(sum(m["qty"] for m in counted), 3), units.pop()
    return 1.0, "lot"


def sheet_line(row: dict, sheet_id: str, before: Optional[dict] = None) -> dict:
    """The PO line for one row. What the purchaser set on that line before (rate, GST, codes) stays."""
    qty, unit = line_qty(row.get("materials"))
    line = {"sku": "", "hsn": "", "rate": 0, "discount_pct": 0, "tax_pct": 0}
    for k in KEEP_FROM_PO:
        if before and k in before:
            line[k] = before[k]
    line.update({"description": line_description(row)[:300], "qty": qty, "unit": unit,
                 "finish": row.get("finish") or "", "colour": row.get("colour") or "",
                 "materials": [dict(m) for m in row.get("materials") or []],
                 "sheet_id": sheet_id, "sheet_row_id": row["id"]})
    return line


def merge_lines(po_lines: list, sheet_id: str, rows: list) -> tuple:
    """(the PO's new lines, problem). The PO's own lines (typed on the PO, or another sheet's) stay where they are; this
    sheet's lines are replaced by its rows, in the sheet's order, after them. problem is set when that would move a
    line tied to a sales order line (its place is remembered there, docs/HYBRID_FULFILMENT.md)."""
    before = {str(ln.get("sheet_row_id")): ln for ln in po_lines or []
              if isinstance(ln, dict) and ln.get("sheet_id") == sheet_id and ln.get("sheet_row_id")}
    others = [ln for ln in po_lines or [] if not (isinstance(ln, dict) and ln.get("sheet_id") == sheet_id)]
    new = others + [sheet_line(r, sheet_id, before.get(r["id"])) for r in rows]
    old_at = {id(ln): i for i, ln in enumerate(po_lines or [])}
    for i, ln in enumerate(others):
        if isinstance(ln, dict) and ln.get("sales_order_item_id") and old_at.get(id(ln)) != i:
            return po_lines, "it has sales order lines after this sheet's rows"
    return new, ""


def po_lock(po: dict) -> str:
    """Why a sheet may not change this PO's lines ("" = it may)."""
    status = po.get("status") or "Draft"
    if status not in EDITABLE_PO:
        return f"it is {status}"
    if any(lc.money(q) > 0 for q in po.get("received_qty") or []):
        return "goods have been received against it"
    return ""


def has_sheet_lines(po: dict, sheet_id: str) -> bool:
    return any(isinstance(ln, dict) and ln.get("sheet_id") == sheet_id for ln in po.get("line_items") or [])


def summary(sheet: dict) -> dict:
    """The list row: rows, PO numbers and the materials asked for, without the rows themselves."""
    rows = sheet.get("rows") or []
    pos = []
    for r in rows:
        if r.get("po_no") and r["po_no"] not in pos:
            pos.append(r["po_no"])
    keep = ("id", "sheet_no", "date", "vendor_id", "vendor_name", "vendor_code", "division", "status", "note",
            "by_user", "created_at", "updated_at", "sent_at")
    return {**{k: sheet.get(k) for k in keep if k in sheet}, "row_count": len(rows), "po_nos": pos,
            "finishes": ", ".join(" / ".join(_lines(r.get("finish"))) for r in rows[:4] if r.get("finish"))[:200]}


# ── Reading the MAP team's Excel back in ───────────────────────────────────
# Headings as people type them. The order sheet's own (S no | Finish | Colour | Material Quantity | PO no | Remarks),
# or a plain item list (Item / Description | Qty | Unit), which becomes one material per row.
_HEAD_KEYS = {
    "finish": ("finish", "finishes", "texture", "product"),
    "colour": ("colour", "color", "colours", "colors", "shade"),
    "materials": ("material quantity", "materials quantity", "material qty", "materials", "material"),
    "po_no": ("po no", "po no.", "po number", "po", "p.o. no", "p.o no", "purchase order", "po #"),
    "remarks": ("remarks", "remark", "notes", "note", "comments"),
    "item": ("item", "items", "description", "item description", "particulars", "product name", "item name"),
    "qty": ("qty", "quantity", "qty.", "nos"),
    "unit": ("unit", "uom", "units"),
}


def _head(cell: Any) -> str:
    text = re.sub(r"\s+", " ", str(cell or "")).strip().lower().rstrip(":")
    for key, names in _HEAD_KEYS.items():
        if text in names:
            return key
    return ""


def rows_from_sheet(cells: list) -> dict:
    """The order sheet's rows from a spreadsheet's cells (po_reader.sheet_rows): the first row whose headings name
    Finish, Colour or Material Quantity (or Item and Qty), then every row under it until a "Note:" row, which becomes
    the note. {"rows", "note", "layout": "sheet" | "items" | ""}; nothing found gives no rows."""
    top, cols = -1, {}
    for i, row in enumerate(cells[:40]):
        found = {}
        for c, cell in enumerate(row):
            key = _head(cell)
            if key and key not in found:
                found[key] = c
        if {"finish", "colour", "materials"} & set(found) and len(found) >= 2 or {"item", "qty"} <= set(found):
            top, cols = i, found
            break
    if top < 0:
        return {"rows": [], "note": "", "layout": ""}
    sheet_layout = bool({"finish", "colour", "materials"} & set(cols))

    def at(row: list, key: str) -> str:
        c = cols.get(key)
        if c is None or c >= len(row):
            return ""
        v = row[c]
        return f"{v:g}" if isinstance(v, float) else str(v or "")

    out, note = [], ""
    for row in cells[top + 1:]:
        texts = [str(v).strip() for v in row if str(v).strip()]
        if not texts:
            continue
        first = texts[0]
        if re.match(r"^note\s*[:\-]", first, re.I):
            note = _text(re.sub(r"^note\s*[:\-]\s*", "", first, flags=re.I), 300)
            break
        if sheet_layout:
            # A spreadsheet reader may run a cell's lines together: "1) Pearl polo 4kg 2) ABC 2kg" is two lines.
            materials = re.sub(r"\s+(?=\(?\d{1,2}\)\s)", "\n", at(row, "materials"))
            raw = {"finish": at(row, "finish"), "colour": at(row, "colour"), "materials_text": materials,
                   "po_no": at(row, "po_no"), "remarks": at(row, "remarks")}
        else:
            qty, unit = _num(at(row, "qty")), _text(at(row, "unit"), 10).lower()
            name = _text(at(row, "item"), 120)
            if not name:
                continue
            raw = {"finish": "", "colour": "", "materials": [{"name": name, "qty": qty, "unit": unit}],
                   "po_no": at(row, "po_no"), "remarks": at(row, "remarks")}
        if raw.get("materials_text", "") or raw.get("materials") or raw["finish"] or raw["colour"]:
            out.append(raw)
        if len(out) >= MAX_ROWS:
            break
    rows = clean_rows(out)
    for r in rows:                              # new rows: the screen gives them its own ids
        r.pop("id", None)
    return {"rows": rows, "note": note, "layout": "sheet" if sheet_layout else "items"}


# ── Excel, laid out like the MAP team's own sheet ──────────────────────────
ORANGE, RED, GRID = "F79646", "FF0000", "808080"
HEADINGS = (("S no", 7), ("Finish", 32), ("Colour", 22), ("Material Quantity", 32), ("PO no", 20))


def xlsx(sheet: dict, company: str = "") -> bytes:
    """The sheet as an .xlsx a vendor can open: orange heading row, numbered material lines, the PO number in red
    bold, the note in an orange row at the foot. A Remarks column is added only when a row has remarks."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    rows = sheet.get("rows") or []
    heads = list(HEADINGS) + ([("Remarks", 26)] if any(r.get("remarks") for r in rows) else [])
    wb = Workbook()
    ws = wb.active
    ws.title = "Order sheet"
    thin = Side(style="thin", color=GRID)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill = PatternFill("solid", fgColor=ORANGE)
    centre = Alignment(horizontal="center", vertical="center", wrap_text=True)
    last = len(heads)

    title = " · ".join(x for x in (company, f"Order sheet {sheet.get('sheet_no') or ''}".strip(),
                                    sheet.get("vendor_name") or "", sheet.get("date") or "") if x)
    ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=12)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
    top = 3
    for c, (head, width) in enumerate(heads, start=1):
        cell = ws.cell(row=top, column=c, value=head)
        cell.font, cell.fill, cell.alignment, cell.border = Font(bold=True, size=12), fill, centre, box
        ws.column_dimensions[cell.column_letter].width = width
    ws.row_dimensions[top].height = 24
    for i, r in enumerate(rows, start=1):
        at = top + i
        values = [i, r.get("finish") or "", r.get("colour") or "", materials_text(r.get("materials") or []),
                  r.get("po_no") or ""] + ([r.get("remarks") or ""] if last > len(HEADINGS) else [])
        for c, value in enumerate(values, start=1):
            cell = ws.cell(row=at, column=c, value=value)
            cell.alignment, cell.border = centre, box
            cell.font = Font(bold=True, color=RED, size=12) if c == 5 else Font(size=12 if c > 1 else 10)
        height = max(len(str(v).split("\n")) for v in values)
        ws.row_dimensions[at].height = max(30, 16 * height + 8)
    if sheet.get("note"):
        at = top + len(rows) + 1
        cell = ws.cell(row=at, column=1, value=f"Note: {sheet['note']}")
        cell.font, cell.fill, cell.alignment = Font(bold=True, size=12), fill, centre
        ws.merge_cells(start_row=at, start_column=1, end_row=at, end_column=last)
        for c in range(1, last + 1):
            ws.cell(row=at, column=c).border = box
            ws.cell(row=at, column=c).fill = fill
        ws.row_dimensions[at].height = 26
    from po_excel import plain_text
    plain_text(ws)
    ws.print_options.horizontalCentered = True
    ws.page_setup.orientation = "portrait"
    ws.page_setup.fitToWidth = 1
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
