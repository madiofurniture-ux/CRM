"""MADIO's three quotation formats, figure for figure.

- Doors & Windows (Sai Silks / Kalamandir, AF-2610-182 /1): rate = MFG ₹/sft
  × 1.6, sft = W×H/90,000, Less : Discount 10%, transport, GST @ 18% on the
  taxable value and transport, net payable rounded, project summary.
- Furniture (Sohini Builders, AF-2602-100): unit price × qty, After
  Discount, H&T untaxed, GST 18% on the value after discount, TOTAL.
- MAP (Gammadion Studios, AF-2610-178): rate per sft × area, H & T Charges,
  GST (18%) Extra, GRAND TOTAL before GST.

Plus what keeps them honest: totals that follow the lines, the
manufacturer's rate hidden from staff who can't see landing prices,
typologies, strict specification lists, payment schedules and validity.
"""
import asyncio
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import quote_pdf  # noqa: E402
import quotation_templates as qt  # noqa: E402
import server  # noqa: E402
from models import QuoteLineCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
MANAGER = {"id": "u2", "tenant_id": "madio", "name": "GK", "role": "user", "role_id": "", "can_view_cost": True, "special_access": ["view_cost"]}  # holds the "Landing prices and cash" set (the old tick alone no longer shows them)
FLOOR = {"id": "u3", "tenant_id": "madio", "name": "Rooth", "role": "user", "role_id": ""}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}

# Sai Silks / Kalamandir revision /1: (W mm, H mm, MFG ₹/sft) per window, qty 1.
SAI_SILKS = [(2115, 1800, 985), (2400, 1890, 945), (2400, 1950, 940), (2400, 1950, 940), (2400, 1950, 940),
             (1800, 1200, 1075), (2115, 1800, 985), (1800, 1200, 1075), (1800, 1200, 1075), (1800, 2200, 980),
             (1800, 1200, 1075), (1800, 1200, 1075)]


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["quote_formats"])


def run(c):
    return asyncio.run(c)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


create_line = _route("/api/quote-lines", "POST")
update_line = _route("/api/quote-lines/{item_id}", "PUT")
delete_line = _route("/api/quote-lines/{item_id}", "DELETE")
list_lines = _route("/api/quote-lines", "GET")
update_quote = _route("/api/quotes/{item_id}", "PUT")


async def _quote(division, user=ADMIN, qid="q1", **extra):
    doc = {"quote_no": "", "date": "2026-10-07", "customer": "Sai Silks (Kalamandir) Ltd", "division": division,
           **extra}
    await server.normalize_quote_template(doc, None, user)
    doc.update(id=qid, version=1, created_at="2026-10-07", tenant_id=user["tenant_id"])
    await server.db.quotes.insert_one(dict(doc))
    return doc


async def _line(qid, user=ADMIN, **fields):
    fields.setdefault("version", 1)
    return await create_line(QuoteLineCreate(quote_id=qid, **fields), user=user)


async def _stored(qid="q1"):
    return await server.db.quotes.find_one({"id": qid}, {"_id": 0})


# ── Doors & Windows ────────────────────────────────────────────────────────
def test_dw_sai_silks_quote_figure_for_figure():
    async def go():
        q = await _quote("D&W")
        assert q["valid_until"] == "2026-10-10"                   # 3 days: aluminium prices move
        for w, h, mfg in SAI_SILKS:
            await _line("q1", user=MANAGER, dim_unit="mm", w=w, h=h, qty=1, cost_rate=mfg, rate_auto=True,
                        specs={"glass": "6 mm Toughen", "location": "1st Floor"})
        ws = await server.quote_workspace("q1", user=MANAGER)
        assert [l["rate"] for l in ws["lines"]][:3] == [1576, 1512, 1504]        # MFG × 1.6
        assert ws["lines"][9]["sft_each"] == 44 and ws["lines"][9]["amount"] == 68992   # 980 × 1.6 × 44
        assert ws["subtotal"] == 719550.4
        saved = await server.quote_save_total("q1", {"discount_pct": 10, "transport": 24000}, user=MANAGER)
        assert saved["discount"] == 71955.04 and saved["value"] == 647595.36
        # GST @ 18% on the taxable value and the transport, as the template computes it.
        assert saved["tax_total"] == 120887.16
        # The template rounds DOWN to the hundred (ROUNDDOWN(total, -2)): AF-2610-182/1 nets ₹7,92,400.
        assert saved["grand_total"] == 792400 and saved["round_off"] == -82.52
        ws = await server.quote_workspace("q1", user=MANAGER)
        assert ws["summary"]["openings"] == 12 and ws["summary"]["sft"] == 455
        assert ws["summary"]["avg_rate"] == 1423.29                # on the value after discount
        assert [(s["pct"], s["amount"]) for s in ws["payment_schedule"]] == [(70, 554680), (20, 158480),
                                                                            (10, 79240)]
        cost = ws["cost_summary"]
        assert cost["cost"] == 449719.0 and cost["lines_costed"] == 12
        assert cost["margin"] == 197876.36 and cost["margin_pct"] == 30.6
        assert ws["preset"]["markup"] == 1.6
    run(go())


def test_mfg_rate_and_markup_never_reach_staff_who_cannot_see_landing_prices():
    async def go():
        await _quote("D&W")
        line = await _line("q1", user=MANAGER, dim_unit="mm", w=1800, h=1200, cost_rate=1075, rate_auto=True)
        assert line["cost_rate"] == 1075 and line["rate"] == 1720
        floor_ws = await server.quote_workspace("q1", user=FLOOR)
        assert "cost_rate" not in floor_ws["lines"][0] and "cost_summary" not in floor_ws
        assert "markup" not in floor_ws["preset"]
        assert all("cost_rate" not in l for l in await list_lines(user=FLOOR))
        assert "markup" not in await server.get_quote_settings(user=FLOOR)
        # Floor staff edit the line: the MFG rate they can't see survives, and
        # they can't set one.
        edited = await update_line(line["id"], {"qty": 2, "cost_rate": 1}, user=FLOOR)
        assert "cost_rate" not in edited
        stored = await server.db.quote_lines.find_one({"id": line["id"]})
        assert stored["cost_rate"] == 1075 and stored["rate"] == 1720 and stored["qty"] == 2
        # Typing a rate takes the line off MFG × markup.
        await update_line(line["id"], {"rate": 1650, "rate_auto": False}, user=FLOOR)
        assert (await server.db.quote_lines.find_one({"id": line["id"]}))["rate"] == 1650
        # The sales order never carries the manufacturer's rate.
        sale, _ = await server._generate_sales_order_and_project(await _stored(), ADMIN)
        assert all("cost_rate" not in l and "rate_auto" not in l for l in sale["line_items"])
        assert sale["value"] == (await _stored())["grand_total"] > 0
    run(go())


