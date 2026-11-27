"""Read a vendor's purchase order, proforma or invoice (PDF or photo) into a draft purchase order for a person to
check. Nothing is saved here: the Purchase Orders screen shows the draft in its normal form. docs/PO_READER.md.

Two readers:
- `read_text(text)`: a PDF with a text layer is read on the server (pypdf), with patterns for Indian vendor documents:
  document number and date, GSTIN, line rows ending "qty rate amount" (checked qty × rate ≈ amount), HSN and GST %,
  and the totals block (taxable value, CGST / SGST / IGST, grand total).
- `read_with_claude(...)`: a photo, or a scanned PDF with no text, is read by Claude (Anthropic API) with a fixed JSON
  schema. Off unless the company sets ANTHROPIC_API_KEY on the server; the document is then sent to Anthropic.

Both return the same draft shape (DRAFT_SCHEMA), plus `notes` saying what could not be read."""
from __future__ import annotations

import base64
import io
import json
import os
import re
from datetime import date
from typing import Optional

MAX_BYTES = 15 * 1024 * 1024
PDF_TYPES = ("application/pdf",)
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
XLS = "application/vnd.ms-excel"
CSV = "text/csv"
SHEET_TYPES = (XLSX, XLS, CSV)
MAX_SHEET_ROWS, MAX_SHEET_COLS = 2000, 60
MAX_UNZIPPED = 150 * 1024 * 1024             # an .xlsx that unpacks to more than this is refused (a zip bomb)
AI_MODEL = "claude-opus-5-5"
MAX_ROW_LINES = 8           # an item row printed over more lines than this is not read
PHOTO_PX = 2000             # a photo is sent at most this size (the API refuses images over 5 MB)

NUM = r"-?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|-?\d+(?:\.\d+)?"   # 1,23,456.00 or 9403 or 12.5
GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
DOCNO_RE = re.compile(
    r"(?:P\.?\s?O\.?|Purchase\s+Order|Proforma(?:\s+Invoice)?|P\.?\s?I\.?|Invoice|Quotation|Order|(?<!way\s)(?<!way-)Bill|Estimate)"
    r"\s*(?:No\.?|Number|#)\s*[:.\-]?\s*(?=[A-Z0-9/\-_.]*\d)([A-Z0-9][A-Z0-9/\-_.]{1,30})", re.I)
# The same heading with its value on the line below, in the same column (Tally's "Invoice No. | e-Way Bill No." box).
DOCNO_HEAD_RE = re.compile(r"(?:Purchase\s+Order|Proforma(?:\s+Invoice)?|Invoice|Quotation|(?<!way\s)Bill|Estimate|P\.?\s?O\.?)"
                           r"\s*(?:No\.?|Number|#)\s*[:.\-]?\s*$|(?:Purchase\s+Order|Proforma(?:\s+Invoice)?|Invoice|"
                           r"Quotation|Estimate|P\.?\s?O\.?)\s*(?:No\.?|Number|#)(?=\s{2,}|\s+[A-Za-z])", re.I)
DOCNO_VALUE_RE = re.compile(r"(?=[A-Z0-9/\-_.]*\d)[A-Z0-9][A-Z0-9/\-_.]{2,30}", re.I)
DATE_RE = re.compile(
    r"(?:Date|Dated|Dt\.?)\s*[:.\-\s]*(\d{1,2}[\-/.]\d{1,2}[\-/.]\d{2,4}|\d{1,2}[\s\-]+[A-Za-z]{3,9}[\s\-,]+\d{2,4})", re.I)
# A number standing on its own: not part of a code (C017, ES0500/EC279), not a size (132”X42”, 16"), not a rate (18%).
TOKEN_RE = re.compile(rf"(?<![\w.,/”″\"'])(?:{NUM})(?![\w.,/”″\"'%]|\s?%|\s?(?:mm|cm|ft)\b)", re.I)
SERIAL_RE = re.compile(r"^\s*(\d{1,3})[.)]?\s+(?=[A-Za-z])")
TOTAL_WORDS = re.compile(r"\b(sub\s*total|total|cgst|sgst|igst|round|taxable|amount in words|grand)\b", re.I)
UNIT_RE = re.compile(r"\b(nos?|pcs?|sets?|sq\.?\s?ft|sft|rft|kgs?|ltrs?|mtrs?|box(?:es)?|each|units?|conts?|bkts?|buckets?|drums?|cans?|tins?|pails?|bags?|rolls?)\b", re.I)
# A batch / lot line under an item row (paint makers print one per row: "Batch : 261029AETW01   10 CONT").
BATCH_RE = re.compile(r"^\s*(?:Batch|Lot)\s*(?:No\.?)?\s*[:.\-]\s*([A-Z0-9][A-Z0-9/\-]{2,30})", re.I)
COMPANY_RE = re.compile(r"\b(pvt\.?\s*ltd|private\s+limited|limited|ltd\.?|llp|enterprises|industries|traders|"
                        r"corporation|& co\.?)\s*$", re.I)
# "Sub Total (Tax Inclusive)", "rates inclusive of GST", "incl. GST": the rates and amounts already carry the GST.
INCLUSIVE_RE = re.compile(r"tax\s*inclusive|inclusive\s+of\s+(?:all\s+)?(?:gst|tax(?:es)?)|incl(?:\.|usive)?\s+(?:of\s+)?"
                          r"(?:gst|tax(?:es)?)\b|gst\s+inclusive|including\s+gst", re.I)
COMPANY_NAME_RE = re.compile(r"(?:^|\bfor\s+)([A-Za-z][\w&.,'\- ]{1,60}?\b(?:pvt\.?\s*ltd\.?|private\s+limited|limited|"
                             r"ltd\.?|llp|enterprises|industries|traders|corporation))(?=\W|$)", re.I)
NOT_A_NAME_RE = re.compile(r"\b(ifsc|a/?c\b|acc(?:ount)?\b|bank|branch|gstin?\b|e-?mail|phone|mobile)", re.I)
BUYER_RE = re.compile(r"\b(customer|bill\s*to|billed\s*to|buyer|ship\s*to|consignee|m/s)\b", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

DRAFT_SCHEMA = {
    "type": "object",
    "properties": {
        "vendor_name": {"type": "string", "description": "The company that issued the document (seller), not the buyer"},
        "vendor_gstin": {"type": "string"},
        "document_type": {"type": "string", "enum": ["purchase order", "proforma invoice", "tax invoice", "quotation", "other"]},
        "document_no": {"type": "string"},
        "date": {"type": "string", "description": "YYYY-MM-DD, or empty"},
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "description": {"type": "string"},
                    "hsn": {"type": "string"},
                    "qty": {"type": "number"},
                    "unit": {"type": "string"},
                    "rate": {"type": "number", "description": "Unit price before GST"},
                    "discount_pct": {"type": "number"},
                    "gst_pct": {"type": "number"},
                    "amount": {"type": "number", "description": "Line amount before GST"},
                },
                "required": ["description", "hsn", "qty", "unit", "rate", "discount_pct", "gst_pct", "amount"],
                "additionalProperties": False,
            },
        },
        "subtotal": {"type": "number", "description": "Taxable value before GST"},
        "tax_total": {"type": "number", "description": "CGST + SGST + IGST"},
        "grand_total": {"type": "number"},
        "notes": {"type": "array", "items": {"type": "string"}, "description": "Anything unclear or unreadable"},
    },
    "required": ["vendor_name", "vendor_gstin", "document_type", "document_no", "date", "lines", "subtotal",
                 "tax_total", "grand_total", "notes"],
    "additionalProperties": False,
}


