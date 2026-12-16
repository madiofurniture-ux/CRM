"""Doors & Windows quotations built from a vendor's estimate (docs/DW_VENDOR_ESTIMATES.md).

The vendor (AlDoor) sends an estimate workbook: overall W × H, options with a rate per sq. ft. MADIO's working sheet
turns that into the customer quotation: Sft = W×H/90,000, Rate = MFG ₹/sft × markup (1.4 – 1.8), Less : Discount,
+ Transport, GST on both, rounded down to ₹100. These tests hold the CRM to the same figures and keep the vendor's
rates, name and the markup away from the customer and from staff who can't see landing prices.
"""
import asyncio
import io
import math
import sys
from pathlib import Path

import openpyxl
import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dw_vendor_estimate as dwest  # noqa: E402
import lifecycle as lc  # noqa: E402
import quotation_templates as qt  # noqa: E402
import server  # noqa: E402
from models import QuoteLineCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
MANAGER = {"id": "u2", "tenant_id": "madio", "name": "GK", "role": "user", "role_id": "", "can_view_cost": True, "special_access": ["view_cost"]}  # holds the "Landing prices and cash" set (the old tick alone no longer shows them)
FLOOR = {"id": "u3", "tenant_id": "madio", "name": "Rooth", "role": "user", "role_id": ""}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["dw_vendor_estimate"])


def run(c):
    return asyncio.run(c)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


create_line = _route("/api/quote-lines", "POST")
update_line = _route("/api/quote-lines/{item_id}", "PUT")
list_lines = _route("/api/quote-lines", "GET")


class _Upload:
    def __init__(self, data: bytes, filename="estimate.xlsx"):
        self._data, self.filename = data, filename

    async def read(self, n=-1):
        return self._data if n < 0 else self._data[:n]


