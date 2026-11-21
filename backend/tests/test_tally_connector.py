"""The office-PC connector (tools/tally_connector): request building, parsing
Tally's XML export, and a full refresh from a fake Tally into the CRM ingest."""
import asyncio
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools" / "tally_connector"))

import madio_tally_connector as tc  # noqa: E402
import server  # noqa: E402

STOCK_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<STOCKITEM NAME="Wardrobe 3 Door &amp; Loft"><PARENT>Furniture</PARENT><BASEUNITS>Nos</BASEUNITS>
 <CLOSINGBALANCE> 7 Nos</CLOSINGBALANCE><CLOSINGRATE>48000.00/Nos</CLOSINGRATE>
 <GSTDETAILS.LIST><HSNCODE>9403</HSNCODE><STATEWISEDETAILS.LIST><RATEDETAILS.LIST>
   <GSTRATEDUTYHEAD>CGST</GSTRATEDUTYHEAD><GSTRATE>9</GSTRATE></RATEDETAILS.LIST><RATEDETAILS.LIST>
   <GSTRATEDUTYHEAD>IGST</GSTRATEDUTYHEAD><GSTRATE>18</GSTRATE></RATEDETAILS.LIST></STATEWISEDETAILS.LIST></GSTDETAILS.LIST>
</STOCKITEM>
<STOCKITEM NAME="Teak Chair"><BASEUNITS>Nos</BASEUNITS><CLOSINGBALANCE>-2 Nos</CLOSINGBALANCE>&#4;
 <PARTNO>CH-9</PARTNO></STOCKITEM>
</COLLECTION></DATA></BODY></ENVELOPE>"""

LEDGER_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<LEDGER NAME="Anita Rao"><PARENT>Sundry Debtors</PARENT><CLOSINGBALANCE>-18000.00</CLOSINGBALANCE>
 <ADDRESS.LIST><ADDRESS>Plot 4, Kondapur</ADDRESS><ADDRESS>Hyderabad</ADDRESS></ADDRESS.LIST>
 <LEDSTATENAME>Telangana</LEDSTATENAME><PARTYGSTIN>36AAAPA1234A1Z5</PARTYGSTIN><LEDGERMOBILE>9876543210</LEDGERMOBILE>
</LEDGER></COLLECTION></DATA></BODY></ENVELOPE>"""

VOUCHER_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<VOUCHER VCHTYPE="Sales"><GUID>g-1</GUID><VOUCHERNUMBER>MF/101</VOUCHERNUMBER><DATE>20261001</DATE>
 <PARTYLEDGERNAME>Anita Rao</PARTYLEDGERNAME><PARTYGSTIN>36AAAPA1234A1Z5</PARTYGSTIN><ISCANCELLED>No</ISCANCELLED>
 <ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>Wardrobe 3 Door &amp; Loft</STOCKITEMNAME><RATE>50000.00/Nos</RATE>
   <BILLEDQTY> 2 Nos</BILLEDQTY><AMOUNT>100000.00</AMOUNT></ALLINVENTORYENTRIES.LIST>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Anita Rao</LEDGERNAME><AMOUNT>-118000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Output CGST 9%</LEDGERNAME><AMOUNT>9000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Output SGST 9%</LEDGERNAME><AMOUNT>9000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
</VOUCHER>
<VOUCHER VCHTYPE="Receipt"><GUID>r-1</GUID><VOUCHERNUMBER>R/7</VOUCHERNUMBER><DATE>20261002</DATE>
 <PARTYLEDGERNAME>Anita Rao</PARTYLEDGERNAME><ISCANCELLED>No</ISCANCELLED>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Anita Rao</LEDGERNAME><AMOUNT>100000.00</AMOUNT>
   <BILLALLOCATIONS.LIST><NAME>MF/101</NAME><BILLTYPE>Agst Ref</BILLTYPE><AMOUNT>90000.00</AMOUNT></BILLALLOCATIONS.LIST>
   <BILLALLOCATIONS.LIST><NAME>adv</NAME><BILLTYPE>On Account</BILLTYPE><AMOUNT>10000.00</AMOUNT></BILLALLOCATIONS.LIST>
 </ALLLEDGERENTRIES.LIST>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>HDFC Bank</LEDGERNAME><AMOUNT>-100000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
