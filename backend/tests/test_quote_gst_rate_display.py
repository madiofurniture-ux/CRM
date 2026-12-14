"""The GST rate on a quotation is printed only at the standard 18% (docs/GST_DETAILS.md "GST rate on quotations").

GST on a quotation is often negotiated below 18% (part of the value billed, an effective rate). Then the customer's
copy (PDF, Excel, the WhatsApp link's PDF) shows the GST in rupees and the grand total, never the percentage: the
totals row, CGST / SGST / IGST, the terms and any text block read plain "GST". At 18% everything reads as before.
"""
import asyncio
import io
import re
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient
from openpyxl import load_workbook
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gst_details as gstd  # noqa: E402
import quote_pdf  # noqa: E402
import server  # noqa: E402
from models import QuoteLineCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
# A rate printed after a GST word: "GST @ 9%", "GST (9%)", "CGST @ 4.5%", "IGST(12%)".
RATE_AFTER_GST = re.compile(r"GST\s*(@|\()\s*\d", re.IGNORECASE)


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["quote_gst_rate"])


def run(c):
    return asyncio.run(c)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


create_line = _route("/api/quote-lines", "POST")


async def _quote(division, qid="q1", **extra):
    doc = {"quote_no": "", "date": "2026-12-14", "customer": "ZZ Test Customer", "division": division, **extra}
    await server.normalize_quote_template(doc, None, ADMIN)
    doc.update(id=qid, version=1, created_at="2026-12-14", tenant_id=ADMIN["tenant_id"])
    await server.db.quotes.insert_one(dict(doc))
    return doc


def _pdf_text(body: bytes) -> str:
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(body)).pages)


def _xlsx_text(body: bytes) -> str:
    ws = load_workbook(io.BytesIO(body)).active
    return "\n".join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)


# ── the rule ────────────────────────────────────────────────────────────────
def test_only_the_standard_rate_is_shown():
    assert gstd.shows_rate(18) and gstd.shows_rate("18") and gstd.shows_rate(18.0)
    assert gstd.shows_rate(None) and gstd.shows_rate("")              # no rate set = the standard 18%
    for negotiated in (0, 5, 9, 12, 17.99, 28):
        assert not gstd.shows_rate(negotiated)


def test_hide_rate_touches_only_a_rate_written_after_gst():
    assert gstd.hide_rate("GST @ 9% will be applied on all applicable charges.", 9) == \
        "GST will be applied on all applicable charges."
    assert gstd.hide_rate("GST (12%) is shown above and included in the grand total.", 12) == \
        "GST is shown above and included in the grand total."
    assert gstd.hide_rate("CGST @ 4.5 % and SGST@4.5%, IGST(9%)", 9) == "CGST and SGST, IGST"
    # other percentages stay: a 50% advance is not a GST rate
    assert gstd.hide_rate("50% advance with PO, GST @ 9% extra.", 9) == "50% advance with PO, GST extra."
    # at 18% nothing changes
    assert gstd.hide_rate("GST @ 18% will be applied on all applicable charges.", 18) == \
        "GST @ 18% will be applied on all applicable charges."
    assert gstd.hide_rate(None, 9) == ""
    # other common wordings: "GST at 9%", "GST of 9%", "9% GST" (the rate before the word)
    assert gstd.hide_rate("GST at 9% extra.", 9) == "GST extra."
    assert gstd.hide_rate("Prices include GST of 12.5%.", 12.5) == "Prices include GST."
    assert gstd.hide_rate("9% GST will be applied; 50% advance.", 9) == "GST will be applied; 50% advance."
    assert gstd.hide_rate("4.5 % CGST and 4.5% SGST", 9) == "CGST and SGST"
    assert gstd.hide_rate("Rated at 9%, GST payable", 9) == "Rated at 9%, GST payable"     # not a GST rate


def test_totals_rows_label_the_gst_with_its_rate_only_at_18():
    totals = {"subtotal": 100000, "value": 100000, "tax_total": 9000, "grand_total": 109000, "before_tax": 100000}
    assert ("GST @ 18%", 9000, False) in quote_pdf.totals_rows({"tax_pct": 18}, totals, {})
    assert ("GST", 9000, False) in quote_pdf.totals_rows({"tax_pct": 9}, totals, {})
    # MAP (GST extra) prints "GST (18%)" at the standard rate, "GST" at a negotiated one
    assert ("GST (18%)", 9000, False) in quote_pdf.totals_rows({"tax_pct": 18}, totals, {"gst_extra": True})
    assert ("GST", 9000, False) in quote_pdf.totals_rows({"tax_pct": 12}, totals, {"gst_extra": True})


