"""Delivery challans: the document that goes with goods to the customer's site.

A challan is raised against a sales order (one order, many challans: partial
deliveries) and carries quantities only, no prices. It moves through
Draft → Dispatched (staff confirm: vehicle, driver) → Delivered (customer
confirms receipt: who received it, when, remarks, photo of the signed copy);
Draft and Dispatched challans can be cancelled. Stock is NOT moved here: the
tax invoice issues stock, so nothing is counted twice.

Pure helpers (no database); the routes are the "Delivery challans" block in
server.py. See docs/DELIVERY_CHALLANS.md.
"""
from __future__ import annotations

import re
from io import BytesIO
from typing import Any, Iterable, Optional
from xml.sax.saxutils import escape

STATUSES = ("Draft", "Dispatched", "Delivered", "Cancelled")
OPEN = ("Draft", "Dispatched", "Delivered")          # hold quantity against the order
MAX_LINES = 200
MAX_TEXT = 300


def _num(value: Any) -> float:
    try:
        return round(float(value or 0), 3)
    except (TypeError, ValueError):
        return 0.0


def _text(value: Any, limit: int = MAX_TEXT) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def fmt_qty(q: Any) -> str:
    q = _num(q)
    return f"{q:g}"


def _specs_text(specs: Any) -> str:
    if isinstance(specs, dict):
        return ", ".join(f"{k}: {v}" for k, v in specs.items() if str(v or "").strip() and k != "Size")
    if isinstance(specs, list):
        return ", ".join(str(s) for s in specs if str(s or "").strip())
    return _text(specs)


def _size(line: dict) -> str:
    w, h = _num(line.get("w")), _num(line.get("h"))
    if w > 0 and h > 0:
        unit = "mm" if line.get("dim_unit") == "mm" else "ft"
        return f"{w:g} × {h:g} {unit}"
    specs = line.get("specs")
    if isinstance(specs, dict) and specs.get("Size"):
        return _text(specs["Size"], 60)
    return _text(line.get("dimensions"), 60)


def order_lines(sale_lines: Iterable[dict]) -> list[dict]:
    """The deliverable lines of a sales order (its quotation lines as they
    were when it was confirmed). Each keeps a stable key: the quotation
    line's id, else its position."""
    out = []
    for i, l in enumerate(sale_lines or []):
        if not isinstance(l, dict):
            continue
        qty = _num(l.get("qty"))
        desc = _text(l.get("description") or l.get("name") or l.get("typology_name") or l.get("sku"))
        if qty <= 0 or not desc:
            continue
        out.append({
            "key": str(l.get("id") or f"L{i}"), "sku": _text(l.get("sku"), 60), "description": desc,
            "specs": _specs_text(l.get("specs")), "size": _size(l), "unit": _text(l.get("unit") or "Nos", 20),
            "group": _text(l.get("group"), 80), "qty": qty,
        })
    return out


def held(challans: Iterable[dict], exclude_id: str = "", statuses: Iterable[str] = OPEN) -> dict[str, float]:
    """Quantity per order line already on challans (cancelled ones release it)."""
    statuses = set(statuses)
    out: dict[str, float] = {}
    for c in challans or []:
        if c.get("id") == exclude_id or c.get("status") not in statuses:
            continue
        for l in c.get("lines") or []:
            if l.get("key"):
                out[l["key"]] = round(out.get(l["key"], 0) + _num(l.get("qty")), 3)
    return out


def pending(lines: list[dict], challans: Iterable[dict], exclude_id: str = "") -> list[dict]:
    """Each order line with ordered, already on a challan, and still to deliver."""
    challans = list(challans or [])
    on = held(challans, exclude_id)
    delivered = held(challans, exclude_id, ("Delivered",))
    return [{**l, "ordered": l["qty"], "on_challans": on.get(l["key"], 0.0),
             "delivered": delivered.get(l["key"], 0.0),
             "pending": max(0.0, round(l["qty"] - on.get(l["key"], 0.0), 3))} for l in lines]


