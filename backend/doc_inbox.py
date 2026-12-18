"""Document inbox: supplier bills, delivery challans and payment proofs read into a review queue
(docs/DOCUMENT_INBOX.md).

A file arrives on the business WhatsApp number (or someone uploads one they got on their own WhatsApp). Claude reads
it once: what kind of document it is, who issued it, its number, date, amounts and item rows. The CRM then suggests
the purchase order or sales order it belongs to. Nothing about money or stock changes here: a person approves the
match, and only then does the CRM make the same draft its own screens make (a vendor invoice draft on the PO, to be
attached there). Payments and goods received are still entered on their own screens, with the figures shown.

Cash stays with the administrator and the promoters (owner, Dec 16 2026): a document paid or marked in cash goes to a
queue only they see, and anyone without "Can see landing price" sees a vendor document's kind, vendor and number but
not its rates or amounts.

Dynamics 365 Business Central has the same idea as "Incoming documents": a file is read (OCR), a purchase invoice
draft is made from it and a person posts it. Salesforce has no payables; its document reader (Intelligent Document
Automation) fills records for a person to check. Both keep a person between the reading and the books, and so does
this. Pure rules here plus the one call to Claude; the routes are in server.py ("DOCUMENT INBOX").
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from typing import Any, Iterable, Optional

import po_reader
from bill_matching import bill_no, tolerance

KINDS = {
    "vendor_invoice": "Supplier bill",
    "delivery_challan": "Delivery challan",
    "payment_proof": "Customer payment proof",
    "other": "Other",
}
STATUSES = ("to_review", "approved", "rejected")
MODES = ("bank", "upi", "cheque", "card", "cash", "")
DAILY_LIMIT = int(os.environ.get("DOC_INBOX_DAILY_LIMIT", "100") or 100)   # files read by AI per company per day
PHOTO_PX = 1600
USD_INR = 86.0
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}

_LINE = po_reader.DRAFT_SCHEMA["properties"]["lines"]
SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "party_name": {"type": "string", "description": "Who issued it: the supplier on a bill or challan; on a "
                                                        "payment proof, the customer who paid (the payer)"},
        "party_gstin": {"type": "string"},
        "party_phone": {"type": "string"},
        "document_no": {"type": "string", "description": "Bill, challan or receipt number as printed"},
        "date": {"type": "string", "description": "YYYY-MM-DD, or empty"},
        "po_reference": {"type": "string", "description": "Our purchase order number if printed, else empty"},
        "order_reference": {"type": "string", "description": "Our sales order, quotation or invoice number if "
                                                             "printed or written in the payment note, else empty"},
        "payment_mode": {"type": "string", "enum": list(MODES)},
        "payment_reference": {"type": "string", "description": "UTR, UPI transaction id or cheque number"},
        "mentions_cash": {"type": "boolean", "description": "True if any part is paid or to be paid in cash"},
        "lines": _LINE,
        "subtotal": {"type": "number", "description": "Taxable value before GST"},
        "tax_total": {"type": "number", "description": "CGST + SGST + IGST"},
        "grand_total": {"type": "number", "description": "The document's total; on a payment proof, the amount paid"},
        "notes": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["kind", "party_name", "party_gstin", "party_phone", "document_no", "date", "po_reference",
                 "order_reference", "payment_mode", "payment_reference", "mentions_cash", "lines", "subtotal",
                 "tax_total", "grand_total", "notes"],
    "additionalProperties": False,
}

PROMPT = ("We are MADIO (furniture, architectural plasters, doors and windows; Hyderabad), the buyer on supplier "
          "documents and the payee on customer payments. Say what this document is: a supplier's bill or tax invoice, "
          "a supplier's delivery challan (goods sent, often without prices), a proof that a customer paid us (bank or "
          "UPI screenshot, cheque, deposit slip, receipt), or something else (a photo of furniture, a drawing, a "
          "quotation request: 'other'). Then extract its details exactly as printed. Amounts are Indian rupees: read "
          "1,23,456.00 as 123456. Item rates and amounts are before GST. Leave a field empty (or 0, or false) when it "
          "is not on the document; never guess. Put anything unclear in notes.")


class ReadError(ValueError):
    """The file could not be read (the message is shown to the person)."""


def _s(v: Any) -> str:
    return str(v if v is not None else "").strip()


def file_hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def model() -> str:
    return _s(os.environ.get("DOC_INBOX_AI_MODEL")) or po_reader.AI_MODEL


def cost_inr(m: str, tokens_in: int, tokens_out: int) -> float:
    p_in, p_out = PRICES.get(m, PRICES["claude-opus-5-5"])
    return round((tokens_in * p_in + tokens_out * p_out) / 1_000_000 * USD_INR, 2)


async def read_with_claude(raw: bytes, media_type: str) -> tuple:
    """(reading, usage) for a PDF or a photo. Photos are sent at most PHOTO_PX (smaller is cheaper)."""
    import anthropic

    if not po_reader.ai_available():
        raise ReadError("Reading documents is not set up: the administrator sets ANTHROPIC_API_KEY on the server.")
    if media_type in po_reader.PDF_TYPES:
        block = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                "data": base64.standard_b64encode(raw).decode("ascii")}}
    elif media_type in po_reader.IMAGE_TYPES:
        try:
            photo = po_reader.shrink_photo(raw, PHOTO_PX)
        except po_reader.ReadError as e:
            raise ReadError(str(e)) from e
        block = {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                             "data": base64.standard_b64encode(photo).decode("ascii")}}
    else:
        raise ReadError("Only PDFs and photos (JPG, PNG, WebP) can be read.")
    m = model()
    client = anthropic.AsyncAnthropic(timeout=120.0, max_retries=2)
    try:
        resp = await client.beta.messages.create(
            model=m, max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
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
        got = json.loads(text)
    except ValueError as e:
        raise ReadError("The document reader returned something unreadable. Try again.") from e
    usage = getattr(resp, "usage", None)
    t_in = int(getattr(usage, "input_tokens", 0) or 0) + int(getattr(usage, "cache_read_input_tokens", 0) or 0)
    t_out = int(getattr(usage, "output_tokens", 0) or 0)
    return clean(got), {"model": getattr(resp, "model", "") or m, "tokens_in": t_in, "tokens_out": t_out,
                        "cost_inr": cost_inr(m, t_in, t_out)}


def clean(r: Any) -> dict:
    """The reader's answer made safe to store: known kinds and modes only, money as numbers, dates as YYYY-MM-DD."""
    r = r if isinstance(r, dict) else {}
    kind = _s(r.get("kind"))
    mode = _s(r.get("payment_mode")).lower()
    date = _s(r.get("date"))
    lines = []
    for ln in (r.get("lines") or [])[:200]:
        if isinstance(ln, dict) and _s(ln.get("description")):
            lines.append({"description": _s(ln.get("description"))[:300], "hsn": _s(ln.get("hsn"))[:12],
                          "qty": po_reader.money(ln.get("qty")), "unit": _s(ln.get("unit"))[:12],
                          "rate": po_reader.money(ln.get("rate")), "discount_pct": po_reader.money(ln.get("discount_pct")),
                          "gst_pct": po_reader.money(ln.get("gst_pct")), "amount": po_reader.money(ln.get("amount"))})
    gstin = _s(r.get("party_gstin")).upper()
    return {
        "kind": kind if kind in KINDS else "other",
        "party_name": _s(r.get("party_name"))[:160],
        "party_gstin": gstin if po_reader.GSTIN_RE.fullmatch(gstin) else "",
        "party_phone": re.sub(r"[^\d+]", "", _s(r.get("party_phone")))[:16],
        "document_no": _s(r.get("document_no"))[:60],
        "date": date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else "",
        "po_reference": _s(r.get("po_reference"))[:60],
        "order_reference": _s(r.get("order_reference"))[:60],
        "payment_mode": mode if mode in MODES else "",
        "payment_reference": _s(r.get("payment_reference"))[:60],
        "mentions_cash": bool(r.get("mentions_cash")),
        "lines": lines,
        "subtotal": po_reader.money(r.get("subtotal")),
        "tax_total": po_reader.money(r.get("tax_total")),
        "grand_total": po_reader.money(r.get("grand_total")),
        "notes": [_s(n)[:300] for n in (r.get("notes") or []) if _s(n)][:10],
    }


