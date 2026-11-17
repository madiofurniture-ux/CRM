"""Purchase Orders → Read vendor document (docs/PO_READER.md): a vendor's PDF with text is read on the server, a photo
or scan goes to Claude only when ANTHROPIC_API_KEY is set, the vendor is matched from this company's Vendors only,
and nothing is saved. Synthetic documents; the Anthropic client is faked."""
import asyncio
import base64
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import po_reader  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OUR_GSTIN = "36AAAAA1111A1Z5"
VENDOR_GSTIN = "36BBBBB2222B1Z3"

PROFORMA = [
    "Sunrise Woodcraft Pvt Ltd",
    f"GSTIN: {VENDOR_GSTIN}",
    "PROFORMA INVOICE",
    "PI No: SW/PI/2026-117        Date: 14/10/2026",
    f"Bill to: MADIO Group, Kondapur  GSTIN: {OUR_GSTIN}",
    "Sl  Description                    HSN    Qty        Rate        Amount",
    "1   Oslo Dining Chair Walnut       9403   4 Nos      12,500.00   50,000.00",
    "2   Teak Side Table 600x600mm      9403   2 Nos      8,000.00    16,000.00",
    "Taxable Value                                                    66,000.00",
    "CGST 9%                                                          5,940.00",
    "SGST 9%                                                          5,940.00",
    "Grand Total                                                      77,880.00",
]


def text_pdf(rows):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for row in rows:
        c.drawString(40, y, row)
        y -= 18
    c.save()
    return buf.getvalue()


def photo():
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), (240, 240, 240)).save(buf, "JPEG")
    return buf.getvalue()