class ReadError(ValueError):
    """The document could not be read (the message is shown to the person)."""


def money(s) -> float:
    try:
        return round(float(str(s).replace(",", "").replace("₹", "").strip() or 0), 2)
    except ValueError:
        return 0.0


def iso_date(text: str) -> str:
    """dd/mm/yyyy, dd-mm-yy, 5 Oct 2026 → YYYY-MM-DD (Indian day-first order); "" when unreadable."""
    s = str(text or "").strip()
    m = re.match(r"(\d{1,2})[\-/.](\d{1,2})[\-/.](\d{2,4})$", s)
    try:
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            m = re.match(r"(\d{1,2})[\s\-]+([A-Za-z]{3,9})[\s\-,]+(\d{2,4})$", s)
            if not m or m.group(2)[:3].lower() not in MONTHS:
                return ""
            d, mo, y = int(m.group(1)), MONTHS[m.group(2)[:3].lower()], int(m.group(3))
        y = y + 2000 if y < 100 else y
        return date(y, mo, d).isoformat()
    except ValueError:
        return ""


def _scrub_pdf(raw: bytes) -> bytes:
    """Some Tally-made PDFs carry stray NUL bytes inside an object's dictionary ("/ProcSet [/PDF /Text \\x00\\x00/ImageB]"),
    which pypdf refuses. They are turned into spaces outside the streams; the length stays the same, so the file's
    cross-reference offsets still hold."""
    out, at = [], 0
    for m in re.finditer(rb"stream\r?\n.*?endstream", raw, re.S):
        out += [raw[at:m.start()].replace(b"\x00", b" "), m.group(0)]
        at = m.end()
    out.append(raw[at:].replace(b"\x00", b" "))
    return b"".join(out)


def pdf_text(raw: bytes, layout: bool = False) -> str:
    """The PDF's text. `layout` keeps columns apart with spaces, as printed (Tally prints a row's numbers so close
    together that plain extraction runs them into one: "11,500.001,754.24185,750.00294018000"). A PDF that reads
    empty is read again with stray NUL bytes taken out (`_scrub_pdf`)."""
    try:
        text = _pdf_text(raw, layout)
    except ReadError as e:
        if "password" in str(e).lower():
            raise
        clean = _scrub_pdf(raw)
        if clean == raw:
            raise
        return _pdf_text(clean, layout)       # pypdf refused the file outright: once more, cleaned
    if not text.strip():
        clean = _scrub_pdf(raw)
        if clean != raw:
            text = _pdf_text(clean, layout)
    return text


def _pdf_text(raw: bytes, layout: bool) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as e:
                raise ReadError("This PDF is password-protected. Save an unprotected copy and try again.") from e
        if layout:
            return "\n".join((p.extract_text(extraction_mode="layout") or "") for p in reader.pages[:20])
        return "\n".join((p.extract_text() or "") for p in reader.pages[:20])
    except ReadError:
        raise
    except Exception as e:
        raise ReadError("This file is not a PDF the CRM can open.") from e


def _total(text: str, *labels) -> float:
    """The first amount after a label on its line, skipping a rate ("CGST @ 9%  5,940.00" → 5940)."""
    for label in labels:
        m = re.search(rf"(?:{label})[^\n\d₹-]{{0,40}}((?:\d+(?:\.\d+)?\s?%[^\n\d₹-]{{0,10}})?)₹?\s*({NUM})(?![\d.,]|\s?%)",
                      text, re.I)
        if m:
            return money(m.group(2))
    return 0.0


def _rate(text: str, label: str) -> float:
    """The % printed after a tax label ("CGST @ 9%" → 9), 0 when none."""
    m = re.search(rf"(?:{label})\s*@?\s*(\d+(?:\.\d+)?)\s?%", text, re.I)
    return float(m.group(1)) if m else 0.0


def _line(row: str, hsn_column: bool = True) -> Optional[dict]:
    """A goods row: text, then at least qty, rate and amount, where qty × rate (less any discount) ≈ amount."""
    nums = [(m.start(), m.group(0)) for m in TOKEN_RE.finditer(row)
            if not re.match(r"\s?%|(?:mm|cm|ft|x)\b|x\d|[\"”″]", row[m.end():m.end() + 3], re.I)]   # GST %, sizes
    if len(nums) < 3:
        return None
    for k in range(len(nums) - 2, 0, -1):            # try the right-most qty/rate/amount triple first
        q, r, a = (money(nums[k - 1][1]), money(nums[k][1]), money(nums[len(nums) - 1][1]))
        if not (0 < q <= 100000 and r > 0 and a > 0):
            continue
        disc = round(100 * (1 - a / (q * r)), 2) if q * r else 0
        if abs(q * r - a) <= max(1.0, 0.01 * a) or 0 < disc <= 60:
            desc = row[:nums[k - 1][0]].strip(" -|:\t")
            # The HSN column stands just before the qty; an earlier 8-digit number is the item's own code.
            hsn = (list(re.finditer(r"(?<![\w/])(\d{4}(?:\d{2}){0,2})(?![\w/])", desc)) or [None])[-1] if hsn_column else None
            gst = re.search(r"\b(0|5|12|18|28)\s?%", row)
            desc_clean = re.sub(r"^\s*\d{1,3}[.)]?\s+", "", desc)          # leading serial number
            if hsn:
                desc_clean = (desc_clean[::-1].replace(hsn.group(1)[::-1], "", 1)[::-1]).strip(" -|")
            if len(re.sub(r"[^A-Za-z]", "", desc_clean)) < 3:
                return None
            unit = UNIT_RE.search(row[nums[k - 1][0]:nums[k][0]])
            desc_clean = _drop_unit(re.sub(r"\s{2,}", " ", desc_clean), unit.group(1) if unit else "")
            return {"description": desc_clean[:200], "hsn": hsn.group(1) if hsn else "",
                    "qty": q, "unit": unit.group(1) if unit else "", "rate": r, "discount_pct": max(disc, 0) if abs(q * r - a) > max(1.0, 0.01 * a) else 0,
                    "gst_pct": float(gst.group(1)) if gst else 0.0, "amount": a}
    return None


