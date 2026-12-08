"""Tally Prime XML voucher envelopes — pure functions, no DB, no FastAPI.

Flat module, same convention as permissions.py / lifecycle.py / csv_engine.py
(this codebase has no services/ package and this file does not introduce one).

The envelope shape below is Tally's real ODBC/HTTP import format, not a
free-form dialect — Tally rejects anything else outright:

    ENVELOPE
      HEADER/TALLYREQUEST = "Import Data"
      BODY/IMPORTDATA
        REQUESTDESC/REPORTNAME = "Vouchers"   (+ SVCURRENTCOMPANY)
        REQUESTDATA/TALLYMESSAGE/VOUCHER

Two details are load-bearing and easy to get wrong:

  * Sign convention. Tally stores a DEBIT as a NEGATIVE <AMOUNT> carrying
    <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>, and a CREDIT as a positive
    amount with ISDEEMEDPOSITIVE=No. Flipping these imports a voucher that
    balances but posts backwards, which is worse than a rejected import
    because it looks like it worked.
  * <DATE> is YYYYMMDD with no separators.

Every voucher is built with xml.etree so ledger names containing &, < or an
apostrophe are escaped rather than producing a malformed envelope.
"""
from __future__ import annotations

import hashlib
import json
import re
import xml.etree.ElementTree as ET

# Voucher classification -------------------------------------------------
# A transfer between two of the entity's own money-holding ledgers is a
# Contra (cash to bank, bank to petty cash). Anything else is money crossing
# the entity boundary: in = Receipt, out = Payment.
#
# ponytail: substring match on the ledger name. Tally's real ledger *groups*
# ("Cash-in-Hand", "Bank Accounts") are the correct source of truth, but
# reading them needs a live Tally export this deployment doesn't have yet.
# Upgrade path: replace _is_money_ledger with a lookup against a synced
# ledger-master collection once one exists.
MONEY_LEDGER_HINTS = ("cash", "bank", "upi", "petty", "wallet", "hdfc",
                      "icici", "axis", "sbi", "kotak")

CONTRA, RECEIPT, PAYMENT = "Contra", "Receipt", "Payment"


def _is_money_ledger(name: str) -> bool:
    low = (name or "").lower()
    return any(h in low for h in MONEY_LEDGER_HINTS)


def classify_voucher(txn: dict) -> str:
    """Contra / Receipt / Payment for a cashbook transaction."""
    frm = txn.get("from_ledger") or ""
    to = txn.get("to_ledger") or ""
    if _is_money_ledger(frm) and _is_money_ledger(to):
        return CONTRA
    return RECEIPT if (txn.get("type") or "").upper() == "IN" else PAYMENT


def _tally_date(iso_date: str) -> str:
    """'2026-03-12' -> '20260312'. Tally takes no separators."""
    return (iso_date or "")[:10].replace("-", "")


def _amount(value: float) -> str:
    return f"{float(value or 0):.2f}"


def _ledger_entry(parent: ET.Element, ledger: str, amount: float, *, debit: bool) -> None:
    """One side of the double entry. See the sign convention in the module
    docstring: a debit is a negative amount flagged ISDEEMEDPOSITIVE=Yes."""
    node = ET.SubElement(parent, "ALLLEDGERENTRIES.LIST")
    ET.SubElement(node, "LEDGERNAME").text = ledger
    ET.SubElement(node, "ISDEEMEDPOSITIVE").text = "Yes" if debit else "No"
    ET.SubElement(node, "LEDGERFROMITEM").text = "No"
    ET.SubElement(node, "REMOVEZEROENTRIES").text = "No"
    ET.SubElement(node, "ISPARTYLEDGER").text = "No"
    ET.SubElement(node, "AMOUNT").text = _amount(-abs(amount) if debit else abs(amount))


def build_voucher_xml(txn: dict, company: str = "") -> str:
    """A complete, importable ENVELOPE for one cashbook transaction.

    from_ledger is the source of the money and is CREDITED; to_ledger is the
    destination and is DEBITED. That holds for all three voucher types, which
    is why one builder covers them and only VCHTYPE differs.
    """
    voucher_type = classify_voucher(txn)

    envelope = ET.Element("ENVELOPE")
    header = ET.SubElement(envelope, "HEADER")
    ET.SubElement(header, "TALLYREQUEST").text = "Import Data"

    body = ET.SubElement(envelope, "BODY")
    importdata = ET.SubElement(body, "IMPORTDATA")

    desc = ET.SubElement(importdata, "REQUESTDESC")
    ET.SubElement(desc, "REPORTNAME").text = "Vouchers"
    statics = ET.SubElement(desc, "STATICVARIABLES")
    ET.SubElement(statics, "SVCURRENTCOMPANY").text = company

    data = ET.SubElement(importdata, "REQUESTDATA")
    message = ET.SubElement(data, "TALLYMESSAGE")
    message.set("xmlns:UDF", "TallyUDF")

    voucher = ET.SubElement(message, "VOUCHER")
    voucher.set("VCHTYPE", voucher_type)
    voucher.set("ACTION", "Create")
    voucher.set("OBJVIEW", "Accounting Voucher View")

    ET.SubElement(voucher, "DATE").text = _tally_date(txn.get("date", ""))
    ET.SubElement(voucher, "EFFECTIVEDATE").text = _tally_date(txn.get("date", ""))
    ET.SubElement(voucher, "VOUCHERTYPENAME").text = voucher_type
    ET.SubElement(voucher, "VOUCHERNUMBER").text = str(txn.get("reference_no") or txn.get("id") or "")
    ET.SubElement(voucher, "REFERENCE").text = str(txn.get("reference_no") or "")
    ET.SubElement(voucher, "NARRATION").text = str(txn.get("narration") or "")
    ET.SubElement(voucher, "PERSISTEDVIEW").text = "Accounting Voucher View"

    amount = float(txn.get("amount") or 0)
    _ledger_entry(voucher, str(txn.get("to_ledger") or ""), amount, debit=True)
    _ledger_entry(voucher, str(txn.get("from_ledger") or ""), amount, debit=False)

    return ET.tostring(envelope, encoding="unicode")


