"""Tests for the visual drag-and-drop Quotation Builder — extends the
existing Quote model (no separate Quotation collection) with optional
sections/layout_config/financial_summary. Same mongomock pattern as
tests/test_petty_cash.py.
"""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import quote_pdf  # noqa: E402
import quotation_templates  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER_TENANT_ADMIN = {"id": "u3", "tenant_id": "globex", "name": "Globex Admin", "role": "admin"}


@pytest.fixture(autouse=True)
def _mongomock_db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["quote_builder_test"])
    yield


async def _make_quote(user=ADMIN, **overrides):
    doc = {
        "id": "q1", "created_at": "2026-01-01T00:00:00+00:00", "quote_no": "Q-0001",
        "date": "2026-01-01", "customer": "Ramesh Kumar", "division": "Furniture",
    }
    doc.update(overrides)
    stamp(doc, "quotes", user)
    await server.db.quotes.insert_one(dict(doc))
    return doc


def test_quotation_templates_list_returns_the_three_seeded_templates():
    async def run():
        result = await server.quotation_templates_list(user=ADMIN)
        assert len(result) == 3
        ids = {t["id"] for t in result}
        assert ids == {"interior-modular-joinery", "architectural-doors-glazing", "surface-coatings-texture-paint"}
        assert all("section_count" in t for t in result)
    asyncio.run(run())


def test_normalize_quote_template_instantiates_sections_on_create():
    async def run():
        doc = {"quote_no": "Q-0002", "customer": "Priya", "template_id": "interior-modular-joinery"}
        await server.normalize_quote_template(doc, existing=None, user=ADMIN)
        assert doc["sections"] is not None
        assert len(doc["sections"]) == len(quotation_templates.get_template("interior-modular-joinery")["sections"])
        assert doc["layout_config"]["section_order"] == [s["id"] for s in doc["sections"]]
        assert doc["financial_summary"]["grand_total"] > 0
    asyncio.run(run())


def test_normalize_quote_template_takes_division_from_the_template():
    # Quote Builder has no division picker of its own — POST /quotes always
    # carries QuoteCreate's "Furniture" default via model_dump(), even when
    # the user clicked a D&W or MAP template. Without this, the new quote's
    # logo/terms/validity (division_preset) silently stayed Furniture's.
    async def run():
        doc = {"quote_no": "Q-0010", "customer": "Priya", "template_id": "architectural-doors-glazing",
               "division": "Furniture"}
        await server.normalize_quote_template(doc, existing=None, user=ADMIN)
        assert doc["division"] == "D&W"
    asyncio.run(run())


def test_normalize_quote_template_leaves_division_alone_on_update():
    # Editing an existing builder quote must not silently re-divisionize it
    # from its template on every save.
    async def run():
        doc = {"template_id": "architectural-doors-glazing", "division": "Furniture"}
        await server.normalize_quote_template(doc, existing={"id": "q1", "division": "Furniture"}, user=ADMIN)
        assert doc["division"] == "Furniture"
    asyncio.run(run())


def test_normalize_quote_template_never_overwrites_existing_sections():
    async def run():
        custom_sections = [{"id": "custom-1", "type": "TEXT_BLOCK", "title": "Custom", "text": "hand-written"}]
        doc = {"quote_no": "Q-0003", "customer": "Priya", "template_id": "interior-modular-joinery",
               "sections": custom_sections}
        await server.normalize_quote_template(doc, existing=None, user=ADMIN)
        assert doc["sections"] == custom_sections  # untouched — already had sections
    asyncio.run(run())


def test_normalize_quote_template_skips_instantiation_on_update():
    async def run():
        doc = {"template_id": "interior-modular-joinery"}
        await server.normalize_quote_template(doc, existing={"id": "q1"}, user=ADMIN)
        assert "sections" not in doc  # update path — template_id alone must not re-stamp sections
    asyncio.run(run())


