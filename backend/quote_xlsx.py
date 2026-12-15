"""A quotation as an Excel workbook.

The same content as the branded PDF (quote_pdf.py) in the same order: who it is for, the division's own line
table, the totals, the payment schedule and the terms. The amounts are numbers, not text, so the sheet can be
sorted, summed or adjusted; the totals rows come from quote_pdf.totals_rows, so the two can't disagree. Product
pictures a line carries are placed in the sheet, and the division's logo heads it, as on the PDF.
"""
from __future__ import annotations

import base64
import re
from io import BytesIO
from typing import Optional

import gst_details as gstd
from quote_pdf import day, gst_info_lines, has_line_discounts, line_gst_text, logo_path, payable, print_terms, totals_rows

NAVY, PALE, GOLD = "14213D", "F4F0E4", "C9A227"
MONEY = '"₹"#,##0.00'
MONEY0 = '"₹"#,##0'
PICTURE_PX = 70


def _f(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _columns(lines: list, preset: dict) -> tuple:
    """([(heading, width, kind)], row(n, line) -> list) for the division's layout. kind: text | num | money | pic."""
    layout = preset.get("layout") or "area"
    spec_fields = preset.get("spec_fields") or []
    col_fields = [f for f in spec_fields if f.get("column")
                  and any(str((l.get("specs") or {}).get(f["key"]) or "").strip() for l in lines)]
    if layout == "finish":
        col_fields = [f for f in spec_fields if f.get("column")][:1]
    desc_fields = [f for f in spec_fields if f not in col_fields]

    def about(l: dict) -> str:
        specs = l.get("specs") or {}
        extra = [f"{f.get('print') or f['label']}: {specs.get(f['key'])}" for f in desc_fields
                 if str(specs.get(f["key"]) or "").strip()]
        if l.get("finish"):
            extra.append(f"Finish: {l['finish']}")
        return "\n".join(x for x in [str(l.get("description") or "")] + extra if x) or "—"

    def spec_cols(l: dict) -> list:
        return [str((l.get("specs") or {}).get(f["key"]) or "") for f in col_fields]

    spec_heads = [(f["label"], 18, "text") for f in col_fields]
    discounts = has_line_discounts(lines)
    if layout == "builder":
        return ([("S.No", 6, "num"), ("Description", 46, "text"), ("Dimensions", 18, "text"), ("Qty", 8, "num"),
                 ("Rate (₹)", 14, "money"), ("Disc %", 8, "num"), ("GST %", 8, "text"), ("Amount (₹)", 16, "money")],
                lambda n, l: [n, about(l), str(l.get("dimensions") or ""), _f(l.get("qty")), _f(l.get("rate")),
                              _f(l.get("discount_pct")), line_gst_text(l.get("gst_rate")), _f(l.get("amount"))])
    if layout == "pricelist":
        return ([("Sl No", 6, "num"), ("Product", 14, "pic"), ("Description", 44, "text"), ("MRP (₹)", 14, "money"),
                 ("Offer Price (₹)", 15, "money"), ("Qty", 8, "num"), ("Amount (₹)", 16, "money")],
                lambda n, l: [n, None, about(l), _f(l.get("mrp")) or None, _f(l.get("rate")), _f(l.get("qty")),
                              _f(l.get("amount"))])
    if layout == "catalogue":
        lead = [("Sl No", 6, "num"), ("Product Picture", 14, "pic"), ("Model Number", 16, "text")] + spec_heads
        if discounts:
            def row(n, l):
                off = _f(l.get("discount_pct")) if _f(l.get("mrp")) > 0 else 0
                unit = _f(l.get("mrp")) if off else _f(l.get("rate"))
                return [n, None, str(l.get("model_no") or l.get("sku") or "")] + spec_cols(l) + [
                    about(l), unit, _f(l.get("qty")), _f(l.get("list_amount") or l.get("amount")), off or None,
                    _f(l.get("amount"))]
            return (lead + [("Description", 40, "text"), ("Unit Price", 14, "money"), ("Qty", 8, "num"),
                            ("Amount", 16, "money"), ("Disc %", 8, "num"), ("After Discount", 16, "money")], row)
        return (lead + [("Description", 44, "text"), ("Unit Price", 14, "money"), ("Qty", 8, "num"),
                        ("Amount", 16, "money")],
                lambda n, l: [n, None, str(l.get("model_no") or l.get("sku") or "")] + spec_cols(l) + [
                    about(l), _f(l.get("rate")), _f(l.get("qty")), _f(l.get("amount"))])
    if layout == "finish":
        def row(n, l):
            specs = l.get("specs") or {}
            finish = "\n".join(x for x in [str(specs.get(col_fields[0]["key"]) or "") if col_fields else ""] + [
                f"{f['label']}: {specs.get(f['key'])}" for f in desc_fields if str(specs.get(f["key"]) or "").strip()] if x)
            note = []
            if _f(l.get("w")) > 0 and _f(l.get("h")) > 0:
                note.append(f"{_f(l['w']):g}′ × {_f(l['h']):g}′" + (f" × {_f(l.get('qty')):g}" if _f(l.get("qty") or 1) != 1 else ""))
            if _f(l.get("wastage_pct")) > 0:
                note.append(f"(incl. {_f(l['wastage_pct']):g}% wastage)")
            text = "\n".join(x for x in [str(l.get("description") or ""), " ".join(note)] if x) or "—"
            return [n, None, finish or "—", text, _f(l.get("rate")), _f(l.get("sft")) or _f(l.get("qty")), _f(l.get("amount"))]
        return ([("Sl No", 6, "num"), ("Product Picture", 14, "pic"),
                 ((col_fields[0]["label"] if col_fields else "Finish"), 26, "text"), ("Description", 40, "text"),
                 ("Rate (₹/Sft)", 14, "money"), ("Area (Sft)", 12, "num"), ("Amount (₹)", 16, "money")], row)
    if layout == "openings":
        return ([("S.No", 6, "num"), ("Typology", 22, "text"), ("Description of Goods", 40, "text"),
                 ("Width (mm)", 11, "num"), ("Height (mm)", 11, "num"), ("Sft", 9, "num"), ("Qty", 7, "num"),
                 ("Total Sft", 11, "num"), ("Rate (₹/Sft)", 13, "money"), ("Amount (₹)", 16, "money")],
                lambda n, l: [n, str(l.get("typology_name") or l.get("typology") or ""), about(l), _f(l.get("w")),
                              _f(l.get("h")), _f(l.get("sft_each")), _f(l.get("qty")), _f(l.get("sft")),
                              _f(l.get("rate")), _f(l.get("amount"))])
    if any(_f(l.get("w")) > 0 and _f(l.get("h")) > 0 for l in lines):
        return ([("S.No", 6, "num"), ("Description", 48, "text"), ("W", 9, "num"), ("H", 9, "num"), ("Qty", 8, "num"),
                 ("Sft", 10, "num"), ("Rate (₹)", 14, "money"), ("Amount (₹)", 16, "money")],
                lambda n, l: [n, about(l), _f(l.get("w")), _f(l.get("h")), _f(l.get("qty")), _f(l.get("sft")),
                              _f(l.get("rate")), _f(l.get("amount"))])
    return ([("S.No", 6, "num"), ("Description", 52, "text"), ("Qty", 9, "num"), ("Unit", 9, "text"),
             ("Rate (₹)", 14, "money"), ("Amount (₹)", 16, "money")],
            lambda n, l: [n, about(l), _f(l.get("qty")), str(l.get("unit") or ""), _f(l.get("rate")), _f(l.get("amount"))])


def _picture(src):
    """An openpyxl image from a line's data: URL picture, scaled to fit its cell; None for anything else."""
    m = re.match(r"data:image/(png|jpe?g|webp);base64,(.+)", str(src or ""), re.S)
    if not m:
        return None
    try:
        from openpyxl.drawing.image import Image as XlImage
        from PIL import Image as PilImage
        im = PilImage.open(BytesIO(base64.b64decode(m.group(2))))
        im.thumbnail((PICTURE_PX * 2, PICTURE_PX * 2))            # twice the shown size: sharp, still small
        out = BytesIO()
        im.convert("RGB").save(out, format="JPEG", quality=80)
        out.seek(0)
        pic = XlImage(out)
        scale = min(PICTURE_PX / max(im.width, 1), PICTURE_PX / max(im.height, 1))
        pic.width, pic.height = int(im.width * scale), int(im.height * scale)
        return pic
    except Exception:
        return None


def _px_col(ws, idx: int) -> int:
    from openpyxl.utils import get_column_letter
    w = ws.column_dimensions[get_column_letter(idx)].width or 8.43
    return int(w * 7 + 5)


def _px_row(ws, idx: int) -> int:
    h = ws.row_dimensions[idx].height or 15
    return int(round(h * 4 / 3))


def _place(ws, pic, col: int, row: int) -> None:
    """Anchor a picture from the top-left of cell (col, row) across the cells its size covers: a two-cell anchor,
    as Excel itself saves pictures. openpyxl's default one-cell anchor is dropped by some spreadsheet apps, which is
    how the logo went missing for some people (docs/QUOTATIONS.md). Call once the column widths and row heights are
    final."""
    from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
    from openpyxl.utils.units import pixels_to_EMU
    c, x = col, int(pic.width)
    while x > _px_col(ws, c) and c < col + 60:
        x -= _px_col(ws, c)
        c += 1
    r, y = row, int(pic.height)
    while y > _px_row(ws, r) and r < row + 200:
        y -= _px_row(ws, r)
        r += 1
    anchor = TwoCellAnchor(editAs="oneCell")
    anchor._from = AnchorMarker(col=col - 1, colOff=0, row=row - 1, rowOff=0)
    anchor.to = AnchorMarker(col=c - 1, colOff=pixels_to_EMU(x), row=r - 1, rowOff=pixels_to_EMU(y))
    pic.anchor = anchor
    ws.add_image(pic)


LOGO_PX = 60


def _logo(tenant_id: str, preset: dict):
    """The division's logo as an openpyxl image (the file the PDF prints), scaled to LOGO_PX high; None if it has none."""
    path = logo_path(tenant_id, preset)
    if not path:
        return None
    try:
        from openpyxl.drawing.image import Image as XlImage
        from PIL import Image as PilImage
        with PilImage.open(path) as im:
            w, h = im.size
        pic = XlImage(str(path))
        pic.height = LOGO_PX
        pic.width = max(1, int(w * LOGO_PX / max(h, 1)))
        return pic
    except Exception:
        return None


def render(*, quote: dict, lines: list, totals: dict, summary: dict, preset: dict, office: dict,
           customer: Optional[dict], tenant_id: str, terms: list, extras: Optional[list] = None,
           schedule: Optional[list] = None) -> bytes:
    """The same arguments as quote_pdf.render, so a route can hand either the same data."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    cols, make_row = _columns(lines, preset)
    last = len(cols)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Quotation"
    for i, (_, width, _) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = width
    bold, white = Font(bold=True), Font(bold=True, color="FFFFFF")
    navy, pale = PatternFill("solid", fgColor=NAVY), PatternFill("solid", fgColor=PALE)
    thin = Side(style="thin", color="BBB4A0")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap, centre = Alignment(wrap_text=True, vertical="top"), Alignment(horizontal="center", vertical="center", wrap_text=True)
    r = 1

    def band(text: str, *, fill=navy, font=white, height: float = 0, align=centre) -> None:
        nonlocal r
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=last)
        c = ws.cell(r, 1, text)
        c.fill, c.font, c.alignment = fill, font, align
        if height:
            ws.row_dimensions[r].height = height
        r += 1

    def text(value: str, *, font=None) -> None:
        nonlocal r
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=last)
        c = ws.cell(r, 1, value)
        c.alignment = wrap
        if font:
            c.font = font
        # a merged cell does not grow with its text: size the row for the lines it will wrap to
        width = sum(w for _, w, _ in cols)
        ws.row_dimensions[r].height = 15 * max(1, -(-len(str(value)) // max(int(width * 1.1), 1)))
        r += 1

    placed = []                         # (picture, column, row): anchored at the end, once the sizes are final
    # ── who it is from and for ──
    logo = _logo(tenant_id, preset)
    if logo:
        ws.row_dimensions[1].height = LOGO_PX * 0.78 + 4
        placed.append((logo, 1, 1))
        r = 2
    if preset.get("invocation"):
        band(preset["invocation"], fill=PatternFill(fill_type=None), font=Font(italic=True, color="8A6D1A"))
    band(preset.get("name") or office.get("name") or "Quotation", fill=PatternFill(fill_type=None),
         font=Font(bold=True, size=16), height=26)
    address = office.get("address") if office.get("address") and office.get("address") != "Hyderabad, Telangana" \
        else preset.get("address")
    strip = " | ".join(str(x) for x in (preset.get("tagline"), address, f"Ph: {preset['phone']}" if preset.get("phone") else "",
                                        preset.get("email"), preset.get("website")) if x)
    if strip:
        band(strip, height=30)
    cust = customer or {}
    left = ["Bill To:", f"Client Name : {quote.get('customer') or ''}",
            f"Customer ID : {cust.get('code')}" if cust.get("code") else "",
            f"Address : {cust.get('address') or quote.get('location') or ''}",
            f"Contact No. : {quote.get('phone') or cust.get('phone')}" if (quote.get("phone") or cust.get("phone")) else "",
            f"Ref : {quote.get('reference') or ''}"]
    right = ["QUOTATION", f"Quotation No. : {quote.get('quote_no') or ''}", f"Quotation Date : {day(quote.get('date'))}",
             f"Valid Until : {day(quote.get('valid_until'))}" if quote.get("valid_until") else "",
             *gst_info_lines(quote, cust, preset), f"Prepared by : {quote.get('by_user')}" if quote.get("by_user") else ""]
    left, right = [x for x in left if x], [x for x in right if x]
    split = max(2, last // 2)
    for i in range(max(len(left), len(right))):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=split)
        ws.merge_cells(start_row=r, start_column=split + 1, end_row=r, end_column=last)
        for col, items in ((1, left), (split + 1, right)):
            c = ws.cell(r, col, items[i] if i < len(items) else "")
            c.fill = pale
            if i == 0:
                c.font = bold
        r += 1
    r += 1

    # ── the line table ──
    head_row = r
    for i, (label, _, _) in enumerate(cols, 1):
        c = ws.cell(r, i, label)
        c.fill, c.font, c.alignment, c.border = navy, white, centre, box
    ws.row_dimensions[r].height = 30
    r += 1
    ws.freeze_panes = ws.cell(r, 1)
    order, grouped = [], {}
    for l in lines:
        g = str(l.get("group") or "").strip()
        if g not in grouped:
            order.append(g)
            grouped[g] = []
        grouped[g].append(l)
    use_groups = any(order) and (len(order) > 1 or order[0])
    n = 0
    for g in order:
        if use_groups:
            band(g or "Other items", fill=pale, font=Font(bold=True, color=NAVY), align=Alignment(horizontal="left"))
        for l in grouped[g]:
            n += 1
            has_pic = False
            for i, ((_, _, kind), value) in enumerate(zip(cols, make_row(n, l)), 1):
                c = ws.cell(r, i, value)
                c.border = box
                c.alignment = wrap if kind == "text" else Alignment(vertical="top", horizontal="center" if kind == "pic" else None)
                if kind == "money":
                    c.number_format = MONEY
                elif kind == "num" and isinstance(value, float) and not value.is_integer():
                    c.number_format = "#,##0.00"
                if kind == "pic":
                    pic = _picture(l.get("image_url"))
                    if pic:
                        placed.append((pic, i, r))
                        has_pic = True
            if has_pic:
                ws.row_dimensions[r].height = PICTURE_PX * 0.78
            r += 1
        if use_groups:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=last - 1)
            c = ws.cell(r, 1, f"Subtotal — {g or 'Other items'}")
            c.font, c.alignment = bold, Alignment(horizontal="right")
            c = ws.cell(r, last, round(sum(_f(l.get("amount")) for l in grouped[g]), 2))
            c.font, c.number_format = bold, MONEY
            r += 1
    if not lines:
        ws.cell(r, 1, "—")
        r += 1
    r += 1

    # ── totals (the same rows the PDF prints) ──
    def total_line(label: str, amount, strong: bool, fill=None, font=None, fmt=MONEY0) -> None:
        nonlocal r
        ws.merge_cells(start_row=r, start_column=max(1, last - 3), end_row=r, end_column=last - 1)
        c = ws.cell(r, max(1, last - 3), label)
        c.alignment = Alignment(horizontal="right")
        v = ws.cell(r, last, amount if amount is not None else "")
        v.number_format = fmt
        for cell in (c, v):
            cell.font = font or (bold if strong else Font())
            if fill:
                cell.fill = fill
        if fill:                                       # the merged label cells take the fill too
            for col in range(max(1, last - 3), last + 1):
                ws.cell(r, col).fill = fill
        r += 1

    for label, amount, strong in totals_rows(quote, totals, preset, has_line_discounts(lines)):
        total_line(label, None if amount is None else round(_f(amount), 2), strong)
    pay_label, pay_amount = payable(totals, preset)
    total_line(pay_label, round(_f(pay_amount), 2), True, fill=navy, font=Font(bold=True, color="FFFFFF", size=12))
    r += 1

    if summary.get("sft"):
        label = preset.get("line_label") or "Items"
        for a, b in (("PROJECT SUMMARY", ""), (f"Total No {label} :", summary.get("openings")),
                     ("Total Area (Sq. Feet):", summary.get("sft")), ("Average Rate (Per Sq. Feet) :", summary.get("avg_rate"))):
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
            ws.cell(r, 1, a).font = bold if not b else Font()
            c = ws.cell(r, 3, b)
            c.font = bold
            r += 1
        r += 1
    if schedule:
        ws.cell(r, 1, "PAYMENT SCHEDULE").font = bold
        r += 1
        for x in schedule:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
            ws.cell(r, 1, str(x.get("label") or ""))
            ws.cell(r, 3, f"{_f(x.get('pct')):g}%")
            c = ws.cell(r, 4, round(_f(x.get("amount")), 2))
            c.number_format, c.font = MONEY0, bold
            r += 1
        r += 1

    # ── the words ──
    if preset.get("note"):
        text(f"NOTE: {gstd.hide_rate(preset['note'], quote.get('tax_pct'))}")
    if preset.get("contact"):
        text(f"If you have any questions concerning this quotation, please contact: {preset['contact']}")

    def section(title: str, items: list, numbered: bool) -> None:
        if not items:
            return
        band(title.upper(), align=Alignment(horizontal="left"))
        for i, item in enumerate(items, 1):
            item = gstd.hide_rate(item, quote.get("tax_pct"))           # a GST rate is printed only at 18%
            text(f"{i}. {item}" if numbered else item)

    section("Executive Highlights", preset.get("highlights") or [], False)
    for extra in extras or []:
        section(extra.get("title") or "", extra.get("items") or [], bool(extra.get("numbered")))
    section("Terms & Conditions", print_terms(terms, preset, quote.get("tax_pct")), True)
    if preset.get("bank"):
        r += 1
        ws.cell(r, 1, "Bank details").font = bold
        r += 1
        for b in preset["bank"]:
            text(str(b))
    r += 2
    ws.cell(r, 1, "Authorized Signatory").font = bold
    c = ws.cell(r, last, "Signature of Customer")
    c.font, c.alignment = bold, Alignment(horizontal="right")

    # Prints on one page width, the table heading repeated on each page.
    ws.page_setup.orientation = "landscape" if last > 8 else "portrait"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{head_row}:{head_row}"
    for pic, col, row in placed:
        _place(ws, pic, col, row)
    out = BytesIO()
    # Nothing on a quotation is a formula: text someone typed that starts with "=" (a description, a customer's
    # name) is kept as text, so Excel never runs it (docs/QUOTATIONS.md "Preview, then export as PDF or Excel").
    for row in ws.iter_rows():
        for c in row:
            if c.data_type == "f":
                c.data_type = "s"
    wb.save(out)
    return out.getvalue()