def test_typology_fills_the_pattern_and_prints_its_diagram(monkeypatch):
    seen = {}
    real = quote_pdf.render
    monkeypatch.setattr(server.qpdf, "render", lambda **kw: (seen.update(kw), real(**kw))[1])

    async def go():
        st = await server.get_quote_settings(user=FLOOR)
        assert [t["code"] for t in st["typologies"]][:2] == ["T-01", "T-02"] and len(st["typologies"]) == 84
        assert sum(1 for t in st["typologies"] if t["image"].startswith("data:image/png;base64,")) == 84
        await _quote("D&W")
        line = await _line("q1", dim_unit="mm", w=2115, h=1800, rate=1576,
                           specs={"glass": "6 mm Toughen"})
        line = await update_line(line["id"], {"typology": "T-01"}, user=FLOOR)
        assert line["specs"]["pattern"] == "3 Track 3 Shutter" and line["specs"]["glass"] == "6 mm Toughen"
        with pytest.raises(HTTPException):
            await update_line(line["id"], {"typology": "T-99"}, user=FLOOR)
        resp = await server.quote_pdf("q1", user=ADMIN)
        assert resp.body[:4] == b"%PDF"
        printed = seen["lines"][0]
        assert printed["typology_name"] == "Sliding Window – 3 Track" and printed["image_url"].startswith("data:image")
        assert any("integrates 6 mm Toughened glass as specified" in h for h in seen["preset"]["highlights"])
    run(go())


def test_typology_library_defaults_endpoint_lets_an_admin_preview_before_adopting():
    """Master Data's "Load the latest library" button: a read-only look at QUOTE_TYPOLOGY_DEFAULTS, separate
    from the company's own saved typologies (which PUT /quote-settings still owns), so code catching up with a
    newer design library never silently changes what a live tenant already saved."""
    async def go():
        defaults = await server.get_typology_library_defaults(user=ADMIN)
        assert len(defaults["typologies"]) == len(server.QUOTE_TYPOLOGY_DEFAULTS["madio"]) == 84
        assert defaults["typologies"][0]["code"] == "T-01"
        assert all(t["image"].startswith("data:image/png;base64,") for t in defaults["typologies"])
        # Saving fewer rows (as if the admin had trimmed the preview) is still a normal library save.
        trimmed = defaults["typologies"][:5]
        out = await server.put_quote_settings({"typologies": trimmed}, user=ADMIN)
        assert [t["code"] for t in out["typologies"]] == [t["code"] for t in trimmed]
    run(go())


def test_typology_category_round_trips_and_is_optional():
    async def go():
        st = await server.get_quote_settings(user=FLOOR)
        categories = {t["category"] for t in st["typologies"]}
        assert categories == set(server.PICKLIST_COMPANY_DEFAULTS["madio"]["dw_categories"])
        out = await server.put_quote_settings(
            {"typologies": [{"code": "T-01", "name": "Sliding Window – 3 Track", "pattern": "3 Track 3 Shutter",
                             "category": "Sliding Window – 3/4 Panel"},
                            {"code": "T-99", "name": "No category set", "pattern": ""}]},
            user=ADMIN)
        by_code = {t["code"]: t for t in out["typologies"]}
        assert by_code["T-01"]["category"] == "Sliding Window – 3/4 Panel"
        assert by_code["T-99"]["category"] == ""                          # never required
    run(go())


def test_strict_specification_lists():
    async def go():
        await _quote("D&W")
        line = await _line("q1", dim_unit="mm", w=1000, h=1000, specs={"series": "madio domal 27"})
        assert line["specs"]["series"] == "Madio Domal 27"              # the list's own spelling
        with pytest.raises(HTTPException) as e:
            await update_line(line["id"], {"specs": {**line["specs"], "glass": "Unobtanium"}}, user=FLOOR)
        assert e.value.status_code == 400
        # Locations and colour names suggest only.
        ok = await update_line(line["id"], {"specs": {**line["specs"], "location": "2nd Floor Kitchen W2"}},
                               user=FLOOR)
        assert ok["specs"]["location"] == "2nd Floor Kitchen W2"
        # A company without its own lists accepts anything.
        await _quote("D&W", user=OTHER, qid="q9")
        assert (await _line("q9", user=OTHER, dim_unit="mm", specs={"glass": "Anything"}))["specs"]["glass"] == "Anything"
    run(go())


def test_revision_number_and_aluminium_rate_term(monkeypatch):
    seen = {}
    real = quote_pdf.render
    monkeypatch.setattr(server.qpdf, "render", lambda **kw: (seen.update(kw), real(**kw))[1])

    async def go():
        await server.put_quote_settings({"aluminium_rate": "480"}, user=ADMIN)
        q = await _quote("D&W", by_user="GK")
        assert q["extra"] == {"aluminium_rate": "480"}
        await _line("q1", dim_unit="mm", w=1800, h=1200, rate=1720)
        await server.quote_revise("q1", user=ADMIN)
        ws = await server.quote_workspace("q1", user=ADMIN)
        assert ws["quote"]["display_no"] == f"{q['quote_no']} /1"
        await server.quote_pdf("q1", user=ADMIN)
        assert seen["quote"]["quote_no"] == f"{q['quote_no']} /1"
        assert seen["terms"][-1] == "Aluminium Alloy 6063 price at the time of quotation: ₹480/kg plus GST."
        assert seen["quote"]["by_user"] == "GK"                   # printed as "Prepared by"
    run(go())