@pytest.fixture()
def api(monkeypatch):
    db = AsyncMongoMockClient()["po_reader"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    async def seed():
        await db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"})
        await db.settings.insert_one({"key": "office", "tenant_id": T, "name": "MADIO", "gstin": OUR_GSTIN})
        await db.vendors.insert_many([
            {"id": "v1", "tenant_id": T, "name": "Sunrise Woodcraft", "code": "V-01"},
            {"id": "v2", "tenant_id": T, "name": "Sunrise", "code": "V-02"},
            {"id": "vx", "tenant_id": "othercorp", "name": "Sunrise Woodcraft Pvt Ltd", "code": "X-1"}])
    asyncio.run(seed())
    return TestClient(server.app), db


def read(client, raw, name="pi.pdf", ctype="application/pdf"):
    return client.post("/api/purchase-orders/read", headers=ADMIN, files={"file": (name, raw, ctype)})


# ── the text reader ───────────────────────────────────────────────────────
def test_read_text_finds_number_date_rows_and_totals():
    d = po_reader.read_text("\n".join(PROFORMA))
    assert d["document_type"] == "proforma invoice"
    assert d["document_no"] == "SW/PI/2026-117" and d["date"] == "2026-10-14"
    assert [(ln["description"], ln["hsn"], ln["qty"], ln["unit"], ln["rate"], ln["amount"]) for ln in d["lines"]] == [
        ("Oslo Dining Chair Walnut", "9403", 4, "Nos", 12500, 50000),
        ("Teak Side Table 600x600mm", "9403", 2, "Nos", 8000, 16000)]
    assert (d["subtotal"], d["tax_total"], d["grand_total"]) == (66000, 11880, 77880)
    assert [ln["gst_pct"] for ln in d["lines"]] == [18, 18]                # the document's CGST 9% + SGST 9%
    assert d["notes"] == []


def test_read_text_discount_rows_indian_digits_and_gaps():
    d = po_reader.read_text("Quotation\n1. Acrylic emulsion 20L 3209 3 1,20,000.00 10 3,24,000.00\nTotal 3,24,000.00")
    ln = d["lines"][0]
    assert (ln["qty"], ln["rate"], ln["discount_pct"], ln["amount"]) == (3, 120000, 10, 324000)
    assert "No document number found." in d["notes"] and "No date found." in d["notes"]
    assert po_reader.read_text("Nothing useful here")["notes"][0].startswith("No item rows")


def test_dates_are_day_first():
    assert po_reader.iso_date("03/04/26") == "2026-04-03"
    assert po_reader.iso_date("5 Oct 2026") == "2026-10-05"
    assert po_reader.iso_date("31/02/2026") == ""


# ── the route ─────────────────────────────────────────────────────────────
def test_text_pdf_becomes_a_draft_po_and_nothing_is_saved(api):
    client, db = api
    r = read(client, text_pdf(PROFORMA))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "text"
    assert body["vendor"] == {"id": "v1", "name": "Sunrise Woodcraft"}      # the longest name, this company's only
    assert body["draft"]["vendor_gstin"] == VENDOR_GSTIN                    # not our own GSTIN on the bill-to
    po = body["po"]
    assert po["vendor_id"] == "v1" and po["date"] == "2026-10-14" and po["status"] == "Draft"
    assert po["remarks"] == "From Proforma Invoice SW/PI/2026-117 dated 2026-10-14"
    assert po["line_items"][0] == {"sku": "", "description": "Oslo Dining Chair Walnut", "hsn": "9403", "qty": 4,
                                   "rate": 12500, "unit": "Nos", "discount_pct": 0, "tax_pct": 18,
                                   "is_charge": False, "picture_id": "", "thumb": ""}
    assert asyncio.run(db.purchase_orders.count_documents({})) == 0
    # The draft saves through the normal create route.
    saved = client.post("/api/purchase-orders", headers=ADMIN, json=po)
    assert saved.status_code == 200, saved.text
    assert (saved.json()["subtotal"], saved.json()["grand_total"]) == (66000, 77880)


def test_vendor_matched_by_gstin_first(api):
    client, db = api
    asyncio.run(db.vendors.update_one({"id": "v2"}, {"$set": {"gstin": VENDOR_GSTIN}}))
    assert read(client, text_pdf(PROFORMA)).json()["vendor"]["id"] == "v2"


def test_unknown_vendor_is_left_to_pick(api):
    client, db = api
    asyncio.run(db.vendors.delete_many({"tenant_id": T}))
    body = read(client, text_pdf(PROFORMA)).json()
    assert body["vendor"] is None and body["po"]["vendor_id"] == ""         # othercorp's vendor is never offered
    assert any("pick one" in n for n in body["draft"]["notes"])


def test_photo_without_api_key_is_refused_clearly(api):
    client, _ = api
    r = read(client, photo(), "pi.jpg", "image/jpeg")
    assert r.status_code == 422 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    scan = text_pdf([])                                                     # a PDF with no text layer
    r = read(client, scan)
    assert r.status_code == 422 and "scan" in r.json()["detail"]
    assert client.get("/api/purchase-orders/read/status", headers=ADMIN).json() == {"ai_available": False}


def test_wrong_type_empty_and_oversized_files(api, monkeypatch):
    client, _ = api
    assert read(client, b"PK\x03\x04 not a sheet", "pi.docx", "application/octet-stream").status_code == 415
    r = read(client, b"name,qty\nchair,4", "pi.csv", "text/csv")                     # a sheet, but no item rows
    assert r.status_code == 422 and "headings" in r.json()["detail"]
    assert read(client, b"%PDF-1.4 fake", "pi.jpg", "image/jpeg").status_code == 422   # sniffed as PDF, unreadable
    assert read(client, b"").status_code == 400
    monkeypatch.setattr(po_reader, "MAX_BYTES", 100)
    assert read(client, text_pdf(PROFORMA)).status_code == 413


def test_needs_purchase_order_create_rights(api):
    client, db = api
    asyncio.run(db.users.insert_one({"id": "u5", "tenant_id": T, "username": "viewer", "name": "V", "role": "user",
                                     "role_id": "r-none"}))
    asyncio.run(db.roles.insert_one({"id": "r-none", "tenant_id": T, "name": "Nothing", "permissions": {}}))
    who = {"Authorization": "Bearer " + auth.create_token("u5", "viewer", "user")}
    r = client.post("/api/purchase-orders/read", headers=who, files={"file": ("pi.pdf", text_pdf(PROFORMA), "application/pdf")})
    assert r.status_code == 403


# ── the Claude reader (client faked) ──────────────────────────────────────
AI_DRAFT = {"vendor_name": "Sunrise Woodcraft Pvt Ltd", "vendor_gstin": VENDOR_GSTIN, "document_type": "tax invoice",
            "document_no": "INV-88", "date": "2026-10-02",
            "lines": [{"description": "Bar stool", "hsn": "9401", "qty": 6, "unit": "pcs", "rate": 4500,
                       "discount_pct": 0, "gst_pct": 18, "amount": 27000}],
            "subtotal": 27000, "tax_total": 4860, "grand_total": 31860, "notes": []}


class FakeClient:
    calls = []
    reply = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(AI_DRAFT))])

    def __init__(self, **kw):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **kw):
        FakeClient.calls.append(kw)
        return FakeClient.reply