def _drop_unit(desc: str, unit: str) -> str:
    """The row's unit printed again in a "per" column ("MASKING TAPE  PCS", "CIMENTO WS Base- 20kg CONT") is not
    part of the name. Only the row's own unit, and only at the end."""
    if not unit:
        return desc.strip()
    return re.sub(rf"(?:\s+{re.escape(unit)}\b\.?)+\s*$", "", desc, flags=re.I).strip() or desc.strip()


def _record(rows: list, hsn_column: bool) -> Optional[dict]:
    """An item that may run over several lines, as on many vendor quotations:
    "SR · item · model · QTY · size · remarks · RATE · AMOUNT". It is complete when it ends in rate and amount and an
    earlier number on it (not the serial) is the qty: qty × rate = amount."""
    text = " ".join(r.strip() for r in rows)
    toks = [(m.start(), m.end(), money(m.group(0))) for m in TOKEN_RE.finditer(text)]
    serial = SERIAL_RE.match(text)
    if serial:
        toks = [t for t in toks if t[0] >= serial.end()]
    if len(toks) < 3:
        return None
    (rs, re_, rate), (as_, ae, amount) = toks[-2], toks[-1]
    if not (amount >= rate > 0) or text[ae:].strip():
        return None
    qty = next((t for t in toks[:-2] if 0 < t[2] <= 100000 and abs(t[2] * rate - amount) <= max(1.0, 0.005 * amount)),
               None)
    if not qty:
        return None
    unit = UNIT_RE.match(text[qty[1]:].lstrip())          # "4 Nos": the unit stands right after the qty
    qty_end = qty[1] + (len(text[qty[1]:]) - len(text[qty[1]:].lstrip()) + unit.end() if unit else 0)
    cut = sorted([(qty[0], qty_end), (rs, re_), (as_, ae)] + ([(0, serial.end())] if serial else []))
    desc, at = "", 0
    for a, b in cut:
        desc += text[at:a] + " "
        at = b
    desc += text[at:]
    hsn = re.search(r"\b(\d{4}(?:\d{2}){0,2})\b", desc) if hsn_column else None
    if hsn:
        desc = desc.replace(hsn.group(1), " ", 1)
    desc = _drop_unit(re.sub(r"\s{2,}", " ", desc).strip(" -|:\t"), unit.group(1) if unit else "")
    if len(re.sub(r"[^A-Za-z]", "", desc)) < 3:
        return None
    gst = re.search(r"\b(0|5|12|18|28)\s?%", text)
    return {"serial": int(serial.group(1)) if serial else 0,
            "description": desc[:200], "hsn": hsn.group(1) if hsn else "", "qty": qty[2],
            "unit": unit.group(1) if unit else "", "rate": rate, "discount_pct": 0,
            "gst_pct": float(gst.group(1)) if gst else 0.0, "amount": amount}


def _rows(text: str, hsn_column: bool) -> list:
    """Item rows: a row on one line ("… qty rate amount", with or without a discount), or a numbered item running
    over up to MAX_ROW_LINES lines (`_record`). Lines that never complete an item are skipped. With a "No. of
    Packs" column (Tally), the pack count after the serial number is left out."""
    packs = re.compile(r"^(\s*\d{1,3}\s+)(\d{1,4})(\s+)(?=\S)") if re.search(r"\bpacks?\b", text, re.I) else None
    lines = [packs.sub(lambda m: m.group(1) + " " * len(m.group(2)) + m.group(3), ln) if packs else ln
             for ln in text.splitlines() if ln.strip()]
    out, i = [], 0
    while i < len(lines):
        row = lines[i]
        batch = BATCH_RE.match(row)
        if batch:                                   # belongs to the item above it
            if out and not out[-1].get("batch"):
                out[-1]["batch"] = batch.group(1).upper()
            i += 1
            continue
        if TOTAL_WORDS.search(row):
            i += 1
            continue
        if SERIAL_RE.match(row):
            for n in range(1, MAX_ROW_LINES + 1):
                chunk = lines[i:i + n]
                if n > 1 and (TOTAL_WORDS.search(chunk[-1]) or SERIAL_RE.match(chunk[-1]) and _record([chunk[-1]], hsn_column)):
                    break                               # the next item, or the totals: this one never completed
                rec = _record(chunk, hsn_column)
                if rec:
                    out.append(rec)
                    i += n
                    break
            else:
                rec = None
            if rec:
                continue
        single = _line(row, hsn_column)
        if single:
            # A serial before an item code ("1     10115021 - Dining Chair") stands apart by a column gap.
            serial = SERIAL_RE.match(row) or re.match(r"^\s*(\d{1,3})[.)]?\s{2,}(?=\S)", row)
            out.append({"serial": int(serial.group(1)) if serial else 0, **single})
        i += 1
    return out