def test_invoice_taxes_transport_when_the_division_does():
    lines = lc.invoice_lines_from_sale([{"w": 0, "h": 0, "qty": 1, "rate": 1000}], 0, 18, 0, "x",
                                       transport=500, transport_tax_pct=18)
    assert lines[-1]["description"] == "Transport / Handling" and lines[-1]["tax_pct"] == 18
    untaxed = lc.invoice_lines_from_sale([{"qty": 1, "rate": 1000}], 0, 18, 0, "x", transport=500)
    assert untaxed[-1]["tax_pct"] == 0


# ── Furniture ──────────────────────────────────────────────────────────────
def test_furniture_sohini_builders_quote(monkeypatch):
    seen = {}
    real = quote_pdf.render
    monkeypatch.setattr(server.qpdf, "render", lambda **kw: (seen.update(kw), real(**kw))[1])

    async def go():
        q = await _quote("Furniture", customer="Sohini Builders LLP")
        assert q["valid_until"] == "2026-10-14"                   # 7 days, as its terms say
        await _line("q1", description="Decon Weaving Metal Accent Chairs", qty=8, rate=21240, model_no="FRN-1012",
                    specs={"colour": "Tan leather", "size": "W-60 × D-60 × H-80"})
        saved = await server.quote_save_total("q1", {"discount": 49920, "transport": 4000}, user=ADMIN)
        assert saved["subtotal"] == 169920 and saved["value"] == 120000          # After Discount
        assert saved["tax_total"] == 21600 and saved["grand_total"] == 145600    # H&T untaxed
        ws = await server.quote_workspace("q1", user=ADMIN)
        # 90% / 10%, the split the Furniture terms themselves state.
        assert [(s["label"], s["amount"]) for s in ws["payment_schedule"]] == [("Advance with PO", 131040),
                                                                              ("Before delivery", 14560)]
        resp = await server.quote_pdf("q1", user=ADMIN)
        assert resp.body[:4] == b"%PDF"
        assert seen["preset"]["discount_style"] == "after" and seen["lines"][0]["model_no"] == "FRN-1012"
        assert seen["preset"]["total_label"] == "TOTAL"
    run(go())


# ── MAP ────────────────────────────────────────────────────────────────────
def test_map_gammadion_quote_gst_extra(monkeypatch):
    seen = {}
    real = quote_pdf.render
    monkeypatch.setattr(server.qpdf, "render", lambda **kw: (seen.update(kw), real(**kw))[1])

    async def go():
        await _quote("MAP", customer="M/s Gammadion Studios")
        await _line("q1", description="Exterior Walls", qty=3300, rate=280,
                    specs={"finish": "Travertine Cimento WS", "colour": "AMD 26031607"})
        saved = await server.quote_save_total("q1", {"discount": 0, "transport": 12000}, user=ADMIN)
        assert saved["subtotal"] == 924000
        ws = await server.quote_workspace("q1", user=ADMIN)
        # An area typed straight in counts toward the project summary.
        assert (ws["summary"]["openings"], ws["summary"]["sft"], ws["summary"]["avg_rate"]) == (1, 3300, 280)
        # GRAND TOTAL on the quotation is before GST; the order value keeps GST.
        assert ws["totals"]["before_tax"] == 936000 and ws["preset"]["gst_extra"] is True
        assert saved["grand_total"] == 1104480 and saved["tax_total"] == 168480
        assert len(ws["payment_schedule"]) == 1
        # The sheet shows Total Before GST, the GST in rupees and a GRAND TOTAL that includes it; the terms say so.
        map_terms = qt.division_preset("madio", "MAP")["terms"]
        assert any("GST" in t and "included in the grand total" in t for t in map_terms)
        rows = quote_pdf.totals_rows(ws["quote"], ws["totals"], ws["preset"])
        assert ("Total Before GST", 936000, True) in rows and ("GST (18%)", 168480, False) in rows
        assert quote_pdf.payable(ws["totals"], ws["preset"]) == ("GRAND TOTAL (INCL. GST)", 1104480)
        resp = await server.quote_pdf("q1", user=ADMIN)
        assert resp.body[:4] == b"%PDF" and seen["preset"]["layout"] == "finish"
    run(go())


def test_map_area_includes_wastage():
    line = lc.calc_line({"w": 6, "h": 15.5, "qty": 1, "rate": 220, "wastage_pct": 10})
    assert (line["sft_measured"], line["sft"], line["amount"]) == (93, 102.3, 22506)
    assert lc.calc_line({"qty": 113, "rate": 220, "wastage_pct": 10})["amount"] == 24860   # typed area stays as typed


def test_map_finishes_default_list_is_the_full_texture_price_list():
    """Nov 2026: MADIO's 17-texture price list (low to high selling price) added to the original two
    ("Cimento - WS", "Travertine Cimento WS"), kept because the same list is also strict for Architect
    Studio's finish_type attribute (studio_catalogue.py) — dropping them would refuse real products
    already saved with one. The quote line's own Finish field (quotation_templates.MAP_SPEC_FIELDS)
    is NOT strict, so this is only its suggested list; an older quotation's text is never re-checked."""
    finishes = server.PICKLIST_COMPANY_DEFAULTS["madio"]["map_finishes"]
    assert finishes == ["Lime Wash", "Pearl Dazzle", "Stucco Marbre", "Marmarino", "Silcol", "Oyster",
                        "2D Metallic", "Pearl Polo", "Cimento", "Aar Coat (LC)", "Stencils Without Embose",
                        "Lime Wash Premium", "Stencils with Embose", "Sculp Paste (Stone Effect)",
                        "Patina Effect", "Rust Effect", "Gold / Silver Leafing Art",
                        "Cimento - WS", "Travertine Cimento WS"]
    assert len(finishes) == len(set(finishes)) == 19                   # no duplicates
    assert not any(f["key"] == "finish" and f.get("strict") for f in qt.MAP_SPEC_FIELDS)