def test_financial_summary_populated_for_legacy_flat_quote():
    async def run():
        # A QuoteWorkspace-shaped quote — no template_id, no sections, only
        # the pre-existing flat fields that page computes client-side.
        doc = {
            "quote_no": "Q-0004", "customer": "Legacy Co", "line_items": [{"description": "Door", "amount": 9000}],
            "subtotal": 9000, "discount": 500, "tax_total": 1530, "grand_total": 10030,
        }
        await server.normalize_quote_template(doc, existing=None, user=ADMIN)
        assert doc["financial_summary"] == {
            "subtotal": 9000, "total_discount": 500, "total_tax": 1530, "grand_total": 10030,
        }
        assert "sections" not in doc  # stays legacy-shaped, never gains sections
    asyncio.run(run())


def test_normalize_quote_template_skips_unrelated_partial_updates():
    async def run():
        doc = {"stage": "Sent"}  # e.g. a stage-only PUT, no financial fields touched
        await server.normalize_quote_template(doc, existing={"id": "q1", "grand_total": 5000}, user=ADMIN)
        assert "financial_summary" not in doc  # must not fabricate one from an unrelated write
    asyncio.run(run())


def test_line_item_arithmetic_aggregates_discount_and_gst_correctly():
    async def run():
        sections = [{
            "id": "s1", "type": "ITEM_GRID", "title": "Test Section",
            "items": [
                {"description": "Item A", "qty": 2, "unit_rate": 1000, "discount_pct": 10, "gst_rate": 18},
                {"description": "Item B", "qty": 1, "unit_rate": 500, "discount_pct": 0, "gst_rate": 18},
            ],
        }]
        summary = server._compute_quote_financials(sections)  # noqa: SLF001
        # Item A: subtotal 2000, discount 200, taxable 1800, tax 324, line_total 2124
        # Item B: subtotal 500, discount 0, taxable 500, tax 90, line_total 590
        assert summary["subtotal"] == 2500
        assert summary["total_discount"] == 200
        assert summary["total_tax"] == 414
        assert summary["grand_total"] == 2714
        assert sections[0]["items"][0]["line_total"] == 2124
        assert sections[0]["items"][1]["line_total"] == 590
    asyncio.run(run())


def test_blank_or_zero_qty_falls_back_to_a_single_unit():
    """A cleared or zero qty box bills one unit, not zero (server
    `lc.money(...) or 1`). The QuoteBuilder preview mirrors this exactly —
    locked here so neither side can drift to a 0 without the other."""
    async def run():
        sections = [{
            "id": "s1", "type": "ITEM_GRID", "title": "Blank qty",
            "items": [
                {"description": "cleared qty box", "qty": "", "unit_rate": 1000, "discount_pct": 0, "gst_rate": 18},
                {"description": "explicit zero", "qty": 0, "unit_rate": 900, "discount_pct": 0, "gst_rate": 18},
            ],
        }]
        summary = server._compute_quote_financials(sections)  # noqa: SLF001
        assert summary["subtotal"] == 1900
        assert sections[0]["items"][0]["line_total"] == 1180  # 1000 + 18%
        assert sections[0]["items"][1]["line_total"] == 1062  # 900 + 18%
    asyncio.run(run())


def test_each_line_is_rounded_to_paise_before_being_summed():
    """Per-line round-then-sum (not sum-then-round) is the server contract the
    builder preview has to reproduce, or preview and stored record disagree."""
    async def run():
        sections = [{
            "id": "s1", "type": "ITEM_GRID", "title": "Odd rates",
            "items": [
                {"description": "A", "qty": 3, "unit_rate": 333.333, "discount_pct": 7.5, "gst_rate": 18},
                {"description": "B", "qty": 7, "unit_rate": 101.017, "discount_pct": 3.33, "gst_rate": 12},
            ],
        }]
        summary = server._compute_quote_financials(sections)  # noqa: SLF001
        # A: subtotal round(999.999)=1000.0, disc round(75.0)=75.0,
        #    taxable 925.0, tax round(166.5)=166.5
        # B: subtotal round(707.119)=707.12, disc round(23.547...)=23.55,
        #    taxable 683.57, tax round(82.0284)=82.03
        assert summary["subtotal"] == 1707.12
        assert summary["total_discount"] == 98.55
        assert summary["total_tax"] == 248.53
        assert summary["grand_total"] == 1857.1
        assert sections[0]["items"][0]["line_total"] == 1091.5
        assert sections[0]["items"][1]["line_total"] == 765.6
    asyncio.run(run())