class ChallanError(ValueError):
    pass


def build_lines(requested: Iterable[dict], rows: list[dict], allow_manual: bool) -> list[dict]:
    """Challan lines from what was asked for: order lines by key (never more
    than is pending), plus typed lines when the order has no lines of its own
    (orders loaded from spreadsheets)."""
    by_key = {r["key"]: r for r in rows}
    out, seen = [], set()
    for item in list(requested or [])[:MAX_LINES]:
        if not isinstance(item, dict):
            continue
        qty = _num(item.get("qty"))
        if qty <= 0:
            continue
        key = str(item.get("key") or "")
        if key:
            row = by_key.get(key)
            if row is None:
                raise ChallanError("A line on this challan isn't on the order")
            if key in seen:
                raise ChallanError(f"“{row['description']}” is on the challan twice")
            if qty > row["pending"] + 1e-9:
                raise ChallanError(f"“{row['description']}”: {fmt_qty(qty)} asked, only "
                                   f"{fmt_qty(row['pending'])} still to deliver")
            seen.add(key)
            out.append({k: row[k] for k in ("key", "sku", "description", "specs", "size", "unit", "group")}
                       | {"qty": qty, "ordered": row["ordered"]})
        else:
            if not allow_manual:
                raise ChallanError("Pick the items from the order")
            desc = _text(item.get("description"))
            if not desc:
                raise ChallanError("A typed line needs a description")
            out.append({"key": "", "sku": _text(item.get("sku"), 60), "description": desc,
                        "specs": _text(item.get("specs")), "size": _text(item.get("size"), 60),
                        "unit": _text(item.get("unit") or "Nos", 20), "group": "", "qty": qty, "ordered": 0})
    if not out:
        raise ChallanError("Put at least one item with a quantity on the challan")
    return out


def order_delivery_status(lines: list[dict], challans: Iterable[dict]) -> str:
    """What the sales order shows: "" (nothing sent yet), Partly dispatched,
    Dispatched, Partly delivered, Delivered."""
    challans = [c for c in challans or [] if c.get("status") in ("Dispatched", "Delivered")]
    if not challans:
        return ""
    if not lines:                                       # an order with no lines: the challans tell
        return "Delivered" if any(c["status"] == "Delivered" for c in challans) else "Dispatched"
    sent = held(challans, statuses=("Dispatched", "Delivered"))
    got = held(challans, statuses=("Delivered",))
    if all(got.get(l["key"], 0) + 1e-9 >= l["qty"] for l in lines):
        return "Delivered"
    if all(sent.get(l["key"], 0) + 1e-9 >= l["qty"] for l in lines):
        return "Partly delivered" if got else "Dispatched"
    return "Partly delivered" if got else "Partly dispatched"


def next_dc_no(existing: Iterable[dict], prefix: str, fy: str) -> str:
    """DC/26-27/0001: one running series per financial year."""
    fy_short = fy[2:] if len(fy) == 7 else fy
    stem = f"{prefix or 'DC'}/{fy_short}/"
    top = 0
    for c in existing:
        no = str(c.get("dc_no") or "")
        if no.startswith(stem):
            m = re.search(r"(\d+)\s*$", no)
            if m:
                top = max(top, int(m.group(1)))
    return f"{stem}{top + 1:04d}"


def can_move(current: str, target: str) -> bool:
    return (current, target) in {("Draft", "Dispatched"), ("Dispatched", "Delivered"),
                                 ("Draft", "Cancelled"), ("Dispatched", "Cancelled")}


# ── PDF ───────────────────────────────────────────────────────────────────

def _day(value: Any) -> str:
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    if not m:
        return str(value or "")
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    return f"{m.group(3)}/{months[int(m.group(2)) - 1]}/{m.group(1)}"


