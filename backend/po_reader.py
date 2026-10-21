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
AI_MODEL = "claude-opus-5-5"
MAX_ROW_LINES = 8           # an item row printed over more lines than this is not read
PHOTO_PX = 2000             # a photo is sent at most this size (the API refuses images over 5 MB)

NUM = r"-?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|-?\d+(?:\.\d+)?"   # 1,23,456.00 or 9403 or 12.5
GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")
DOCNO_RE = re.compile(
    r"(?:P\.?\s?O\.?|Purchase\s+Order|Proforma(?:\s+Invoice)?|P\.?\s?I\.?|Invoice|Quotation|Order|Bill|Estimate)"
    r"\s*(?:No\.?|Number|#)\s*[:.\-]?\s*([A-Z0-9][A-Z0-9/\-_.]{1,30})", re.I)
DATE_RE = re.compile(
    r"(?:Date|Dated|Dt\.?)\s*[:.\-\s]*(\d{1,2}[\-/.]\d{1,2}[\-/.]\d{2,4}|\d{1,2}[\s\-]+[A-Za-z]{3,9}[\s\-,]+\d{2,4})", re.I)
# A number standing on its own: not part of a code (C017, ES0500/EC279), not a size (132”X42”, 16"), not a rate (18%).
TOKEN_RE = re.compile(rf"(?<![\w.,/”″\"'])(?:{NUM})(?![\w.,/”″\"'%]|\s?%|\s?(?:mm|cm|ft)\b)", re.I)
SERIAL_RE = re.compile(r"^\s*(\d{1,3})[.)]?\s+(?=[A-Za-z])")
TOTAL_WORDS = re.compile(r"\b(sub\s*total|total|cgst|sgst|igst|round|taxable|amount in words|grand)\b", re.I)
UNIT_RE = re.compile(r"\b(nos?|pcs?|sets?|sq\.?\s?ft|sft|rft|kgs?|ltrs?|mtrs?|box(?:es)?|each|units?)\b", re.I)
COMPANY_RE = re.compile(r"\b(pvt\.?\s*ltd|private\s+limited|limited|ltd\.?|llp|enterprises|industries|traders|"
                        r"corporation|& co\.?)\s*$", re.I)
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


