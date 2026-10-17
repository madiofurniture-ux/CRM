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
        "debtor_group": name("debtor_group", False) or "Sundry Debtors",
    }
    return out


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


def _entry(parent, ledger: str, amount_p: int, *, debit: bool, party: bool = False, bills: list | None = None) -> None:
    node = ET.SubElement(parent, "ALLLEDGERENTRIES.LIST")
    ET.SubElement(node, "LEDGERNAME").text = ledger
    ET.SubElement(node, "ISDEEMEDPOSITIVE").text = "Yes" if debit else "No"
    ET.SubElement(node, "ISPARTYLEDGER").text = "Yes" if party else "No"
    signed = -abs(amount_p) if debit else abs(amount_p)
    ET.SubElement(node, "AMOUNT").text = rupees(signed)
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
