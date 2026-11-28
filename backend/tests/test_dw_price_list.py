"""Doors & Windows manufacturer price lists (docs/DW_PRICE_LISTS.md).

MADIO sends manufacturers one Excel template; the filled sheet is read and checked (nothing saved), loaded for the
vendor in one click, and a quotation's openings then take their MFG ₹/sft from the row that fits their typology and
specification. Landing prices stay with cost viewers, and no company sees another's lists.
"""
import asyncio
import io
import sys
from pathlib import Path

import openpyxl
import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import dw_price_list as dwpl  # noqa: E402
import server  # noqa: E402
from models import QuoteLineCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
FLOOR = {"id": "u3", "tenant_id": "madio", "name": "Rooth", "role": "user", "role_id": ""}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["dw_price_list"])


def run(c):
    return asyncio.run(c)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


create_line = _route("/api/quote-lines", "POST")


class _Upload:
    def __init__(self, data: bytes, filename="prices.xlsx"):
        self._data, self.filename = data, filename

    async def read(self, n=-1):
        return self._data if n < 0 else self._data[:n]


def _lists():
    co = server.PICKLIST_COMPANY_DEFAULTS["madio"]
    return {k: co.get(k, server.PICKLISTS[k][1]) for k in server._PRICE_LIST_PICKLISTS}


SERIES = "Madio Domal 27"


def filled(rows, vendor="AlDoor Systems Pvt Ltd", gstin="36ABCDE1234F1Z5", date="01-12-2026") -> bytes:
    """The template as a manufacturer sends it back."""
    data = dwpl.template(_lists(), server.QUOTE_TYPOLOGY_DEFAULTS["madio"], "MADIO")
    wb = openpyxl.load_workbook(io.BytesIO(data))
    v = wb[dwpl.VENDOR_SHEET]
    keys = [k for k, _, _ in dwpl.VENDOR_FIELDS]
    for key, value in (("vendor_name", vendor), ("gstin", gstin), ("price_date", date), ("gst_pct", 18)):
        v.cell(row=2 + keys.index(key), column=2, value=value)
    p = wb[dwpl.PRICES_SHEET]
    for i, row in enumerate(rows, start=3):
        for key, value in row.items():
            p.cell(row=i, column=dwpl.KEYS.index(key) + 1, value=value)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


ROWS = [
    {"description": "2 Track Sliding, clear glass", "typology": "T-01", "series": SERIES, "glass": "5mm clear",
     "unit": "Per Sq.Ft", "rate": 650, "min_sft": 12},
    {"description": "2 Track Sliding, any glass", "typology": "T-01", "series": SERIES, "unit": "Per Sq.Ft",
     "rate": "₹600/-"},
    {"description": "Any design in this series", "series": SERIES, "unit": "Per Sq.M", "rate": 6458.34},
    {"description": "Ventilator", "typology": "T-02", "series": SERIES, "unit": "Per Piece", "rate": 3500},
    {"description": "Wrong", "series": SERIES, "unit": "Per Kg", "rate": "abc"},
]


# ── the template ──────────────────────────────────────────────────────────
def test_template_offers_the_companys_own_names_as_dropdowns():
    wb = openpyxl.load_workbook(io.BytesIO(dwpl.template(_lists(), server.QUOTE_TYPOLOGY_DEFAULTS["madio"], "MADIO")))
    assert wb.sheetnames[:3] == ["How to fill", "Prices", "Manufacturer"]
    p = wb["Prices"]
    assert [c.value for c in p[1]][:2] == ["Your item code", "Product / description *"]
    lists = wb["Lists"]
    assert lists.sheet_state == "hidden"
    series_col = [c.value for c in lists[1]].index("dw_series") + 1
    assert lists.cell(row=2, column=series_col).value == SERIES
    validations = [dv.formula1 for dv in p.data_validations.dataValidation]
    assert any("Lists!" in (f or "") for f in validations)
    assert wb["Typologies"]["A2"].value == "T-01"


def test_a_blank_template_reads_as_nothing_to_load():
    with pytest.raises(ValueError, match="no rows"):
        dwpl.read(dwpl.template(_lists(), [], "MADIO"), "blank.xlsx", lists=_lists())