def content_hash(payload: dict) -> str:
    """Stable hash of a sync payload's content — the SyncRun/SyncItem
    idempotency ledger (server.py) keys on this, keyed together with
    (tenant_id, entity_type, source_id, operation), to answer "did this
    record's Tally-relevant fields change since the last successful sync"
    without re-deriving that per entity type."""
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_ledger_xml(customer: dict, company: str = "", parent_group: str = "Sundry Debtors") -> str:
    """A Tally Masters envelope creating/updating one Ledger (a customer, as
    a Sundry Debtor by default). Same envelope shape as build_voucher_xml's
    module docstring describes, except REPORTNAME is "All Masters" and the
    message body is a LEDGER master instead of a VOUCHER — Tally's import
    format for a master is a different tag under the same envelope, not a
    different transport."""
    envelope = ET.Element("ENVELOPE")
    header = ET.SubElement(envelope, "HEADER")
    ET.SubElement(header, "TALLYREQUEST").text = "Import Data"

    body = ET.SubElement(envelope, "BODY")
    importdata = ET.SubElement(body, "IMPORTDATA")

    desc = ET.SubElement(importdata, "REQUESTDESC")
    ET.SubElement(desc, "REPORTNAME").text = "All Masters"
    statics = ET.SubElement(desc, "STATICVARIABLES")
    ET.SubElement(statics, "SVCURRENTCOMPANY").text = company

    data = ET.SubElement(importdata, "REQUESTDATA")
    message = ET.SubElement(data, "TALLYMESSAGE")
    message.set("xmlns:UDF", "TallyUDF")

    ledger = ET.SubElement(message, "LEDGER")
    ledger.set("NAME", str(customer.get("name") or ""))
    ledger.set("ACTION", "Create")
    ET.SubElement(ledger, "PARENT").text = parent_group
    if customer.get("gstin"):
        ET.SubElement(ledger, "GSTIN").text = str(customer["gstin"])
    if customer.get("phone"):
        ET.SubElement(ledger, "LEDGERPHONE").text = str(customer["phone"])
    if customer.get("address"):
        addr_list = ET.SubElement(ledger, "ADDRESS.LIST")
        ET.SubElement(addr_list, "ADDRESS").text = str(customer["address"])

    return ET.tostring(envelope, encoding="unicode")


def parse_sync_response(body: str) -> tuple[bool, str]:
    """(accepted, message) from Tally's import reply.

    Tally answers a successful import with <CREATED>1</CREATED> (or
    <ALTERED>1</ALTERED> when it updated an existing voucher) and reports
    failures in <LINEERROR>. A zero CREATED with no error still means nothing
    was imported, so it is not treated as success.
    """
    if not body:
        return False, "Empty response from Tally"
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return False, f"Unparseable Tally response: {body[:200]}"

    def _int(tag: str) -> int:
        node = root.find(f".//{tag}")
        try:
            return int((node.text or "0").strip()) if node is not None else 0
        except ValueError:
            return 0

    error = root.find(".//LINEERROR")
    if error is not None and (error.text or "").strip():
        return False, error.text.strip()
    if _int("CREATED") > 0:
        return True, "Created"
    if _int("ALTERED") > 0:
        return True, "Altered"
    return False, f"Tally accepted nothing (created=0, altered=0): {body[:200]}"


# ── CRM → Tally: sales invoices and customer receipts (queued, sent by the office connector) ──────────────────────
# Amounts are handled in whole paise (int) from here on: a voucher Tally accepts must balance to the paisa, and float
# sums do not reliably do that. Every voucher carries REMOTEID "madio-crm:<kind>:<crm id>" so that (a) sending it again
# alters the same voucher instead of creating a second one, and (b) when the connector later reads Tally's vouchers back,
# the CRM recognises its own and does not import them as new invoices or receipts (which would count money twice).
from decimal import Decimal, ROUND_HALF_UP  # noqa: E402

REMOTE_PREFIX = "madio-crm"
RECEIPT_MODES = ("Bank", "UPI", "Cheque", "Cash", "Other")


def remote_id(kind: str, source_id: str) -> str:
    return f"{REMOTE_PREFIX}:{kind}:{source_id}"


def parse_remote_id(value: str) -> tuple[str, str] | None:
    parts = str(value or "").split(":", 2)
    if len(parts) == 3 and parts[0] == REMOTE_PREFIX and parts[1] and parts[2]:
        return parts[1], parts[2]
    return None


def paise(value) -> int:
    """Rupees (float, int or numeric text) → whole paise, rounded half-up at the paisa."""
    try:
        d = Decimal(str(value if value not in (None, "") else 0))
    except Exception:
        raise ValueError(f"not an amount: {value!r}")
    if not d.is_finite():
        raise ValueError(f"not an amount: {value!r}")
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def rupees(p: int) -> str:
    """Whole paise → '1234.50' (no float on the way)."""
    sign = "-" if p < 0 else ""
    return f"{sign}{abs(p) // 100}.{abs(p) % 100:02d}"


class MappingError(ValueError):
    pass