def pdf_row_pictures(raw: bytes, max_per_row: int = 4) -> dict:
    """{serial number: [picture bytes, top first]}: the product pictures printed beside each numbered item row of a
    vendor's PDF. A picture belongs to the row whose serial number (the left-most column) is nearest it vertically,
    within three quarters of the usual row height; one further away (a letterhead logo) belongs to no row. Empty
    when the PDF has no pictures or its layout can't be read."""
    from pypdf import PdfReader
    import vendor_catalogue as vc

    try:
        reader = PdfReader(io.BytesIO(raw))
        pages = list(reader.pages[:20])
    except Exception:
        return {}
    out: dict = {}
    for page in pages:
        try:
            boxes = vc._image_boxes(page, reader)
            lines = vc._text_lines(page)
        except Exception:
            continue
        if not boxes:
            continue
        cands = [(ln["x"], ln["y"], int(m.group(1))) for ln in lines
                 for m in [re.match(r"(\d{1,3})(?:[.)]|\s|$)", ln["text"])] if m]
        if not cands:
            continue
        left = min(c[0] for c in cands)
        rows = sorted(((y, n) for x, y, n in cands if x <= left + 15), reverse=True)
        gaps = sorted(a[0] - b[0] for a, b in zip(rows, rows[1:]) if a[0] - b[0] > 5)
        reach = 0.75 * (gaps[len(gaps) // 2] if gaps else 80)
        try:
            images = page.images
        except Exception:
            continue
        for im in images:
            ref = getattr(im, "indirect_reference", None)
            box = boxes.get(getattr(ref, "idnum", None))
            if not box:
                continue
            cy = (box[1] + box[3]) / 2
            y, n = min(rows, key=lambda r: abs(r[0] - cy))
            if abs(y - cy) > reach or len(out.get(n, [])) >= max_per_row:
                continue
            try:
                pic = im.image
                if min(pic.size) < 40 or _looks_like_code(pic):
                    continue                           # an icon, a rule or a QR code, not a product
                buf = io.BytesIO()
                pic.convert("RGB").save(buf, "PNG")
            except Exception:
                continue
            out.setdefault(n, []).append((box[3], buf.getvalue()))
    return {n: [b for _, b in sorted(v, key=lambda t: -t[0])] for n, v in out.items()}


DATE_HEAD_RE = re.compile(r"\b(?:Invoice\s+)?Dated?\b\s*:?\s*(?:$|(?=\s{2,}))", re.I)
DATE_VALUE_RE = re.compile(r"\d{1,2}[\-/.]\d{1,2}[\-/.]\d{2,4}|\d{1,2}[\s\-]+[A-Za-z]{3,9}[\s\-,]+\d{2,4}")


def _docno_below(text: str, head_re=None, value_re=None) -> str:
    """A value printed under its heading (Tally's boxes: "Invoice No. | e-Way Bill No. | Dated" over a row of
    values): the value on the next line nearest the heading's column. Document numbers by default."""
    head_re, value_re = head_re or DOCNO_HEAD_RE, value_re or DOCNO_VALUE_RE
    rows = text.splitlines()
    for i, ln in enumerate(rows[:-1]):
        for m in head_re.finditer(ln):
            vals = list(value_re.finditer(rows[i + 1]))
            if vals:
                best = min(vals, key=lambda v: abs(v.start() - m.start()))
                if abs(best.start() - m.start()) <= 12:
                    return best.group(0).strip(".-")
    return ""


def _looks_like_code(pic) -> bool:
    """A QR code or barcode (e-invoice, e-way bill), not a product: square, nearly all black or white, much of it
    black. Line drawings are mostly white, photos have mid-tones."""
    w, h = pic.size
    if not (0.85 <= w / max(h, 1) <= 1.18):
        return False
    g = pic.convert("L").resize((64, 64))
    px = list(g.tobytes())
    dark = sum(1 for v in px if v < 80) / len(px)
    two_tone = sum(1 for v in px if v < 80 or v > 175) / len(px)
    return two_tone >= 0.85 and 0.2 <= dark <= 0.8


def _lone_numbers(text: str) -> list:
    """Amounts printed on a line of their own: totals whose labels the PDF keeps in a separate column."""
    return [money(ln) for ln in text.splitlines() if re.fullmatch(rf"\s*₹?\s*(?:{NUM})\s*(?:/-)?\s*", ln)]


def _near(values: list, target: float) -> float:
    return next((v for v in values if target and abs(v - target) <= max(2.0, 0.005 * target)), 0.0)


def _vendor_name(text: str) -> str:
    """The seller's name as printed: the first company-like line (… Pvt Ltd, … Industries) that is not under a
    "Customer / Bill to / Buyer" heading. From a longer line (a spreadsheet letterhead in one cell: name, address,
    GSTIN) or a signature line ("For ... Pvt Ltd" beside the bank details), the company name alone."""
    rows = [ln.strip() for ln in text.splitlines()]
    for i, ln in enumerate(rows):
        if any(BUYER_RE.search(r) for r in rows[max(i - 2, 0):i + 1]):
            continue
        if 3 <= len(ln) <= 80 and COMPANY_RE.search(ln) and not NOT_A_NAME_RE.search(ln):
            return re.sub(r"\s{2,}", " ", ln)
        m = COMPANY_NAME_RE.search(ln)
        if m and not NOT_A_NAME_RE.search(m.group(1)):
            return re.sub(r"\s{2,}", " ", m.group(1)).strip()
    return _letterhead_name(rows)


LETTERHEAD_SKIP_RE = re.compile(r"\b(tax|invoice|original|duplicate|triplicate|copy|recipient|bill|estimate|quotation|"
                                r"proforma|challan|delivery|gstin?|state|page)\b", re.I)


def _letterhead_name(rows: list) -> str:
    """Tally's letterhead: the seller's name in capitals at the top-left, before the first GSTIN ("HEURISTIC
    FORMULATIONS   Invoice No.   Dated"). Its first column only; two or more words, letters only."""
    for ln in rows[:12]:
        if GSTIN_RE.search(ln) or BUYER_RE.search(ln):
            break
        cell = re.split(r"\s{2,}", ln.strip())[0] if ln.strip() else ""
        words = cell.split()
        if 2 <= len(words) <= 6 and cell.upper() == cell and re.fullmatch(r"[A-Z&.' ]{5,60}", cell) \
                and not LETTERHEAD_SKIP_RE.search(cell):
            return cell
    return ""


def read_text(text: str, lines: Optional[list] = None) -> dict:
    """The draft from a document's text (see module notes). Fields not found stay empty and are listed in notes.
    `lines`: item rows already read (from a spreadsheet's columns); otherwise they are read from the text."""
    t = str(text or "")
    notes = []
    gstins = GSTIN_RE.findall(t)
    no = DOCNO_RE.search(t)
    no_value = no.group(1).strip(".-") if no else _docno_below(t)
    dt = DATE_RE.search(t)
    dt_value = iso_date(dt.group(1)) if dt else iso_date(_docno_below(t, DATE_HEAD_RE, DATE_VALUE_RE) or "")
    kind = "other"
    low = t.lower()
    for word, k in (("proforma", "proforma invoice"), ("purchase order", "purchase order"), ("tax invoice", "tax invoice"),
                    ("quotation", "quotation")):
        if word in low:
            kind = k
            break
    if lines is None:
        lines = _rows(t, hsn_column=bool(re.search(r"\bHSN|\bSAC\b", t, re.I)))
    sub = _total(t, r"Taxable\s+(?:Value|Amount)", r"Sub\s*-?\s*Total", r"Total\s+before\s+tax")
    tax = round(_total(t, r"CGST") + _total(t, r"SGST|UTGST") + _total(t, r"IGST"), 2)
    if not tax:                            # a single "GST 18%  22,860" line (not "GST IN / GST No: 36…", nor the
        no_totals = "\n".join(ln for ln in t.splitlines() if not re.search(r"total", ln, re.I))   # "Sub Total (GST 18%)")
        tax = _total(no_totals, r"(?<![CSIU])GST(?!\s*(?:IN\b|NO\b|N\b|/|UIN|REG|NUMBER|#|:))")
    grand = _total(t, r"Grand\s+Total", r"Total\s+Amount", r"Net\s+Amount", r"Invoice\s+Total", r"Amount\s+Payable")
    plain_total = _total(t, r"(?m:^)\s*Total\b(?!\s*(?:qty|quantity|items?|pcs|nos)\b)")
    doc_rate = round(_rate(t, "CGST") + _rate(t, "SGST|UTGST") or _rate(t, "IGST") or _rate(t, r"(?<![CSIU])GST"), 2)
    # Totals printed apart from their labels: accept an amount on its own line only when it is the rows' sum, the
    # tax at the document's GST rate, or their total.
    lone = _lone_numbers(t)
    row_sum = round(sum(ln["amount"] for ln in lines), 2)
    sub = sub or _near(lone, row_sum)
    if not tax and sub and doc_rate:
        tax = _near(lone, sub * doc_rate / 100)
    grand = grand or _near(lone, sub + tax)
    if not sub and lines:
        sub = row_sum
    if not doc_rate and sub and tax:             # "IGST  109.32" with the rate only in the HSN summary below
        doc_rate = next((g for g in (5, 12, 18, 28) if abs(sub * g / 100 - tax) <= max(1.0, 0.002 * tax)), 0)
    near = lambda a, b: bool(a and b) and abs(a - b) <= max(2.0, 0.005 * b)
    if not grand and (near(plain_total, sub + tax) or near(plain_total, sub)):
        grand = plain_total                # a plain "Total" line, when it agrees with the rest
    # Rates that already include GST ("Sub Total (Tax Inclusive)", or a total equal to the subtotal with the GST
    # being its 18/118 share): taken back to before-GST rates, so the PO's GST is not added a second time.
    if lines and sub:
        rate_of = lambda ln: ln.get("gst_pct") or doc_rate
        share = doc_rate or (rate_of(lines[0]) if len({rate_of(ln) for ln in lines}) == 1 else 0)
        inclusive = bool(INCLUSIVE_RE.search(t)) or bool(
            share and tax and near(grand, sub) and near(tax, sub * share / (100 + share)))
        if inclusive and all(rate_of(ln) for ln in lines):
            example = None
            for ln in lines:
                g = rate_of(ln)
                ex = round(ln["rate"] / (1 + g / 100), 2)
                example = example or (ln["rate"], ex)
                ln.update({"rate_incl_gst": ln["rate"], "rate": ex, "gst_pct": g,
                           "amount": round(ln["amount"] / (1 + g / 100), 2)})
            grand = grand if near(grand, row_sum) else row_sum
            sub = round(sum(ln["amount"] for ln in lines), 2)
            tax = round(grand - sub, 2)
            notes.append(f"The vendor's rates include GST: they are taken before GST ({example[0]:,.2f} → "
                         f"{example[1]:,.2f}), so the PO adds the GST once.")
        elif inclusive:
            notes.append("The vendor's rates include GST but no GST rate was found: set each line's GST and rate.")
    if not grand and sub:
        grand = round(sub + tax, 2)
        rounding = _total(t, r"Round(?:ing|ed)?\s*[- ]?\s*Off")
        if rounding and abs(rounding) < 5:             # Tally's "Rounding Off  0.35" up to the whole rupee
            grand = round(grand + rounding, 2)
    # One GST rate for the whole document (CGST 9% + SGST 9%, IGST 18% or GST 18%) goes on rows that show none, when
    # it agrees with the tax charged.
    if doc_rate and sub and tax and abs(sub * doc_rate / 100 - tax) <= max(2.0, 0.01 * tax):
        for ln in lines:
            ln["gst_pct"] = ln["gst_pct"] or doc_rate
    if not lines:
        notes.append("No item rows could be read; add them by hand.")
    elif sub and abs(sum(ln["amount"] for ln in lines) - sub) > max(2.0, 0.01 * sub):
        notes.append("The item rows don't add up to the document's subtotal: check for a missed or split row.")
    if not no_value:
        notes.append("No document number found.")
    if not dt_value:
        notes.append("No date found.")
    return {"vendor_name": _vendor_name(t), "vendor_gstin": gstins[0] if gstins else "", "document_type": kind,
            "document_no": no_value, "date": dt_value,
            "lines": lines, "subtotal": sub, "tax_total": tax, "grand_total": grand, "notes": notes}


# ── spreadsheets (.xlsx, .xls, .csv) ──────────────────────────────────────
def sniff_sheet(raw: bytes, filename: str = "") -> str:
    """XLSX / XLS / CSV from the file's bytes ("" when it is none of them). CSV has no signature: a .csv name and
    text that reads as rows."""
    if raw[:4] == b"PK\x03\x04":
        try:
            import zipfile
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if "xl/workbook.xml" in z.namelist():
                    return XLSX
        except Exception:
            return ""
        return ""
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return XLS
    if str(filename or "").lower().endswith((".csv", ".txt")) and b"\x00" not in raw[:4096]:
        return CSV
    return ""


def _cell(v):
    """A cell as the reader sees it: numbers stay numbers, dates become dd/mm/yyyy, text is trimmed."""
    from datetime import datetime, date as _date
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, _date):
        return v.strftime("%d/%m/%Y")
    return re.sub(r"\s+", " ", str(v)).strip()


def sheet_rows(raw: bytes, kind: str) -> tuple:
    """(rows, pictures): the busiest sheet's rows (lists of cells, see _cell) and the pictures placed on it as
    [(0-based row, bytes)]. Only .xlsx carries pictures. Raises ReadError."""
    if kind == XLSX:
        import zipfile
        import openpyxl
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                    raise ReadError("That spreadsheet is too large to read.")
            wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
        except ReadError:
            raise
        except Exception as e:
            raise ReadError("This Excel file can't be opened. Save it again as .xlsx and try once more.") from e
        best = None
        for ws in wb.worksheets:
            rows = [[_cell(v) for v in r[:MAX_SHEET_COLS]]
                    for r in ws.iter_rows(max_row=MAX_SHEET_ROWS, values_only=True)]
            filled = sum(1 for r in rows for c in r if c != "")
            if best is None or filled > best[0]:
                best = (filled, rows, ws)
        pics = []
        for im in getattr(best[2], "_images", []) if best else []:
            try:
                pics.append((int(im.anchor._from.row), im._data()))
            except Exception:
                continue
        return (best[1] if best else []), pics
    if kind == XLS:
        import xlrd
        try:
            book = xlrd.open_workbook(file_contents=raw)
        except Exception as e:
            raise ReadError("This .xls file can't be opened. Save it as .xlsx and try again.") from e
        best = None
        for sh in book.sheets():
            rows = []
            for r in range(min(sh.nrows, MAX_SHEET_ROWS)):
                row = []
                for c in range(min(sh.ncols, MAX_SHEET_COLS)):
                    cell = sh.cell(r, c)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            row.append(_cell(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode)))
                            continue
                        except Exception:
                            pass
                    row.append(_cell(cell.value))
                rows.append(row)
            filled = sum(1 for r in rows for c in r if c != "")
            if best is None or filled > best[0]:
                best = (filled, rows)
        return (best[1] if best else []), []
    import csv
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = []
    for r in csv.reader(io.StringIO(text), dialect):
        rows.append([_cell(money(c) if re.fullmatch(rf"\s*₹?\s*(?:{NUM})\s*", c or "") else c) for c in r[:MAX_SHEET_COLS]])
        if len(rows) >= MAX_SHEET_ROWS:
            break
    return rows, []