@pytest.fixture()
def fake_claude(monkeypatch):
    import anthropic
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setattr(anthropic, "AsyncAnthropic", FakeClient)
    FakeClient.calls = []
    return FakeClient


def test_photo_is_read_by_claude_with_the_schema(api, fake_claude):
    client, _ = api
    r = read(client, photo(), "pi.jpg", "application/octet-stream")          # the type comes from the bytes
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "ai" and body["vendor"]["id"] == "v1"
    assert body["po"]["line_items"][0]["tax_pct"] == 18 and body["po"]["remarks"] == "From Tax Invoice INV-88 dated 2026-10-02"
    call = fake_claude.calls[0]
    assert call["model"] == po_reader.AI_MODEL
    assert call["output_config"]["format"]["schema"] is po_reader.DRAFT_SCHEMA
    assert call["messages"][0]["content"][0]["source"]["media_type"] == "image/jpeg"


def test_a_big_phone_photo_is_shrunk_before_sending(api, fake_claude):
    import base64
    client, _ = api
    buf = io.BytesIO()
    Image.new("RGB", (4000, 3000), (200, 200, 200)).save(buf, "PNG")
    assert read(client, buf.getvalue(), "pi.png", "image/png").status_code == 200
    sent = base64.b64decode(fake_claude.calls[0]["messages"][0]["content"][0]["source"]["data"])
    assert Image.open(io.BytesIO(sent)).size == (2000, 1500)
    assert client.get("/api/purchase-orders/read/status", headers=ADMIN).json() == {"ai_available": True}


def test_scanned_pdf_goes_to_claude_as_a_document(api, fake_claude):
    client, _ = api
    assert read(client, text_pdf([])).json()["source"] == "ai"
    assert fake_claude.calls[0]["messages"][0]["content"][0]["type"] == "document"


def test_claude_refusal_and_cut_off_are_explained(api, fake_claude, monkeypatch):
    client, _ = api
    monkeypatch.setattr(FakeClient, "reply", SimpleNamespace(stop_reason="refusal", content=[]))
    assert "declined" in read(client, photo(), "a.jpg", "image/jpeg").json()["detail"]
    monkeypatch.setattr(FakeClient, "reply", SimpleNamespace(stop_reason="max_tokens", content=[]))
    assert "too long" in read(client, photo(), "a.jpg", "image/jpeg").json()["detail"]
    bad_date = {**AI_DRAFT, "date": "2nd Oct"}
    monkeypatch.setattr(FakeClient, "reply", SimpleNamespace(
        stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(bad_date))]))
    assert read(client, photo(), "a.jpg", "image/jpeg").json()["draft"]["date"] == ""