def test_cgst_sgst_and_igst_carry_the_rate_only_at_18():
    totals = {"subtotal": 100000, "value": 100000, "tax_total": 9000, "grand_total": 109000}
    home = {"place_of_supply": "Telangana", "is_igst": False}
    assert [r[0] for r in quote_pdf.totals_rows({"tax_pct": 18, **home}, totals, {})][-2:] == ["CGST @ 9%", "SGST @ 9%"]
    rows = quote_pdf.totals_rows({"tax_pct": 9, **home}, totals, {})
    assert rows[-2:] == [("CGST", 4500, False), ("SGST", 4500, False)]
    away = {"place_of_supply": "Maharashtra", "is_igst": True}
    assert quote_pdf.totals_rows({"tax_pct": 18, **away}, totals, {})[-1][0] == "IGST @ 18%"
    assert quote_pdf.totals_rows({"tax_pct": 9, **away}, totals, {})[-1] == ("IGST", 9000, False)


def test_terms_and_builder_line_rates():
    terms = ["GST @ 9% will be applied on all applicable charges.", "Delivery in 30 days."]
    assert quote_pdf.print_terms(terms, {}, 9) == ["GST will be applied on all applicable charges.", "Delivery in 30 days."]
    assert quote_pdf.print_terms(terms, {}, 18) == terms           # a hand-typed rate at 18% is left as written
    assert quote_pdf.print_terms(["GST @ 18% extra."], {}, None) == ["GST @ 18% extra."]
    # a builder quote's per-line GST column: 18% shows, any other rate is left blank
    assert (quote_pdf.line_gst_text(18), quote_pdf.line_gst_text(12), quote_pdf.line_gst_text(0)) == ("18%", "", "")


# ── the customer's copy, end to end ─────────────────────────────────────────
@pytest.mark.parametrize("rate", [9, 12.5, 0])
def test_a_negotiated_rate_is_not_printed_on_the_pdf_or_excel(rate):
    async def go():
        await _quote("D&W", tax_pct=rate)
        await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=1800, h=1200, rate=1720), user=ADMIN)
        saved = await server.quote_save_total("q1", {"discount": 0, "tax_pct": rate}, user=ADMIN)
        assert saved["tax_pct"] == rate                              # staff keep the rate on the record
        pdf = _pdf_text((await server.quote_pdf("q1", user=ADMIN)).body)
        xlsx = _xlsx_text((await server.quote_xlsx_export("q1", user=ADMIN)).body)
        for text in (pdf, xlsx):
            assert "GST" in text                                     # the GST row is still there, with its amount
            assert not RATE_AFTER_GST.search(text), text
            assert "GST will be applied on all applicable charges." in text.replace("\n", " ")
        if rate:
            amount = f"{saved['tax_total']:,.0f}"
            assert amount in pdf
    run(go())


def test_the_standard_rate_still_prints_on_the_pdf_and_excel():
    async def go():
        await _quote("D&W", tax_pct=18)
        await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=1800, h=1200, rate=1720), user=ADMIN)
        await server.quote_save_total("q1", {"discount": 0, "tax_pct": 18}, user=ADMIN)
        pdf = _pdf_text((await server.quote_pdf("q1", user=ADMIN)).body)
        xlsx = _xlsx_text((await server.quote_xlsx_export("q1", user=ADMIN)).body)
        for text in (pdf, xlsx):
            assert "GST @ 18%" in text
    run(go())


def test_map_at_a_negotiated_rate_prints_gst_without_its_rate():
    async def go():
        await _quote("MAP", tax_pct=12)
        await create_line(QuoteLineCreate(quote_id="q1", version=1, description="Exterior Walls", qty=1000, rate=280,
                                          specs={"finish": "Travertine Cimento WS"}), user=ADMIN)
        await server.quote_save_total("q1", {"discount": 0, "tax_pct": 12}, user=ADMIN)
        pdf = _pdf_text((await server.quote_pdf("q1", user=ADMIN)).body)
        assert "GST is shown above and included in the grand total." in pdf.replace("\n", " ")
        assert not RATE_AFTER_GST.search(pdf)
    run(go())