def _num_text(v) -> str:
    if isinstance(v, float):
        return str(int(v)) if v == int(v) else f"{v:.2f}"
    return str(v)


def sheet_text(rows: list) -> str:
    """The sheet as text, one line per row, for the same reading as a PDF: document number, date, GSTIN, totals."""
    return "\n".join(" ".join(_num_text(c) for c in r if c != "") for r in rows if any(c != "" for c in r))


# Column headings on vendors' quotations and proformas, by what the column holds.
_HEADINGS = [
    ("serial", r"^(sr|s\.?\s*no|sl\.?\s*no|sno|#|no\.?)$|^s\.?r\.?\s*no"),
    ("image", r"image|photo|picture|pic\b"),
    ("hsn", r"hsn|sac"),
    ("gst", r"gst|igst|tax\s*%|tax\s*rate"),
    ("disc", r"disc"),
    ("qty", r"^(qty|quantity|nos|pcs|units?)\b|qty|quantity"),
    ("unit", r"^(unit|uom|u\.o\.m)$"),
    ("rate", r"rate|unit\s*price|price|mrp"),
    ("amount", r"amount|total|value|net"),
    ("model", r"model|code|article|sku|design|ref"),
    ("size", r"size|dimension|dim\b"),
    ("remark", r"remark|colou?r|finish|spec|fabric|note"),
    ("desc", r"desc|particular|item|product|name|category|details|material|goods"),
]