def validate_mapping(raw: dict) -> dict:
    """The ledger names the CRM posts to. Names must match ledgers that exist in the Tally company; the CRM cannot check
    that from the cloud, so a wrong name comes back as Tally's own error on the outbox item."""
    raw = raw if isinstance(raw, dict) else {}

    def name(key, required=True):
        v = str(raw.get(key) or "").strip()[:120]
        if required and not v:
            raise MappingError(f"Tally ledger for “{key.replace('_', ' ')}” is required.")
        return v

    by_rate = {}
    for rate, ledger in (raw.get("sales_ledgers_by_rate") or {}).items():
        try:
            r = f"{float(rate):g}"
        except (TypeError, ValueError):
            raise MappingError(f"GST rate “{rate}” is not a number.")
        if str(ledger or "").strip():
            by_rate[r] = str(ledger).strip()[:120]
    receipts = {}
    for mode, ledger in (raw.get("receipt_ledgers") or {}).items():
        if mode not in RECEIPT_MODES:
            raise MappingError(f"Payment mode “{mode}” is not one of {', '.join(RECEIPT_MODES)}.")
        if str(ledger or "").strip():
            receipts[mode] = str(ledger).strip()[:120]
    out = {
        "sales_ledger": name("sales_ledger"), "sales_ledgers_by_rate": by_rate,
        "cgst_ledger": name("cgst_ledger"), "sgst_ledger": name("sgst_ledger"), "igst_ledger": name("igst_ledger"),
        "round_off_ledger": name("round_off_ledger"), "receipt_ledgers": receipts,
        "default_receipt_ledger": name("default_receipt_ledger"),
        "sales_voucher_type": name("sales_voucher_type", False) or "Sales",
        "receipt_voucher_type": name("receipt_voucher_type", False) or "Receipt",
        "credit_note_voucher_type": name("credit_note_voucher_type", False) or "Credit Note",
        "debtor_group": name("debtor_group", False) or "Sundry Debtors",
    }
    # Purchases (vendor bills and payments, docs/HYBRID_FULFILMENT.md): optional, so a mapping saved before them still
    # validates; nothing is sent to Tally for purchases until the purchase ledger and input GST ledgers are named.
    payments = {}
    for mode, ledger in (raw.get("vendor_payment_ledgers") or {}).items():
        if mode not in RECEIPT_MODES:
            raise MappingError(f"Payment mode “{mode}” is not one of {', '.join(RECEIPT_MODES)}.")
        if str(ledger or "").strip():
            payments[mode] = str(ledger).strip()[:120]
    out.update({
        "purchase_ledger": name("purchase_ledger", False),
        "purchase_service_ledger": name("purchase_service_ledger", False),
        "input_cgst_ledger": name("input_cgst_ledger", False), "input_sgst_ledger": name("input_sgst_ledger", False),
        "input_igst_ledger": name("input_igst_ledger", False),
        "purchase_voucher_type": name("purchase_voucher_type", False) or "Purchase",
        "payment_voucher_type": name("payment_voucher_type", False) or "Payment",
        "vendor_payment_ledgers": payments, "default_payment_ledger": name("default_payment_ledger", False),
    })
    return out


PURCHASE_MAPPING_KEYS = ("purchase_ledger", "purchase_service_ledger", "input_cgst_ledger", "input_sgst_ledger",
                         "input_igst_ledger", "purchase_voucher_type", "payment_voucher_type", "vendor_payment_ledgers",
                         "default_payment_ledger")


def purchase_mapping_ready(mapping: dict) -> bool:
    """The purchase ledger and input GST ledgers are named, so vendor bills and payments can go to Tally."""
    m = mapping or {}
    return bool(m.get("purchase_ledger") and m.get("input_cgst_ledger") and m.get("input_sgst_ledger")
                and m.get("input_igst_ledger"))


def _is_service(line: dict) -> bool:
    """Services (application, installation) are under a SAC code (it starts 99); goods under HSN."""
    return bool(str(line.get("sac") or "").strip()) or str(line.get("hsn") or "").strip().startswith("99")


def _code_summary(lines: list) -> str:
    """'HSN 9403 ₹1,000.00; SAC 9987 ₹500.00' — goods and services codes kept apart on the voucher."""
    import lifecycle as lc
    by: dict = {}
    for ln in lines:
        code = (f"SAC {ln.get('sac')}" if ln.get("sac") else f"HSN {ln.get('hsn')}" if ln.get("hsn") else
                ("SAC -" if _is_service(ln) else "HSN -"))
        by[code] = by.get(code, 0) + paise(lc.po_line_amount(ln))
    return "; ".join(f"{k} {rupees(v)}" for k, v in sorted(by.items()))


def build_purchase_bill_xml(bill: dict, party: str, mapping: dict, company: str = "", alter: bool = False) -> str:
    """A vendor's bill recorded at goods receipt as a Tally Purchase voucher (accounting view): goods to the purchase
    ledger and services (SAC) to the purchase-services ledger, input GST Dr; the vendor Cr against their invoice number
    (New Ref), so Tally's payable is bill-wise. Intra-state GST splits CGST / SGST; `is_igst` uses IGST."""
    import lifecycle as lc
    if not purchase_mapping_ready(mapping):
        raise ValueError("set the purchase and input GST ledgers first (Finance → Tally → Ledger mapping)")
    party = str(party or "").strip()
    number = str(bill.get("vendor_invoice_no") or "").strip()
    if not party or not number:
        raise ValueError("a vendor bill needs the vendor and their invoice number before it can go to Tally")
    lines = bill.get("lines") or []
    goods = sum(paise(lc.po_line_amount(ln)) for ln in lines if not _is_service(ln))
    services = sum(paise(lc.po_line_amount(ln)) for ln in lines if _is_service(ln))
    tax = sum(paise(lc.po_line_amount(ln) * lc.money(ln.get("tax_pct")) / 100) for ln in lines)
    if goods + services <= 0:
        raise ValueError(f"{number}: nothing to post (no value)")
    envelope, message = _envelope(company)
    v = ET.SubElement(message, "VOUCHER")
    v.set("REMOTEID", remote_id("purchase_bill", str(bill.get("id") or "")))
    vtype = mapping.get("purchase_voucher_type") or "Purchase"
    v.set("VCHTYPE", vtype)
    v.set("ACTION", "Alter" if alter else "Create")
    v.set("OBJVIEW", "Accounting Voucher View")
    ET.SubElement(v, "DATE").text = _tally_date(bill.get("date", ""))
    ET.SubElement(v, "EFFECTIVEDATE").text = _tally_date(bill.get("date", ""))
    ET.SubElement(v, "VOUCHERTYPENAME").text = vtype
    ET.SubElement(v, "REFERENCE").text = number
    ET.SubElement(v, "PARTYLEDGERNAME").text = party
    ET.SubElement(v, "NARRATION").text = (f"CRM vendor bill {number} against {bill.get('po_no') or 'PO'}"
                                          + f" · {_code_summary(lines)}")[:400]
    ET.SubElement(v, "PERSISTEDVIEW").text = "Accounting Voucher View"
    service_ledger = mapping.get("purchase_service_ledger") or mapping["purchase_ledger"]
    posted = []
    if goods:
        _entry(v, mapping["purchase_ledger"], goods, debit=True)
        posted.append((goods, True))
    if services:
        _entry(v, service_ledger, services, debit=True)
        posted.append((services, True))
    if tax:
        if bill.get("is_igst"):
            _entry(v, mapping["input_igst_ledger"], tax, debit=True)
            posted.append((tax, True))
        else:
            half = tax // 2
            _entry(v, mapping["input_cgst_ledger"], half, debit=True)
            _entry(v, mapping["input_sgst_ledger"], tax - half, debit=True)
            posted += [(half, True), (tax - half, True)]
    total = sum(a for a, _ in posted)
    _entry(v, party, total, debit=False, party=True, bills=[(number, "New Ref", total)])
    posted.append((total, False))
    _check_balanced(posted, f"Vendor bill {number}")
    return ET.tostring(envelope, encoding="unicode")