def is_cash(reading: dict) -> bool:
    """Shown only to the administrator and the promoters."""
    return reading.get("payment_mode") == "cash" or bool(reading.get("mentions_cash"))


def _norm(v: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _s(v).lower()).strip()


def _paise(v: Any) -> int:
    return int(round(po_reader.money(v) * 100))


def _close(a: Any, b: Any) -> bool:
    pa, pb = _paise(a), _paise(b)
    return bool(pa and pb) and abs(pa - pb) <= tolerance(max(pa, pb))


def find_vendor(reading: dict, vendors: Iterable[dict]) -> Optional[dict]:
    vendors = list(vendors)
    g = reading.get("party_gstin")
    if g:
        hit = next((v for v in vendors if _s(v.get("gstin")).upper() == g), None)
        if hit:
            return hit
    return po_reader.match_vendor({"vendor_name": reading.get("party_name", "")}, "", vendors)


def suggest_pos(reading: dict, vendor: Optional[dict], pos: Iterable[dict], limit: int = 3) -> list:
    """Purchase orders this bill or challan likely belongs to, best first, each with why."""
    ref = bill_no(reading.get("po_reference"))
    total = reading.get("grand_total")
    out = []
    for po in pos:
        if po.get("status") in ("Cancelled", "Draft"):
            continue
        why, score = [], 0
        if ref and bill_no(po.get("po_no")) == ref:
            why.append("its PO number is on the document")
            score += 100
        if vendor and po.get("vendor_id") == vendor.get("id"):
            why.append("same vendor")
            score += 40
        elif _norm(reading.get("party_name")) and _norm(reading.get("party_name")) == _norm(po.get("vendor_name")):
            why.append("same vendor name")
            score += 30
        if reading.get("kind") == "vendor_invoice" and _close(total, po.get("grand_total")):
            why.append("same total")
            score += 30
        if score >= 40:
            out.append({"type": "purchase_order", "id": po.get("id", ""), "ref": po.get("po_no", ""),
                        "party": po.get("vendor_name", ""), "date": po.get("date", ""), "status": po.get("status", ""),
                        "why": ", ".join(why), "score": score})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