def _roles(labels: list) -> dict:
    cols = {}
    for c, label in enumerate(labels):
        label = str(label or "").strip().lower()
        if not label or len(label) > 40:
            continue
        for role, pat in _HEADINGS:
            if role not in cols.values() and re.search(pat, label, re.I):
                cols[c] = role
                break
    return cols


def _header(rows: list) -> Optional[tuple]:
    """(the last heading row, {column: role}) for the first row in the top 40 that, on its own, names a qty column,
    a rate or amount column and something describing the item. A text-only row straight under it is the heading's
    second line ("SR" / "NO.") and completes those labels."""
    for i, row in enumerate(rows[:40]):
        own = [v if isinstance(v, str) else "" for v in row]
        roles = set(_roles(own).values())
        if not ("qty" in roles and roles & {"rate", "amount"} and roles & {"desc", "model"}):
            continue
        nxt = rows[i + 1] if i + 1 < len(rows) else []
        two_row = bool(nxt) and any(isinstance(v, str) and v for v in nxt) and not any(isinstance(v, float) for v in nxt)
        if two_row:
            own = [f"{v} {nxt[c] if c < len(nxt) and isinstance(nxt[c], str) else ''}".strip() if v else ""
                   for c, v in enumerate(own)]
        return (i + 1 if two_row else i), _roles(own)
    return None


def read_sheet(rows: list, pictures: Optional[list] = None) -> tuple:
    """(draft, {line index: [picture bytes]}) from a vendor's spreadsheet. With a heading row, items are read
    column by column: the qty / rate / amount cells, the description from the item, model, size and remark
    columns in order, and text-only rows under an item (more sizes, a colour) added to it. Without one, the rows
    are read as text like a PDF. A picture belongs to the item whose rows it is placed on; one above the first
    item (a logo) to none."""
    text = sheet_text(rows)
    head = _header(rows)
    lines, spans = [], []
    if head:
        h, cols = head
        role_of = lambda r: {role: r[c] for c, role in cols.items() if c < len(r)}
        text_cols = [c for c, role in sorted(cols.items()) if role in ("desc", "model", "size", "remark")]
        for r_i in range(h + 1, len(rows)):
            row = rows[r_i]
            got = role_of(row)
            words = " ".join(_num_text(row[c]) for c in text_cols if c < len(row) and row[c] != "")
            loose = " ".join(str(v) for c, v in enumerate(row) if c not in cols and isinstance(v, str) and v)
            if TOTAL_WORDS.search(f"{words} {loose}") and not money(got.get("qty")):
                if lines:
                    spans[-1][1] = r_i - 1
                break
            qty, rate, amount = money(got.get("qty")), money(got.get("rate")), money(got.get("amount"))
            if qty > 0 and (rate > 0 or amount > 0):
                if lines:
                    spans[-1][1] = r_i - 1
                rate = rate or round(amount / qty, 2)
                amount = amount or round(qty * rate, 2)
                disc = money(got.get("disc"))
                if not disc and qty * rate and amount < qty * rate - max(1.0, 0.01 * amount):
                    disc = round(100 * (1 - amount / (qty * rate)), 2)
                    if not 0 < disc <= 60:                 # not a discount: the rate column holds something else
                        rate, disc = round(amount / qty, 2), 0
                gst = money(got.get("gst"))
                if 0 < gst < 1:                            # a percent cell (18% is stored as 0.18)
                    gst = round(gst * 100, 2)
                lines.append({"serial": int(money(got.get("serial"))) if money(got.get("serial")) else 0,
                              "description": words[:200], "hsn": _num_text(got.get("hsn") or "")[:12],
                              "qty": qty, "unit": str(got.get("unit") or "")[:12], "rate": rate,
                              "discount_pct": disc, "gst_pct": gst if 0 <= gst <= 28 else 0.0, "amount": amount})
                spans.append([r_i, len(rows) - 1])
            elif lines and words and r_i - spans[-1][0] < MAX_ROW_LINES:
                lines[-1]["description"] = f"{lines[-1]['description']} {words}".strip()[:200]
        lines = [ln for ln in lines if len(re.sub(r"[^A-Za-z]", "", ln["description"])) >= 2]
        draft = read_text(text, lines=lines if lines else None)
    else:
        draft = read_text(text)
    by_line: dict = {}
    if pictures and draft["lines"]:
        if not spans:                                     # read as text: items start at their serial number
            starts = {}
            for r_i, row in enumerate(rows):
                first = next((c for c in row if c != ""), "")
                if isinstance(first, float) and first == int(first) and 0 < first < 1000:
                    starts.setdefault(int(first), r_i)
            order = sorted((starts[ln["serial"]], k) for k, ln in enumerate(draft["lines"]) if ln.get("serial") in starts)
            spans_by = {k: [r, (order[j + 1][0] - 1) if j + 1 < len(order) else r + MAX_ROW_LINES]
                        for j, (r, k) in enumerate(order)}
        else:
            spans_by = {k: spans[k] for k in range(min(len(spans), len(draft["lines"])))}
        for row_at, data in sorted(pictures, key=lambda p: p[0]):
            k = next((k for k, (a, b) in spans_by.items() if a <= row_at <= b), None)
            if k is not None and len(by_line.get(k, [])) < 4:
                by_line.setdefault(k, []).append(data)
    return draft, by_line