def render_pdf(dc: dict, preset: dict, office: dict, tenant_id: str, customer: Optional[dict] = None) -> bytes:
    """A4 delivery challan in the company's quotation branding (logo, colour
    strip): who it goes to, transport, the items with quantities (no prices),
    and the receiver's and authorised signatures."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    import quote_pdf as qpdf

    font, bold = qpdf._fonts()
    pc = preset.get("pdf_colors") or {}
    navy = colors.HexColor(pc.get("dark") or qpdf.NAVY)
    pale = colors.HexColor(pc.get("pale") or qpdf.PALE)
    gold = colors.HexColor(pc.get("accent") or qpdf.GOLD)
    base = ParagraphStyle("b", fontName=font, fontSize=8.5, leading=11)
    small = ParagraphStyle("s", parent=base, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#555555"))
    white = ParagraphStyle("w", parent=base, textColor=colors.white, fontSize=7.5, alignment=TA_CENTER)
    head = ParagraphStyle("h", parent=base, fontName=bold, textColor=colors.white, fontSize=8, alignment=TA_CENTER)
    title = ParagraphStyle("t", parent=base, fontName=bold, fontSize=13, leading=16, alignment=TA_CENTER,
                           textColor=navy)
    right = ParagraphStyle("r", parent=base, alignment=TA_RIGHT)
    centre = ParagraphStyle("c", parent=base, alignment=TA_CENTER)
    P = lambda t, st=base: Paragraph(t, st)  # noqa: E731
    e = lambda t: escape(str(t or ""))       # noqa: E731

    buf = BytesIO()
    width = A4[0] - 24 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=10 * mm,
                            bottomMargin=12 * mm, title=f"Delivery Challan {dc.get('dc_no', '')}")
    story = []
    lp = qpdf.logo_path(tenant_id, preset)
    if lp:
        from reportlab.lib.utils import ImageReader
        iw, ih = ImageReader(str(lp)).getSize()
        h = 15 * mm
        story.append(Image(str(lp), width=min(iw * h / ih, 85 * mm),
                           height=h if iw * h / ih <= 85 * mm else ih * 85 * mm / iw))
    else:
        story.append(P(f"<b>{e(preset.get('name') or office.get('name') or 'Delivery Challan')}</b>", title))
    story.append(Spacer(1, 2 * mm))
    address = office.get("address") if office.get("address") and office.get("address") != "Hyderabad, Telangana" \
        else preset.get("address")
    strip = " | ".join(x for x in (e(address), f"Ph: {e(preset['phone'])}" if preset.get("phone") else "",
                                    e(preset.get("email")), e(preset.get("website")),
                                    f"GSTIN: {e(office.get('gstin'))}" if office.get("gstin") else "") if x)
    if strip:
        t = Table([[P(strip, white)]], colWidths=[width])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), navy), ("TOPPADDING", (0, 0), (-1, -1), 4),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story.append(t)
    story.append(Spacer(1, 3 * mm))
    status = dc.get("status") or "Draft"
    label = "DELIVERY CHALLAN" + {"Cancelled": " — CANCELLED", "Draft": " — DRAFT"}.get(status, "")
    story.append(P(label, title))
    story.append(Spacer(1, 2 * mm))

    cust = customer or {}
    to = ["<b>Deliver To:</b>", f"<b>{e(dc.get('customer'))}</b>",
          e(dc.get("delivery_address") or cust.get("address") or ""),
          f"Contact: {e(dc.get('contact_name') or '')} {e(dc.get('phone') or cust.get('phone') or '')}".strip()]
    info = [f"Challan No. : <b>{e(dc.get('dc_no'))}</b>", f"Date : {e(_day(dc.get('date')))}",
            f"Order No. : {e(dc.get('sale_no'))}" if dc.get("sale_no") else "",
            f"Quotation : {e(dc.get('quote_ref'))}" if dc.get("quote_ref") else "",
            f"Vehicle No. : {e(dc.get('vehicle_no'))}" if dc.get("vehicle_no") else "",
            f"Driver : {e(dc.get('driver_name'))} {e(dc.get('driver_phone'))}".strip()
            if dc.get("driver_name") or dc.get("driver_phone") else "",
            f"Transporter : {e(dc.get('transporter'))}" if dc.get("transporter") else "",
            f"E-Way Bill : <b>{e(dc.get('ewb_no'))}</b>" + (f" (valid till {e(_day(dc.get('ewb_valid_until')))})"
                                                              if dc.get("ewb_valid_until") else "")
            if dc.get("ewb_no") else ""]
    t = Table([[P("<br/>".join(x for x in to if x and x != "Contact:")), P("<br/>".join(x for x in info if x))]],
              colWidths=[width * .55, width * .45])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), pale), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("BOX", (0, 0), (-1, -1), .5, colors.HexColor("#CFC6AE")),
                           ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story += [t, Spacer(1, 4 * mm)]

    rows = [[P("#", head), P("Item / Description", head), P("Size", head), P("Unit", head), P("Qty", head)]]
    group = None
    style = [("BACKGROUND", (0, 0), (-1, 0), navy), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#D6DDE6")),
             ("VALIGN", (0, 0), (-1, -1), "TOP")]
    total = 0.0
    n = 0
    for line in dc.get("lines") or []:
        if line.get("group") and line["group"] != group:
            group = line["group"]
            rows.append([P(f"<b>{e(group)}</b>"), "", "", "", ""])
            style += [("SPAN", (0, len(rows) - 1), (-1, len(rows) - 1)),
                      ("BACKGROUND", (0, len(rows) - 1), (-1, len(rows) - 1), pale)]
        n += 1
        total += _num(line.get("qty"))
        desc = f"<b>{e(line.get('description'))}</b>"
        if line.get("sku"):
            desc += f" <font size=7 color='#777777'>({e(line['sku'])})</font>"
        if line.get("specs"):
            desc += f"<br/><font size=7.5>{e(line['specs'])}</font>"
        rows.append([P(str(n), centre), P(desc), P(e(line.get("size")), centre), P(e(line.get("unit")), centre),
                     P(f"<b>{fmt_qty(line.get('qty'))}</b>", right)])
    rows.append(["", P("<b>Total quantity</b>", right), "", "", P(f"<b>{fmt_qty(total)}</b>", right)])
    style += [("SPAN", (1, len(rows) - 1), (3, len(rows) - 1)), ("LINEABOVE", (0, -1), (-1, -1), .8, gold)]
    items = Table(rows, colWidths=[9 * mm, width - 9 * mm - 32 * mm - 16 * mm - 18 * mm, 32 * mm, 16 * mm, 18 * mm],
                  repeatRows=1)
    items.setStyle(TableStyle(style))
    story += [items, Spacer(1, 3 * mm)]

    if dc.get("remarks"):
        story.append(P(f"<b>Remarks:</b> {e(dc['remarks'])}"))
    story.append(P("Goods are sent for delivery against the above order. This is not a tax invoice.", small))
    story.append(Spacer(1, 3 * mm))
    if status == "Delivered":
        got = f"Received by <b>{e(dc.get('received_by'))}</b>"
        if dc.get("received_phone"):
            got += f" ({e(dc['received_phone'])})"
        got += f" on {e(_day(dc.get('delivered_date')))}"
        if dc.get("receipt_remarks"):
            got += f". Remarks: {e(dc['receipt_remarks'])}"
        story.append(P(got))
        story.append(Spacer(1, 3 * mm))
    company = preset.get("name") or office.get("name") or ""
    sign = Table([[P("Received the above goods in good condition.<br/><br/><br/>"
                     "Receiver's signature, name &amp; date", small),
                   P(f"For <b>{e(company)}</b><br/><br/><br/>Authorised signatory", ParagraphStyle(
                       "sr", parent=small, alignment=TA_RIGHT))]], colWidths=[width / 2, width / 2])
    sign.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .5, colors.HexColor("#CFC6AE")),
                              ("LINEBEFORE", (1, 0), (1, 0), .5, colors.HexColor("#CFC6AE")),
                              ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(KeepTogether([sign]))
    doc.build(story)
    return buf.getvalue()