# ── totals follow the lines ────────────────────────────────────────────────
def test_stored_totals_follow_line_changes_and_recheck_the_discount():
    async def go():
        await _quote("Furniture")
        a = await _line("q1", qty=1, rate=150000)
        b = await _line("q1", qty=1, rate=50000)
        assert (await _stored())["grand_total"] == 236000                      # 2,00,000 + 18%
        await server.quote_save_total("q1", {"discount": 10000}, user=ADMIN)    # 5%: no sign-off needed
        assert (await _stored())["approval"] == ""
        await delete_line(a["id"], user=ADMIN)                                 # now 20% of what's left
        q = await _stored()
        assert q["subtotal"] == 50000 and q["grand_total"] == 47200 and q["approval"] == "pending"
        await delete_line(b["id"], user=ADMIN)
        q = await _stored()
        assert q["grand_total"] == 0 and q["priced_by_lines"] is True
    run(go())


def test_a_typed_value_without_lines_is_left_alone():
    async def go():
        await server.db.quotes.insert_one({"id": "legacy", "tenant_id": "madio", "quote_no": "AF-1", "date": "2026-01-01",
                                           "customer": "Old", "division": "Furniture", "version": 1,
                                           "value": 50000, "grand_total": 59000})
        await update_quote("legacy", {"remarks": "called"}, user=ADMIN)
        q = await _stored("legacy")
        assert (q["value"], q["grand_total"]) == (50000, 59000)
    run(go())


def test_percentage_discount_follows_the_subtotal_and_keeps_its_approval():
    async def go():
        await _quote("D&W")
        line = await _line("q1", dim_unit="mm", w=3000, h=3000, rate=1000)        # 100 sft
        saved = await server.quote_save_total("q1", {"discount_pct": 15}, user=ADMIN)
        assert saved["discount"] == 15000 and saved["approval"] == "pending"
        await server.quote_approve("q1", {"approved": False}, user=ADMIN)
        await server.db.quotes.update_one({"id": "q1"}, {"$set": {"approval": "approved"}})
        await update_line(line["id"], {"qty": 2}, user=ADMIN)                     # same 15% of more
        q = await _stored()
        assert q["discount"] == 30000 and q["approval"] == "approved"
        with pytest.raises(HTTPException):
            await server.quote_save_total("q1", {"discount_pct": 120}, user=ADMIN)
        # A plain edit can't change the % behind an approval's back.
        await update_quote("q1", {"discount_pct": 60}, user=ADMIN)
        assert (await _stored())["discount_pct"] == 15
    run(go())


def test_line_fields_give_map_its_finish_dropdown_and_say_its_quantity_is_an_area():
    """New Quotation's inline line editor has no SKU for the division's own spec fields the way the Quote
    Workspace does (reported: a MAP line there has no Finish/Colour, nowhere to put location, and "auto load
    price" never had real stock to load from) — this is the preset lookup it needs, before the quote itself
    exists to call GET /quotes/{id}/workspace for one."""
    route = next(r for r in server.api.routes
                if getattr(r, "path", "") == "/api/quote-settings/line-fields/{division}").endpoint

    async def go():
        got = await route("MAP", user=ADMIN)
        assert got["area_priced"] is True
        assert got["layout"] == "finish"
        assert {f["key"] for f in got["spec_fields"]} == {"finish", "colour"}
        finish = next(f for f in got["spec_fields"] if f["key"] == "finish")
        assert finish["list"] == "map_finishes"

        furniture = await route("Furniture", user=ADMIN)
        assert furniture["area_priced"] is False
        assert furniture["layout"] == "catalogue"
        assert {f["key"] for f in furniture["spec_fields"]} == {"colour", "size"}

        dw = await route("D&W", user=ADMIN)
        assert dw["layout"] == "openings"
    run(go())


# ── settings, schedules, validity ─────────────────────────────────────────
def test_quote_settings_are_admin_only_and_checked():
    route = next(r for r in server.api.routes if getattr(r, "path", "") == "/api/quote-settings"
                 and "PUT" in r.methods)
    assert any(d.call is server.require_admin for d in route.dependant.dependencies)

    async def go():
        out = await server.put_quote_settings({"markup": {"D&W": 1.5}}, user=ADMIN)
        assert out["markup"]["D&W"] == 1.5
        await _quote("D&W")
        line = await _line("q1", user=MANAGER, dim_unit="mm", w=1800, h=1200, cost_rate=1000, rate_auto=True)
        assert line["rate"] == 1500
        for bad in ({"markup": {"D&W": 25}}, {"aluminium_rate": "lots"},
                    {"typologies": [{"code": "", "name": "x"}]},
                    {"typologies": [{"code": "A", "name": "x"}, {"code": "a", "name": "y"}]},
                    {"typologies": [{"code": "A", "name": "x", "image": "data:image/svg+xml;base64,AAAA"}]}):
            with pytest.raises(HTTPException):
                await server.put_quote_settings(bad, user=ADMIN)
        saved = await server.put_quote_settings({"typologies": [{"code": "D1", "name": "Pivot door",
                                                                 "pattern": "Pivot 1 Shutter"}]}, user=ADMIN)
        assert [t["code"] for t in saved["typologies"]] == ["D1"]
    run(go())


def test_payment_schedule_and_validity_rules():
    plans = qt.division_preset("madio", "D&W")["payment_plans"]
    assert [s["amount"] for s in lc.payment_schedule(100000, plans)] == [100000]          # up to ₹1,00,000
    assert [s["amount"] for s in lc.payment_schedule(100001, plans)] == [70001, 20000, 10000.0]
    assert lc.payment_schedule(0, plans) == []
    assert qt.division_preset("madio", "MAP")["gst_extra"] is True
    assert qt.division_preset("studio", "MAP")["gst_extra"] is False                    # MADIO's practice only

    async def go():
        q = await _quote("MAP")
        assert q["valid_until"] == (date(2026, 10, 7) + timedelta(days=lc.QUOTE_VALIDITY_DAYS)).isoformat()
        other = await _quote("D&W", user=OTHER, qid="q9")
        assert other["valid_until"] == (date(2026, 10, 7) + timedelta(days=lc.QUOTE_VALIDITY_DAYS)).isoformat()
    run(go())


