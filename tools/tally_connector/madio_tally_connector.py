"""MADIO Tally Connector: keeps the MADIO CRM refreshed from Tally.

Runs on the office computer where Tally (TallyPrime or Tally.ERP 9) is open.
By default it READS from Tally only:

  1. asks Tally (its XML server, normally http://localhost:9000) for stock
     items, Sundry Debtor and Sundry Creditor ledgers, and recent Sales,
     Receipt and Purchase vouchers;
  2. turns Tally's XML into plain records;
  3. posts them to the CRM over HTTPS with the company's connector key.

With push_to_tally = yes in the settings it also WRITES the vouchers a finance
user queued in the CRM (sales invoices, customer receipts and the customers'
ledgers): it collects them from the CRM, posts each to Tally, and tells the CRM
what Tally answered. Each carries a REMOTEID, so re-sending alters the same
voucher in Tally instead of adding a second one.

Nothing in the office network is opened to the internet: the connector only
makes outgoing calls. Standard library only (Python 3.9+), so the PC needs
nothing installed beyond Python.

    python madio_tally_connector.py --live      # always on: watches Tally every minute (what the installer sets up)
    python madio_tally_connector.py --once      # one refresh (use with Task Scheduler)
    python madio_tally_connector.py --loop      # refresh every N minutes until stopped
    python madio_tally_connector.py --check     # test Tally and CRM connections, send nothing

Live mode: every live_seconds it tells the CRM it is running and whether
Tally is open (the CRM shows Tally online / offline), sends anything queued
for Tally, and asks Tally for the company's alteration counters. When they
move (a voucher or master was entered or changed) it re-sends the last
live_days of vouchers plus ledgers and stock; every full_minutes, or when
someone presses "Refresh now" in the CRM, it re-sends days_back days.

Settings come from tally_connector.ini next to this file (see the example).
"""
from __future__ import annotations

import argparse
import codecs
import configparser
import json
import logging
import logging.handlers
import re
import socket
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

VERSION = "2.3"
HERE = Path(__file__).resolve().parent
BATCH = 500
ALL_KINDS = "stock_items,ledgers,sales_vouchers,receipts,vendor_ledgers,purchase_vouchers,cash_bank_ledgers,money_vouchers"
# The list every settings file had before wallets came from Tally: read as "everything", so an installed connector
# starts sending cash / bank ledgers and money vouchers once updated, without anyone editing tally_connector.ini.
OLD_DEFAULT_KINDS = "stock_items,ledgers,sales_vouchers,receipts,vendor_ledgers,purchase_vouchers"
log = logging.getLogger("madio-tally")


# ─────────────────────────────── settings ────────────────────────────────
def load_settings(path: Path) -> dict:
    cp = configparser.ConfigParser()
    if not path.exists():
        raise SystemExit(f"Settings file not found: {path}. Copy tally_connector.example.ini to "
                         f"tally_connector.ini and fill it in.")
    cp.read(path, encoding="utf-8")
    s = cp["connector"] if "connector" in cp else {}
    out = {
        "crm_url": str(s.get("crm_url", "")).rstrip("/"),
        "connector_key": str(s.get("connector_key", "")).strip(),
        "tally_url": str(s.get("tally_url", "http://localhost:9000")).rstrip("/"),
        "company": str(s.get("company", "")).strip(),
        "days_back": int(s.get("days_back", "45")),
        "interval_minutes": int(s.get("interval_minutes", "15")),
        "kinds": [k.strip() for k in str(ALL_KINDS if re.sub(r"\s", "", str(s.get("kinds", ""))) in ("", OLD_DEFAULT_KINDS)
                                         else s.get("kinds")).split(",") if k.strip()],
        "debtor_group": str(s.get("debtor_group", "Sundry Debtors")).strip(),
        "creditor_group": str(s.get("creditor_group", "Sundry Creditors")).strip(),
        # The groups whose ledgers are wallets: cash in hand and bank accounts (an overdraft account too, if used).
        "cash_groups": [g.strip() for g in str(s.get("cash_groups", "Cash-in-Hand,Bank Accounts,Bank OD A/c")).split(",")
                        if g.strip()],
        "live_seconds": max(30, int(s.get("live_seconds", "60"))),
        "live_days": max(1, int(s.get("live_days", "3"))),
        "full_minutes": max(5, int(s.get("full_minutes", "30"))),
        "lock_port": int(s.get("lock_port", "47931")),
        "push_to_tally": str(s.get("push_to_tally", "no")).strip().lower() in ("yes", "true", "1", "on"),
    }
    if not out["crm_url"].startswith("https://") and "localhost" not in out["crm_url"]:
        raise SystemExit("crm_url must be the CRM API address starting with https://")
    if not out["connector_key"].startswith("mtc_"):
        raise SystemExit("connector_key is missing. Generate one in the CRM: Finance → Tally → Connector key.")
    return out