def build_vendor_payment_xml(payment: dict, party: str, mapping: dict, company: str = "", bill_ref: str = "",
                             alter: bool = False) -> str:
    """A payment to a vendor against a PO as a Tally Payment voucher: the vendor Dr (against their bill when it is
    known and this isn't an advance; an advance stays as one), the bank / cash ledger Cr."""
    party = str(party or "").strip()
    if not party:
        raise ValueError("a vendor payment needs the vendor's name (their Tally ledger) before it can go to Tally")
    amount = paise(payment.get("amount"))
    if amount <= 0:
        raise ValueError("nothing to post (amount is zero)")
    mode = payment.get("mode") or "Other"
    money_ledger = ((mapping.get("vendor_payment_ledgers") or {}).get(mode) or mapping.get("default_payment_ledger")
                    or (mapping.get("receipt_ledgers") or {}).get(mode) or mapping.get("default_receipt_ledger"))
    if not money_ledger:
        raise ValueError("name the bank / cash ledger vendor payments go out of (Finance → Tally → Ledger mapping)")
    number = str(payment.get("reference_no") or payment.get("id") or "")[:60]
    envelope, message = _envelope(company)
    v = ET.SubElement(message, "VOUCHER")
    v.set("REMOTEID", remote_id("vendor_payment", str(payment.get("id") or "")))
    vtype = mapping.get("payment_voucher_type") or "Payment"
    v.set("VCHTYPE", vtype)
    v.set("ACTION", "Alter" if alter else "Create")
    v.set("OBJVIEW", "Accounting Voucher View")
    ET.SubElement(v, "DATE").text = _tally_date(payment.get("date", ""))
    ET.SubElement(v, "EFFECTIVEDATE").text = _tally_date(payment.get("date", ""))
    ET.SubElement(v, "VOUCHERTYPENAME").text = vtype
    ET.SubElement(v, "REFERENCE").text = number
    ET.SubElement(v, "PARTYLEDGERNAME").text = party
    ET.SubElement(v, "NARRATION").text = (f"CRM vendor payment ({payment.get('kind') or 'part'}) against "
                                          f"{payment.get('po_no') or 'PO'}"
                                          + (f" · {payment['remarks']}" if payment.get("remarks") else ""))[:400]
    ET.SubElement(v, "PERSISTEDVIEW").text = "Accounting Voucher View"
    if bill_ref and payment.get("kind") != "advance":
        bills = [(bill_ref, "Agst Ref", amount)]
    else:
        bills = [(f"{payment.get('po_no') or 'PO'} advance", "Advance", amount)]
    _entry(v, party, amount, debit=True, party=True, bills=bills)
    _entry(v, money_ledger, amount, debit=False)
    _check_balanced([(amount, True), (amount, False)], f"Vendor payment {number}")
    return ET.tostring(envelope, encoding="unicode")


def _envelope(company: str, report: str = "Vouchers"):
    envelope = ET.Element("ENVELOPE")
    ET.SubElement(ET.SubElement(envelope, "HEADER"), "TALLYREQUEST").text = "Import Data"
    importdata = ET.SubElement(ET.SubElement(envelope, "BODY"), "IMPORTDATA")
    desc = ET.SubElement(importdata, "REQUESTDESC")
    ET.SubElement(desc, "REPORTNAME").text = report
    ET.SubElement(ET.SubElement(desc, "STATICVARIABLES"), "SVCURRENTCOMPANY").text = company
    message = ET.SubElement(ET.SubElement(importdata, "REQUESTDATA"), "TALLYMESSAGE")
    message.set("xmlns:UDF", "TallyUDF")
    return envelope, message