def test_get_quote_returns_persisted_sections():
    async def run():
        await _make_quote(sections=[{"id": "s1", "type": "TEXT_BLOCK", "title": "Scope", "text": "hello"}])
        quote = await server.get_quote("q1", user=ADMIN)
        assert quote["sections"][0]["text"] == "hello"
    asyncio.run(run())


def test_get_quote_404_for_missing_or_other_tenant_quote():
    async def run():
        await _make_quote(user=ADMIN)
        with pytest.raises(HTTPException) as exc:
            await server.get_quote("q1", user=OTHER_TENANT_ADMIN)
        assert exc.value.status_code == 404
    asyncio.run(run())


def test_drag_and_drop_section_reorder_persists():
    async def run():
        sections = [
            {"id": "a", "type": "TEXT_BLOCK", "title": "A", "text": ""},
            {"id": "b", "type": "TEXT_BLOCK", "title": "B", "text": ""},
        ]
        await _make_quote(sections=sections, layout_config={"section_order": ["a", "b"], "visible": {"a": True, "b": True}})

        # Simulates the drag-and-drop canvas's PATCH: new order persisted directly.
        new_order = {"section_order": ["b", "a"], "visible": {"a": True, "b": True}}
        owned = {"id": "q1", "tenant_id": "acme"}
        await server.db.quotes.update_one(owned, {"$set": {"layout_config": new_order}})

        quote = await server.get_quote("q1", user=ADMIN)
        assert quote["layout_config"]["section_order"] == ["b", "a"]
    asyncio.run(run())


def test_quote_pdf_returns_valid_pdf_bytes():
    async def run():
        doc = {"quote_no": "Q-0002", "customer": "Priya", "template_id": "interior-modular-joinery"}
        await server.normalize_quote_template(doc, existing=None, user=ADMIN)
        await _make_quote(id="q2", **{k: v for k, v in doc.items() if k != "id"})

        response = await server.quote_pdf("q2", user=ADMIN)
        assert response.media_type == "application/pdf"
        assert response.body.startswith(b"%PDF")
    asyncio.run(run())


def test_quote_pdf_renders_legacy_line_items_quote():
    async def run():
        doc = {
            "line_items": [{"description": "Main Door", "w": 3, "h": 7, "qty": 1, "rate": 8000, "sft": 21, "amount": 8000}],
            "subtotal": 8000, "discount": 0, "tax_total": 1440, "grand_total": 9440,
        }
        await server.normalize_quote_template(doc, existing=None, user=ADMIN)
        await _make_quote(id="q_legacy", **doc)

        response = await server.quote_pdf("q_legacy", user=ADMIN)
        assert response.media_type == "application/pdf"
        assert response.body.startswith(b"%PDF")
        # A real item table + financial summary render meaningfully more
        # bytes than a near-blank page (header + zeroed summary only).
        assert len(response.body) > 1500
    asyncio.run(run())


def test_quote_pdf_404_for_missing_quote():
    async def run():
        with pytest.raises(HTTPException) as exc:
            await server.quote_pdf("nope", user=ADMIN)
        assert exc.value.status_code == 404
    asyncio.run(run())


def test_builder_quote_prints_its_own_division_layout_not_a_generic_one(monkeypatch):
    """Reported: a MAP or D&W quote built in Quote Builder printed the same flat generic table
    regardless of division — Description/Qty/Rate/Disc%/GST%, no Finish, no Picture, no Width/Height
    — because _branded_builder_pdf hardcoded layout="builder". A Quote Builder quote is still a MAP
    quote: it must print MAP's real "finish" layout, with the item's Finish spec in its own column."""
    seen = {}
    real = quote_pdf.render

    def spy(**kw):
        seen.update(kw)
        return real(**kw)
    monkeypatch.setattr(server.qpdf, "render", spy)

    async def run():
        doc = {"id": "q_map", "quote_no": "Q-MAP", "customer": "Priya", "division": "MAP",
               "sections": [{"id": "s1", "type": "ITEM_GRID", "title": "Hall", "items": [
                   {"description": "East wall", "qty": 900, "unit_rate": 75, "gst_rate": 18,
                    "specs": {"finish": "Cimento"}},
               ]}]}
        await server.normalize_quote_template(doc, existing=None, user=ADMIN)
        await _make_quote(id="q_map", **{k: v for k, v in doc.items() if k != "id"})

        response = await server.quote_pdf("q_map", user=ADMIN)
        assert response.media_type == "application/pdf"
        assert seen["preset"]["layout"] == "finish"
        assert seen["lines"][0]["specs"]["finish"] == "Cimento"
    asyncio.run(run())