# ---------- GST: any rate from 0 to 28 can be typed, and the printed GST term follows it ----------

def test_gst_rate_can_be_typed_and_the_totals_follow():
    async def go():
        await _quote("Furniture")
        await _line("q1", description="Sofa", qty=1, rate=100000)
        # 18% on half the value of a part-billed order is quoted as 9%.
        saved = await server.quote_save_total("q1", {"discount": 0, "tax_pct": 9}, user=ADMIN)
        assert (saved["tax_pct"], saved["tax_total"], saved["grand_total"]) == (9, 9000, 109000)
        saved = await server.quote_save_total("q1", {"discount": 0, "tax_pct": "7.5"}, user=ADMIN)
        assert (saved["tax_pct"], saved["tax_total"]) == (7.5, 7500)
        saved = await server.quote_save_total("q1", {"discount": 0, "tax_pct": 0}, user=ADMIN)
        assert (saved["tax_pct"], saved["grand_total"]) == (0, 100000)
        for bad in (28.5, -1, "eighteen"):
            with pytest.raises(HTTPException) as e:
                await server.quote_save_total("q1", {"discount": 0, "tax_pct": bad}, user=ADMIN)
            assert e.value.status_code == 400
        assert (await server.db.quotes.find_one({"id": "q1"}))["tax_pct"] == 0          # a refused rate changes nothing
    run(go())


def test_the_standard_gst_term_states_the_quotations_own_rate():
    dw_18 = "GST @ 18% will be applied on all applicable charges."

    async def go():
        q = await _quote("D&W")
        assert dw_18 in q["terms"] and q["tax_pct"] == 18
        await _line("q1", dim_unit="mm", w=1800, h=1200, rate=1720)
        saved = await server.quote_save_total("q1", {"discount": 0, "tax_pct": 12}, user=ADMIN)
        assert "GST @ 12% will be applied on all applicable charges." in saved["terms"] and dw_18 not in saved["terms"]
        assert saved["terms"].index("GST @ 12% will be applied on all applicable charges.") == q["terms"].index(dw_18)
        assert "GST @ 12%" in saved["remarks"]                      # the text block older screens read stays in step
        # A quotation made at its own rate says so from the start; MAP's "GST extra" term too.
        q2 = await _quote("D&W", qid="q2", tax_pct=5)
        assert "GST @ 5% will be applied on all applicable charges." in q2["terms"]
        q3 = await _quote("MAP", qid="q3", tax_pct=12)
        assert "GST (12%) is shown above and included in the grand total." in q3["terms"]
        # Changing the rate from the quotation form restates it as well.
        out = await update_quote("q3", {"tax_pct": 18}, user=ADMIN)
        assert "GST (18%) is shown above and included in the grand total." in out["terms"]
    run(go())


def test_older_and_hand_written_gst_terms():
    async def go():
        q = await _quote("D&W")
        own = "GST as per Government norms at the time of billing."
        legacy = "18% GST will be applied on all applicable charges."        # how the term read before Nov 2026
        await server.db.quotes.update_one({"id": "q1"}, {"$set": {"terms": [q["terms"][0], legacy, own]}})
        await _line("q1", dim_unit="mm", w=1800, h=1200, rate=1720)
        saved = await server.quote_save_total("q1", {"discount": 0, "tax_pct": 9}, user=ADMIN)
        # the old standard wording is restated; a term someone worded themselves is theirs
        assert saved["terms"] == [q["terms"][0], "GST @ 9% will be applied on all applicable charges.", own]
        # Furniture's terms name no rate, so nothing is rewritten there.
        f = await _quote("Furniture", qid="q5")
        await _line("q5", description="Chair", qty=1, rate=1000)
        assert (await server.quote_save_total("q5", {"discount": 0, "tax_pct": 9}, user=ADMIN))["terms"] == f["terms"]
    run(go())


def test_new_furniture_and_dw_quotations_start_with_the_sheets_terms():
    furn = qt.division_preset("madio", "Furniture")["terms"]
    assert len(furn) == 16 and furn[0].startswith("Individual product prices quoted are exclusive of GST")
    assert any("90% advance" in t for t in furn) and furn[-1] == "All disputes are subject to Hyderabad jurisdiction."
    dw = qt.division_preset("madio", "D&W")["terms"]
    assert len(dw) == 14 and "GST @ 18% will be applied on all applicable charges." in dw
    assert not any("{gst}" in t for d in ("Furniture", "D&W", "MAP") for t in qt.division_preset("madio", d)["terms"])


# ---------- A line's own discount (Furniture: unit price, discount %, After Discount) ----------

def _pdf_text(body: bytes) -> str:
    import io
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(body)).pages)


def test_a_line_discount_keeps_the_list_price_and_bills_the_discounted_one():
    async def go():
        await _quote("Furniture")
        sofa = await _line("q1", description="Sofa", qty=1, rate=480000, mrp=480000, discount_pct=30)
        assert (sofa["mrp"], sofa["rate"], sofa["discount_pct"]) == (480000, 336000, 30)
        # No list price given: the rate typed is the list price.
        chair = await _line("q1", description="Chair", qty=6, rate=28000, discount_pct=40)
        assert (chair["mrp"], chair["rate"]) == (28000, 16800)
        plain = await _line("q1", description="Stool", qty=1, rate=28500)
        assert (plain["rate"], plain["discount_pct"]) == (28500, 0)
        ws = await server.quote_workspace("q1", user=ADMIN)
        by = {l["description"]: l for l in ws["lines"]}
        assert (by["Sofa"]["amount"], by["Sofa"]["list_amount"]) == (336000, 480000)
        assert (by["Chair"]["amount"], by["Chair"]["list_amount"]) == (100800, 168000)
        assert "list_amount" not in by["Stool"]
        # The quotation's subtotal, and so the order value, is after the lines' discounts.
        assert ws["subtotal"] == 336000 + 100800 + 28500
        assert ws["discounts"]["list_total"] == 480000 + 168000 + 28500
        assert ws["discounts"]["saved"] == 144000 + 67200
        assert (await _stored())["subtotal"] == 465300
        # Saving the line again (the screen sends the whole line) changes nothing; a new unit price re-prices it.
        again = await update_line(sofa["id"], {**sofa, "qty": 1}, user=ADMIN)
        assert (again["mrp"], again["rate"]) == (480000, 336000)
        dearer = await update_line(sofa["id"], {"mrp": 500000}, user=ADMIN)
        assert dearer["rate"] == 350000
        # Taking the discount off puts the line back at its list price.
        cleared = await update_line(chair["id"], {"discount_pct": 0}, user=ADMIN)
        assert (cleared["rate"], cleared["discount_pct"]) == (28000, 0)
        for bad in (101, -5):
            with pytest.raises(HTTPException) as e:
                await update_line(chair["id"], {"discount_pct": bad}, user=ADMIN)
            assert e.value.status_code == 400
    run(go())