def _entry(parent, ledger: str, amount_p: int, *, debit: bool, party: bool = False, bills: list | None = None,
           cost_centre: tuple[str, str] | None = None) -> None:
    """One ledger line. `cost_centre` (category, centre) books the whole line to that cost centre (Tally: the ledger
    must have "Cost centres are applicable" set, else Tally ignores the allocation)."""
    node = ET.SubElement(parent, "ALLLEDGERENTRIES.LIST")
    ET.SubElement(node, "LEDGERNAME").text = ledger
    ET.SubElement(node, "ISDEEMEDPOSITIVE").text = "Yes" if debit else "No"
    ET.SubElement(node, "ISPARTYLEDGER").text = "Yes" if party else "No"
    signed = -abs(amount_p) if debit else abs(amount_p)
    ET.SubElement(node, "AMOUNT").text = rupees(signed)
    if cost_centre and cost_centre[1]:
        cat = ET.SubElement(node, "CATEGORYALLOCATIONS.LIST")
        ET.SubElement(cat, "CATEGORY").text = cost_centre[0] or PRIMARY_COST_CATEGORY
        ET.SubElement(cat, "ISDEEMEDPOSITIVE").text = "Yes" if debit else "No"
        cc = ET.SubElement(cat, "COSTCENTREALLOCATIONS.LIST")
        ET.SubElement(cc, "NAME").text = cost_centre[1]
        ET.SubElement(cc, "AMOUNT").text = rupees(signed)
    for name, billtype, amt in bills or []:
        b = ET.SubElement(node, "BILLALLOCATIONS.LIST")
        ET.SubElement(b, "NAME").text = name
        ET.SubElement(b, "BILLTYPE").text = billtype
        ET.SubElement(b, "AMOUNT").text = rupees(-abs(amt) if debit else abs(amt))


def _check_balanced(entries: list[tuple[int, bool]], what: str) -> None:
    dr = sum(a for a, d in entries if d)
    cr = sum(a for a, d in entries if not d)
    if dr != cr:
        raise ValueError(f"{what} does not balance: debit {rupees(dr)} vs credit {rupees(cr)}")


def _taxable_by_rate(invoice: dict, sales_ledger: str, by_rate: dict) -> list[tuple[str, int]]:
    """The invoice's taxable value split by sales ledger (one per GST rate when mapped). Shares follow the line amounts;
    the last ledger takes the paise remainder so the split always sums exactly to the stored subtotal."""
    import lifecycle as lc
    subtotal = paise(invoice.get("subtotal"))
    shares: dict[str, int] = {}
    for line in invoice.get("line_items") or []:
        ledger = by_rate.get(f"{float(line.get('tax_pct') or 0):g}") or sales_ledger
        shares[ledger] = shares.get(ledger, 0) + paise(lc.po_line_amount(line))
    if not shares:
        return [(sales_ledger, subtotal)]
    names = list(shares)
    out = [(n, shares[n]) for n in names[:-1]]
    out.append((names[-1], subtotal - sum(a for _, a in out)))
    return out


def build_sales_invoice_xml(invoice: dict, mapping: dict, company: str = "", alter: bool = False) -> str:
    """One CRM tax invoice as a Tally Sales voucher (accounting view: party Dr total; sales, output GST and round-off Cr).
    Stock items are not posted (the CRM's own stock is the stock of record)."""
    party = str(invoice.get("customer") or "").strip()
    number = str(invoice.get("invoice_no") or "").strip()
    if not party or not number:
        raise ValueError("an invoice needs a customer and a number before it can go to Tally")
    total = paise(invoice.get("total"))
    if total <= 0:
        raise ValueError(f"{number}: nothing to post (total is zero)")
    envelope, message = _envelope(company)
    v = ET.SubElement(message, "VOUCHER")
    v.set("REMOTEID", remote_id("invoice", str(invoice.get("id") or "")))
    vtype = mapping["sales_voucher_type"]
    v.set("VCHTYPE", vtype)
    v.set("ACTION", "Alter" if alter else "Create")
    v.set("OBJVIEW", "Accounting Voucher View")
    ET.SubElement(v, "DATE").text = _tally_date(invoice.get("date", ""))
    ET.SubElement(v, "EFFECTIVEDATE").text = _tally_date(invoice.get("date", ""))
    ET.SubElement(v, "VOUCHERTYPENAME").text = vtype
    ET.SubElement(v, "VOUCHERNUMBER").text = number
    ET.SubElement(v, "REFERENCE").text = number
    ET.SubElement(v, "PARTYLEDGERNAME").text = party
    if invoice.get("gstin"):
        ET.SubElement(v, "PARTYGSTIN").text = str(invoice["gstin"])
    if invoice.get("place_of_supply"):
        ET.SubElement(v, "PLACEOFSUPPLY").text = str(invoice["place_of_supply"])
    ET.SubElement(v, "NARRATION").text = f"CRM invoice {number}" + (f" · {invoice['notes']}" if invoice.get("notes") else "")[:400]
    ET.SubElement(v, "PERSISTEDVIEW").text = "Accounting Voucher View"

    posted = [(total, True)]
    _entry(v, party, total, debit=True, party=True, bills=[(number, "New Ref", total)])
    for ledger, amt in _taxable_by_rate(invoice, mapping["sales_ledger"], mapping.get("sales_ledgers_by_rate") or {}):
        if amt:
            _entry(v, ledger, amt, debit=False)
            posted.append((amt, False))
    for key, ledger_key in (("cgst", "cgst_ledger"), ("sgst", "sgst_ledger"), ("igst", "igst_ledger")):
        amt = paise(invoice.get(key))
        if amt:
            _entry(v, mapping[ledger_key], amt, debit=False)
            posted.append((amt, False))
    ro = paise(invoice.get("round_off"))
    if ro:
        _entry(v, mapping["round_off_ledger"], ro, debit=ro < 0)       # rounded up: credit; rounded down: debit
        posted.append((abs(ro), ro < 0))
    _check_balanced(posted, f"Invoice {number}")
    return ET.tostring(envelope, encoding="unicode")