def estimate_workbook(width=4832, height=2785, rates=(2150, 2550), unit="mm", alternatives=True) -> bytes:
    """A workbook laid out like AlDoor's "Estimate Quotation" (formulas without saved values, as their file is)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "ALDOOR™"
    ws["A2"] = "BUILT FOR VISION  |  ESTIMATE QUOTATION"
    ws["A4"] = "PROJECT MEASUREMENT & AREA CALCULATION"
    ws.append([])
    ws["A6"], ws["B6"], ws["C6"], ws["D6"] = "Width", width, unit, "=B6/25.4"
    ws["A7"], ws["B7"], ws["C7"], ws["D7"] = "Height", height, unit, "=B7/25.4"
    ws["A9"], ws["B9"], ws["C9"] = "Total Area", "=B6*B7/92903.04", "Sq.ft."
    ws["A11"] = "PRICE OPTIONS"
    for c, t in zip("ABCDEF", ["Option", "Product Description", "Area (Sq.ft.)", "Rate (₹/Sq.ft.)",
                               "Basic Amount (₹)", "Total incl. GST (₹)"]):
        ws[f"{c}12"] = t
    names = ["40 mm Super Slim Window with 24 mm DGU Glass – Two Track Sliding Window",
             "ALDOOR 40 mm Super Slim Window with 24 mm DGU Glass – Four Track Center Openable Sliding Window"]
    for i, rate in enumerate(rates):
        r = 13 + i
        ws[f"A{r}"], ws[f"B{r}"], ws[f"C{r}"], ws[f"D{r}"] = i + 1, names[i % 2], "=$B$9", rate
        ws[f"E{r}"], ws[f"F{r}"] = f"=C{r}*D{r}", f"=E{r}*1.18"
    ws["A16"] = "TAX & COMMERCIAL SUMMARY"
    ws["A17"], ws["B17"], ws["D17"] = "GST", "18%", "Included in the displayed total incl. GST"
    ws["A18"], ws["B18"], ws["D18"] = "Transportation", "Included", "Transportation cost is included in the above rates"
    ws["A20"], ws["B20"] = "Lifting – First Floor and above", "Extra"
    ws["A22"] = "IMPORTANT NOTES & TERMS"
    ws["A23"] = "1. Final billing quantity and amount shall be subject to site measurement and confirmation."
    if alternatives:
        ws["A24"] = "2. The two options are alternatives; select either Option 1 or Option 2. They are not cumulative."
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


async def _quote(division="D&W", user=ADMIN, qid="q1"):
    doc = {"quote_no": "", "date": "2026-11-05", "customer": "Mr Poorna Chandra Rao", "division": division}
    await server.normalize_quote_template(doc, None, user)
    doc.update(id=qid, version=1, created_at="2026-11-05", tenant_id=user["tenant_id"])
    await server.db.quotes.insert_one(dict(doc))
    return doc


async def _lines(qid="q1"):
    return await server.db.quote_lines.find({"quote_id": qid}, {"_id": 0}).sort("created_at", 1).to_list(100)


# ── reading the estimate ──────────────────────────────────────────────────
def test_reads_aldoors_estimate_layout():
    est = dwest.read_estimate(estimate_workbook(), "ALDOOR estimate.xlsx")
    assert est["vendor_name"] == "ALDOOR" and est["file_name"] == "ALDOOR estimate.xlsx"
    assert (est["width_mm"], est["height_mm"]) == (4832, 2785)
    assert est["gst_pct"] == 18 and est["alternatives"] is True
    one, two = est["rows"]
    assert (one["option"], one["rate"], one["w"], one["h"], one["qty"]) == ("1", 2150, 4832, 2785, 1)
    assert two["rate"] == 2550
    # The vendor's own area is the true sq. ft. (92,903.04 mm²): 144.85 sft, ₹3,11,427.50 before GST.
    assert one["vendor_sft"] == 144.85 and one["basic"] == 311427.5
    assert any("Transportation" in n for n in est["notes"]) and any("Lifting" in n for n in est["notes"])


def test_reads_sizes_in_inches_and_a_sheet_without_alternatives():
    est = dwest.read_estimate(estimate_workbook(width=100, height=50, unit="inch", rates=(1800,), alternatives=False))
    assert est["width_mm"] == 2540 and est["height_mm"] == 1270 and est["alternatives"] is False
    assert len(est["rows"]) == 1


def test_a_file_that_is_not_an_estimate_is_refused():
    with pytest.raises(ValueError):
        dwest.read_estimate(b"not a workbook")
    wb = openpyxl.Workbook()
    wb.active["A1"] = "Hello"
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ValueError, match="price table"):
        dwest.read_estimate(buf.getvalue())


def test_vendor_name_never_reaches_the_customer_description():
    assert dwest.customer_description("ALDOOR™ 40 mm Super Slim – Two Track", "ALDOOR") == "40 mm Super Slim – Two Track"
    assert dwest.customer_description("Aldoor 40 mm Slim", "ALDOOR") == "40 mm Slim"


# ── markup ────────────────────────────────────────────────────────────────
def test_markup_range_is_1_1_to_2_for_madio_dw():
    preset = qt.division_preset("madio", "D&W")
    assert preset["markup_range"] == [1.1, 2.0] and preset["markup"] == 1.6
    assert dwest.check_markup(1.1, preset) == 1.1 and dwest.check_markup("2", preset) == 2.0
    assert dwest.check_markup(1.4, preset) == 1.4 and dwest.check_markup("1.8", preset) == 1.8
    assert dwest.check_markup(None, preset) is None and dwest.check_markup("", preset) is None
    for bad in (1.09, 2.01, 2.6, "x"):
        with pytest.raises(ValueError):
            dwest.check_markup(bad, preset)
    # Other divisions / companies have no range: any sensible factor.
    assert dwest.check_markup(2.6, qt.division_preset("madio", "Furniture")) == 2.6
    # Line's own, else the quotation's, else the division's.
    assert dwest.effective_markup({"markup": 1.7}, 1.5, preset) == 1.7
    assert dwest.effective_markup({}, 1.5, preset) == 1.5
    assert dwest.effective_markup({}, None, preset) == 1.6


# ── the working sheet, figure for figure ──────────────────────────────────
# Rows of MADIO's working sheet (TEMPLATE tab): W, H, MFG ₹/sft; Markup 1.5, Discount 10%, Transport ₹24,000.
SHEET_ROWS = [(2145, 2130, 945), (1800, 1200, 1075), (2115, 2130, 950), (2436, 1890, 945), (2430, 1890, 945),
              (2115, 1800, 985), (2400, 1950, 940), (1800, 2200, 980)]


def _sheet_net(rows, markup, discount_pct, transport, gst=0.18):
    """The sheet's own formulas: J = W*H/SftDivisor*G * (L*Markup); Taxable = Sub − Sub*Disc;
    GST = (Taxable + Transport)*GstRate; Net = ROUNDDOWN(Taxable + Transport + GST, -2)."""
    sub = sum(w * h / 90000 * 1 * (mfg * markup) for w, h, mfg in rows)
    taxable = sub - sub * discount_pct / 100
    total = taxable + transport + (taxable + transport) * gst
    return sub, math.floor(total / 100) * 100


@pytest.mark.parametrize("markup", [1.1, 1.4, 1.5, 1.6, 1.8, 2.0])
def test_quotation_matches_the_working_sheet(markup):
    async def go():
        await _quote()
        for w, h, mfg in SHEET_ROWS:
            await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=w, h=h, qty=1,
                                              cost_rate=mfg, rate_auto=True), user=MANAGER)
        await server.quote_set_markup("q1", {"markup": markup}, user=MANAGER)
        saved = await server.quote_save_total("q1", {"discount_pct": 10, "transport": 24000}, user=MANAGER)
        sub, net = _sheet_net(SHEET_ROWS, markup, 10, 24000)
        assert abs(saved["subtotal"] - sub) < 0.05
        assert saved["grand_total"] == net
        ws = await server.quote_workspace("q1", user=MANAGER)
        assert ws["costing"]["markup"] == markup
        assert ws["preset"]["markup_range"] == [1.1, 2.0]
        # Margin = value after discount − MFG × sft.
        cost = sum(w * h / 90000 * mfg for w, h, mfg in SHEET_ROWS)
        assert abs(ws["cost_summary"]["cost"] - cost) < 0.05
    run(go())


# ── import, markup per quotation and per line ─────────────────────────────
def test_import_estimate_rows_as_lines_priced_at_the_chosen_markup():
    async def go():
        await _quote()
        est = await server.quote_vendor_estimate_read("q1", file=_Upload(estimate_workbook()), user=MANAGER)
        assert not await server.db.quote_lines.count_documents({})          # reading saves nothing
        one, two = est["rows"]
        res = await server.quote_vendor_estimate_apply("q1", {"estimate": est, "row_ids": [one["id"]], "markup": 1.5},
                                                       user=MANAGER)
        assert len(res["lines"]) == 1 and res["warning"] == ""
        line = (await _lines())[0]
        assert line["cost_rate"] == 2150 and line["rate"] == 3225 and line["rate_auto"] is True
        assert line["dim_unit"] == "mm" and (line["w"], line["h"]) == (4832, 2785)
        assert line["estimate_id"] == res["estimate_id"] and line["markup"] is None
        # Sft on MADIO's 90,000 divisor, as the sheet: 149.52 sft × ₹3,225.
        ws = await server.quote_workspace("q1", user=MANAGER)
        assert ws["lines"][0]["sft"] == 149.52 and ws["lines"][0]["amount"] == round(4832 * 2785 / 90000 * 3225, 2)
        assert ws["costing"]["estimates"][0]["vendor_name"] == "ALDOOR"
        # Option 2 at its own markup (1.7) beside option 1.
        two["markup"] = 1.7
        await server.quote_vendor_estimate_apply("q1", {"estimate": est, "row_ids": [two["id"]]}, user=MANAGER)
        l2 = (await _lines())[1]
        assert l2["markup"] == 1.7 and l2["rate"] == 4335
        assert "ALDOOR" not in l2["description"]
        costing = await server._quote_costing("q1", MANAGER)
        assert costing["markup"] == 1.5 and len(costing["estimates"]) == 2       # second import kept the markup
    run(go())


def test_alternatives_ticked_together_land_in_their_own_groups_with_a_warning():
    async def go():
        await _quote()
        est = dwest.read_estimate(estimate_workbook())
        res = await server.quote_vendor_estimate_apply(
            "q1", {"estimate": est, "row_ids": [r["id"] for r in est["rows"]], "markup": 1.6}, user=ADMIN)
        assert "alternatives" in res["warning"]
        assert [l["group"] for l in await _lines()] == ["Option 1", "Option 2"]
    run(go())


def test_markup_outside_1_1_to_2_is_refused():
    async def go():
        await _quote()
        est = dwest.read_estimate(estimate_workbook())
        with pytest.raises(HTTPException) as e:
            await server.quote_set_markup("q1", {"markup": 2.1}, user=MANAGER)
        assert e.value.status_code == 400 and "1.1" in e.value.detail
        with pytest.raises(HTTPException):
            await server.quote_vendor_estimate_apply(
                "q1", {"estimate": est, "row_ids": [est["rows"][0]["id"]], "markup": 1.05}, user=MANAGER)
        est["rows"][0]["markup"] = 2.2
        with pytest.raises(HTTPException):
            await server.quote_vendor_estimate_apply(
                "q1", {"estimate": est, "row_ids": [est["rows"][0]["id"]], "markup": 1.5}, user=MANAGER)
        await server.quote_vendor_estimate_apply("q1", {"estimate": est, "row_ids": [est["rows"][1]["id"]]},
                                                 user=MANAGER)
        line = (await _lines())[0]
        with pytest.raises(HTTPException) as e:
            await update_line(line["id"], {**line, "markup": 1.0}, user=MANAGER)
        assert e.value.status_code == 400
    run(go())


def test_changing_the_quotation_markup_reprices_lines_that_follow_it():
    async def go():
        await _quote()
        auto = await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=1800, h=1200,
                                                 cost_rate=1000, rate_auto=True), user=MANAGER)
        own = await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=1800, h=1200,
                                                cost_rate=1000, rate_auto=True, markup=1.8), user=MANAGER)
        typed = await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=1800, h=1200,
                                                  cost_rate=1000, rate=1999), user=MANAGER)
        assert (auto["rate"], own["rate"], typed["rate"]) == (1600, 1800, 1999)        # 1.6 = division default
        await server.quote_set_markup("q1", {"markup": 1.4}, user=MANAGER)
        rates = {l["id"]: l["rate"] for l in await _lines()}
        assert (rates[auto["id"]], rates[own["id"]], rates[typed["id"]]) == (1400, 1800, 1999)
        stored = await server.db.quotes.find_one({"id": "q1"})
        assert stored["subtotal"] == round(24 * (1400 + 1800 + 1999), 2)          # totals follow
        # "Apply to every line" puts the line's own markup and the typed rate back on the quotation's.
        await server.quote_set_markup("q1", {"markup": 1.5, "apply_to": "all"}, user=MANAGER)
        assert {l["rate"] for l in await _lines()} == {1500}
        # A line's own markup, set in the workspace.
        line = next(l for l in await _lines() if l["id"] == auto["id"])
        await update_line(line["id"], {**line, "markup": 1.75}, user=MANAGER)
        assert (await server.db.quote_lines.find_one({"id": auto["id"]}))["rate"] == 1750
    run(go())


# ── kept from the customer and from staff without landing prices ──────────
def test_vendor_rates_markup_and_estimate_stay_with_cost_viewers():
    async def go():
        await _quote()
        est = dwest.read_estimate(estimate_workbook())
        with pytest.raises(HTTPException) as e:
            await server.quote_vendor_estimate_read("q1", file=_Upload(estimate_workbook()), user=FLOOR)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException):
            await server.quote_vendor_estimate_apply("q1", {"estimate": est, "row_ids": [est["rows"][0]["id"]]},
                                                     user=FLOOR)
        with pytest.raises(HTTPException):
            await server.quote_set_markup("q1", {"markup": 1.5}, user=FLOOR)
        await server.quote_vendor_estimate_apply(
            "q1", {"estimate": est, "row_ids": [est["rows"][0]["id"]], "markup": 1.5}, user=MANAGER)
        floor_ws = await server.quote_workspace("q1", user=FLOOR)
        assert "costing" not in floor_ws and "markup_range" not in floor_ws["preset"]
        assert all(not set(server.QUOTE_LINE_COST_FIELDS) & set(l) for l in floor_ws["lines"])
        assert all(not set(server.QUOTE_LINE_COST_FIELDS) & set(l) for l in await list_lines(user=FLOOR))
        # Floor staff can't set a line's markup either.
        line = (await _lines())[0]
        await update_line(line["id"], {"qty": 2, "markup": 1.8}, user=FLOOR)
        stored = await server.db.quote_lines.find_one({"id": line["id"]})
        assert stored["markup"] is None and stored["rate"] == 3225
        # The printed quotation: no vendor name, no vendor rate, no markup.
        body = (await server.quote_xlsx_export("q1", user=ADMIN)).body
        cells = [str(v) for row in openpyxl.load_workbook(io.BytesIO(body)).active.iter_rows(values_only=True)
                 for v in row if v not in (None, "")]
        text = " ".join(cells)
        assert "ALDOOR" not in text.upper() and "2150" not in text.replace(",", "") and "1.5" not in cells
        # The sales order made from it carries neither.
        sale, _ = await server._generate_sales_order_and_project(await server.db.quotes.find_one({"id": "q1"},
                                                                                                  {"_id": 0}), ADMIN)
        assert all(not set(server.QUOTE_LINE_COST_FIELDS) & set(l) for l in sale["line_items"])
        # Another company never sees this quotation's costing.
        assert await server._quote_costing("q1", OTHER) == {}
    run(go())


def test_furniture_quotation_refuses_a_vendor_estimate():
    async def go():
        await _quote("Furniture")
        est = dwest.read_estimate(estimate_workbook())
        with pytest.raises(HTTPException) as e:
            await server.quote_vendor_estimate_apply("q1", {"estimate": est, "row_ids": [est["rows"][0]["id"]],
                                                            "markup": 2}, user=ADMIN)
        assert e.value.status_code == 400
    run(go())


# ── a chosen vendor quote from Procurement ────────────────────────────────
def test_procurement_vendor_quote_becomes_the_lines_mfg_rates():
    async def go():
        await _quote()
        a = await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=1800, h=1200, qty=2),
                              user=MANAGER)
        b = await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=3000, h=2100, qty=1),
                              user=MANAGER)
        await server.db.vendor_rfqs.insert_one({
            "id": "r1", "rfq_no": "RFQ-2611-001", "tenant_id": "madio", "quote_id": "q1",
            "lines": [{"id": "x1", "quote_line_id": a["id"], "qty": 2}, {"id": "x2", "quote_line_id": b["id"], "qty": 1}],
            "awarded_response_id": "p1",
            "responses": [{"id": "p1", "vendor_name": "AlDoor", "vendor_code": "V-001", "status": "Accepted",
                           "rates": {"x1": 24000, "x2": 98000}, "actual_amount": 146000},
                          {"id": "p2", "vendor_name": "NHPC", "vendor_code": "V-002", "status": "Lost",
                           "rates": {"x1": 1}, "actual_amount": 2}]})
        listed = await server.quote_vendor_quotes("q1", user=ADMIN)
        assert [(x["response_id"], x["chosen"], x["lines_priced"]) for x in listed] == [("p1", True, 2)]
        res = await server.quote_costs_from_rfq("q1", {"rfq_id": "r1"}, user=ADMIN)
        assert res == {"lines_costed": 2, "lines": 2}
        got = {l["id"]: l for l in await _lines()}
        # ₹24,000 per 1800×1200 opening = 24 sft → ₹1,000 / sft; ₹98,000 per 70 sft → ₹1,400 / sft; × 1.6.
        assert got[a["id"]]["cost_rate"] == 1000 and got[a["id"]]["rate"] == 1600
        assert got[b["id"]]["cost_rate"] == 1400 and got[b["id"]]["rate"] == 2240
        # Another company's request is never found.
        with pytest.raises(HTTPException) as e:
            await server.quote_costs_from_rfq("q1", {"rfq_id": "r1"}, user={**OTHER})
        assert e.value.status_code == 404
    run(go())


def test_supplier_name_follows_the_view_supplier_names_rule():
    assert server._rfq_vendor_label({"vendor_name": "AlDoor", "vendor_code": "V-001"}, MANAGER) in ("V-001", "AlDoor")
    assert server._rfq_vendor_label({"vendor_name": "AlDoor", "vendor_code": "V-001"}, ADMIN) == "AlDoor"


# ── a window schedule in feet, some openings priced per piece ─────────────
def window_schedule() -> bytes:
    """A site's window list as MADIO gets it: sizes in feet (inches beside them as formulas), a "Rate Basis" column
    (Per Sq.Ft. / Per Piece) before the rate, per-unit and total area as formulas with no saved values, and the
    specification under the table."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["S.No.", "Location", "Item", "Width (ft)", "Height (ft)", "Width (in)", "Height (in)", "Qty",
               "Area / Unit (sq.ft.)", "Total Area (sq.ft.)", "Rate Basis", "Rate (₹)", "Amount (₹)", "GST 18% (₹)"])
    data = [("Living Room", "French Door", 83 / 12, 80 / 12, 1, "Per Sq.Ft.", 1000),
            ("Pooja Room", "Ventilator", 2, 2, 1, "Per Piece", 5000),
            ("Kitchen", "Window", 3, 3, 2, "Per Sq.Ft.", 1500)]
    for i, (loc, item, w, h, q, basis, rate) in enumerate(data, start=2):
        ws.append([i - 1, loc, item, w, h, f"=D{i}*12", f"=E{i}*12", q, f"=D{i}*E{i}", f"=I{i}*H{i}", basis, rate,
                   f"=J{i}*L{i}", f"=M{i}*18%"])
    ws.append([None] * 9 + ["=SUM(J2:J4)", "TOTAL", None, "=SUM(M2:M4)"])
    ws.append(["Specification", "25 MM Economy Series with Mosquito Mesh, 5 MM Clear Toughened Glass"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_reads_a_window_schedule_in_feet_with_per_piece_openings():
    est = dwest.read_estimate(window_schedule(), "schedule.xlsx")
    door, vent, win = est["rows"]
    # "Rate Basis" is not the rate: the numbers are in "Rate (₹)". Feet become millimetres.
    assert (door["description"], door["location"], door["rate"]) == ("French Door", "Living Room", 1000)
    assert (door["w"], door["h"]) == (2108, 2032)
    assert (win["w"], win["h"], win["qty"], win["rate"]) == (914, 914, 2, 1500)
    # Per piece: ₹5,000 for one 2' × 2' opening = ₹5,000 ÷ MADIO's sft of that opening.
    assert vent["piece_rate"] == 5000 and vent["basic"] == 5000
    assert vent["rate"] == round(5000 / (610 * 610 / 90000), 4)
    assert est["specification"].startswith("25 MM Economy Series")
    assert est["vendor_name"] == ""                                     # a heading cell is not a vendor
    assert "piece_rate" not in door


def test_feet_and_inches_in_one_cell_are_read_whole():
    wb = openpyxl.load_workbook(io.BytesIO(window_schedule()))
    ws = wb.active
    ws["D2"], ws["E2"], ws["D3"] = "6'11\"", "6' 8\"", "2'"
    buf = io.BytesIO()
    wb.save(buf)
    door, vent, _ = dwest.read_estimate(buf.getvalue())["rows"]
    assert (door["w"], door["h"]) == (2108, 2032)        # not 6 ft = 1829 mm
    assert vent["w"] == 610


def test_window_schedule_lines_keep_rooms_spec_and_the_piece_price_times_markup():
    async def go():
        await _quote()
        est = dwest.read_estimate(window_schedule())
        res = await server.quote_vendor_estimate_apply(
            "q1", {"estimate": est, "row_ids": [r["id"] for r in est["rows"]], "markup": 1.6}, user=MANAGER)
        assert len(res["lines"]) == 3
        door, vent, win = await _lines()
        assert [door["group"], vent["group"], win["group"]] == ["Living Room", "Pooja Room", "Kitchen"]
        assert door["specs"]["pattern"].startswith("25 MM Economy Series")
        assert door["rate"] == 1600 and win["rate"] == 2400
        ws = await server.quote_workspace("q1", user=MANAGER)
        by_id = {l["id"]: l for l in ws["lines"]}
        assert abs(by_id[vent["id"]]["amount"] - 5000 * 1.6) < 1          # the piece price × markup
        costing = await server._quote_costing("q1", MANAGER)
        kept = costing["estimates"][0]
        assert kept["specification"].startswith("25 MM") and kept["rows"][1]["piece_rate"] == 5000
    run(go())


def floor_schedule() -> bytes:
    """MADIO's own floor-wise schedule: the type of opening sits under "Window / Door" (or "Window Without
    Glass"), sizes in mm and inches, a total block under the table with "GST 18% (₹)" and the GST amount."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append([])
    ws.append(["Floor", "S.No.", "Width (mm)", "Height (mm)", "Width (inch)", "Height (inch)", "Window Without Glass",
               "Series", "Qty", "Area / Pc (sq.ft.)", "Total Area (sq.ft.)", "Rate / sq.ft. (₹)", "Amount (₹)"])
    ws.append(["1st Floor", 2, 864, 1957, 34.02, 77.05, "bottom fix top openable ", "25 mm Slim Series", 1,
               18.2, 18.2, 2366.86, 43077.25])
    ws.append(["Open Room", 7, 2396, 2800, 94.33, 110.24, "top fix with double Openable door", "25 mm Slim Series", 1,
               72.21, 72.21, 1188.24, 85806.1])
    ws.append(["Total Quantity", 2])
    ws.append(["Basic Amount (₹)", 128883.35])
    ws.append(["GST 18% (₹)", 23199.0])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.mark.parametrize("heading", ["Window Without Glass", "Window / Door"])
def test_reads_a_floor_wise_schedule_whose_type_column_says_window(heading):
    wb = openpyxl.load_workbook(io.BytesIO(floor_schedule()))
    wb.active["G2"] = heading
    buf = io.BytesIO()
    wb.save(buf)
    est = dwest.read_estimate(buf.getvalue())
    first, last = est["rows"]
    assert (first["description"], first["location"], first["w"], first["h"], first["rate"]) == \
        ("bottom fix top openable", "1st Floor", 864, 1957, 2366.86)
    assert (last["location"], last["w"], last["h"], last["qty"]) == ("Open Room", 2396, 2800, 1)
    # "GST 18% (₹) | 23,199" is the rate in the label, not ₹23,199 read as a percentage.
    assert est["gst_pct"] == 18


# ── one sizes table priced by option blocks ("OPTION 1 – … | Rate (₹/sq.ft.) | 2650") ──────────────────────────
def options_workbook(panels=(("Left Fixed", 305, 2438), ("Left Door", 914, 2438), ("Right Door", 914, 2438),
                             ("Right Fixed", 305, 2438)), rates=(2650, 1675), saved_values=True) -> bytes:
    """A window quotation laid out like the one jags sent for AF-2611-239: the opening's panels once, then one
    block per option with its total area and rate per sq. ft."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["A3"] = "WINDOW QUOTATION", "OVERALL SIZE"
    for c, t in zip("ABCDEFGH", ["Description", "Width (mm)", "Height (mm)", "Width (in)", "Height (in)",
                                 "Area (sq.ft.)", "Qty.", "Total Area (sq.ft.)"]):
        ws[f"{c}4"] = t
    total = 0.0
    for i, (name, w, h) in enumerate(panels):
        r = 5 + i
        area = w * h / 92903.04
        total += area
        ws[f"A{r}"], ws[f"B{r}"], ws[f"C{r}"] = name, w, h
        ws[f"D{r}"], ws[f"E{r}"], ws[f"F{r}"], ws[f"G{r}"] = f"=B{r}/25.4", f"=C{r}/25.4", f"=B{r}*C{r}/92903.04", 1
        ws[f"H{r}"] = f"=F{r}*G{r}"
    t = 5 + len(panels)
    ws[f"A{t}"], ws[f"H{t}"] = "TOTAL", f"=SUM(H5:H{t - 1})"
    titles = ["OPTION 1 – 5 MM CLEAR TOUGHENED GLASS | 2 SIDE FIXED + CENTRE DOUBLE OPENABLE DOOR",
              "OPTION 2 – TWO TRACK SLIDING WINDOW"]
    r = t + 2
    for i, rate in enumerate(rates):
        ws[f"A{r}"] = titles[i]
        ws[f"A{r + 1}"], ws[f"B{r + 1}"] = "Total Area (sq.ft.)", round(total, 6) if saved_values else f"=H{t}"
        ws[f"C{r + 1}"], ws[f"D{r + 1}"] = "Rate (₹/sq.ft.)", rate
        ws[f"E{r + 1}"], ws[f"F{r + 1}"] = "Basic Amount (₹)", f"=B{r + 1}*D{r + 1}"
        ws[f"G{r + 1}"], ws[f"H{r + 1}"] = "GST 18% (₹)", f"=F{r + 1}*18%"
        ws[f"A{r + 2}"], ws[f"B{r + 2}"] = "Grand Total (₹)", f"=F{r + 1}+H{r + 1}"
        r += 4
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


@pytest.mark.parametrize("saved_values", [True, False])
def test_reads_options_priced_in_blocks_under_one_sizes_table(saved_values):
    est = dwest.read_estimate(options_workbook(saved_values=saved_values), "Window_Quotation_Options.xlsx")
    one, two = est["rows"]
    assert est["alternatives"] is True and est["gst_pct"] == 18 and est["vendor_name"] == ""
    # Four panels side by side make one 2438 × 2438 opening, priced once per option.
    assert (one["w"], one["h"], one["qty"]) == (2438, 2438, 1) and (two["w"], two["h"]) == (2438, 2438)
    assert (one["option"], one["rate"], two["option"], two["rate"]) == ("1", 2650, "2", 1675)
    assert one["description"].startswith("5 MM CLEAR TOUGHENED GLASS") and two["description"] == "TWO TRACK SLIDING WINDOW"
    assert one["vendor_sft"] == 63.98 and one["basic"] == round(63.98 * 2650, 2)


def test_option_blocks_over_separate_openings_price_each_opening_per_option():
    est = dwest.read_estimate(options_workbook(panels=(("Bedroom", 1200, 1500), ("Kitchen", 900, 1200))))
    assert [(r["option"], r["w"], r["h"]) for r in est["rows"]] == [
        ("1", 1200, 1500), ("1", 900, 1200), ("2", 1200, 1500), ("2", 900, 1200)]
    assert est["rows"][0]["description"].startswith("Bedroom — 5 MM")


def test_both_options_load_as_alternative_groups():
    async def go():
        await _quote()
        est = await server.quote_vendor_estimate_read("q1", file=_Upload(options_workbook()), user=MANAGER)
        res = await server.quote_vendor_estimate_apply(
            "q1", {"estimate": est, "row_ids": [r["id"] for r in est["rows"]], "markup": 1.5}, user=MANAGER)
        assert "alternatives" in res["warning"]
        lines = await _lines()
        assert [(l["group"], l["cost_rate"], l["rate"]) for l in lines] == [
            ("Option 1", 2650, 3975), ("Option 2", 1675, 2512.5)]
        assert all((l["w"], l["h"]) == (2438, 2438) for l in lines)
    run(go())


def test_madio_vendor_template_reads_and_spots_options_of_one_opening():
    """The template MADIO sends vendors (one row per opening per option) reads through the normal price table."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "ALDOOR"
    ws.append([])
    ws.append(["Ref", "Option", "Location / Floor", "Description", "Width (mm)", "Height (mm)", "Qty", "Glass",
               "Rate (₹/sft, before GST)", "Area (sft)", "Basic Amount (₹)"])
    ws.append(["W1", 1, "Ground", "ALDOOR 2 side fixed + centre double door", 2438, 2438, 1, "5 mm", 2650,
               "=E4*F4/92903.04", "=J4*I4"])
    ws.append(["W1", 2, "Ground", "Two track sliding window", 2438, 2438, 1, "5 mm", 1675, "=E5*F5/92903.04", "=J5*I5"])
    ws.append(["W2", 1, "First", "Casement", 1200, 1500, 2, "", 2400, "", ""])
    out = io.BytesIO()
    wb.save(out)
    est = dwest.read_estimate(out.getvalue())
    assert est["alternatives"] is True and est["vendor_name"] == "ALDOOR"
    assert [(r["option"], r["w"], r["rate"], r["location"]) for r in est["rows"]] == [
        ("1", 2438, 2650, "Ground"), ("2", 2438, 1675, "Ground"), ("1", 1200, 2400, "First")]
    assert est["rows"][2]["vendor_sft"] == round(1200 * 1500 / 92903.04 * 2, 2)
    # One option per opening: not alternatives, so every row is ticked.
    single = dwest.read_estimate(estimate_workbook(alternatives=False, rates=(2150,)))
    assert single["alternatives"] is False


def test_equal_height_rooms_stay_separate_openings():
    est = dwest.read_estimate(options_workbook(panels=(("Bedroom", 1200, 1500), ("Kitchen", 900, 1500))))
    assert [(r["option"], r["w"], r["h"]) for r in est["rows"]] == [
        ("1", 1200, 1500), ("1", 900, 1500), ("2", 1200, 1500), ("2", 900, 1500)]