def pdf_text(raw: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as e:
                raise ReadError("This PDF is password-protected. Save an unprotected copy and try again.") from e
        return "\n".join((p.extract_text() or "") for p in reader.pages[:20])
    except ReadError:
        raise
    except Exception as e:
        raise ReadError("This file is not a PDF the CRM can open.") from e


def _total(text: str, *labels) -> float:
    """The first amount after a label on its line, skipping a rate ("CGST @ 9%  5,940.00" → 5940)."""
    for label in labels:
        m = re.search(rf"(?:{label})[^\n\d₹-]{{0,40}}((?:\d+(?:\.\d+)?\s?%[^\n\d₹-]{{0,10}})?)₹?\s*({NUM})", text, re.I)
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
            hsn = re.search(r"\b(\d{4}(?:\d{2}){0,2})\b", desc) if hsn_column else None
            gst = re.search(r"\b(0|5|12|18|28)\s?%", row)
            desc_clean = re.sub(r"^\s*\d{1,3}[.)]?\s+", "", desc)          # leading serial number
            if hsn:
                desc_clean = desc_clean.replace(hsn.group(1), "").strip(" -|")
            if len(re.sub(r"[^A-Za-z]", "", desc_clean)) < 3:
                return None
            unit = UNIT_RE.search(row[nums[k - 1][0]:nums[k][0]])
            return {"description": re.sub(r"\s{2,}", " ", desc_clean)[:200], "hsn": hsn.group(1) if hsn else "",
                    "qty": q, "unit": unit.group(1) if unit else "", "rate": r, "discount_pct": max(disc, 0) if abs(q * r - a) > max(1.0, 0.01 * a) else 0,
                    "gst_pct": float(gst.group(1)) if gst else 0.0, "amount": a}
    return None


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
    desc = re.sub(r"\s{2,}", " ", desc).strip(" -|:\t")
    if len(re.sub(r"[^A-Za-z]", "", desc)) < 3:
        return None
    gst = re.search(r"\b(0|5|12|18|28)\s?%", text)
    return {"serial": int(serial.group(1)) if serial else 0,
            "description": desc[:200], "hsn": hsn.group(1) if hsn else "", "qty": qty[2],
            "unit": unit.group(1) if unit else "", "rate": rate, "discount_pct": 0,
            "gst_pct": float(gst.group(1)) if gst else 0.0, "amount": amount}


def _rows(text: str, hsn_column: bool) -> list:
    """Item rows: a row on one line ("… qty rate amount", with or without a discount), or a numbered item running
    over up to MAX_ROW_LINES lines (`_record`). Lines that never complete an item are skipped."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    out, i = [], 0
    while i < len(lines):
        row = lines[i]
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
            serial = SERIAL_RE.match(row)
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
                if min(pic.size) < 40:
                    continue                           # an icon or a rule, not a product
                buf = io.BytesIO()
                pic.convert("RGB").save(buf, "PNG")
            except Exception:
                continue
            out.setdefault(n, []).append((box[3], buf.getvalue()))
    return {n: [b for _, b in sorted(v, key=lambda t: -t[0])] for n, v in out.items()}


def _lone_numbers(text: str) -> list:
    """Amounts printed on a line of their own: totals whose labels the PDF keeps in a separate column."""
    return [money(ln) for ln in text.splitlines() if re.fullmatch(rf"\s*₹?\s*(?:{NUM})\s*(?:/-)?\s*", ln)]


def _near(values: list, target: float) -> float:
    return next((v for v in values if target and abs(v - target) <= max(2.0, 0.005 * target)), 0.0)


def _vendor_name(text: str) -> str:
    """The seller's name as printed: the first company-like line (… Pvt Ltd, … Industries) that is not under a
    "Customer / Bill to / Buyer" heading."""
    rows = [ln.strip() for ln in text.splitlines()]
    for i, ln in enumerate(rows):
        if 3 <= len(ln) <= 80 and COMPANY_RE.search(ln) and not any(BUYER_RE.search(r) for r in rows[max(i - 2, 0):i + 1]):
            return re.sub(r"\s{2,}", " ", ln)
    return ""


def read_text(text: str) -> dict:
    """The draft from a document's text (see module notes). Fields not found stay empty and are listed in notes."""
    t = str(text or "")
    notes = []
    gstins = GSTIN_RE.findall(t)
    no = DOCNO_RE.search(t)
    dt = DATE_RE.search(t)
    kind = "other"
    low = t.lower()
    for word, k in (("proforma", "proforma invoice"), ("purchase order", "purchase order"), ("tax invoice", "tax invoice"),
                    ("quotation", "quotation")):
        if word in low:
            kind = k
            break
    lines = _rows(t, hsn_column=bool(re.search(r"\bHSN|\bSAC\b", t, re.I)))
    sub = _total(t, r"Taxable\s+(?:Value|Amount)", r"Sub\s*-?\s*Total", r"Total\s+before\s+tax")
    tax = round(_total(t, r"CGST") + _total(t, r"SGST|UTGST") + _total(t, r"IGST"), 2)
    grand = _total(t, r"Grand\s+Total", r"Total\s+Amount", r"Net\s+Amount", r"Invoice\s+Total", r"Amount\s+Payable")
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
    if not grand and sub:
        grand = round(sub + tax, 2)
    # One GST rate for the whole document (CGST 9% + SGST 9%, IGST 18% or GST 18%) goes on rows that show none, when
    # it agrees with the tax charged.
    if doc_rate and sub and tax and abs(sub * doc_rate / 100 - tax) <= max(2.0, 0.01 * tax):
        for ln in lines:
            ln["gst_pct"] = ln["gst_pct"] or doc_rate
    if not lines:
        notes.append("No item rows could be read; add them by hand.")
    elif sub and abs(sum(ln["amount"] for ln in lines) - sub) > max(2.0, 0.01 * sub):
        notes.append("The item rows don't add up to the document's subtotal: check for a missed or split row.")
    if not no:
        notes.append("No document number found.")
    if not dt:
        notes.append("No date found.")
    return {"vendor_name": _vendor_name(t), "vendor_gstin": gstins[0] if gstins else "", "document_type": kind,
            "document_no": no.group(1).strip(".-") if no else "", "date": iso_date(dt.group(1)) if dt else "",
            "lines": lines, "subtotal": sub, "tax_total": tax, "grand_total": grand, "notes": notes}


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


async def read_with_claude(raw: bytes, media_type: str) -> dict:
    """Read a photo or scanned PDF with Claude into DRAFT_SCHEMA. Raises ReadError (shown to the person)."""
    import anthropic

    if not ai_available():
        raise ReadError("Reading photos and scanned PDFs is not set up. Upload the vendor's PDF (with text), or "
                        "ask the administrator to set ANTHROPIC_API_KEY.")
    data = base64.standard_b64encode(raw).decode("ascii")
    block = ({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}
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


def to_po_lines(draft: dict) -> list:
    """Draft rows in the PO form's line shape (models.LineItem)."""
    out = []
    for ln in draft.get("lines") or []:
        out.append({"sku": "", "description": str(ln.get("description") or "")[:300], "hsn": str(ln.get("hsn") or "")[:12],
                    "qty": money(ln.get("qty")) or 1, "rate": money(ln.get("rate")), "unit": str(ln.get("unit") or "")[:12],
                    "discount_pct": min(max(money(ln.get("discount_pct")), 0), 100),
                    "tax_pct": money(ln.get("gst_pct")),
                    "picture_id": str(ln.get("picture_id") or ""), "thumb": str(ln.get("thumb") or "")})
    return out