# A vendor quotation laid out "SR · item · model · QTY · size · remark · RATE · AMOUNT": the qty stands far from the
# rate, items run over several lines, model numbers look like HSN codes, and the totals print in a column apart from
# their labels. (Synthetic; the layout of a real vendor quotation that first read only one row.)
SPREAD = [
    "SR",
    "NO. CATEGORY IMAGE MODEL NO QTY SIZE REMARK RATE AMOUNT",
    "1 SOFA 2516 1",
    "3 STR : 132”X42”",
    "AFTER OPEN SIZE",
    ": 70”",
    "TAN 1,27,000 1,27,000",
    "2 SOFA SET ES0500/EC279 1",
    "3 STR :- 92”X40”X17”H",
    "3+1+1 93,000 93,000",
    "3 CABINET BCBG258 1 79”X18”X31”H 39,500 39,500",
    "9 POUF C017 2 16”X16”X16”H TAN 5,500 11,000",
    "11 DINING CHAIR CH763 6 21”X25”X19”H GREY 13,500 81,000",
    "12 ACCENT CHAIR F2276 2",
    "CHAIR :- 37”X47”X17”H",
    "41,000 82,000",
    "QUOTATION",
    "DEMO TIMBER WORKS PVT LTD",
    f"GST IN/UIN : {VENDOR_GSTIN}",
    " DATE :- 28/09/2026 ",
    "CUSTOMER DETAILS:",
    "SAMPLE FURNITURE STUDIO PVT LTD",
    f"GST NO : {OUR_GSTIN}",
    "17 SIDE TABLE CJ1138 B/C 1 A)24”X21”X22”H SET OF 2 20,000 20,000",
    "4,53,500",
    "81,630",
    "5,35,130",
    "Terms Of Payment",
    "TAXABLE AMOUNT",
    "GST 18%",
    "GRAND TOTAL",
]


def test_rows_spread_over_lines_with_qty_apart_from_the_rate():
    d = po_reader.read_text("\n".join(SPREAD))
    got = [(ln["description"], ln["qty"], ln["rate"], ln["amount"]) for ln in d["lines"]]
    assert got == [
        ("SOFA 2516 3 STR : 132”X42” AFTER OPEN SIZE : 70” TAN", 1, 127000, 127000),
        ("SOFA SET ES0500/EC279 3 STR :- 92”X40”X17”H 3+1+1", 1, 93000, 93000),
        ("CABINET BCBG258 79”X18”X31”H", 1, 39500, 39500),
        ("POUF C017 16”X16”X16”H TAN", 2, 5500, 11000),
        ("DINING CHAIR CH763 21”X25”X19”H GREY", 6, 13500, 81000),
        ("ACCENT CHAIR F2276 CHAIR :- 37”X47”X17”H", 2, 41000, 82000),
        ("SIDE TABLE CJ1138 B/C A)24”X21”X22”H SET OF 2", 1, 20000, 20000),
    ]
    assert all(ln["hsn"] == "" and ln["unit"] == "" and ln["gst_pct"] == 18 for ln in d["lines"])  # no HSN column
    assert (d["subtotal"], d["tax_total"], d["grand_total"]) == (453500, 81630, 535130)
    assert d["date"] == "2026-09-28" and d["vendor_name"] == "DEMO TIMBER WORKS PVT LTD"   # not the customer's name
    assert d["notes"] == ["No document number found."]


def test_spread_layout_pdf_through_the_route(api):
    client, db = api
    asyncio.run(db.vendors.insert_one({"id": "v3", "tenant_id": T, "name": "Demo Timber Works", "code": "V-03"}))
    body = read(client, text_pdf(SPREAD)).json()
    assert len(body["po"]["line_items"]) == 7 and body["vendor"]["id"] == "v3"
    saved = client.post("/api/purchase-orders", headers=ADMIN, json=body["po"]).json()
    assert (saved["subtotal"], saved["grand_total"]) == (453500, 535130)