def test_price_item_bills_by_area_when_width_and_height_are_given():
    """Doors & Windows: a row with Width (mm) and Height (mm) filled bills by area (W×H/90,000 × qty) ×
    rate, the same formula lc.calc_line uses for a real D&W quote line — not qty × rate."""
    item = {"description": "W1", "w": 1800, "h": 1350, "qty": 2, "unit_rate": 1000, "gst_rate": 18}
    _, subtotal, discount, tax = server._price_item(item)  # noqa: SLF001
    # sft_each = 1800*1350/90000 = 27.0, sft = 54.0, subtotal = 54.0 * 1000
    assert item["sft_each"] == 27.0 and item["sft"] == 54.0
    assert subtotal == 54000.0 and discount == 0 and tax == 9720.0

    # No width/height at all: falls back to the ordinary qty × rate pricing, unaffected.
    plain = {"description": "Sofa", "qty": 2, "unit_rate": 1000, "gst_rate": 18}
    _, plain_subtotal, _, _ = server._price_item(plain)  # noqa: SLF001
    assert plain_subtotal == 2000.0 and "sft" not in plain


def test_old_flat_finish_field_falls_back_into_the_divisions_own_spec_column():
    """A builder item saved before item.specs existed only had a flat `finish` string. Printing it must
    not lose that value: it falls back into the division's own first column spec field (MAP: "finish")
    rather than disappearing from the Finish column."""
    quote = {"id": "q_old", "division": "MAP", "layout_config": {}, "financial_summary": {}, "sections": [
        {"id": "s1", "type": "ITEM_GRID", "title": "Hall",
         "items": [{"description": "East wall", "qty": 900, "unit_rate": 75, "gst_rate": 18, "finish": "Cimento"}]},
    ]}
    preset = quotation_templates.division_preset("acme", "MAP")

    async def run():
        lines, _totals, _extras = server._builder_lines(quote, preset, {"typologies": []})  # noqa: SLF001
        assert lines[0]["specs"]["finish"] == "Cimento"
    asyncio.run(run())


def test_builder_dw_item_resolves_its_chosen_typology_to_a_name_and_picture():
    """A Quote Builder D&W row picks a typology by code (item.typology, like the Quote Workspace's own
    Typology dropdown) instead of just typing free text — printing it must resolve the same library
    _branded_quote_pdf already uses: the typology's name, and its diagram picture when the row has no
    picture of its own."""
    quote = {"id": "q_dw", "division": "D&W", "layout_config": {}, "financial_summary": {}, "sections": [
        {"id": "s1", "type": "ITEM_GRID", "title": "Living Room",
         "items": [{"description": "", "qty": 1, "w": 1200, "h": 1500, "unit_rate": 1000, "gst_rate": 18,
                    "typology": "T-04"}]},
    ]}
    preset = quotation_templates.division_preset("acme", "D&W")
    settings = {"typologies": [{"code": "T-04", "name": "2 Track Sliding Window", "image": "data:image/jpeg;base64,abc"}]}

    async def run():
        lines, _totals, _extras = server._builder_lines(quote, preset, settings)  # noqa: SLF001
        assert lines[0]["typology_name"] == "2 Track Sliding Window"
        assert lines[0]["image_url"] == "data:image/jpeg;base64,abc"   # falls back to the typology's own diagram

        # A row's own uploaded picture always wins over the typology's diagram.
        quote["sections"][0]["items"][0]["image_url"] = "data:image/jpeg;base64,own-photo"
        lines2, _t, _e = server._builder_lines(quote, preset, settings)  # noqa: SLF001
        assert lines2[0]["image_url"] == "data:image/jpeg;base64,own-photo"

        # An unknown/blank typology code resolves to nothing, not an error.
        quote["sections"][0]["items"][0]["typology"] = ""
        quote["sections"][0]["items"][0]["image_url"] = ""
        lines3, _t2, _e2 = server._builder_lines(quote, preset, settings)  # noqa: SLF001
        assert lines3[0]["typology_name"] == "" and lines3[0]["image_url"] == ""
    asyncio.run(run())