</VOUCHER></COLLECTION></DATA></BODY></ENVELOPE>"""


def _root(xml):
    return ET.fromstring(tc.clean_xml(xml))


def test_requests_are_well_formed_xml_with_company_and_dates():
    from datetime import date
    for body in (tc.stock_items_request("MADIO & Co"), tc.ledgers_request("", "Sundry Debtors"),
                 tc.vouchers_request("MADIO", date(2026, 9, 1), date(2026, 10, 2))):
        ET.fromstring(body)
    v = tc.vouchers_request("MADIO", date(2026, 9, 1), date(2026, 10, 2))
    assert "<SVFROMDATE>20260901</SVFROMDATE>" in v and "$$IsReceipt:$VoucherTypeName" in v
    assert "<SVCURRENTCOMPANY>MADIO &amp; Co</SVCURRENTCOMPANY>" in tc.stock_items_request("MADIO & Co")


def test_parse_stock_items():
    items = tc.parse_stock_items(_root(STOCK_XML))
    assert items[0] == {"name": "Wardrobe 3 Door & Loft", "group": "Furniture", "unit": "Nos", "part_no": "",
                        "closing_qty": 7.0, "rate": 48000.0, "hsn": "9403", "gst_pct": "18"}
    assert (items[1]["part_no"], items[1]["closing_qty"]) == ("CH-9", -2.0)


def test_parse_ledgers_flips_tally_debit_sign():
    led = tc.parse_ledgers(_root(LEDGER_XML))[0]
    assert (led["closing_balance"], led["address"], led["gstin"], led["phone"]) == \
           (18000.0, "Plot 4, Kondapur, Hyderabad", "36AAAPA1234A1Z5", "9876543210")


def test_parse_vouchers():
    sales, receipts = tc.parse_vouchers(_root(VOUCHER_XML))
    s = sales[0]
    assert (s["voucher_no"], s["total"], s["cgst"], s["sgst"], s["igst"], s["subtotal"]) == \
           ("MF/101", 118000.0, 9000.0, 9000.0, 0.0, 100000.0)
    assert s["lines"][0]["qty"] == 2.0 and s["lines"][0]["rate"] == 50000.0
    r = receipts[0]
    assert (r["amount"], r["mode"], r["bill_refs"]) == (100000.0, "HDFC Bank", [{"name": "MF/101", "amount": 90000.0}])


def test_full_refresh_from_fake_tally_into_the_crm(monkeypatch):
    db = AsyncMongoMockClient()["connector_e2e"]
    monkeypatch.setattr(server, "db", db)
    admin = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
    key = asyncio.run(server.tally_connector_key_create(user=admin))["key"]
    answers = {"MadioCrmStock": STOCK_XML, "MadioCrmDebtors": LEDGER_XML, "MadioCrmVouchers": VOUCHER_XML}
    monkeypatch.setattr(tc, "ask_tally", lambda url, body, timeout=120: _root(
        next(x for k, x in answers.items() if f"<ID>{k}</ID>" in body)))

    def send(settings, kind, items):
        return [asyncio.run(server.tally_ingest({"kind": kind, "items": items}, x_tally_key=settings["connector_key"]))]
    monkeypatch.setattr(tc, "send", send)
    settings = {"crm_url": "https://x", "connector_key": key, "tally_url": "http://localhost:9000", "company": "",
                "days_back": 45, "kinds": ["stock_items", "ledgers", "sales_vouchers", "receipts"],
                "debtor_group": "Sundry Debtors"}
    out = tc.refresh(settings)
    assert {k: v[0]["created"] for k, v in out.items()} == \
           {"stock_items": 2, "ledgers": 1, "sales_vouchers": 1, "receipts": 2}

    async def check():
        inv = await db.invoices.find_one({"tally_guid": "g-1"})
        cust = await db.customers.find_one({"tally_ledger_name": "Anita Rao"})
        item = await db.inventory.find_one({"tally_name": "Wardrobe 3 Door & Loft"})
        return inv, cust, item
    inv, cust, item = asyncio.run(check())
    assert (inv["paid"], inv["balance"], inv["customer_id"]) == (90000, 28000, cust["id"])
    assert inv["line_items"][0]["sku"] == item["sku"]
    assert (cust["tally_outstanding"], item["tally_qty"], item["qty"]) == (18000, 7, 0)
    # A second refresh changes nothing.
    again = tc.refresh(settings)
    assert all(v[0]["created"] == 0 for v in again.values())


def test_settings_validation(tmp_path):
    p = tmp_path / "c.ini"
    p.write_text("[connector]\ncrm_url = http://evil.example\nconnector_key = mtc_x\n")
    with pytest.raises(SystemExit, match="https"):
        tc.load_settings(p)
    p.write_text("[connector]\ncrm_url = https://madio-crm-api.onrender.com\nconnector_key = \n")
    with pytest.raises(SystemExit, match="connector_key"):
        tc.load_settings(p)


def test_tally_answers_with_odd_text_are_still_read():
    raw = '﻿<ENVELOPE><LEDGER NAME="ZZ M&M Traders"><NAME>ZZ M&M Traders</NAME><PARENT>Sundry Debtors</PARENT>' \
          '<CLOSINGBALANCE>-100.00</CLOSINGBALANCE><ADDRESS>Plot 4\x04 &#4; Kondapur￾</ADDRESS></LEDGER></ENVELOPE>'
    led = tc.parse_ledgers(ET.fromstring(tc.clean_xml(raw)))[0]
    assert led["name"] == "ZZ M&M Traders" and led["closing_balance"] == 100.0 and "Kondapur" in led["address"]
    assert tc.clean_xml("&amp; &lt; &#8377; &#x20B9;") == "&amp; &lt; &#8377; &#x20B9;"         # real entities kept


def test_an_unreadable_answer_names_the_request_and_the_spot(monkeypatch):
    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"<ENVELOPE><VOUCHER><NARRATION>ok</NARRATION><BAD <<</VOUCHER></ENVELOPE>"
    monkeypatch.setattr(tc.urllib.request, "urlopen", lambda req, timeout=120: Resp())
    with pytest.raises(RuntimeError, match=r"MadioCrmVouchers: Tally's answer isn't readable at line 1, column \d+"):
        tc.ask_tally("http://localhost:9000", "<ENVELOPE><HEADER><ID>MadioCrmVouchers</ID></HEADER></ENVELOPE>")


def test_one_kind_failing_does_not_stop_the_others(monkeypatch):
    def ask(url, body, timeout=120):
        if "<ID>MadioCrmVouchers</ID>" in body:
            raise RuntimeError("MadioCrmVouchers: Tally's answer isn't readable at line 1, column 9")
        return _root(LEDGER_XML if "MadioCrmDebtors" in body else STOCK_XML)
    sent = []
    monkeypatch.setattr(tc, "ask_tally", ask)
    monkeypatch.setattr(tc, "send", lambda settings, kind, items: sent.append(kind) or [{"created": len(items)}])
    settings = {"crm_url": "https://x", "connector_key": "mtc_x", "tally_url": "http://localhost:9000", "company": "",
                "days_back": 45, "kinds": ["stock_items", "sales_vouchers", "receipts", "ledgers"],
                "debtor_group": "Sundry Debtors"}
    out = tc.refresh(settings)
    assert sent == ["stock_items", "ledgers"] and "line 1, column 9" in out["failed"]["sales_vouchers"]


def _answer(monkeypatch, raw: bytes):
    class Resp:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return raw
    monkeypatch.setattr(tc.urllib.request, "urlopen", lambda req, timeout=120: Resp())
    return tc.ask_tally("http://localhost:9000", "<ENVELOPE><HEADER><ID>MadioCrmStock</ID></HEADER></ENVELOPE>")


@pytest.mark.parametrize("encode", [
    lambda t: t.encode("utf-8"),
    lambda t: b"\xef\xbb\xbf" + t.encode("utf-8"),            # UTF-8 with a byte-order mark
    lambda t: t.encode("utf-16"),                              # UTF-16 with a byte-order mark
    lambda t: t.encode("utf-16-le"),                           # UTF-16 without one (TallyPrime's default)
    lambda t: t.encode("utf-16-be"),
    lambda t: ("\r\n  " + t + "\r\n\x00").encode("utf-8"),     # blank lines before, junk after
])
def test_every_way_tally_encodes_its_answer_is_read(monkeypatch, encode):
    text = LEDGER_XML.replace("Anita Rao", "Anita Rao ₹ Interiors")
    led = tc.parse_ledgers(_answer(monkeypatch, encode(text)))[0]
    assert led["name"] == "Anita Rao ₹ Interiors" and led["closing_balance"] == 18000.0


def test_references_to_characters_xml_forbids_are_dropped():
    raw = "<A><N>Hi &#55357;&#56842; &#x1F; &#4; &#65535; &#8377; &#128512; &#10;</N></A>"
    assert ET.fromstring(tc.clean_xml(raw)).find("N").text.split(" ") == ["Hi", "", "", "", "", "₹", "😀", "\n"]


@pytest.mark.parametrize("raw, said", [(b"", "nothing"), (b"   \r\n", "nothing"),
                                       (b"Unknown Request, cannot be processed", "Unknown Request")])
def test_an_answer_that_is_not_xml_says_so(monkeypatch, raw, said):
    with pytest.raises(RuntimeError, match=rf"MadioCrmStock: Tally sent back .*{said}"):
        _answer(monkeypatch, raw)


def test_the_crm_knows_the_connector_version_it_hands_out():
    from tally_import import CONNECTOR_VERSION, connector_outdated
    assert CONNECTOR_VERSION == tc.VERSION
    assert connector_outdated("2.0") and connector_outdated("2.1")
    assert not connector_outdated(tc.VERSION) and not connector_outdated("") and not connector_outdated("9.0")