def build_credit_note_xml(note: dict, mapping: dict, company: str = "", alter: bool = False) -> str:
    """One CRM credit note as a Tally Credit Note voucher, the sales invoice turned round: sales, output GST Dr; the
    customer Cr against the invoice it reduces (Agst Ref), so Tally's bill-wise balance for that invoice drops too."""
    party = str(note.get("customer") or "").strip()
    number = str(note.get("credit_note_no") or "").strip()
    invoice_no = str(note.get("invoice_no") or "").strip()
    if not party or not number:
        raise ValueError("a credit note needs a customer and a number before it can go to Tally")
    total = paise(note.get("total"))
    if total <= 0:
        raise ValueError(f"{number}: nothing to post (total is zero)")
    envelope, message = _envelope(company)
    v = ET.SubElement(message, "VOUCHER")
    v.set("REMOTEID", remote_id("credit_note", str(note.get("id") or "")))
    vtype = mapping.get("credit_note_voucher_type") or "Credit Note"
    v.set("VCHTYPE", vtype)
    v.set("ACTION", "Alter" if alter else "Create")
    v.set("OBJVIEW", "Accounting Voucher View")
    ET.SubElement(v, "DATE").text = _tally_date(note.get("date", ""))
    ET.SubElement(v, "EFFECTIVEDATE").text = _tally_date(note.get("date", ""))
    ET.SubElement(v, "VOUCHERTYPENAME").text = vtype
    ET.SubElement(v, "VOUCHERNUMBER").text = number
    ET.SubElement(v, "REFERENCE").text = invoice_no or number
    ET.SubElement(v, "PARTYLEDGERNAME").text = party
    if note.get("gstin"):
        ET.SubElement(v, "PARTYGSTIN").text = str(note["gstin"])
    if note.get("place_of_supply"):
        ET.SubElement(v, "PLACEOFSUPPLY").text = str(note["place_of_supply"])
    ET.SubElement(v, "NARRATION").text = (f"CRM credit note {number}" + (f" against {invoice_no}" if invoice_no else "")
                                          + (f" · {note['reason']}" if note.get("reason") else ""))[:400]
    ET.SubElement(v, "PERSISTEDVIEW").text = "Accounting Voucher View"

    bill = (invoice_no, "Agst Ref", total) if invoice_no else (number, "On Account", total)
    _entry(v, party, total, debit=False, party=True, bills=[bill])
    posted = [(total, False)]
    for ledger, amt in _taxable_by_rate(note, mapping["sales_ledger"], mapping.get("sales_ledgers_by_rate") or {}):
        if amt:
            _entry(v, ledger, amt, debit=True)
            posted.append((amt, True))
    for key, ledger_key in (("cgst", "cgst_ledger"), ("sgst", "sgst_ledger"), ("igst", "igst_ledger")):
        amt = paise(note.get(key))
        if amt:
            _entry(v, mapping[ledger_key], amt, debit=True)
            posted.append((amt, True))
    ro = paise(note.get("round_off"))
    if ro:
        _entry(v, mapping["round_off_ledger"], ro, debit=ro > 0)       # mirror of the invoice's round-off
        posted.append((abs(ro), ro > 0))
    _check_balanced(posted, f"Credit note {number}")
    return ET.tostring(envelope, encoding="unicode")


def build_receipt_xml(payment: dict, party: str, mapping: dict, company: str = "", invoice_no: str = "",
                      alter: bool = False) -> str:
    """One CRM customer receipt as a Tally Receipt voucher: bank/cash Dr, customer Cr, against the invoice when known
    (Agst Ref), else on account."""
    party = str(party or "").strip()
    if not party:
        raise ValueError("a receipt needs the customer's name (its Tally ledger) before it can go to Tally")
    if (payment.get("direction") or "In") != "In":
        raise ValueError("only money received (direction In) is sent to Tally; refunds and payments out are not")
    amount = paise(payment.get("amount"))
    if amount <= 0:
        raise ValueError("nothing to post (amount is zero)")
    mode = payment.get("mode") or "Other"
    money_ledger = (mapping.get("receipt_ledgers") or {}).get(mode) or mapping["default_receipt_ledger"]
    number = str(payment.get("payment_id") or payment.get("id") or "")
    envelope, message = _envelope(company)
    v = ET.SubElement(message, "VOUCHER")
    v.set("REMOTEID", remote_id("receipt", str(payment.get("id") or "")))
    vtype = mapping["receipt_voucher_type"]
    v.set("VCHTYPE", vtype)
    v.set("ACTION", "Alter" if alter else "Create")
    v.set("OBJVIEW", "Accounting Voucher View")
    ET.SubElement(v, "DATE").text = _tally_date(payment.get("date", ""))
    ET.SubElement(v, "EFFECTIVEDATE").text = _tally_date(payment.get("date", ""))
    ET.SubElement(v, "VOUCHERTYPENAME").text = vtype
    ET.SubElement(v, "VOUCHERNUMBER").text = number
    ET.SubElement(v, "PARTYLEDGERNAME").text = party
    ET.SubElement(v, "NARRATION").text = (f"CRM receipt {number}" + (f" against {invoice_no}" if invoice_no else "")
                                          + (f" · {payment['remarks']}" if payment.get("remarks") else ""))[:400]
    ET.SubElement(v, "PERSISTEDVIEW").text = "Accounting Voucher View"
    _entry(v, money_ledger, amount, debit=True)
    bills = [(invoice_no, "Agst Ref", amount)] if invoice_no else [(number, "On Account", amount)]
    _entry(v, party, amount, debit=False, party=True, bills=bills)
    _check_balanced([(amount, True), (amount, False)], f"Receipt {number}")
    return ET.tostring(envelope, encoding="unicode")


def build_party_ledger_xml(name: str, details: dict, group: str, company: str = "") -> str:
    """The customer's ledger master, sent before their first invoice so Tally can post it. ACTION Create on a ledger that
    already exists is refused by Tally; the outbox treats “already exists” as done (see is_already_exists)."""
    return build_ledger_xml({**details, "name": name}, company, group)


def is_already_exists(message: str) -> bool:
    low = (message or "").lower()
    return "already exists" in low or "duplicate" in low