def test_a_line_discount_past_the_limit_needs_sign_off():
    async def go():
        await _quote("Furniture")
        a = await _line("q1", description="Sofa", qty=1, rate=100000, discount_pct=45)
        b = await _line("q1", description="Chair", qty=2, rate=10000)
        assert (await _stored())["approval"] == ""                       # 45% is the limit, not past it
        await update_line(a["id"], {"discount_pct": 50}, user=ADMIN)
        ws = await server.quote_workspace("q1", user=FLOOR)
        assert ws["quote"]["approval"] == "pending"
        assert ws["discounts"]["over"] == [{"id": a["id"], "pct": 50}] and ws["discounts"]["limit"] == 45
        assert ws["discounts"]["by_total"] is False
        # Signed off at 50%: a smaller discount on that line still stands, a bigger one or another line does not.
        await server.db.quotes.update_one({"id": "q1"}, {"$set": {"approval": "approved", "approved_by": "admin"}})
        await update_line(a["id"], {"discount_pct": 48}, user=ADMIN)
        assert (await _stored())["approval"] == "approved"
        await update_line(b["id"], {"qty": 3}, user=ADMIN)                # an ordinary edit keeps the sign-off
        assert (await _stored())["approval"] == "approved"
        await update_line(a["id"], {"discount_pct": 55}, user=ADMIN)
        assert (await _stored())["approval"] == "pending" and (await _stored())["approved_by"] == ""
        await server.db.quotes.update_one({"id": "q1"}, {"$set": {"approval": "approved"}})
        await update_line(b["id"], {"discount_pct": 60}, user=ADMIN)       # a second line past the limit
        assert (await _stored())["approval"] == "pending"
        # Rejected, then changed: it is asked again. Back within the limit: nothing to sign.
        await server.db.quotes.update_one({"id": "q1"}, {"$set": {"approval": "rejected"}})
        await update_line(b["id"], {"discount_pct": 50}, user=ADMIN)
        assert (await _stored())["approval"] == "pending"
        await update_line(a["id"], {"discount_pct": 40}, user=ADMIN)
        await update_line(b["id"], {"discount_pct": 0}, user=ADMIN)
        st = await _stored()
        assert (st["approval"], st["line_discount_sig"]) == ("", "")
    run(go())


def test_the_line_discount_limit_is_the_companys_own():
    async def go():
        assert (await server.get_quote_settings(user=FLOOR))["line_discount_limit"] == 45
        await _quote("Furniture")
        a = await _line("q1", description="Sofa", qty=1, rate=100000, discount_pct=50)
        assert (await _stored())["approval"] == "pending"
        out = await server.put_quote_settings({"line_discount_limit": "60"}, user=ADMIN)
        assert out["line_discount_limit"] == 60
        await update_line(a["id"], {"qty": 1}, user=ADMIN)
        assert (await _stored())["approval"] == ""
        for bad in (101, -1, "lots"):
            with pytest.raises(HTTPException) as e:
                await server.put_quote_settings({"line_discount_limit": bad}, user=ADMIN)
            assert e.value.status_code == 400
        # Another company keeps its own limit.
        assert (await server.get_quote_settings(user=OTHER))["line_discount_limit"] == 45
    run(go())


def test_the_whole_quotation_discount_rule_still_applies_beside_line_discounts():
    async def go():
        await _quote("Furniture")
        await _line("q1", description="Sofa", qty=1, rate=100000, discount_pct=20)       # within the line limit
        saved = await server.quote_save_total("q1", {"discount": 9000}, user=ADMIN)       # > 10% of 80,000
        assert saved["approval"] == "pending"
        ws = await server.quote_workspace("q1", user=ADMIN)
        assert ws["discounts"]["by_total"] is True and ws["discounts"]["over"] == []
        saved = await server.quote_save_total("q1", {"discount": 8000}, user=ADMIN)
        assert saved["approval"] == ""
    run(go())


def test_the_furniture_quotation_prints_unit_price_amount_and_after_discount():
    async def go():
        await _quote("Furniture")
        await _line("q1", description="Sofa", qty=1, rate=480000, discount_pct=30, model_no="MFWC")
        await _line("q1", description="Chair", qty=6, rate=28000)
        text = _pdf_text((await server.quote_pdf("q1", user=ADMIN)).body)
        assert "After Discount" in text and "(30% off)" in text
        flat = text.replace(",", "")
        assert "480000" in flat and "336000" in flat          # the unit price and what it comes to
        assert "648000" in flat and "504000" in flat          # Sub Total at list prices, then After Discount
        # Without any line discount the catalogue prints as before: no extra column.
        await _quote("Furniture", qid="q2")
        await _line("q2", description="Chair", qty=6, rate=28000)
        assert "After Discount" not in _pdf_text((await server.quote_pdf("q2", user=ADMIN)).body)
    run(go())


def test_doors_and_windows_prints_section_and_finish_as_on_its_quotation():
    async def go():
        await _quote("D&W")
        await _line("q1", dim_unit="mm", w=2440, h=1830, qty=2, rate=2635,
                    specs={"pattern": "2 Track 2 Shutter", "section": "CPHN REGULAR", "color_type": "Akzonobel Coating"})
        text = _pdf_text((await server.quote_pdf("q1", user=ADMIN)).body)
        assert "Section: CPHN REGULAR" in text and "Finish: Akzonobel Coating" in text
        assert "Section Company:" not in text and "Color Type:" not in text
    run(go())