# ── reading a filled sheet ────────────────────────────────────────────────
def test_reads_a_filled_sheet_with_errors_warnings_and_the_companys_spelling():
    res = dwpl.read(filled(ROWS), "aldoor.xlsx", lists=_lists(), typologies=server.QUOTE_TYPOLOGY_DEFAULTS["madio"])
    assert res["vendor"]["vendor_name"] == "AlDoor Systems Pvt Ltd"
    assert res["vendor"]["price_date"] == "2026-12-01" and res["vendor"]["gst_pct"] == 18
    assert res["template"] == dwpl.TEMPLATE_VERSION
    assert res["summary"] == {"rows": 5, "ok": 4, "errors": 1, "warnings": 0}
    a, b, c, d, bad = res["rows"]
    assert a["glass"] == "5 mm Clear" and a["rate"] == 650 and a["unit"] == "sft"   # "5mm clear" → the list's name
    assert b["rate"] == 600
    assert c["unit"] == "sqm" and d["unit"] == "piece"
    assert len(bad["errors"]) == 2


def test_names_not_on_the_company_list_are_warned_not_refused():
    res = dwpl.read(filled([{"description": "X", "series": "Someone Else's 40", "rate": 700}]), lists=_lists())
    (row,) = res["rows"]
    assert not row["errors"] and "isn't on the company's list" in row["warnings"][0]
    assert row["unit"] == "sft"                                           # a blank unit is per sq.ft


def test_a_file_that_is_not_a_price_list_is_refused():
    wb = openpyxl.Workbook()
    wb.active.append(["Name", "Phone"])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ValueError, match="price table"):
        dwpl.read(buf.getvalue())
    with pytest.raises(ValueError, match="Excel"):
        dwpl.read(b"not a workbook")


# ── pricing one opening ───────────────────────────────────────────────────
def test_cost_rate_per_unit_and_minimum_area():
    line = {"w": 1500, "h": 1200}                                         # 20 MADIO sft
    assert dwpl.cost_rate({"rate": 650, "unit": "sft"}, line) == 650
    assert dwpl.cost_rate({"rate": 6458.34, "unit": "sqm"}, line) == 600
    assert dwpl.cost_rate({"rate": 3500, "unit": "piece"}, line) == 175
    small = {"w": 900, "h": 900}                                          # 9 sft, billed as 12
    assert dwpl.cost_rate({"rate": 600, "unit": "sft", "min_sft": 12}, small) == 800


def test_the_most_exact_row_wins_and_ties_are_not_guessed():
    rows = [dwpl.stored_row(r) for r in dwpl.read(filled(ROWS[:3]), lists=_lists())["rows"]]
    clear = {"typology": "T-01", "w": 1500, "h": 1200, "specs": {"series": SERIES, "glass": "5 mm Clear"}}
    other = {**clear, "specs": {"series": SERIES, "glass": "6 mm Toughen"}}
    design = {**clear, "typology": "T-09", "specs": {"series": SERIES}}
    stranger = {**clear, "specs": {"series": "Madio Superslim 20"}}
    assert dwpl.best_row(clear, rows)[0]["rate"] == 650
    assert dwpl.best_row(other, rows)[0]["rate"] == 600
    assert dwpl.best_row(design, rows)[0]["unit"] == "sqm"
    assert dwpl.best_row(stranger, rows)[0] is None
    tie = rows + [{**rows[1], "id": "x", "rate": 610}]
    row, why = dwpl.best_row(other, tie)
    assert row is None and "equally" in why


def test_size_limits_send_a_big_opening_to_another_row():
    rows = [{"id": "a", "series": SERIES, "rate": 500, "unit": "sft", "max_width_mm": 2000},
            {"id": "b", "rate": 900, "unit": "sft"}]
    line = {"w": 2400, "h": 1200, "specs": {"series": SERIES}}
    assert dwpl.best_row(line, rows)[0]["id"] == "b"


# ── loading and using a list ──────────────────────────────────────────────
async def _vendor(user=ADMIN, vid="v1", name="AlDoor Systems Pvt Ltd", gstin="36ABCDE1234F1Z5"):
    await server.db.vendors.insert_one({"id": vid, "tenant_id": user["tenant_id"], "name": name, "code": "V-001",
                                        "gstin": gstin, "division": "D&W"})


async def _quote(user=ADMIN, qid="q1"):
    doc = {"quote_no": "", "date": "2026-12-02", "customer": "ZZ Test", "division": "D&W"}
    await server.normalize_quote_template(doc, None, user)
    doc.update(id=qid, version=1, created_at="2026-12-02", tenant_id=user["tenant_id"])
    await server.db.quotes.insert_one(dict(doc))


async def _lines(qid="q1"):
    return await server.db.quote_lines.find({"quote_id": qid}, {"_id": 0}).sort("created_at", 1).to_list(100)