def test_builder_item_picture_is_sanitized_like_any_other_form_line_picture():
    """An ITEM_GRID item's image_url goes through the same check as a hand-added product's photo
    (_form_line_picture): a real small data: URL is kept, garbage or an oversized one is dropped rather
    than bloating the document."""
    async def run():
        doc = {"quote_no": "Q-0020", "customer": "Priya", "division": "Furniture", "sections": [
            {"id": "s1", "type": "ITEM_GRID", "title": "Room", "items": [
                {"description": "Sofa", "qty": 1, "unit_rate": 1000, "gst_rate": 18,
                 "image_url": "data:image/jpeg;base64,/9j/abc"},
                {"description": "Chair", "qty": 1, "unit_rate": 500, "gst_rate": 18,
                 "image_url": "not-a-real-picture"},
            ]}]}
        await server.normalize_quote_template(doc, existing=None, user=ADMIN)
        assert doc["sections"][0]["items"][0]["image_url"] == "data:image/jpeg;base64,/9j/abc"
        assert doc["sections"][0]["items"][1]["image_url"] == ""
    asyncio.run(run())


def test_builder_quote_grand_total_is_not_zero_for_a_gst_extra_division():
    """MAP prints its GRAND TOTAL before GST (gst_extra: quote_pdf.render reads totals["before_tax"]
    for it, not totals["grand_total"]) — a builder quote's totals dict left that key out entirely, so
    every MAP (or any gst_extra division) quote built in Quote Builder silently printed ₹0 there."""
    quote = {"id": "q_zero", "division": "MAP", "layout_config": {}, "sections": [
        {"id": "s1", "type": "ITEM_GRID", "title": "Hall",
         "items": [{"description": "East wall", "qty": 900, "unit_rate": 75, "gst_rate": 18}]},
    ]}
    quote["financial_summary"] = server._compute_quote_financials(quote["sections"])  # noqa: SLF001
    preset = quotation_templates.division_preset("acme", "MAP")

    async def run():
        _lines, totals, _extras = server._builder_lines(quote, preset, {"typologies": []})  # noqa: SLF001
        assert totals["before_tax"] == 67500.0 and totals["before_tax"] > 0
    asyncio.run(run())


def test_tenant_isolation_on_quote_builder_endpoints():
    async def run():
        await _make_quote(user=ADMIN, id="q_acme")
        await _make_quote(user=OTHER_TENANT_ADMIN, id="q_globex")

        acme_quote = await server.get_quote("q_acme", user=ADMIN)
        assert acme_quote["id"] == "q_acme"
        with pytest.raises(HTTPException):
            await server.get_quote("q_globex", user=ADMIN)
        with pytest.raises(HTTPException):
            await server.quote_pdf("q_globex", user=ADMIN)
    asyncio.run(run())


def test_new_quote_must_say_who_it_is_for():
    """Quote Builder used to create a quotation named "New Customer" before anyone was chosen; leaving the screen
    then left a placeholder quotation behind. A new quotation now needs a customer, project, lead or name."""
    async def run():
        for name in ("", "  ", "New Customer", "new  customer"):
            with pytest.raises(HTTPException) as exc:
                await server.normalize_quote_template({"customer": name, "template_id": "x"}, existing=None, user=ADMIN)
            assert exc.value.status_code == 400
        # A linked customer / project / lead, or a real name (a name-only quote) is fine.
        for doc in ({"customer": "", "customer_id": "c1"}, {"customer": "", "project_id": "p1"},
                    {"customer": "New Customer", "lead_id": "l1"}, {"customer": "Ramesh Kumar"}):
            await server.normalize_quote_template(dict(doc), existing=None, user=ADMIN)
        # Editing an older placeholder quotation is never refused.
        await server.normalize_quote_template({"customer": "New Customer"}, existing={"id": "q1"}, user=ADMIN)
    asyncio.run(run())