def shrink_photo(raw: bytes, max_px: int = PHOTO_PX) -> bytes:
    """A photo as a JPEG of at most `max_px`, turned the right way up: small enough for the API's per-image limit and
    still sharp enough to read print. Re-encoding drops the camera's location and other metadata."""
    import pictures
    from PIL import Image

    try:
        img = pictures._open(raw)
    except pictures.PictureError as e:
        raise ReadError(str(e)) from e
    if max(img.size) > max_px:
        img.thumbnail((max_px, max_px), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return buf.getvalue()


SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[\"”″]\s*[xX×]\s*(\d+(?:\.\d+)?)\s*[\"”″]?"
                     r"(?:\s*[xX×]\s*(\d+(?:\.\d+)?)\s*[\"”″]?\s*H?)?")
MODEL_RE = re.compile(r"^(?=[A-Z0-9/\-.]*\d)(?=.{3,})[A-Z0-9][A-Z0-9/\-.]*$", re.I)


def item_from_line(description: str) -> dict:
    """A new stock item's details from a purchase order line read off a vendor's quotation, for the person to check:
    "SOFA 2516 3 STR : 132”X42” … TAN" → name "SOFA 2516", model no "2516", 132 × 42 in (as mm), the rest as finish.
    The model number is the first code with a digit after the item's name; sizes are in inches (” or ")."""
    text = re.sub(r"\s+", " ", str(description or "")).strip()
    words = text.split(" ")
    model, name_words, at = "", [], 0
    for i, w in enumerate(words):
        if i and MODEL_RE.match(w) and not re.search(r"[\"”″]", w) and not re.fullmatch(r"\d{1,2}", w):
            model, at = w, i + 1
            break
        if re.search(r"\d|[:\"”″]", w):
            at = i
            break
        name_words.append(w)
    else:
        at = len(words)
    name = " ".join(name_words + ([model] if model else []))[:80] or text[:80]
    rest = " ".join(words[at:])
    out = {"name": name, "model_no": model, "category_hint": " ".join(name_words)}
    size = SIZE_RE.search(rest)
    if size:
        w, d, h = (float(v) if v else None for v in size.groups())
        out.update(width_mm=round(w * 25.4), depth_mm=round(d * 25.4), dimension_unit="in")
        if h:
            out["height_mm"] = round(h * 25.4)
        out["dimensions"] = re.sub(r"\s+", " ", size.group(0)).strip(" :-")[:160]      # as the vendor wrote it, for the tag
        rest = (rest[:size.start()] + " " + rest[size.end():])
    out["material_finish"] = re.sub(r"\s{2,}", " ", re.sub(r"(^|\s)[:\-]+(?=\s|$)", " ", rest)).strip(" :-")[:120]
    return out


def ai_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())


PROMPT = ("This is a document from one of our suppliers (a purchase order, proforma invoice, tax invoice or quotation). "
          "We are the buyer, MADIO (furniture, paints, doors and windows, Hyderabad). Extract the seller's details and "
          "every item row exactly as printed. Amounts are in Indian rupees: read 1,23,456.00 as 123456. Rates and line "
          "amounts are before GST. Leave a field empty (or 0) when it is not on the document; never guess. Put anything "
          "unclear in notes.")


async def read_with_claude(raw: bytes, media_type: str, text: str = "") -> dict:
    """Read a photo or scanned PDF with Claude into DRAFT_SCHEMA. Raises ReadError (shown to the person).
    `text`: a spreadsheet's cells, row by row, sent as text instead of a file."""
    import anthropic

    if not ai_available():
        raise ReadError("Reading photos and scanned PDFs is not set up. Upload the vendor's PDF (with text), or "
                        "ask the administrator to set ANTHROPIC_API_KEY.")
    data = base64.standard_b64encode(raw).decode("ascii") if not text else ""
    block = ({"type": "text", "text": "The document, a spreadsheet, row by row:\n" + text[:60000]} if text else
             {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}
             if media_type in PDF_TYPES else
             {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}})
    client = anthropic.AsyncAnthropic(timeout=120.0, max_retries=2)
    try:
        resp = await client.beta.messages.create(
            model=AI_MODEL, max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": DRAFT_SCHEMA}},
            messages=[{"role": "user", "content": [block, {"type": "text", "text": PROMPT}]}],
        )
    except anthropic.AuthenticationError as e:
        raise ReadError("The Anthropic API key on the server is not valid.") from e
    except anthropic.RateLimitError as e:
        raise ReadError("The document reader is busy. Try again in a minute.") from e
    except anthropic.BadRequestError as e:
        raise ReadError("The document reader could not open this file.") from e
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        raise ReadError("The document reader is not reachable right now. Try again later.") from e
    if resp.stop_reason == "refusal":
        raise ReadError("The document reader declined this file.")
    if resp.stop_reason == "max_tokens":
        raise ReadError("The document is too long to read in one go; split it into smaller PDFs.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    try:
        draft = json.loads(text)
    except ValueError as e:
        raise ReadError("The document reader returned something unreadable. Try again.") from e
    draft["date"] = draft.get("date") if re.match(r"\d{4}-\d{2}-\d{2}$", str(draft.get("date") or "")) else ""
    return draft


def match_vendor(draft: dict, text: str, vendors: list) -> Optional[dict]:
    """The vendor from the master list: the issuer's name printed in the document (or the name the reader found).
    The longest name that appears wins, so "Asian Paints Ltd" beats "Asian"."""
    hay = re.sub(r"[^a-z0-9]+", " ", f"{draft.get('vendor_name', '')} {text}".lower())
    best = None
    for v in vendors:
        name = re.sub(r"[^a-z0-9]+", " ", str(v.get("name") or "").lower()).strip()
        if len(name) >= 4 and f" {name} " in f" {hay} " and (best is None or len(name) > len(best[0])):
            best = (name, v)
    return best[1] if best else None


# ── a vendor's invoice against the PO it bills ─────────────────────────────
_FILLER = {"nos", "pcs", "set", "sets", "the", "and", "with", "for", "per", "each", "size", "colour", "color"}


def _codes(desc: str) -> set:
    """Item codes in a description: words of 4+ characters with 3+ digits ("10115021", "15211034/110" and its
    "15211034"). Sizes ("16x16") are not codes."""
    out = set()
    for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9/\-.]{3,}", str(desc or "")):
        w = w.strip(".-/").lower()
        if len(re.sub(r"\D", "", w)) >= 3 and not re.search(r"\d\s*[x×]\s*\d", w):
            out.add(w)
            out.update(p for p in re.split(r"[/\-]", w) if len(p) >= 4 and re.search(r"\d", p))
    return out


def _words(desc: str) -> set:
    """Description words, singular ("Dining Chairs" and "Dining Chair" agree)."""
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w
            for w in re.findall(r"[a-z]{3,}", str(desc or "").lower()) if w not in _FILLER}