# ── spreadsheets ──────────────────────────────────────────────────────────
def _xlsx(heading=True):
    """A vendor quotation as an Excel sheet: letterhead with a logo, a two-line heading ("SR" / "NO."), an item over
    two rows, a picture on each item's row, and totals with their labels in the same row."""
    import openpyxl
    from openpyxl.drawing.image import Image as XI

    def pic(c):
        b = io.BytesIO()
        Image.new("RGB", (160, 120), c).save(b, "PNG")
        b.seek(0)
        return XI(b)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.add_image(pic((0, 0, 0)), "B1")
    ws.append(["DEMO TIMBER WORKS PVT LTD"])
    ws.append([f"GST IN/UIN : {VENDOR_GSTIN}"])
    ws.append(["QUOTATION No: DT/Q/88", None, None, "DATE :-", "28/09/2026"])
    if heading:
        ws.append(["SR", "CATEGORY", "IMAGE", "MODEL NO", "QTY", "SIZE", "REMARK", "RATE", "AMOUNT"])
        ws.append(["NO."])
    else:
        ws.append([])
        ws.append([])
    ws.append([1, "SOFA", None, "2516", 2, "3 STR : 132”X42”", "TAN", 20000, 40000])
    ws.add_image(pic((150, 90, 40)), "C6")
    ws.append([None, None, None, None, None, "AFTER OPEN SIZE : 70”"])
    ws.append([2, "POUF", None, "C017", 3, "16”X16”X16”H", "BROWN", 2000, 6000])
    ws.add_image(pic((40, 90, 150)), "C8")
    ws.append([])
    ws.append([None, None, None, None, None, None, "TAXABLE AMOUNT", None, 46000])
    ws.append([None, None, None, None, None, None, "GST 18%", None, 8280])
    ws.append([None, None, None, None, None, None, "GRAND TOTAL", None, 54280])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def test_excel_quotation_with_a_heading_row(api):
    client, db = api
    asyncio.run(db.vendors.insert_one({"id": "v3", "tenant_id": T, "name": "Demo Timber Works", "code": "V-03"}))
    r = read(client, _xlsx(), "quote.xlsx", XLSX_TYPE)
    assert r.status_code == 200, r.text
    body = r.json()
    lines = body["po"]["line_items"]
    assert [(ln["description"], ln["qty"], ln["rate"], ln["tax_pct"]) for ln in lines] == [
        ("SOFA 2516 3 STR : 132”X42” TAN AFTER OPEN SIZE : 70”", 2, 20000, 18),
        ("POUF C017 16”X16”X16”H BROWN", 3, 2000, 18)]
    d = body["draft"]
    assert (d["subtotal"], d["tax_total"], d["grand_total"]) == (46000, 8280, 54280)
    assert (d["document_no"], d["date"], d["vendor_gstin"]) == ("DT/Q/88", "2026-09-28", VENDOR_GSTIN)
    assert body["vendor"]["id"] == "v3"
    # Each item's own picture, not the letterhead logo.
    pics = [client.get(f"/api/purchase-orders/pictures/{ln['picture_id']}", headers=ADMIN).json()["images"]
            for ln in lines]
    colours = [Image.open(io.BytesIO(base64.b64decode(p[0].split(",", 1)[1]))).convert("RGB").getpixel((40, 40))
               for p in pics]
    assert all(len(p) == 1 for p in pics)
    assert abs(colours[0][0] - 150) < 30 and abs(colours[1][2] - 150) < 30


def test_excel_without_headings_reads_like_a_pdf(api):
    client, _ = api
    body = read(client, _xlsx(heading=False), "quote.xlsx", XLSX_TYPE).json()
    lines = body["po"]["line_items"]
    assert [(ln["qty"], ln["rate"]) for ln in lines] == [(2, 20000), (3, 2000)]
    assert all(ln["picture_id"] for ln in lines)                         # pictures follow the serial numbers