def test_read_matches_the_vendor_then_load_replaces_the_previous_list():
    async def go():
        await _vendor()
        read = await server.dw_price_list_read(file=_Upload(filled(ROWS)), user=ADMIN)
        assert read["vendor_match"]["id"] == "v1" and read["vendor_match"]["matched_by"] == "GSTIN"
        first = await server.dw_price_list_load({"vendor_id": "v1", "price_list": read}, user=ADMIN)
        assert first["status"] == "Current" and first["row_count"] == 4 and first["skipped"] == 1
        assert first["price_date"] == "2026-12-01"
        # A row the screen sends with errors cleared is still checked again.
        tampered = {**read, "rows": [{**read["rows"][-1], "errors": []}]}
        with pytest.raises(HTTPException) as e:
            await server.dw_price_list_load({"vendor_id": "v1", "price_list": tampered}, user=ADMIN)
        assert e.value.status_code == 400
        second = await server.dw_price_list_load({"vendor_id": "v1", "price_list": read}, user=ADMIN)
        listed = {d["id"]: d["status"] for d in await server.dw_price_lists(user=ADMIN)}
        assert listed == {first["id"]: "Replaced", second["id"]: "Current"}
        assert "rows" not in (await server.dw_price_lists(user=ADMIN))[0]
        # Removing the new one puts the old one back in use.
        res = await server.dw_price_list_remove(second["id"], user=ADMIN)
        assert res["restored"] == first["id"]
        listed = {d["id"]: d["status"] for d in await server.dw_price_lists(user=ADMIN)}
        assert listed == {first["id"]: "Current", second["id"]: "Removed"}
    run(go())


def test_a_quotation_takes_its_mfg_rates_from_the_price_list():
    async def go():
        await _vendor()
        await _quote()
        read = await server.dw_price_list_read(file=_Upload(filled(ROWS)), user=ADMIN)
        pl = await server.dw_price_list_load({"vendor_id": "v1", "price_list": read}, user=ADMIN)
        a = await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=1500, h=1200, qty=1,
                                              typology="T-01", specs={"series": SERIES, "glass": "5 mm Clear"}),
                              user=ADMIN)
        b = await create_line(QuoteLineCreate(quote_id="q1", version=1, dim_unit="mm", w=1500, h=1200, qty=1,
                                              typology="T-01", specs={"series": "Madio Superslim 20"}), user=ADMIN)
        offered = await server.quote_price_lists("q1", user=ADMIN)
        assert [(x["id"], x["lines_fit"]) for x in offered] == [(pl["id"], 1)]
        res = await server.quote_costs_from_price_list("q1", {"price_list_id": pl["id"]}, user=ADMIN)
        assert res["lines_costed"] == 1 and res["missed"][0]["line_id"] == b["id"]
        got = {l["id"]: l for l in await _lines()}
        assert got[a["id"]]["cost_rate"] == 650 and got[a["id"]]["rate_auto"]
        assert got[a["id"]]["rate"] == round(650 * server.lc.money(
            (await server._quote_preset_for({"division": "D&W", "tenant_id": "madio"}, ADMIN))["markup"]), 2)
        # A line that already has an MFG rate keeps it unless asked to replace.
        again = await server.quote_costs_from_price_list("q1", {"price_list_id": pl["id"]}, user=ADMIN)
        assert again["lines_costed"] == 0
        replaced = await server.quote_costs_from_price_list("q1", {"price_list_id": pl["id"], "replace": True},
                                                            user=ADMIN)
        assert replaced["lines_costed"] == 1
    run(go())


def test_price_lists_stay_with_cost_viewers_and_their_own_company():
    async def go():
        await _vendor()
        read = await server.dw_price_list_read(file=_Upload(filled(ROWS)), user=ADMIN)
        pl = await server.dw_price_list_load({"vendor_id": "v1", "price_list": read}, user=ADMIN)
        for call in (server.dw_price_lists(user=FLOOR), server.dw_price_list_template(user=FLOOR),
                     server.dw_price_list_read(file=_Upload(filled(ROWS)), user=FLOOR)):
            with pytest.raises(HTTPException) as e:
                await call
            assert e.value.status_code == 403
        assert await server.dw_price_lists(user=OTHER) == []
        with pytest.raises(HTTPException) as e:
            await server.dw_price_list_get(pl["id"], user=OTHER)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException) as e:                          # another company's vendor
            await server.dw_price_list_load({"vendor_id": "v1", "price_list": read}, user=OTHER)
        assert e.value.status_code == 400
    run(go())


def test_template_download_is_an_xlsx_with_madios_lists():
    async def go():
        res = await server.dw_price_list_template(user=ADMIN)
        assert res.media_type.endswith("spreadsheetml.sheet")
        assert "MADIO-Doors-Windows-Price-List-Template.xlsx" in res.headers["content-disposition"]
        wb = openpyxl.load_workbook(io.BytesIO(res.body))
        assert "Prices" in wb.sheetnames
    run(go())