def _digits(v: Any) -> str:
    d = re.sub(r"\D", "", _s(v))
    return d[-10:] if len(d) >= 10 else ""


def suggest_orders(reading: dict, sales: Iterable[dict], limit: int = 3) -> list:
    """Sales orders a customer's payment likely belongs to: the number on the payment note, the payer's phone or
    name, and an amount that fits what is still due."""
    ref = bill_no(reading.get("order_reference"))
    phone = _digits(reading.get("party_phone"))
    name = _norm(reading.get("party_name"))
    amount = _paise(reading.get("grand_total"))
    out = []
    for so in sales:
        if so.get("status") == "Cancelled":
            continue
        why, score = [], 0
        if ref and ref in (bill_no(so.get("sale_no")), bill_no(so.get("quote_ref")), bill_no(so.get("invoice_no"))):
            why.append("its number is on the payment")
            score += 100
        if phone and phone == _digits(so.get("phone")):
            why.append("same phone")
            score += 40
        if name and len(name) >= 4 and (name == _norm(so.get("customer")) or name in _norm(so.get("customer"))):
            why.append("same customer name")
            score += 30
        balance = _paise(so.get("balance"))
        if amount and balance and (amount <= balance + tolerance(balance)):
            why.append("fits the balance due" if not _close(amount, so.get("balance")) else "equals the balance due")
            score += 20 if not _close(amount, so.get("balance")) else 30
        if score >= 40:
            out.append({"type": "sales_order", "id": so.get("id", ""), "ref": so.get("sale_no", ""),
                        "party": so.get("customer", ""), "date": so.get("date", ""), "status": so.get("status", ""),
                        "why": ", ".join(why), "score": score})
    out.sort(key=lambda x: -x["score"])
    return out[:limit]


def duplicate_of(reading: dict, rows: Iterable[dict], own_id: str = "") -> Optional[dict]:
    """An earlier document in the inbox with the same issuer and number (or the same UTR), not rejected."""
    no = bill_no(reading.get("document_no"))
    utr = bill_no(reading.get("payment_reference"))
    party = _norm(reading.get("party_gstin") or reading.get("party_name"))
    for r in rows:
        if r.get("id") == own_id or r.get("status") == "rejected":
            continue
        rd = r.get("reading") or {}
        if utr and utr == bill_no(rd.get("payment_reference")):
            return r
        if no and no == bill_no(rd.get("document_no")) and party and \
                party == _norm(rd.get("party_gstin") or rd.get("party_name")):
            return r
    return None


MONEY_KEYS = ("subtotal", "tax_total", "grand_total")


def view(row: dict, *, see_cost: bool) -> dict:
    """A row as a person may see it. Without "Can see landing price", a supplier document keeps its kind, vendor,
    number and date but not its rates, amounts or item lines (they are MADIO's purchase cost)."""
    out = {k: v for k, v in row.items() if k not in ("_id", "tenant_id", "file_hash", "file_url")}
    out["has_file"] = bool(row.get("file_url"))
    rd = dict(row.get("reading") or {})
    if rd.get("kind") in ("vendor_invoice", "delivery_challan") and not see_cost:
        rd["lines"] = [{"description": ln.get("description", ""), "qty": ln.get("qty", 0), "unit": ln.get("unit", "")}
                       for ln in rd.get("lines") or []]
        for k in MONEY_KEYS:
            rd[k] = None
        out["amounts_hidden"] = True
    out["reading"] = rd
    out["kind_label"] = KINDS.get(rd.get("kind", "other"), "Other")
    return out
