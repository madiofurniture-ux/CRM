"""The quotation module's December 2026 clean-up, across Furniture, Madio Architectural Plasters and Doors & Windows
(docs/QUOTATIONS.md "Quotation clean-up, December 2026"): money that can't slip past a sign-off, lines that can't be
moved or mis-measured, and printed quotations that carry MADIO's own GSTIN and bank details. Synthetic data."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import quote_pdf  # noqa: E402
import quote_xlsx  # noqa: E402
import quotation_templates as qt  # noqa: E402
import server  # noqa: E402
from models import QuoteLineCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["quote_cleanup"])


def run(c):
    return asyncio.run(c)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


create_line = _route("/api/quote-lines", "POST")
update_line = _route("/api/quote-lines/{item_id}", "PUT")
update_quote = _route("/api/quotes/{item_id}", "PUT")


async def _quote(division, qid="q1", **extra):
    doc = {"quote_no": "", "date": "2026-12-15", "customer": "ZZ Test Customer", "division": division, **extra}
    await server.normalize_quote_template(doc, None, ADMIN)
    doc.update(id=qid, version=doc.get("version") or 1, created_at="2026-12-15", tenant_id="madio")
    await server.db.quotes.insert_one(dict(doc))
    return doc


async def _line(qid="q1", **fields):
    return await create_line(QuoteLineCreate(quote_id=qid, **fields), user=ADMIN)


async def _stored(qid="q1"):
    return await server.db.quotes.find_one({"id": qid}, {"_id": 0})


# ── Money and sign-off ─────────────────────────────────────────────────────
def test_resaving_without_a_discount_keeps_the_rupee_discount():
    async def go():
        await _quote("Furniture")
        await _line(qty=1, rate=100000)
        await server.quote_save_total("q1", {"discount": 5000}, user=ADMIN)
        # The quotations form re-saves with the same 0% it always shows: the ₹5,000 stays.
        saved = await server.quote_save_total("q1", {"discount_pct": 0}, user=ADMIN)
        assert saved["discount"] == 5000
        saved = await server.quote_save_total("q1", {"transport": 500}, user=ADMIN)
        assert saved["discount"] == 5000 and saved["transport"] == 500
        # A new % replaces it.
        saved = await server.quote_save_total("q1", {"discount_pct": 2}, user=ADMIN)
        assert saved["discount"] == 2000
        with pytest.raises(HTTPException):
            await server.quote_save_total("q1", {"discount": -10}, user=ADMIN)
    run(go())


def test_a_deal_price_sign_off_does_not_cover_lines_added_after_it():
    async def go():
        await _quote("Furniture")
        await _line(qty=1, rate=100000)
        saved = await server.quote_save_total("q1", {"deal_price": 70000, "deal_price_basis": "excl"}, user=ADMIN)
        assert saved["approval"] == "pending"
        await server.db.quotes.update_one({"id": "q1"}, {"$set": {"approval": "approved"}})
        await _line(qty=1, rate=100000)                   # same deal price, double the goods: a bigger discount
        assert (await _stored())["approval"] == "pending"
    run(go())


def test_a_typed_subtotal_does_not_clear_a_waiting_sign_off():
    async def go():
        await _quote("MAP", qid="t1")
        await server.db.quotes.update_one({"id": "t1"}, {"$set": {"subtotal": 100000, "discount": 40000,
                                                                  "approval": "pending"}})
        await update_quote("t1", {"subtotal": 900000}, user=ADMIN)
        assert (await _stored("t1"))["approval"] == "pending"
        await update_quote("t1", {"discount": 0}, user=ADMIN)     # the discount itself taken off: nothing to sign
        assert (await _stored("t1"))["approval"] == ""
    run(go())


def test_convert_checks_the_sign_off_on_fresh_totals():
    async def go():
        await _quote("Furniture")
        await _line(qty=1, rate=100000)
        await server.quote_save_total("q1", {"discount": 10000}, user=ADMIN)       # 10%: no sign-off
        # A line taken off behind the stored totals' back (an older screen): 10,000 is now 50%.
        await server.db.quote_lines.update_many({"quote_id": "q1"}, {"$set": {"rate": 20000}})
        with pytest.raises(HTTPException) as e:
            await server.quote_to_sale("q1", user=ADMIN)
        assert "awaiting approval" in e.value.detail
        assert not await server.db.sales.find_one({"quote_id": "q1"})
    run(go())


def test_quote_builder_quotations_keep_totals_gst_and_sign_off():
    async def go():
        sections = [{"type": "ITEM_GRID", "items": [
            {"name": "Sofa", "qty": 2, "unit_rate": 50000, "discount_pct": 40, "gst_rate": 18},
            {"name": "Bad", "qty": 1, "unit_rate": 1000, "discount_pct": 250, "gst_rate": 99}]}]
        q = await _quote("Furniture", sections=sections)
        # The bad row is clamped: at most 100% off, GST at most 28%.
        assert q["subtotal"] == 101000 and q["value"] == 60000 and q["tax_total"] == 10800
        assert q["grand_total"] == 70800 and q["approval"] == "pending"
        assert server._gst_in(q, q["grand_total"]) == 10800
    run(go())


def test_a_negative_builder_quantity_is_refused_and_never_billed():
    sections = [{"type": "ITEM_GRID", "items": [{"name": "Chair", "qty": -3, "unit_rate": 1000}]}]
    with pytest.raises(HTTPException) as e:
        run(_quote("Furniture", sections=sections))
    assert e.value.status_code == 400 and "Chair" in e.value.detail
    # An older saved row with one prints at nothing, not as one unit.
    _, subtotal, _, _ = server._price_item({"qty": -3, "unit_rate": 1000})
    assert subtotal == 0


def test_revising_a_builder_quotation_keeps_its_discount_waiting_for_sign_off(monkeypatch):
    async def nothing(*a, **k):
        return None
    monkeypatch.setattr(server, "_keep_quote_pdf", nothing)

    async def go():
        sections = [{"type": "ITEM_GRID", "items": [
            {"name": "Sofa", "qty": 2, "unit_rate": 50000, "discount_pct": 40, "gst_rate": 18}]}]
        await _quote("Furniture", sections=sections)
        assert (await _stored())["approval"] == "pending"
        out = await server.quote_revise("q1", user=ADMIN)
        assert out["version"] == 2 and out["approval"] == "pending"
        with pytest.raises(HTTPException):
            await server.quote_to_sale("q1", user=ADMIN)
    run(go())


# ── Lines ──────────────────────────────────────────────────────────────────
def test_a_dw_line_sent_without_its_unit_is_measured_in_millimetres():
    async def go():
        await _quote("D&W")
        line = await _line(w=1200, h=1500, qty=1, rate=1000)
        assert line["dim_unit"] == "mm"                                   # 20 sft, not 18,00,000
        q = await _stored()
        assert q["subtotal"] == 20000
    run(go())


def test_line_numbers_are_checked():
    async def go():
        await _quote("MAP")
        for bad in ({"qty": -1}, {"rate": -5}, {"w": -2}, {"wastage_pct": 150}, {"description": "x" * 1501}):
            with pytest.raises(HTTPException):
                await _line(**{"qty": 1, "rate": 10, **bad})
        await _line(qty=1, rate=10, w=10, h=10, wastage_pct=10)
    run(go())


def test_a_line_stays_on_its_quotation_and_version():
    async def go():
        await _quote("Furniture", qid="q1")
        await _quote("Furniture", qid="q2")
        line = await _line("q1", qty=1, rate=100)
        with pytest.raises(HTTPException):
            await update_line(line["id"], {"quote_id": "q2"}, user=ADMIN)
        with pytest.raises(HTTPException):
            await update_line(line["id"], {"version": 3}, user=ADMIN)
        await server.db.quotes.update_one({"id": "q1"}, {"$set": {"version": 2}})
        new = await _line("q1", qty=1, rate=100, version=1)                 # sent as 1: goes on the current version
        assert new["version"] == 2
        with pytest.raises(HTTPException):
            await update_quote("q1", {"version": 5}, user=ADMIN)            # only Revise moves the version
    run(go())


def test_a_converted_quotation_keeps_its_division_and_is_not_marked_lost():
    async def go():
        await _quote("D&W")
        await server.db.sales.insert_one({"id": "s1", "tenant_id": "madio", "quote_id": "q1", "sale_no": "SO-1"})
        with pytest.raises(HTTPException):
            await update_quote("q1", {"division": "Furniture"}, user=ADMIN)
        with pytest.raises(HTTPException):
            await update_quote("q1", {"stage": "Lost", "lost_reason": "Other"}, user=ADMIN)
    run(go())


def test_a_survey_is_given_back_when_its_quotation_could_not_be_made(monkeypatch):
    async def go():
        await server.db.dw_surveys.insert_one({"id": "s1", "tenant_id": "madio", "survey_id": "SV-1",
                                               "customer": "ZZ", "status": "Draft"})

        async def boom(*a, **k):
            raise HTTPException(status_code=400, detail="nope")
        monkeypatch.setattr(server, "normalize_quote_template", boom)
        with pytest.raises(HTTPException):
            await server.survey_to_quote("s1", user=ADMIN)
        assert (await server.db.dw_surveys.find_one({"id": "s1"}))["quote_id"] == ""
    run(go())


# ── Printed quotations ─────────────────────────────────────────────────────
OFFICE = {"name": "MADIO", "gstin": "36AAAAA0000A1Z3", "legal_name": "MADIO TEST LLP", "bank_account_name": "",
          "bank_account_no": "1234567890", "bank_name": "ZZ BANK", "bank_branch": "Kondapur",
          "bank_ifsc": "ZZZZ0001234", "upi_id": ""}


def test_seller_details_come_from_what_is_saved():
    dw = qt.with_seller(qt.division_preset("madio", "D&W"), {}, OFFICE)
    assert dw["seller_gstin"] == "36AAAAA0000A1Z3"
    assert dw["bank"] == ["Name: MADIO TEST LLP", "Ac no: 1234567890", "Bank: ZZ BANK", "Branch: Kondapur",
                          "IFSC: ZZZZ0001234"]
    own = qt.with_seller(qt.division_preset("madio", "MAP"),
                         {"MAP": {"gstin": "36BBBBB0000B1ZU", "bank": ["Ac no: 999"]}}, OFFICE)
    assert own["seller_gstin"] == "36BBBBB0000B1ZU" and own["bank"] == ["Ac no: 999"]
    # Nothing saved anywhere: nothing printed.
    bare = qt.with_seller(qt.division_preset("studio", "MAP"), {}, {})
    assert bare["seller_gstin"] == "" and bare["bank"] == []


def test_header_shows_our_gstin_and_no_card_gstin_on_an_unregistered_quote():
    preset = {"seller_gstin": "36AAAAA0000A1Z3"}
    lines = quote_pdf.gst_info_lines({"gst_type": "Unregistered", "place_of_supply": "Telangana"},
                                     {"gstin": "36CCCCC0000C1ZL"}, preset)
    assert lines[0] == "Our GSTIN : 36AAAAA0000A1Z3" and "Customer GSTIN : NA" in lines
    assert any(l.startswith("Place of Supply : 36-Telangana") for l in lines)
    lines = quote_pdf.gst_info_lines({"gst_type": "Registered", "gstin": "36DDDDD0000D1ZC",
                                      "place_of_supply": "Telangana", "gst_legal_name": "ZZ LLP"}, {}, preset)
    assert "Customer GSTIN : 36DDDDD0000D1ZC" in lines and "Name as per GST : ZZ LLP" in lines


def test_printed_quotation_and_excel_carry_gstin_and_bank(monkeypatch):
    seen = {}
    real = quote_pdf.render
    monkeypatch.setattr(server.qpdf, "render", lambda **kw: (seen.update(kw), real(**kw))[1])

    async def go():
        await server.db.settings.insert_one({"key": "office", "tenant_id": "madio", **OFFICE})
        await _quote("MAP", customer="=HYPERLINK(\"x\")")
        await _line(description="=1+1 Venetian", qty=1, rate=100, w=10, h=10)
        resp = await server.quote_pdf("q1", user=ADMIN)
        assert resp.body[:4] == b"%PDF"
        assert seen["preset"]["seller_gstin"] == "36AAAAA0000A1Z3" and "Ac no: 1234567890" in seen["preset"]["bank"]
        _, data = await server._quote_document("q1", ADMIN, render=quote_xlsx.render)
        ws = load_workbook(io.BytesIO(data)).active
        cells = [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
        assert any("Our GSTIN : 36AAAAA0000A1Z3" in c for c in cells)
        assert any("Ac no: 1234567890" in c for c in cells)
        assert all(c.data_type != "f" for row in ws.iter_rows() for c in row)     # typed "=" stays text
    run(go())


def test_a_quotation_with_only_a_stored_amount_prints_it(monkeypatch):
    seen = {}
    real = quote_pdf.render
    monkeypatch.setattr(server.qpdf, "render", lambda **kw: (seen.update(kw), real(**kw))[1])

    async def go():
        await server.db.quotes.insert_one({"id": "old", "tenant_id": "madio", "quote_no": "AF-1", "date": "2026-01-01",
                                           "customer": "Old", "division": "Furniture", "version": 1,
                                           "value": 50000, "tax_total": 9000, "grand_total": 59000})
        await server.quote_pdf("old", user=ADMIN)
        assert seen["totals"]["grand_total"] == 59000
        assert seen["totals"]["before_tax"] == 50000          # MAP's "Total Before GST" reads this
    run(go())


def test_price_list_layout_is_for_catalogue_divisions_only():
    async def go():
        with pytest.raises(HTTPException):
            await _quote("D&W", print_layout="pricelist")
        await _quote("Furniture", print_layout="pricelist")
    run(go())


def test_seller_details_are_saved_per_division_and_checked():
    async def go():
        out = await server.put_quote_settings({"seller": {"MAP": {"gstin": "36bbbbb0000b1zu",
                                                                   "bank": "Ac no: 999\n\nIFSC: ZZZZ0001234"}}},
                                              user=ADMIN)
        assert out["seller"]["MAP"]["gstin"] == "36BBBBB0000B1ZU"
        assert out["seller"]["MAP"]["bank"] == ["Ac no: 999", "IFSC: ZZZZ0001234"]
        assert out["seller_printed"]["MAP"]["gstin"] == "36BBBBB0000B1ZU"
        with pytest.raises(HTTPException):
            await server.put_quote_settings({"seller": {"D&W": {"gstin": "NOT-A-GSTIN"}}}, user=ADMIN)
    run(go())