# ---------- Export: the quotation as an Excel workbook, from the same data as the PDF ----------

def _sheet(body: bytes):
    import io
    import openpyxl
    return openpyxl.load_workbook(io.BytesIO(body)).active


def _cells(ws) -> list:
    return [[v for v in row if v not in (None, "")] for row in ws.iter_rows(values_only=True)]


def test_excel_export_carries_each_divisions_table_and_the_pdfs_totals():
    async def go():
        await _quote("Furniture")
        await _line("q1", description="Sofa", qty=1, rate=480000, discount_pct=30, model_no="MFWC", specs={"colour": "Tan"})
        await _line("q1", description="Chair", qty=6, rate=28000)
        resp = await server.quote_xlsx_export("q1", user=ADMIN)
        assert resp.media_type == server.XLSX_MEDIA_TYPE and resp.headers["content-disposition"].endswith('.xlsx"')
        rows = _cells(_sheet(resp.body))
        assert ["Sl No", "Product Picture", "Model Number", "Colour / Finish", "Description", "Unit Price", "Qty", "Amount",
                "Disc %", "After Discount"] in rows
        assert [1, "MFWC", "Tan", "Sofa", 480000, 1, 480000, 30, 336000] in rows       # numbers, not text
        assert ["Sub Total", 648000] in rows and ["After Discount", 504000] in rows
        assert ["GST @ 18%", 90720] in rows and ["TOTAL", 594720] in rows
        assert any(r and str(r[0]).startswith("16. All disputes") for r in rows)       # the terms, numbered
        # the rows between table and total are the PDF's own, so the two can't disagree
        ws = await server.quote_workspace("q1", user=ADMIN)
        preset = qt.division_preset("madio", "Furniture")
        expect = quote_pdf.totals_rows(ws["quote"], {**ws["totals"], "list_total": ws["discounts"]["list_total"]}, preset, True)
        assert [[label, amount] for label, amount, _ in expect if amount is not None] == \
            [r for r in rows if r and r[0] in {label for label, _, _ in expect}]

        await _quote("MAP", qid="q2")
        await _line("q2", description="GBR wall", qty=113, rate=220, specs={"finish": "Cimento - WS", "colour": "Pending"})
        rows = _cells(_sheet((await server.quote_xlsx_export("q2", user=ADMIN)).body))
        assert ["Sl No", "Product Picture", "Finish", "Description", "Rate (₹/Sft)", "Area (Sft)", "Amount (₹)"] in rows
        assert [1, "Cimento - WS\nColour code: Pending", "GBR wall", 220, 113, 24860] in rows
        # the GST is a rupee amount and the grand total includes it (24,860 + 18% = 29,334.8, rounded to the rupee)
        assert ["Total Before GST", 24860] in rows and ["GST (18%)", 4474.8] in rows
        assert ["GRAND TOTAL (INCL. GST)", 29335] in rows

        await _quote("D&W", qid="q3")
        await _line("q3", dim_unit="mm", w=2440, h=1830, qty=2, rate=2635, specs={"pattern": "2 Track 2 Shutter"})
        sheet = _sheet((await server.quote_xlsx_export("q3", user=ADMIN)).body)
        rows = _cells(sheet)
        assert rows[0] == [] and rows[1] == ["|| Shree Ganeshaya Namah ||"] and sheet.page_setup.orientation == "landscape"
        assert ["S.No", "Typology", "Description of Goods", "Width (mm)", "Height (mm)", "Sft", "Qty", "Total Sft",
                "Rate (₹/Sft)", "Amount (₹)"] in rows
        assert ["NET AMOUNT PAYABLE (₹)", 308500] in rows
    run(go())


def test_excel_export_keeps_the_pdfs_access_rules_and_hides_landing_prices():
    async def go():
        await _quote("D&W")
        await _line("q1", dim_unit="mm", w=1800, h=1200, qty=1, cost_rate=1075, rate_auto=True)
        body = (await server.quote_xlsx_export("q1", user=ADMIN)).body
        flat = [v for row in _cells(_sheet(body)) for v in row]
        assert 1720 in flat and 1075 not in flat                    # the customer rate; never the MFG rate
        with pytest.raises(HTTPException) as e:                     # another company's quotation
            await server.quote_xlsx_export("q1", user=OTHER)
        assert e.value.status_code == 404
    run(go())


def test_excel_export_places_a_lines_picture():
    import base64
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 30, 30)).save(buf, format="PNG")
    src = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    async def go():
        await _quote("Furniture")
        await _line("q1", description="Sofa", qty=1, rate=1000, image_url=src)
        await _line("q1", description="No picture", qty=1, rate=1000)
        sheet = _sheet((await server.quote_xlsx_export("q1", user=ADMIN)).body)
        assert len(sheet._images) == 2                  # the product picture, and the division logo at the top
    run(go())


def test_map_older_quotation_terms_agree_with_the_new_totals_and_excel_carries_the_logo():
    """An older MAP quotation still holds "the amount above is before GST": it prints as included now; the
    workbook has the division logo at the top (it had none)."""
    old = "GST (12%) is extra and will be added to the invoice: the amount above is before GST."
    preset = qt.division_preset("madio", "MAP")
    assert quote_pdf.print_terms(["Area includes wastage.", old], preset) == [
        "Area includes wastage.", "GST (12%) is shown above and included in the grand total."]
    assert quote_pdf.print_terms([old], qt.division_preset("madio", "Furniture")) == [old]      # other divisions untouched
    import quote_xlsx
    from io import BytesIO
    import openpyxl
    wb = openpyxl.load_workbook(BytesIO(quote_xlsx.render(
        quote={"quote_no": "AF-1", "customer": "ZZ"}, lines=[], totals={"subtotal": 0, "before_tax": 0, "tax_total": 0},
        summary={}, preset=preset, office={}, customer=None, tenant_id="madio", terms=[])))
    assert len(wb.active._images) == 1