# ─────────────────────────────── Tally side ──────────────────────────────
def _esc(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def collection_request(name: str, tdl_type: str, fetch: list[str], company: str = "",
                       child_of: str = "", filters: dict | None = None,
                       from_date: str = "", to_date: str = "") -> str:
    """An Export/Collection request with an inline TDL collection definition.
    Works on TallyPrime and Tally.ERP 9 (XML server enabled)."""
    statics = ["<SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>"]
    if company:
        statics.append(f"<SVCURRENTCOMPANY>{_esc(company)}</SVCURRENTCOMPANY>")
    if from_date:
        statics.append(f"<SVFROMDATE>{from_date}</SVFROMDATE>")
    if to_date:
        statics.append(f"<SVTODATE>{to_date}</SVTODATE>")
    parts = [f"<TYPE>{tdl_type}</TYPE>"]
    if child_of:
        parts.append(f"<CHILDOF>{_esc(child_of)}</CHILDOF><BELONGSTO>Yes</BELONGSTO>")
    parts.append(f"<FETCH>{', '.join(fetch)}</FETCH>")
    systems = ""
    if filters:
        parts.append(f"<FILTERS>{', '.join(filters)}</FILTERS>")
        systems = "".join(f'<SYSTEM TYPE="Formulae" NAME="{k}">{_esc(v)}</SYSTEM>' for k, v in filters.items())
    return (
        "<ENVELOPE><HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST>"
        f"<TYPE>Collection</TYPE><ID>{name}</ID></HEADER><BODY><DESC>"
        f"<STATICVARIABLES>{''.join(statics)}</STATICVARIABLES>"
        f'<TDL><TDLMESSAGE><COLLECTION NAME="{name}" ISMODIFY="No">{"".join(parts)}</COLLECTION>'
        f"{systems}</TDLMESSAGE></TDL></DESC></BODY></ENVELOPE>"
    )


def stock_items_request(company: str) -> str:
    return collection_request("MadioCrmStock", "StockItem", [
        "Name", "Parent", "BaseUnits", "ClosingBalance", "ClosingRate", "StandardPrice",
        "PartNo", "MailingName", "GSTDetails", "HSNDetails"], company)


def company_state_request() -> str:
    """The companies open in Tally with their alteration counters: AltMstId moves when a master (ledger, stock item)
    is created or changed, AltVchId when a voucher is. Cheap enough to ask every minute."""
    return collection_request("MadioCrmCompanies", "Company", ["Name", "AltMstId", "AltVchId"])


def ledgers_request(company: str, group: str) -> str:
    return collection_request("MadioCrmDebtors", "Ledger", [
        "Name", "Parent", "ClosingBalance", "Address", "LedStateName", "StateName", "PartyGSTIN",
        "LedgerPhone", "LedgerMobile", "Email", "LedGSTRegDetails"], company, child_of=group)


def vouchers_request(company: str, from_date: date, to_date: date) -> str:
    return collection_request("MadioCrmVouchers", "Voucher", [
        "GUID", "VoucherNumber", "Date", "VoucherTypeName", "PartyLedgerName", "PartyGSTIN",
        "PlaceOfSupply", "IsCancelled", "Narration", "Amount", "AllInventoryEntries", "AllLedgerEntries",
        "LedgerEntries", "InventoryEntries"], company,
        filters={"MadioSalesOrReceipt": "$$IsSales:$VoucherTypeName OR $$IsReceipt:$VoucherTypeName"},
        from_date=from_date.strftime("%Y%m%d"), to_date=to_date.strftime("%Y%m%d"))


def money_request(company: str, from_date: date, to_date: date) -> str:
    """Payment, Receipt and Contra vouchers with every ledger leg: what moves money in and out of cash and bank."""
    return collection_request("MadioCrmMoney", "Voucher", [
        "GUID", "VoucherNumber", "Date", "VoucherTypeName", "PartyLedgerName", "IsCancelled", "Narration", "Amount",
        "AllLedgerEntries", "LedgerEntries"], company,
        filters={"MadioMoney": "$$IsPayment:$VoucherTypeName OR $$IsReceipt:$VoucherTypeName OR $$IsContra:$VoucherTypeName"},
        from_date=from_date.strftime("%Y%m%d"), to_date=to_date.strftime("%Y%m%d"))


def parse_money(root: ET.Element) -> list[dict]:
    """Each money voucher with all its legs: amount = the debit (positive = into that ledger). Tally's XML writes a
    debit as a negative amount, so the sign is turned round here."""
    out = []
    for v in _all(root, "VOUCHER"):
        entries = []
        for e in _all(v, "ALLLEDGERENTRIES.LIST") or _all(v, "LEDGERENTRIES.LIST"):
            name = _direct(e, "LEDGERNAME")
            if not name:
                continue
            entries.append({"ledger": name, "amount": -_num(_direct(e, "AMOUNT")),
                            "bill_refs": [{"name": _direct(b, "NAME")} for b in _all(e, "BILLALLOCATIONS.LIST")
                                          if _direct(b, "NAME") and _direct(b, "BILLTYPE").lower() != "on account"]})
        out.append({"guid": _direct(v, "GUID"), "voucher_no": _direct(v, "VOUCHERNUMBER"), "date": _direct(v, "DATE"),
                    "voucher_type": (v.get("VCHTYPE") or _direct(v, "VOUCHERTYPENAME")).strip(),
                    "remote_id": (v.get("REMOTEID") or _direct(v, "REMOTEID")).strip(),
                    "cancelled": _tally_bool(_direct(v, "ISCANCELLED")), "narration": _direct(v, "NARRATION"),
                    "entries": entries})
    return out


def purchases_request(company: str, from_date: date, to_date: date) -> str:
    return collection_request("MadioCrmPurchases", "Voucher", [
        "GUID", "VoucherNumber", "Date", "VoucherTypeName", "PartyLedgerName", "PartyGSTIN", "Reference",
        "ReferenceDate", "IsCancelled", "Narration", "Amount", "AllInventoryEntries", "AllLedgerEntries",
        "LedgerEntries", "InventoryEntries"], company,
        filters={"MadioPurchase": "$$IsPurchase:$VoucherTypeName"},
        from_date=from_date.strftime("%Y%m%d"), to_date=to_date.strftime("%Y%m%d"))


_BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_NON_XML = re.compile("[\ufffe\uffff\ud800-\udfff]")
# A numeric character reference (&#4; &#x1F; &#55357;): kept only when it names a character XML allows.
_NUM_REF = re.compile(r"&#(x[0-9a-fA-F]+|\d+);")
# An "&" that doesn't start an entity (a company called "M&M" in a narration, typed straight into Tally).
_BARE_AMP = re.compile(r"&(?!(?:#\d+|#x[0-9a-fA-F]+|[A-Za-z][\w.-]*);)")


def _xml_char_ok(code: int) -> bool:
    return code in (0x9, 0xA, 0xD) or 0x20 <= code <= 0xD7FF or 0xE000 <= code <= 0xFFFD or 0x10000 <= code <= 0x10FFFF


def _keep_ref(m: re.Match) -> str:
    ref = m.group(1)
    try:
        code = int(ref[1:], 16) if ref[0] in "xX" else int(ref)
    except ValueError:
        return ""
    return m.group(0) if _xml_char_ok(code) else ""


def decode_tally(raw: bytes) -> str:
    """Tally answers in UTF-8, or UTF-16 (with or without a byte-order mark), depending on its version and settings.
    Read UTF-16 as UTF-16: taken as UTF-8 it reads as text with a nothing between every letter."""
    if raw.startswith(codecs.BOM_UTF8):
        return raw[len(codecs.BOM_UTF8):].decode("utf-8", "replace")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", "replace")
    head = raw[:200]
    if len(head) >= 4 and head.count(b"\x00") >= len(head) // 3:     # UTF-16 without a byte-order mark
        odd_nuls = head[1::2].count(b"\x00")
        return raw.decode("utf-16-le" if odd_nuls >= head[0::2].count(b"\x00") else "utf-16-be", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")                         # Windows text from an older Tally


def clean_xml(text: str) -> str:
    """Make Tally's answer readable XML: drop anything before the first tag and after the last one (a byte-order mark,
    stray bytes), control characters, references to characters XML doesn't allow (&#4;, half an emoji), characters
    XML doesn't allow, and escape a bare "&"."""
    start, end = text.find("<"), text.rfind(">")
    if start >= 0 and end > start:
        text = text[start:end + 1]
    return _BARE_AMP.sub("&amp;", _NON_XML.sub("", _BAD_CHARS.sub("", _NUM_REF.sub(_keep_ref, text))))


def ask_tally(tally_url: str, body: str, timeout: int = 120) -> ET.Element:
    req = urllib.request.Request(tally_url, data=body.encode("utf-8"), method="POST",
                                 headers={"Content-Type": "text/xml; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    what = (re.search(r"<ID>([^<]+)</ID>", body) or [None, "Tally"])[1]
    cleaned = clean_xml(decode_tally(raw))
    if "<" not in cleaned:
        # Not XML at all: an empty answer, or a message such as "Unknown Request" (company closed, Tally busy).
        said = " ".join(cleaned.split())[:120]
        raise RuntimeError(f"{what}: Tally sent back " + (f"text instead of XML: {said!r}" if said else "nothing")
                           + " (is the company open, and nothing else running in Tally?)")
    try:
        root = ET.fromstring(cleaned)
    except ET.ParseError as e:
        # Say which request and show the bad spot, so it can be found in Tally (a ledger or voucher with odd text).
        line, col = getattr(e, "position", (1, 0))
        row = cleaned.splitlines()[line - 1] if cleaned.splitlines() else ""
        raise RuntimeError(f"{what}: Tally's answer isn't readable at line {line}, column {col}: "
                           f"{row[max(0, col - 40):col + 40]!r}") from None
    err = root.find(".//LINEERROR")
    if err is not None and (err.text or "").strip():
        raise RuntimeError(f"{what}: Tally said: {err.text.strip()}")
    return root


# ─────────────────────────────── parsing ─────────────────────────────────
def _t(el: ET.Element | None, *paths: str) -> str:
    """First non-empty text among child paths (case-insensitive tag match)."""
    if el is None:
        return ""
    for p in paths:
        for child in el.iter():
            if child.tag.upper() == p.upper() and (child.text or "").strip():
                return child.text.strip()
    return ""


def _direct(el: ET.Element, tag: str) -> str:
    for child in el:
        if child.tag.upper() == tag.upper():
            return (child.text or "").strip()
    return ""


def _num(text: str) -> float:
    m = re.search(r"-?[\d,]*\.?\d+", str(text or "").replace(" ", ""))
    if not m:
        return 0.0
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return 0.0


def _all(el: ET.Element, tag: str) -> list[ET.Element]:
    return [c for c in el.iter() if c.tag.upper() == tag.upper()]


def _gst_rate(el: ET.Element) -> str:
    """IGST rate on the item, read from its GST details (TallyPrime layouts vary)."""
    for rd in _all(el, "RATEDETAILS.LIST"):
        head = _t(rd, "GSTRATEDUTYHEAD").upper()
        if head in ("IGST", "INTEGRATED TAX"):
            rate = _t(rd, "GSTRATE")
            if rate:
                return rate
    return _t(el, "IGSTRATE", "GSTRATE")


def parse_stock_items(root: ET.Element) -> list[dict]:
    out = []
    for item in _all(root, "STOCKITEM"):
        name = item.get("NAME") or _direct(item, "NAME")
        if not name:
            continue
        out.append({
            "name": name, "group": _direct(item, "PARENT"), "unit": _direct(item, "BASEUNITS"),
            "part_no": _t(item, "PARTNO", "PARTNUMBER"),
            "closing_qty": _num(_direct(item, "CLOSINGBALANCE")),
            "rate": _num(_direct(item, "CLOSINGRATE")) or _num(_t(item, "STANDARDPRICE", "RATE")),
            "hsn": _t(item, "HSNCODE", "HSN"), "gst_pct": _gst_rate(item),
        })
    return out


def parse_ledgers(root: ET.Element) -> list[dict]:
    out = []
    for led in _all(root, "LEDGER"):
        name = led.get("NAME") or _direct(led, "NAME")
        if not name:
            continue
        address = ", ".join(a.text.strip() for a in _all(led, "ADDRESS") if (a.text or "").strip())
        out.append({
            "name": name, "group": _direct(led, "PARENT"),
            # Tally XML writes debit balances as negative; a debtor who owes us
            # is a debit, so flip the sign: positive = receivable.
            "closing_balance": -_num(_direct(led, "CLOSINGBALANCE")),
            "address": address, "state": _t(led, "LEDSTATENAME", "STATENAME"),
            "gstin": _t(led, "PARTYGSTIN", "GSTIN"),
            "phone": _t(led, "LEDGERMOBILE", "LEDGERPHONE"), "email": _t(led, "EMAIL"),
        })
    return out


def parse_companies(root: ET.Element) -> list[dict]:
    out = []
    for c in _all(root, "COMPANY"):
        name = c.get("NAME") or _direct(c, "NAME")
        if name:
            out.append({"name": name, "alt_mst": _direct(c, "ALTMSTID"), "alt_vch": _direct(c, "ALTVCHID")})
    return out


def _tally_bool(text: str) -> bool:
    return str(text or "").strip().lower() in ("yes", "true", "1")


def parse_vouchers(root: ET.Element, debtor_names: set | None = None) -> tuple[list[dict], list[dict]]:
    """(sales vouchers, receipts) from one voucher export."""
    sales, receipts = [], []
    for v in _all(root, "VOUCHER"):
        guid = _direct(v, "GUID")
        vtype = (v.get("VCHTYPE") or _direct(v, "VOUCHERTYPENAME")).strip()
        party = _direct(v, "PARTYLEDGERNAME")
        base = {"guid": guid, "voucher_no": _direct(v, "VOUCHERNUMBER"), "date": _direct(v, "DATE"),
                "remote_id": (v.get("REMOTEID") or _direct(v, "REMOTEID")).strip(),
                "party": party, "cancelled": _tally_bool(_direct(v, "ISCANCELLED")),
                "narration": _direct(v, "NARRATION")}
        # Exports carry ALL… lists, older ones the plain lists; never both, or taxes double.
        ledger_entries = _all(v, "ALLLEDGERENTRIES.LIST") or _all(v, "LEDGERENTRIES.LIST")
        if "receipt" in vtype.lower():
            party_entry = next((e for e in ledger_entries if _direct(e, "LEDGERNAME") == party), None)
            amount = abs(_num(_direct(party_entry, "AMOUNT"))) if party_entry is not None else abs(_num(_direct(v, "AMOUNT")))
            refs = [{"name": _direct(b, "NAME"), "amount": abs(_num(_direct(b, "AMOUNT")))}
                    for b in (_all(party_entry, "BILLALLOCATIONS.LIST") if party_entry is not None else [])
                    if _direct(b, "BILLTYPE").lower() != "on account" and _direct(b, "NAME")]
            mode = next((_direct(e, "LEDGERNAME") for e in ledger_entries if _direct(e, "LEDGERNAME") != party), "")
            receipts.append({**base, "amount": amount, "bill_refs": refs, "mode": mode})
            continue
        sales.append({**base, **_trade(v, ledger_entries, party),
                      "place_of_supply": _direct(v, "PLACEOFSUPPLY")})
    return sales, receipts


def _trade(v: ET.Element, ledger_entries: list, party: str) -> dict:
    """Item lines, GST split and totals of a sales or purchase voucher."""
    lines = []
    for ie in _all(v, "ALLINVENTORYENTRIES.LIST") or _all(v, "INVENTORYENTRIES.LIST"):
        lines.append({"item": _direct(ie, "STOCKITEMNAME"),
                      "qty": _num(_direct(ie, "BILLEDQTY") or _direct(ie, "ACTUALQTY")),
                      "rate": _num(_direct(ie, "RATE")), "amount": abs(_num(_direct(ie, "AMOUNT"))),
                      "unit": re.sub(r"[\d.,\-\s]", "", _direct(ie, "BILLEDQTY")),
                      "hsn": _t(ie, "HSNCODE"), "gst_pct": _t(ie, "IGSTRATE", "GSTRATE")})
    taxes = {"cgst": 0.0, "sgst": 0.0, "igst": 0.0}
    total = 0.0
    for e in ledger_entries:
        name, amt = _direct(e, "LEDGERNAME"), abs(_num(_direct(e, "AMOUNT")))
        low = name.lower()
        if name == party:
            total = amt
        elif "cgst" in low or "central tax" in low:
            taxes["cgst"] += amt
        elif "sgst" in low or "utgst" in low or "state tax" in low:
            taxes["sgst"] += amt
        elif "igst" in low or "integrated tax" in low:
            taxes["igst"] += amt
    if not total:
        total = abs(_num(_direct(v, "AMOUNT")))
    subtotal = sum(l["amount"] for l in lines) or round(total - sum(taxes.values()), 2)
    return {"party_gstin": _direct(v, "PARTYGSTIN"), "lines": lines, "subtotal": round(subtotal, 2),
            **{k: round(x, 2) for k, x in taxes.items()}, "total": round(total, 2)}


def parse_purchases(root: ET.Element) -> list[dict]:
    """Purchase vouchers (one export filtered to purchase types): supplier, their bill number (Reference), lines, GST."""
    out = []
    for v in _all(root, "VOUCHER"):
        party = _direct(v, "PARTYLEDGERNAME")
        ledger_entries = _all(v, "ALLLEDGERENTRIES.LIST") or _all(v, "LEDGERENTRIES.LIST")
        out.append({"guid": _direct(v, "GUID"), "voucher_no": _direct(v, "VOUCHERNUMBER"), "date": _direct(v, "DATE"),
                    "voucher_type": (v.get("VCHTYPE") or _direct(v, "VOUCHERTYPENAME")).strip(), "party": party,
                    "reference": _direct(v, "REFERENCE"), "reference_date": _direct(v, "REFERENCEDATE"),
                    "cancelled": _tally_bool(_direct(v, "ISCANCELLED")), "narration": _direct(v, "NARRATION"),
                    # A purchase bill the CRM itself sent (outbox kind purchase_bill) is recognised by it, not doubled.
                    "remote_id": (v.get("REMOTEID") or _direct(v, "REMOTEID")).strip(),
                    **_trade(v, ledger_entries, party)})
    return out


# ─────────────────────────────── CRM side ────────────────────────────────
def send(settings: dict, kind: str, items: list[dict]) -> list[dict]:
    results = []
    for i in range(0, len(items), BATCH) or [0]:
        chunk = items[i:i + BATCH]
        body = json.dumps({"kind": kind, "items": chunk, "company": settings["company"]}).encode("utf-8")
        req = urllib.request.Request(f"{settings['crm_url']}/api/tally/ingest", data=body, method="POST",
                                     headers={"Content-Type": "application/json",
                                              "X-Tally-Key": settings["connector_key"],
                                              "User-Agent": "MADIO-Tally-Connector/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                results.append(json.loads(resp.read().decode("utf-8")))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            raise RuntimeError(f"CRM refused {kind} ({e.code}): {detail}")
    return results


def _crm(settings: dict, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{settings['crm_url']}/api{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json", "X-Tally-Key": settings["connector_key"],
                                          "User-Agent": "MADIO-Tally-Connector/1.1"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8") or "{}")


def heartbeat(settings: dict, state: dict, last_sync: dict) -> dict:
    """Tell the CRM the connector is running and whether Tally is open. The answer says whether someone asked for a
    refresh now."""
    tally_state = {k: state.get(k) for k in ("ok", "error", "company", "companies")}
    return _crm(settings, "POST", "/tally/heartbeat", {
        "mode": "live", "version": VERSION, "host": socket.gethostname()[:60],
        "interval_s": settings["live_seconds"], "tally": tally_state, "last_sync": last_sync})


def tally_state(settings: dict) -> dict:
    """Is Tally open with our company loaded? Plus that company's alteration counters."""
    try:
        companies = parse_companies(ask_tally(settings["tally_url"], company_state_request(), timeout=20))
    except (urllib.error.URLError, ConnectionError, TimeoutError, socket.timeout):
        return {"ok": False, "error": f"Tally is closed, or its XML server is off ({settings['tally_url']})"}
    except Exception as e:
        return {"ok": False, "error": f"Tally did not answer properly ({settings['tally_url']}): {e}"}
    names = [c["name"] for c in companies]
    want = settings["company"].strip().lower()
    pick = next((c for c in companies if c["name"].strip().lower() == want), None) if want else \
        (companies[0] if companies else None)
    if not pick:
        return {"ok": False, "companies": names,
                "error": (f"Company '{settings['company']}' is not open in Tally" if want else "No company open in Tally")
                + (f" (open: {', '.join(names)})" if names else "")}
    return {"ok": True, "company": pick["name"], "companies": names, "alt_mst": pick["alt_mst"], "alt_vch": pick["alt_vch"]}


def tally_import_reply(body: str) -> tuple[bool, str]:
    """(accepted, message) from Tally's answer to an import: CREATED or ALTERED above zero, and no LINEERROR."""
    try:
        root = ET.fromstring(clean_xml(body))
    except ET.ParseError:
        return False, f"Unreadable reply from Tally: {body[:200]}"
    err = root.find(".//LINEERROR")
    if err is not None and (err.text or "").strip():
        return False, err.text.strip()
    for tag in ("CREATED", "ALTERED"):
        node = root.find(f".//{tag}")
        try:
            if node is not None and int((node.text or "0").strip()) > 0:
                return True, tag.title()
        except ValueError:
            pass
    return False, f"Tally imported nothing: {body[:200]}"


def push_outbox(settings: dict) -> dict:
    """Post the CRM's queued vouchers to Tally and report each result back. Ledgers come first (Tally cannot post an
    invoice to a customer it does not know)."""
    done = {"sent": 0, "failed": 0}
    items = _crm(settings, "GET", "/tally/outbox?limit=100").get("items") or []
    for it in items:
        try:
            req = urllib.request.Request(settings["tally_url"], data=it["xml"].encode("utf-8"), method="POST",
                                         headers={"Content-Type": "text/xml; charset=utf-8"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                accepted, message = tally_import_reply(resp.read().decode("utf-8", "replace"))
        except Exception as e:                      # Tally closed or busy: report it, the CRM keeps the item to retry
            accepted, message = False, f"Could not reach Tally: {e}"
        _crm(settings, "POST", f"/tally/outbox/{it['id']}/result", {"accepted": accepted, "message": message})
        done["sent" if accepted else "failed"] += 1
        log.info("%s %s %s: %s", "Sent" if accepted else "FAILED", it.get("kind"), it.get("ref"), message)
    return done


def refresh(settings: dict, days: int | None = None, push: bool = True) -> dict:
    """Read Tally and send what the settings' kinds name. `days` = how far back vouchers go (default days_back)."""
    company, url = settings["company"], settings["tally_url"]
    summary: dict = {}
    if push and settings.get("push_to_tally"):
        summary["pushed"] = push_outbox(settings)   # before reading back, so this run's own vouchers are recognised
    kinds = settings["kinds"]
    today = date.today()
    since = today - timedelta(days=days or settings["days_back"])
    failed: dict = {}

    def step(name: str, fn) -> None:
        """One kind at a time: a kind Tally can't answer is reported, and the others still come across."""
        try:
            fn()
        except Exception as e:
            log.error("%s failed: %s", name, e)
            failed[name] = str(e)[:200]

    if "stock_items" in kinds:
        step("stock_items", lambda: summary.__setitem__(
            "stock_items", send(settings, "stock_items", parse_stock_items(ask_tally(url, stock_items_request(company))))))
    if "ledgers" in kinds:
        step("ledgers", lambda: summary.__setitem__("ledgers", send(settings, "ledgers", parse_ledgers(
            ask_tally(url, ledgers_request(company, settings["debtor_group"]))))))
    if "vendor_ledgers" in kinds:
        step("vendor_ledgers", lambda: summary.__setitem__("vendor_ledgers", send(settings, "vendor_ledgers", parse_ledgers(
            ask_tally(url, ledgers_request(company, settings["creditor_group"]))))))
    if "sales_vouchers" in kinds or "receipts" in kinds:
        def vouchers():
            sales, receipts = parse_vouchers(ask_tally(url, vouchers_request(company, since, today)))
            if "sales_vouchers" in kinds:
                summary["sales_vouchers"] = send(settings, "sales_vouchers", sales)
            if "receipts" in kinds:
                summary["receipts"] = send(settings, "receipts", receipts)
        step("sales_vouchers", vouchers)
    if "purchase_vouchers" in kinds:
        step("purchase_vouchers", lambda: summary.__setitem__("purchase_vouchers", send(
            settings, "purchase_vouchers", parse_purchases(ask_tally(url, purchases_request(company, since, today))))))
    if "cash_bank_ledgers" in kinds:
        def books():
            rows = []
            for group in settings.get("cash_groups") or []:
                rows += parse_ledgers(ask_tally(url, ledgers_request(company, group)))
            summary["cash_bank_ledgers"] = send(settings, "cash_bank_ledgers", rows)
        step("cash_bank_ledgers", books)
    if "money_vouchers" in kinds:
        step("money_vouchers", lambda: summary.__setitem__("money_vouchers", send(
            settings, "money_vouchers", parse_money(ask_tally(url, money_request(company, since, today))))))
    if failed:
        summary["failed"] = failed
    return summary


def log_summary(summary: dict) -> None:
    for kind, results in summary.items():
        if kind == "pushed":
            log.info("To Tally: %s sent, %s failed", results.get("sent"), results.get("failed"))
            continue
        if kind == "failed":
            for name, err in results.items():
                log.warning("%s not read from Tally: %s", name, err)
            continue
        for r in results:
            log.info("%s: %s new, %s updated, %s skipped, %s errors", kind, r.get("created"),
                     r.get("updated"), r.get("skipped"), r.get("error_count"))
            for err in r.get("errors") or []:
                log.warning("%s: %s", kind, err)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def single_instance(port: int):
    """A socket on localhost held for the life of the process: a second copy (Startup + a manual start) exits."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
    except OSError:
        sock.close()
        return None
    return sock


def live(settings: dict, max_cycles: int | None = None, sleep=time.sleep) -> int:
    """Always-on mode. See the module docstring."""
    lock = single_instance(settings["lock_port"])
    if lock is None:
        log.info("Another copy of the connector is already running; this one exits.")
        return 0
    log.info("MADIO Tally Connector %s live: every %ss, recent %s day(s), full refresh every %s min",
             VERSION, settings["live_seconds"], settings["live_days"], settings["full_minutes"])
    last_ids, last_full, last_try, last_sync = None, 0.0, 0.0, {}
    cycles = 0
    try:
        while max_cycles is None or cycles < max_cycles:
            cycles += 1
            started = time.time()
            state = tally_state(settings)
            try:
                reply = heartbeat(settings, state, last_sync)
            except Exception as e:                       # CRM asleep or offline: keep watching Tally
                log.warning("CRM not reachable for the heartbeat: %s", e)
                reply = {}
            if state["ok"]:
                if settings.get("push_to_tally"):
                    try:
                        pushed = push_outbox(settings)
                        if pushed["sent"] or pushed["failed"]:
                            log_summary({"pushed": pushed})
                    except Exception as e:
                        log.warning("Sending to Tally failed: %s", e)
                ids = (state.get("alt_mst") or "", state.get("alt_vch") or "")
                full_due = reply.get("sync_now") or started - last_full >= settings["full_minutes"] * 60
                if any(ids):
                    changed = ids != last_ids
                else:                                     # Tally didn't give counters: look every 5 minutes
                    changed = started - last_try >= 300
                if full_due or changed:
                    what = "full" if full_due else "changes"
                    last_try = started
                    try:
                        summary = refresh(settings, days=None if full_due else settings["live_days"], push=False)
                        log_summary(summary)
                        failed = summary.get("failed") or {}
                        last_sync = {"at": _now_iso(), "ok": not failed, "what": what}
                        if failed:                       # the rest came across; say which kind didn't, and why
                            last_sync["error"] = "; ".join(f"{k}: {v}" for k, v in failed.items())[:300]
                        last_ids = ids
                        if full_due:
                            last_full = started
                    except Exception as e:
                        log.error("Refresh failed: %s", e)
                        last_sync = {"at": _now_iso(), "ok": False, "what": what, "error": str(e)[:300]}
                    try:
                        heartbeat(settings, state, last_sync)    # so the CRM shows the result straight away
                    except Exception:
                        pass
            elif state.get("error"):
                log.info("Waiting for Tally: %s", state["error"])
            if max_cycles is not None and cycles >= max_cycles:
                break
            sleep(max(5.0, settings["live_seconds"] - (time.time() - started)))
    finally:
        lock.close()
    return 0


def check(settings: dict) -> int:
    ok = True
    try:
        root = ask_tally(settings["tally_url"], stock_items_request(settings["company"]), timeout=30)
        log.info("Tally OK: %d stock items visible", len(parse_stock_items(root)))
    except Exception as e:
        ok = False
        log.error("Cannot read Tally at %s: %s. Is Tally open, with the company loaded and "
                  "the XML server (port) enabled?", settings["tally_url"], e)
    try:
        res = send({**settings}, "ledgers", [])
        log.info("CRM OK: key accepted (%s)", res[0].get("at", ""))
    except Exception as e:
        ok = False
        log.error("Cannot reach the CRM: %s", e)
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Refresh the MADIO CRM from Tally.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="one refresh, then exit (default)")
    mode.add_argument("--live", action="store_true", help="always on: watch Tally every live_seconds")
    mode.add_argument("--loop", action="store_true", help="refresh every interval_minutes until stopped")
    mode.add_argument("--check", action="store_true", help="test Tally and CRM connections only")
    ap.add_argument("--config", default=str(HERE / "tally_connector.ini"))
    args = ap.parse_args(argv)
    handlers: list = [logging.handlers.RotatingFileHandler(HERE / "tally_connector.log", maxBytes=1_000_000,
                                                           backupCount=3, encoding="utf-8")]
    if sys.stdout is not None:                       # pythonw (the installed, windowless copy) has no console
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    settings = load_settings(Path(args.config))
    if args.check:
        return check(settings)
    if args.live:
        return live(settings)
    while True:
        try:
            log_summary(refresh(settings))
            status = 0
        except Exception as e:
            log.error("Refresh failed: %s", e)
            status = 1
        if not args.loop:
            return status
        time.sleep(max(1, settings["interval_minutes"]) * 60)


if __name__ == "__main__":
    sys.exit(main())