# What a vendor bills besides products: transport, packing, loading ... These are costs of getting the goods here, not
# items: they are spread over the products' landing cost (lifecycle.po_landing_units), never made into stock.
CHARGE_RE = re.compile(
    r"\b(transport(?:ation)?|freight|cartage|carriage|packing|packaging|forwarding|loading|unloading|handling|insurance|"
    r"courier|logistics|shipping|hamali|labou?r|tinting(?:\s+charges?)?|(?:delivery|installation|service)\s+charges?)\b", re.I)


def is_charge_description(description) -> bool:
    d = re.sub(r"\s+", " ", str(description or "")).strip()
    return bool(d) and len(d) <= 80 and bool(CHARGE_RE.search(d))


def suggest_billing_pct(po_lines: list, rows: list, po_billing) -> Optional[int]:
    """The billed share an invoice implies. A PO raised at the real price, whose invoice bills the same items and
    quantities at one steady fraction of it (usually half), was billed at that share: the lines take the invoice's
    rates and the PO is billed at that % (the rest is the cash part, docs/PURCHASE_RECEIPT.md). None when the PO is
    already part-billed, nothing pairs up, or the rates are not one steady fraction."""
    if money(po_billing) and money(po_billing) < 100:
        return None
    ratios = []
    for r in rows:
        if r.get("po") is None or r.get("invoice") is None or r["po"].get("is_charge") or r["invoice"].get("is_charge"):
            continue
        p, q = _net(r["po"]), _net(r["invoice"])
        if r["po"]["qty"] != r["invoice"]["qty"] or p <= 0 or q <= 0:
            continue
        ratios.append(q / p)
    if not ratios:
        return None
    mean = sum(ratios) / len(ratios)
    if max(abs(x - mean) for x in ratios) > 0.03 * mean or not 0.2 <= mean <= 0.95:
        return None
    pct = round(mean * 100)
    return pct if abs(mean * 100 - pct) <= 1.5 else None


def _net(line: dict) -> float:
    return money(line.get("rate")) * (1 - money(line.get("discount_pct")) / 100)


def _pair_score(po: dict, inv: dict) -> float:
    """How surely an invoice row bills this PO row: a shared item code settles it; otherwise the description's
    words, helped by the same qty and rate."""
    if _codes(po.get("description")) & _codes(inv.get("description")):
        return 3.0
    a, b = _words(po.get("description")), _words(inv.get("description"))
    score = len(a & b) / len(a | b) if a and b else 0.0
    if money(po.get("qty")) == money(inv.get("qty")):
        score += 0.25
    if abs(_net(po) - _net(inv)) <= max(1.0, 0.005 * _net(inv)):
        score += 0.25
    return score


def _cmp_line(ln: dict) -> dict:
    return {"description": str(ln.get("description") or ""), "qty": money(ln.get("qty")), "rate": money(ln.get("rate")),
            "discount_pct": money(ln.get("discount_pct")), "tax_pct": money(ln.get("tax_pct", ln.get("gst_pct"))),
            "hsn": str(ln.get("hsn") or ""),
            "is_charge": bool(ln.get("is_charge")) or is_charge_description(ln.get("description"))}


def compare_invoice(po_lines: list, inv_lines: list) -> list:
    """Each PO line beside the invoice line that bills it (item code, else description, qty and rate), then the
    invoice's extra lines. A row: {po_index, invoice_index, description, po, invoice, status, differences};
    status same / different (qty, rate, gst) / po_only (not on the invoice) / invoice_only (not on the PO)."""
    po, inv = [_cmp_line(ln) for ln in po_lines], [_cmp_line(ln) for ln in inv_lines]
    scored = sorted(((_pair_score(p, q), -i, -j) for i, p in enumerate(po) for j, q in enumerate(inv)), reverse=True)
    match, used = {}, set()
    for score, i, j in scored:
        i, j = -i, -j
        if score >= 0.5 and i not in match and j not in used:
            match[i] = j
            used.add(j)
    rows = []
    for i, p in enumerate(po):
        j = match.get(i)
        if j is None:
            rows.append({"po_index": i, "invoice_index": None, "description": p["description"], "po": p,
                         "invoice": None, "status": "po_only", "differences": []})
            continue
        q = inv[j]
        diffs = [k for k, same in (("qty", p["qty"] == q["qty"]),
                                   ("rate", abs(_net(p) - _net(q)) <= max(1.0, 0.005 * max(_net(q), 1))),
                                   ("gst", p["tax_pct"] == q["tax_pct"])) if not same]
        rows.append({"po_index": i, "invoice_index": j, "description": p["description"] or q["description"], "po": p,
                     "invoice": q, "status": "different" if diffs else "same", "differences": diffs})
    for j, q in enumerate(inv):
        if j not in used:
            rows.append({"po_index": None, "invoice_index": j, "description": q["description"], "po": None,
                         "invoice": q, "status": "invoice_only", "differences": []})
    return rows


def to_po_lines(draft: dict) -> list:
    """Draft rows in the PO form's line shape (models.LineItem)."""
    out = []
    for ln in draft.get("lines") or []:
        out.append({"sku": "", "description": str(ln.get("description") or "")[:300], "hsn": str(ln.get("hsn") or "")[:12],
                    "qty": money(ln.get("qty")) or 1, "rate": money(ln.get("rate")), "unit": str(ln.get("unit") or "")[:12],
                    "discount_pct": min(max(money(ln.get("discount_pct")), 0), 100),
                    "tax_pct": money(ln.get("gst_pct")),
                    "is_charge": is_charge_description(ln.get("description")),
                    "picture_id": str(ln.get("picture_id") or ""), "thumb": str(ln.get("thumb") or "")})
    if any(ln.get("rate_incl_gst") for ln in draft.get("lines") or []):
        out = _settle_pennies(out, money(draft.get("grand_total")))
    return out


def _settle_pennies(lines: list, target: float) -> list:
    """Rates quoted with GST included are divided by 1.18 to get the rate before GST, and rounding each to paise can
    leave the PO a paisa or two off the vendor's own total (76,899.98 for 76,900.00), which would then show as a balance.
    When one line's rate moved by a few paise makes the PO's total exactly the document's, do that. Nothing larger than
    a rupee is ever adjusted, and a document with no total is left alone."""
    import lifecycle as lc
    if not target or not lines:
        return lines
    now = lc.po_totals(lines)["grand_total"]
    diff = round(target - now, 2)
    if diff == 0 or abs(diff) > 1.0:
        return lines
    steps = [d / 100 for d in (1, -1, 2, -2, 3, -3, 4, -4, 5, -5)]
    for i in range(len(lines) - 1, -1, -1):
        for d in steps:
            trial = [dict(x) for x in lines]
            trial[i]["rate"] = round(trial[i]["rate"] + d, 2)
            if lc.po_totals(trial)["grand_total"] == round(target, 2):
                return trial
    return lines