def test_csv_and_xls(api):
    client, _ = api
    csv = ("Description,HSN,Qty,Unit,Rate,Disc %,GST %,Amount\n"
           "Teak side table,9403,2,Nos,8000,10,18,14400\n"
           "Oslo chair,9401,4,Nos,12500,,18,50000\n"
           "Total,,,,,,,64400\n").encode()
    body = read(client, csv, "po.csv", "text/csv").json()
    got = [(ln["description"], ln["hsn"], ln["qty"], ln["unit"], ln["rate"], ln["discount_pct"], ln["tax_pct"])
           for ln in body["po"]["line_items"]]
    assert got == [("Teak side table", "9403", 2, "Nos", 8000, 10, 18), ("Oslo chair", "9401", 4, "Nos", 12500, 0, 18)]
    bad_xls = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600                # an .xls header, nothing behind it
    r = read(client, bad_xls, "po.xls", "application/vnd.ms-excel")
    assert r.status_code == 422 and ".xlsx" in r.json()["detail"]


def _inclusive_proforma():
    """A proforma laid out like a furniture importer's (synthetic): the letterhead (name, address, GSTIN) in one
    merged cell, a two-row heading with GST "%" / "Amt." under it, GST as a percent cell (0.18), a picture per row,
    rates that INCLUDE GST ("Sub Total (Tax Inclusive)"), and the bank details beside "FOR <company>"."""
    import openpyxl
    from openpyxl.drawing.image import Image as XI

    def pic(c):
        b = io.BytesIO()
        Image.new("RGB", (120, 90), c).save(b, "PNG")
        b.seek(0)
        return XI(b)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([f"DEMO MOBILIA PRIVATE LIMITED\nPlot 4, Industrial Estate, Thane\nGST: - {VENDOR_GSTIN}",
               None, None, None, None, None, None, "Proforma \nInvoice"])
    ws.merge_cells("A1:G1")
    ws.append(["DATE : 17-10-2026"])
    ws.append(["Bill To:", None, None, None, None, "Ship To:"])
    ws.append(["ARMADIO FURNITURE"])
    ws.append(["Sr.No", "Image", "Code", "CATEGORY", "Qty.", "Rate", "Amt.", "GST", None, "Amount"])
    ws.append([None, None, None, None, None, None, None, "%", "Amt.", None])
    ws.append([1, None, 10115021, "Dining Chair", 2, 5900, 11800, 0.18, 1800, 11800])
    ws.add_image(pic((150, 90, 40)), "B7")
    ws.append([2, None, "15211034/110", "Dining Table", 1, 11800, 11800, 0.18, 1800, 11800])
    ws.add_image(pic((40, 90, 150)), "B8")
    for r in (7, 8):
        ws.cell(row=r, column=8).number_format = "0%"
    ws.append(["Thank you for your business!", None, None, None, None, None, None,
               "Sub Total\n(Tax Inclusive)\nGST 18 %)", None, 23600])
    ws.append([None, None, None, None, None, None, None, "GST 18 %", None, 3600])
    ws.append(["IFSC CODE : DEMO0000035", None, None, None, None, None, None, "Total", None, 23600])
    ws.append(["BRANCH : THANE", None, None, None, None, None, None, "FOR DEMO MOBILIA PRIVATE LIMITED"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_proforma_with_gst_inclusive_rates_is_taken_before_gst(api):
    client, db = api
    asyncio.run(db.vendors.insert_one({"id": "v9", "tenant_id": T, "name": "Demo Mobilia", "code": "V-09",
                                       "gstin": VENDOR_GSTIN}))
    body = read(client, _inclusive_proforma(), "pi.xlsx", XLSX_TYPE).json()
    d = body["draft"]
    assert (d["vendor_name"], d["document_type"], d["date"]) == ("DEMO MOBILIA PRIVATE LIMITED", "proforma invoice",
                                                               "2026-10-17")
    assert (d["subtotal"], d["tax_total"], d["grand_total"]) == (20000, 3600, 23600)
    assert any("include GST" in n for n in d["notes"])
    lines = body["po"]["line_items"]
    assert [(ln["description"], ln["qty"], ln["rate"], ln["tax_pct"]) for ln in lines] == [
        ("10115021 Dining Chair", 2, 5000, 18), ("15211034/110 Dining Table", 1, 10000, 18)]
    assert all(ln["picture_id"] for ln in lines) and body["vendor"]["id"] == "v9"
    # Saved, the PO costs what the vendor asked: GST added once.
    saved = client.post("/api/purchase-orders", headers=ADMIN, json=body["po"]).json()
    assert (saved["subtotal"], saved["grand_total"]) == (20000, 23600)


def test_gst_exclusive_rates_are_left_alone():
    lines = [{"serial": 1, "description": "Sofa", "hsn": "", "qty": 2, "unit": "", "rate": 20000, "discount_pct": 0,
              "gst_pct": 18, "amount": 40000}]
    d = po_reader.read_text("PROFORMA INVOICE\nSub Total 40000\nGST 18% 7200\nTotal 47200", lines=lines)
    assert (d["lines"][0]["rate"], d["subtotal"], d["tax_total"], d["grand_total"]) == (20000, 40000, 7200, 47200)
    assert not any("include GST" in n for n in d["notes"])


# A Tally tax invoice + e-way bill (synthetic): plain extraction runs each row's columns together, the laid-out text
# keeps them apart. "No. of Packs" sits after the serial, the item's own 8-digit code before the HSN, the invoice
# number under its heading, beside the e-way bill number.
TALLY_PLAIN = (f"Tax Invoice\nDemo Mobilia Private Limited\nGSTIN/UIN: {VENDOR_GSTIN}\nInvoice No. e-Way Bill No.\n"
               "DM/OCT/7/26-27 202399990000\nDated\n20-Oct-26\nSr. No of IGSTHSN\nNo. Packs Item & Description\n"
               "1 2 10115021 - Dining Chair 11,800.001,800.00185,900.00294018000\n"
               "Sub Total ( Tax Inclusive ) 23,600.00\nIGST @ 18% Output 3,600.00\nTOTAL 23,600.00\n"
               "e-Way Bill No.: 202399990000\n")
TALLY_LAID = (
    "                                       Tax Invoice\n"
    "Demo Mobilia Private Limited                         Invoice No.       e-Way Bill No.  Dated\n"
    f"GSTIN/UIN: {VENDOR_GSTIN}                         DM/OCT/7/26-27    202399990000    20-Oct-26\n"
    "Sr.   No of                                                         HSN                       IGST\n"
    "No.   Packs      Item & Description                                 /SAC    Qty   Rate     %   Amt      Amount\n"
    " 1       2      10115021 - Dining Chair                           94018000    2   5,900.00  18  1,800.00   11,800.00\n"
    " 2       1      15211034/110 - Dining Table                       94032090    1  11,800.00  18  1,800.00   11,800.00\n"
    " Company's Bank Details                                 Sub Total ( Tax Inclusive )            23,600.00\n"
    " A/c Holder Name : Demo Mobilia Private Limited          IGST @ 18% Output                      3,600.00\n"
    "                                                                                   TOTAL         23,600.00\n"
    "1. e-Way Bill Details\ne-Way Bill No.: 202399990000 Mode : 1 - Road\n")


def test_tally_invoice_laid_out_columns():
    assert not po_reader.read_text(TALLY_PLAIN)["lines"]                # the run-together row reads as nothing
    d = po_reader.read_text(TALLY_LAID)
    assert (d["document_no"], d["date"], d["document_type"]) == ("DM/OCT/7/26-27", "2026-10-20", "tax invoice")
    assert [(ln["serial"], ln["description"], ln["hsn"], ln["qty"], ln["rate"], ln["gst_pct"]) for ln in d["lines"]] == [
        (1, "10115021 - Dining Chair", "94018000", 2, 5000, 18),
        (2, "15211034/110 - Dining Table", "94032090", 1, 10000, 18)]
    assert (d["subtotal"], d["tax_total"], d["grand_total"]) == (20000, 3600, 23600)
    assert po_reader.read_text(TALLY_PLAIN)["document_no"] == "DM/OCT/7/26-27"   # not the e-way bill number


def test_pdf_whose_columns_run_together_is_read_laid_out(api, monkeypatch):
    client, _ = api
    monkeypatch.setattr(po_reader, "pdf_text", lambda raw, layout=False: TALLY_LAID if layout else TALLY_PLAIN)
    monkeypatch.setattr(po_reader, "pdf_row_pictures", lambda raw: {})
    body = read(client, b"%PDF-1.4 synthetic", "invoice.pdf").json()
    assert [(ln["qty"], ln["rate"], ln["hsn"]) for ln in body["po"]["line_items"]] == [(2, 5000, "94018000"),
                                                                                     (1, 10000, "94032090")]
    assert body["po"]["remarks"].startswith("From Tax Invoice DM/OCT/7/26-27")


def test_qr_codes_are_not_product_pictures():
    import random
    random.seed(7)
    qr = Image.new("L", (41, 41), 255)
    for x in range(0, 41, 3):
        for y in range(0, 41, 3):
            if random.random() < 0.5:
                qr.paste(0, (x, y, x + 3, y + 3))
    photo = Image.new("RGB", (120, 120))
    photo.putdata([(80 + (i % 120), 60 + (i // 120) // 2, 40) for i in range(120 * 120)])
    drawing = Image.new("L", (100, 100), 255)
    drawing.paste(0, (10, 10, 90, 12))
    drawing.paste(0, (10, 10, 12, 90))
    assert po_reader._looks_like_code(qr.convert("RGB"))
    assert not po_reader._looks_like_code(photo) and not po_reader._looks_like_code(drawing.convert("RGB"))


def _incl(lines, grand):
    return {"lines": [{"description": f"ZZ item {i}", "qty": q, "rate": round(g / 1.18, 2), "gst_pct": 18.0, "rate_incl_gst": g}
                      for i, (q, g) in enumerate(lines, 1)], "grand_total": grand}


def test_rates_quoted_with_gst_settle_to_the_documents_own_total():
    import lifecycle as lc
    # A proforma whose rates include GST: each divided by 1.18 and rounded drifts from the printed total by paise.
    draft = _incl([(2, 5750), (1, 11000), (2, 7000), (1, 8000), (6, 5400)], 76900.0)
    plain = [{"qty": l["qty"], "rate": l["rate"], "tax_pct": l["gst_pct"]} for l in draft["lines"]]
    assert lc.po_totals(plain)["grand_total"] != 76900.0                        # the drift is real
    lines = po_reader.to_po_lines(draft)
    assert lc.po_totals(lines)["grand_total"] == 76900.0
    changed = [(a["rate"], b["rate"]) for a, b in zip(plain, lines) if a["rate"] != b["rate"]]
    assert len(changed) == 1 and abs(changed[0][0] - changed[0][1]) <= 0.05      # one line, a few paise


def test_settling_never_moves_more_than_a_rupee_and_needs_a_total():
    import lifecycle as lc
    far = _incl([(1, 5750), (1, 11000)], 99999.0)
    assert [l["rate"] for l in po_reader.to_po_lines(far)] == [l["rate"] for l in far["lines"]]
    none = _incl([(2, 5750), (1, 11000)], 0)
    assert lc.po_totals(po_reader.to_po_lines(none))["grand_total"] == lc.po_totals(
        [{"qty": l["qty"], "rate": l["rate"], "tax_pct": 18.0} for l in none["lines"]])["grand_total"]
    exact = {"lines": [{"description": "x", "qty": 2, "rate": 100.0, "gst_pct": 18.0}], "grand_total": 236.0}
    assert po_reader.to_po_lines(exact)[0]["rate"] == 100.0                             # rates before GST are never touched