# ── Petty cash → Tally ───────────────────────────────────────────────────────────────────────────────
# A CRM-only wallet (a person's float, a site's cash box) is a Cash-in-Hand ledger in Tally. Its approved spends go as
# Payment vouchers (expense ledger Dr, the wallet's ledger Cr) and its top-ups as Contra vouchers (the wallet's ledger
# Dr, the bank / main cash ledger it was filled from Cr). The ledger names live in `petty_mapping` on the Tally
# connection; the CRM cannot check them from the cloud, so a wrong name comes back as Tally's own error on the outbox.
PETTY_EXPENSE, PETTY_TOPUP = "petty-expense", "petty-topup"
PETTY_KINDS = (PETTY_EXPENSE, PETTY_TOPUP)
COST_CENTRE = "cost_centre"
PRIMARY_COST_CATEGORY = "Primary Cost Category"
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]Z[0-9A-Z]$")


def clean_gstin(value) -> str:
    """A GSTIN as Tally and the GST portal write it (15 characters, capitals); "" when blank. Raises ValueError when it
    can't be one (wrong length or shape)."""
    v = re.sub(r"\s+", "", str(value or "")).upper()
    if v and not GSTIN_RE.match(v):
        raise ValueError("That GSTIN doesn't look right: 15 characters, like 36ABCDE1234F1Z5")
    return v


def cost_centre_name(project: dict | None) -> str:
    """The Tally cost centre for a project: its number and customer ("PRJ-0012 Ramesh Rao"), at most 60 characters.
    The number keeps it unique and stable when the customer's name is corrected later (the number comes first)."""
    p = project or {}
    no = str(p.get("project_no") or "").strip()
    who = str(p.get("customer") or p.get("project_name") or "").strip()
    name = " ".join(x for x in (no, who) if x)
    return re.sub(r"[<>&\"]", "", name)[:60].strip()


def build_cost_centre_xml(name: str, company: str = "", category: str = PRIMARY_COST_CATEGORY) -> str:
    """A cost centre master under `category`. Sent before the first voucher booked to it; "already exists" from Tally
    counts as done (is_already_exists), like a ledger."""
    if not str(name or "").strip():
        raise ValueError("cost centre name is empty")
    envelope, message = _envelope(company)
    cc = ET.SubElement(message, "COSTCENTRE")
    cc.set("NAME", name)
    cc.set("ACTION", "Create")
    ET.SubElement(cc, "NAME").text = name
    ET.SubElement(cc, "CATEGORY").text = category or PRIMARY_COST_CATEGORY
    ET.SubElement(cc, "PARENT").text = ""
    return ET.tostring(envelope, encoding="unicode")


def petty_gst(entry: dict) -> tuple[int, bool]:
    """(input GST in paise, IGST?) on a wallet spend: only when the bill carries a GSTIN and a GST amount (docs/PETTY_CASH.md
    "GST on a bill"); 0 otherwise, and the whole amount is expense."""
    if not str(entry.get("vendor_gstin") or "").strip():
        return 0, False
    gst = paise(entry.get("gst_amount"))
    if gst <= 0 or gst >= paise(entry.get("amount")):
        return 0, False
    return gst, bool(entry.get("gst_igst"))


def validate_petty_mapping(raw: dict, wallet_ids: set | None = None) -> dict:
    """Ledger names for petty cash. `wallet_ledgers` {cashbook id: Tally ledger} says which wallets go to Tally and as
    which ledger; `expense_ledgers` {category: ledger}, else `default_expense_ledger`. `wallet_ids`: the wallets that
    may be mapped (this company's CRM-only wallets); anything else is refused."""
    raw = raw if isinstance(raw, dict) else {}

    def name(value, label, required=False):
        v = str(value or "").strip()[:120]
        if required and not v:
            raise MappingError(f"Tally ledger for “{label}” is required.")
        return v

    wallets = {}
    for wid, ledger in (raw.get("wallet_ledgers") or {}).items():
        ledger = name(ledger, "wallet")
        if not ledger:
            continue
        if wallet_ids is not None and str(wid) not in wallet_ids:
            raise MappingError("A wallet in the mapping wasn't found, or it already follows a Tally ledger.")
        wallets[str(wid)] = ledger
    expenses = {}
    for cat, ledger in (raw.get("expense_ledgers") or {}).items():
        cat, ledger = str(cat or "").strip()[:60], name(ledger, "category")
        if cat and ledger:
            expenses[cat] = ledger
    return {
        "wallet_ledgers": wallets, "expense_ledgers": expenses,
        "default_expense_ledger": name(raw.get("default_expense_ledger"), "expenses (default)", True),
        "topup_source_ledger": name(raw.get("topup_source_ledger"), "top-ups come from"),
        "payment_voucher_type": name(raw.get("payment_voucher_type"), "") or "Payment",
        "contra_voucher_type": name(raw.get("contra_voucher_type"), "") or "Contra",
        "cash_group": name(raw.get("cash_group"), "") or "Cash-in-Hand",
        # Each spend tied to a project is booked to that project's cost centre (made in Tally the first time).
        "project_cost_centres": raw.get("project_cost_centres") is not False,
        "cost_category": name(raw.get("cost_category"), "") or PRIMARY_COST_CATEGORY,
        # Input GST on bills with a GSTIN; blank = the ledgers named in the main Tally mapping (purchases).
        "input_cgst_ledger": name(raw.get("input_cgst_ledger"), ""),
        "input_sgst_ledger": name(raw.get("input_sgst_ledger"), ""),
        "input_igst_ledger": name(raw.get("input_igst_ledger"), ""),
    }


def ist_day(value: str) -> str:
    """The India date of a UTC timestamp ('2026-10-01T20:00:00+00:00' → '2026-10-02'); a plain date is kept."""
    from datetime import datetime, timedelta, timezone
    s = str(value or "").strip()
    if len(s) <= 10:
        return s[:10]
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return s[:10]
    if dt.tzinfo is None:
        return dt.date().isoformat()
    return dt.astimezone(timezone(timedelta(hours=5, minutes=30))).date().isoformat()