def _map_sheet(n_lines: int = 5):
    preset = qt.division_preset("madio", "MAP")
    t = lc.quote_total(529660, 0, 18, 6000, 1, tax_transport=True, discount_pct=15)
    lines = [{"description": f"Finish {i}", "rate": 240, "sft": 100, "amount": 24000, "group": f"Area {i % 4}",
              "specs": {"finish": f"Finish {i}"}} for i in range(n_lines)]
    return dict(quote={"quote_no": "AF-1", "customer": "ZZ Test", "tax_pct": 18, "date": "2026-11-16"}, lines=lines,
                totals={**t, "list_total": 529660}, summary={"sft": 500, "openings": n_lines, "avg_rate": 240},
                preset=preset, office={}, customer=None, tenant_id="madio", terms=preset["terms"],
                schedule=[{"label": "Before delivery", "pct": 100, "amount": t["grand_total"]}])


def test_a_quotation_that_spills_one_line_onto_a_new_page_is_laid_out_tighter_to_fit():
    """The signature block alone on a second page: the same quotation is laid out again with tighter gaps and
    margins and that one is kept when it needs fewer pages."""
    kw = _map_sheet(5)
    normal = quote_pdf._page_count(quote_pdf._render(tight=1.0, **kw))       # noqa: SLF001
    assert normal == 2                                                         # spills at the normal spacing
    assert quote_pdf._page_count(quote_pdf.render(**kw)) == 1                  # noqa: SLF001
    fits = _map_sheet(2)
    assert quote_pdf._page_count(quote_pdf.render(**fits)) == 1                # a short one is untouched  # noqa: SLF001


def test_a_long_quotation_still_runs_over_and_never_gets_more_pages_than_before():
    kw = _map_sheet(60)
    pages = quote_pdf._page_count(quote_pdf.render(**kw))                      # noqa: SLF001
    assert 2 <= pages <= quote_pdf._page_count(quote_pdf._render(tight=1.0, **kw))   # noqa: SLF001


def test_a_quotation_with_no_terms_saved_prints_the_divisions_standard_terms(monkeypatch):
    """Quotations loaded from the AF sheet at go-live carry no terms (terms: []): their PDF and Excel print the
    division's standard terms at the quotation's own GST rate. A quotation with its own terms keeps them."""
    seen = {}
    real = quote_pdf.render
    monkeypatch.setattr(server.qpdf, "render", lambda **kw: (seen.update(kw), real(**kw))[1])

    async def go():
        await server.db.quotes.insert_one({"id": "imp", "tenant_id": ADMIN["tenant_id"], "quote_no": "AF-2610-183",
                                           "date": "2026-10-01", "customer": "ZZ Shiv", "division": "MAP",
                                           "terms": [], "remarks": "", "tax_pct": 12, "version": 1})
        await _line("imp", description="Marmarino", qty=100, rate=125)
        await server.quote_pdf("imp", user=ADMIN)
        standard = qt.division_preset("madio", "MAP")["terms"]
        assert len(seen["terms"]) == len(standard)
        assert seen["terms"][0] == standard[0]
        assert seen["terms"][-1] == "GST (12%) is shown above and included in the grand total."   # its own rate
        await server.db.quotes.update_one({"id": "imp"}, {"$set": {"terms": ["Our own single term."]}})
        await server.quote_pdf("imp", user=ADMIN)
        assert seen["terms"] == ["Our own single term."]
    run(go())


# ---------- Versions: every revision stays printable, and a copy of each is kept ----------

def test_revising_keeps_the_outgoing_versions_pdf_and_any_version_prints(monkeypatch, tmp_path):
    monkeypatch.setattr(server.storage, "UPLOAD_ROOT", tmp_path)

    async def go():
        await _quote("Furniture")
        await _line("q1", description="Sofa", qty=1, rate=100000)
        await server.quote_revise("q1", user=ADMIN)                       # v1 -> v2, v1's PDF kept
        await _line("q1", description="Extra chair", qty=2, rate=5000, version=2)
        docs = await server.db.documents.find({"entity_id": "q1"}, {"_id": 0}).to_list(10)
        assert [(d["quote_pdf"], d["quote_version"], d["category"]) for d in docs] == [("version", 1, "Quotation")]
        assert "Version 1" in docs[0]["file_name"]
        v1 = _pdf_text((await server.quote_pdf("q1", version=1, user=ADMIN)).body)
        v2 = _pdf_text((await server.quote_pdf("q1", user=ADMIN)).body)
        assert "Extra chair" not in v1 and "Extra chair" in v2
        with pytest.raises(HTTPException) as e:
            await server.quote_pdf("q1", version=5, user=ADMIN)
        assert e.value.status_code == 404
        assert _cells(_sheet((await server.quote_xlsx_export("q1", version=1, user=ADMIN)).body))
        # the final copy, once (asking again returns the same one)
        a = await server.quote_keep_final_pdf("q1", user=ADMIN)
        b = await server.quote_keep_final_pdf("q1", user=ADMIN)
        assert a["id"] == b["id"] and a["quote_pdf"] == "final" and a["quote_version"] == 2
        with pytest.raises(HTTPException):
            await server.quote_keep_final_pdf("q1", user=OTHER)
    run(go())


def test_excel_pictures_use_a_two_cell_anchor():
    """Some spreadsheet apps drop pictures anchored the openpyxl way (one cell); Excel's own two-cell anchor shows."""
    import quote_xlsx
    from io import BytesIO
    from zipfile import ZipFile
    body = quote_xlsx.render(quote={"quote_no": "AF-1", "customer": "ZZ"}, lines=[],
                             totals={"subtotal": 0, "before_tax": 0, "tax_total": 0}, summary={},
                             preset=qt.division_preset("madio", "MAP"), office={}, customer=None, tenant_id="madio", terms=[])
    drawing = ZipFile(BytesIO(body)).read("xl/drawings/drawing1.xml").decode()
    assert "<twoCellAnchor" in drawing and "<oneCellAnchor" not in drawing
