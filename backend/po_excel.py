"""A purchase order as an Excel file (docs/ORDER_SHEETS.md "Excel in and out"): the same lines and totals as the PO's
PDF, in a sheet the vendor or accounts can work in (numbers stay numbers, the amount column is a formula).
Pure: the route is GET /purchase-orders/{id}/xlsx in server.py."""
from __future__ import annotations

from io import BytesIO

import lifecycle as lc

HEADINGS = (("S no", 6), ("Description", 48), ("HSN", 11), ("Qty", 9), ("Unit", 8), ("Rate", 13), ("Disc %", 8),
            ("GST %", 8), ("Amount", 15))
ORANGE, GRID = "F79646", "808080"


def plain_text(ws, keep=()) -> None:
    """Every cell that would open as a formula becomes plain text, except the ones this file wrote itself (keep).
    A PO's or sheet's words come from people (a line reading "=HYPERLINK(...)"), and Excel would run them."""
    keep = set(keep)
    for row in ws.iter_rows():
        for cell in row:
            if cell.data_type == "f" and cell.coordinate not in keep:
                cell.data_type = "s"


def xlsx(po: dict, company: str = "") -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "Purchase order"
    thin = Side(style="thin", color=GRID)
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill = PatternFill("solid", fgColor=ORANGE)
    last = len(HEADINGS)
    ws.cell(row=1, column=1, value=" · ".join(x for x in (company, f"Purchase Order {po.get('po_no') or ''}".strip(),
                                                          po.get("date") or "") if x)).font = Font(bold=True, size=12)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=last)
    meta = (("Vendor", po.get("vendor_name") or po.get("vendor_code") or ""),
            ("Expected", po.get("expected_date") or ""), ("Payment terms", po.get("payment_terms") or ""),
            ("Delivery address", po.get("delivery_address") or ""), ("Status", po.get("status") or ""))
    r = 2
    for label, value in meta:
        if value:
            ws.cell(row=r, column=1, value=label).font = Font(bold=True)
            ws.cell(row=r, column=3, value=value)
            ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=last)
            r += 1
    top = r + 1
    for c, (head, width) in enumerate(HEADINGS, start=1):
        cell = ws.cell(row=top, column=c, value=head)
        cell.font, cell.fill, cell.border = Font(bold=True), fill, box
        cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[cell.column_letter].width = width
    lines = po.get("line_items") or []
    ours = []
    for i, ln in enumerate(lines, start=1):
        at = top + i
        values = [i, ln.get("description") or ln.get("sku") or "", ln.get("hsn") or ln.get("sac") or "",
                  lc.money(ln.get("qty")), ln.get("unit") or "", lc.money(ln.get("rate")),
                  lc.money(ln.get("discount_pct")), lc.money(ln.get("tax_pct")),
                  f"=ROUND(D{at}*F{at}*(1-G{at}/100),2)"]
        for c, value in enumerate(values, start=1):
            cell = ws.cell(row=at, column=c, value=value)
            cell.border = box
            cell.alignment = Alignment(vertical="top", wrap_text=c == 2)
            if c in (6, 9):
                cell.number_format = "#,##0.00"
            if c == 9:
                ours.append(cell.coordinate)
    totals = lc.po_totals(lines)
    at = top + len(lines) + 1
    for label, value in (("Subtotal", totals["subtotal"]), ("GST", totals["tax_total"]),
                         ("Grand total", totals["grand_total"])):
        ws.cell(row=at, column=8, value=label).font = Font(bold=True)
        cell = ws.cell(row=at, column=9, value=value)
        cell.number_format, cell.font = "#,##0.00", Font(bold=label == "Grand total")
        at += 1
    if po.get("remarks"):
        ws.cell(row=at + 1, column=1, value=f"Remarks: {po['remarks']}")
        ws.merge_cells(start_row=at + 1, start_column=1, end_row=at + 1, end_column=last)
    plain_text(ws, ours)
    ws.freeze_panes = ws.cell(row=top + 1, column=1)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