def petty_voucher_date(entry: dict) -> str:
    """The day a wallet entry happened: its own spend date, else the day it was approved, else made (India time)."""
    return str(entry.get("date") or "")[:10] or ist_day(entry.get("approved_at") or entry.get("created_at") or "")


def petty_kind(entry: dict) -> tuple[str, str]:
    """(kind, why not) for a wallet entry. kind is PETTY_EXPENSE / PETTY_TOPUP, or "" with the reason it isn't sent."""
    if entry.get("source") == "tally":
        return "", "came from Tally"
    if entry.get("status") != "Approved":
        return "", f"{(entry.get('status') or 'Pending').lower()}: only approved entries go to Tally"
    if entry.get("type") == "CASH_IN":
        if entry.get("customer_payment_id") or entry.get("finance_payment_id"):
            return "", "a customer receipt: send it with the receipts"
        return PETTY_TOPUP, ""
    if entry.get("purchase_order_id") or entry.get("manufacturer_order_id") or entry.get("vendor_id") \
            or entry.get("category") == "Vendor payment":
        return "", "paid to a vendor: record it in Tally against the vendor's bill"
    if entry.get("customer_payment_id"):
        return "", "a customer refund: record it in Tally against the customer"
    if entry.get("pnl_exclude"):
        return "", "a transfer, not spending"
    return PETTY_EXPENSE, ""


def _petty_voucher(company: str, kind: str, entry: dict, vtype: str, narration: str, alter: bool):
    envelope, message = _envelope(company)
    v = ET.SubElement(message, "VOUCHER")
    v.set("REMOTEID", remote_id(kind, str(entry.get("id") or "")))
    v.set("VCHTYPE", vtype)
    v.set("ACTION", "Alter" if alter else "Create")
    v.set("OBJVIEW", "Accounting Voucher View")
    day = _tally_date(petty_voucher_date(entry))
    if not day:
        raise ValueError("the entry has no date")
    ET.SubElement(v, "DATE").text = day
    ET.SubElement(v, "EFFECTIVEDATE").text = day
    ET.SubElement(v, "VOUCHERTYPENAME").text = vtype
    if entry.get("payout_utr"):
        ET.SubElement(v, "REFERENCE").text = str(entry["payout_utr"])[:60]
    ET.SubElement(v, "NARRATION").text = narration[:400]
    ET.SubElement(v, "PERSISTEDVIEW").text = "Accounting Voucher View"
    return envelope, v


def build_petty_expense_xml(entry: dict, wallet_ledger: str, mapping: dict, company: str = "", narration: str = "",
                            alter: bool = False, cost_centre: str = "") -> str:
    """An approved wallet spend as a Tally Payment voucher: the category's expense ledger Dr, the wallet's ledger Cr.
    A bill with a GSTIN and a GST amount splits the debit: expense (amount − GST) plus input CGST / SGST halves, or IGST.
    `cost_centre` (the project's) books the expense line to it under `mapping["cost_category"]`."""
    if not str(wallet_ledger or "").strip():
        raise ValueError("the wallet has no Tally ledger")
    amount = paise(entry.get("amount"))
    if amount <= 0:
        raise ValueError("nothing to post (amount is zero)")
    expense = (mapping.get("expense_ledgers") or {}).get(entry.get("category") or "") or mapping["default_expense_ledger"]
    gst, igst = petty_gst(entry)
    if gst:
        need = ("input_igst_ledger",) if igst else ("input_cgst_ledger", "input_sgst_ledger")
        if not all(str(mapping.get(k) or "").strip() for k in need):
            raise ValueError("this bill has GST: name the input GST ledgers (Finance → Tally → Petty cash or Ledger mapping)")
    envelope, v = _petty_voucher(company, PETTY_EXPENSE, entry, mapping["payment_voucher_type"], narration, alter)
    if gst and entry.get("vendor_gstin"):
        ET.SubElement(v, "PARTYGSTIN").text = str(entry["vendor_gstin"])
    cc = (mapping.get("cost_category") or PRIMARY_COST_CATEGORY, cost_centre) if cost_centre else None
    lines = [(amount - gst, True)]
    _entry(v, expense, amount - gst, debit=True, cost_centre=cc)
    if gst and igst:
        _entry(v, mapping["input_igst_ledger"], gst, debit=True)
        lines.append((gst, True))
    elif gst:
        half = gst // 2
        _entry(v, mapping["input_cgst_ledger"], half, debit=True)
        _entry(v, mapping["input_sgst_ledger"], gst - half, debit=True)
        lines += [(half, True), (gst - half, True)]
    _entry(v, wallet_ledger, amount, debit=False)
    _check_balanced(lines + [(amount, False)], "Petty cash payment")
    return ET.tostring(envelope, encoding="unicode")


def build_petty_topup_xml(entry: dict, wallet_ledger: str, source_ledger: str, mapping: dict, company: str = "",
                          narration: str = "", alter: bool = False) -> str:
    """A wallet top-up as a Tally Contra voucher: the wallet's ledger Dr, the ledger the money came from Cr."""
    if not str(wallet_ledger or "").strip():
        raise ValueError("the wallet has no Tally ledger")
    if not str(source_ledger or "").strip():
        raise ValueError("set the ledger top-ups come from (Finance → Tally → Petty cash)")
    if source_ledger == wallet_ledger:
        raise ValueError("a top-up can't come from the wallet's own ledger")
    amount = paise(entry.get("amount"))
    if amount <= 0:
        raise ValueError("nothing to post (amount is zero)")
    envelope, v = _petty_voucher(company, PETTY_TOPUP, entry, mapping["contra_voucher_type"], narration, alter)
    _entry(v, wallet_ledger, amount, debit=True)
    _entry(v, source_ledger, amount, debit=False)
    _check_balanced([(amount, True), (amount, False)], "Petty cash top-up")
    return ET.tostring(envelope, encoding="unicode")
