"""MAP order sheets (docs/ORDER_SHEETS.md): the Excel-style material order whose rows become purchase order lines,
grouped by the PO no column. Synthetic data only."""
import asyncio
import io
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import order_sheet as osheet  # noqa: E402

STRICT_ROLES = True


# ---------- the pure parts ----------
def test_material_lines_read_their_quantity_and_unit_and_keep_codes_whole():
    cases = {
        "1) Pearl polo 4kg": ("Pearl polo", 4, "kg"),
        "80sft": ("", 80, "sft"),
        "Oyster 3 kg": ("Oyster", 3, "kg"),
        "80 sq.ft": ("", 80, "sq.ft"),
        "Cement 2.5kg": ("Cement", 2.5, "kg"),
        "ABC22DS Black": ("ABC22DS Black", 0, ""),
        "ABC22DS 24012713": ("ABC22DS 24012713", 0, ""),
    }
    for text, (name, qty, unit) in cases.items():
        got = osheet.parse_material(text)
        assert (got["name"], got["qty"], got["unit"]) == (name, qty, unit), text


def test_rows_are_cleaned_blank_rows_dropped_and_grouped_by_po_number():
    rows = osheet.clean_rows([
        {"finish": "Pearl polo 24020509", "colour": "Same as Pannel",
         "materials_text": "1) Pearl polo 4kg\n2) ABC 2kg", "po_no": "AF/26-27/236"},
        {"finish": "", "colour": "", "materials_text": "", "po_no": ""},
        {"finish": "Silcol 26112305", "colour": "8301 Coal Mine", "materials_text": "80sft", "po_no": "af / 26-27 / 235"},
        {"finish": "Oyster Luster", "colour": "AVMN 09", "materials_text": "Oyster 3kg", "po_no": ""},
    ])
    assert len(rows) == 3 and all(r["id"] for r in rows)
    groups = osheet.po_groups(rows)
    assert [len(g[2]) for g in groups] == [1, 1, 1]
    assert {g[1] for g in groups} == {"AF/26-27/236", "AF/26-27/235", ""}


def test_a_sheet_row_becomes_a_po_line_with_the_finish_colour_and_summed_quantity():
    row = osheet.clean_rows([{"finish": "Cimento BD\nCimento WS", "colour": "Same as Pannel",
                              "materials_text": "Cimento 4kg\nABC 2kg"}])[0]
    line = osheet.sheet_line(row, "s1")
    assert line["sheet_id"] == "s1" and line["sheet_row_id"] == row["id"]
    assert line["qty"] == 6 and line["unit"] == "kg"
    assert "Cimento BD" in line["description"] and "Same as Pannel" in line["description"]
    assert line["description"].endswith(": Cimento 4kg; ABC 2kg")      # the vendor reads every material on the PO
    mixed = osheet.clean_rows([{"finish": "Silcol", "materials_text": "80sft\nABC 2kg"}])[0]
    assert osheet.sheet_line(mixed, "s1")["qty"] == 1          # mixed units: one lot, details in the materials


def test_merging_keeps_other_lines_and_the_rates_already_typed_on_the_po():
    row = osheet.clean_rows([{"id": "r1", "finish": "Pearl", "materials_text": "Pearl 4kg"}])[0]
    po_lines = [{"description": "Freight", "qty": 1, "rate": 500},
                {**osheet.sheet_line(row, "s1"), "rate": 320, "tax_pct": 18}]
    row2 = {**row, "materials": osheet.clean_materials("Pearl 6kg")}
    lines, problem = osheet.merge_lines(po_lines, "s1", [row2])
    assert problem is None or problem == ""
    assert lines[0]["description"] == "Freight"
    assert lines[1]["qty"] == 6 and lines[1]["rate"] == 320 and lines[1]["tax_pct"] == 18
    lines, _ = osheet.merge_lines(po_lines, "s1", [])
    assert [ln["description"] for ln in lines] == ["Freight"]


def test_a_po_that_has_been_received_or_closed_is_locked():
    assert osheet.po_lock({"status": "Draft", "received_qty": [0, 0]}) in (None, "")
    assert osheet.po_lock({"status": "Issued", "received_qty": [0, 1]})
    assert osheet.po_lock({"status": "Received"})
    assert osheet.po_lock({"status": "Cancelled"})


def test_the_excel_file_looks_like_the_sheet():
    openpyxl = pytest.importorskip("openpyxl")
    sheet = {"sheet_no": "OS-2612-001", "vendor_name": "ZZ Vendor", "date": "2026-12-13", "note": "Please Send Stainer Seperately",
             "rows": osheet.clean_rows([{"finish": "Pearl polo", "colour": "Same as Pannel",
                                         "materials_text": "Pearl polo 4kg", "po_no": "AF/26-27/236"}])}
    wb = openpyxl.load_workbook(io.BytesIO(osheet.xlsx(sheet, "ZZ Co")))
    ws = wb.active
    values = [c.value for row in ws.iter_rows() for c in row if c.value]
    assert "S no" in values and "Material Quantity" in values and "AF/26-27/236" in values
    assert any(str(v).startswith("Note:") for v in values)


# ---------- the routes ----------
try:
    from fastapi import HTTPException  # noqa: E402
    from mongomock_motor import AsyncMongoMockClient  # noqa: E402
    import server  # noqa: E402
    HAVE_SERVER = True
except Exception:                                    # the pure tests above still run without the app's packages
    HAVE_SERVER = False

needs_server = pytest.mark.skipif(not HAVE_SERVER, reason="server packages not installed")
TENANT = "acme"
ADMIN = {"id": "u1", "tenant_id": TENANT, "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


def run(c):
    return asyncio.run(c)


def _route(path, method):
    return next(r.endpoint for r in server.api.routes
                if getattr(r, "path", None) == f"/api{path}" and method in r.methods)


@pytest.fixture()
def db(monkeypatch):
    if not HAVE_SERVER:
        pytest.skip("server packages not installed")
    d = AsyncMongoMockClient()["order_sheet_test"]
    monkeypatch.setattr(server, "db", d)
    run(d.vendors.insert_many([
        {"id": "v1", "tenant_id": TENANT, "name": "ZZ Paints", "code": "VEN-001"},
        {"id": "v2", "tenant_id": TENANT, "name": "ZZ Other", "code": "VEN-002"},
    ]))
    return d


ROWS = [
    {"finish": "Pearl polo 24020509", "colour": "Same as Pannel", "materials_text": "1) Pearl polo 4kg\n2) ABC 2kg",
     "po_no": ""},
    {"finish": "2D Metalic S-12", "colour": "Same as Pannel", "materials_text": "1) Pearl 2kg\n2) ABC 1kg", "po_no": ""},
]


@needs_server
def test_saving_a_sheet_raises_one_draft_po_for_the_rows_without_a_number(db):
    async def go():
        sheet = await _route("/order-sheets", "POST")({"vendor_id": "v1", "date": "2026-12-13", "rows": ROWS,
                                                        "note": "Please Send Stainer Seperately"}, user=ADMIN)
        assert sheet["sheet_no"].startswith("OS-") and sheet["status"] == "Draft"
        po_ids = {r["po_id"] for r in sheet["rows"]}
        assert len(po_ids) == 1
        po = await db.purchase_orders.find_one({"id": po_ids.pop()}, {"_id": 0})
        assert po["status"] == "Draft" and po["vendor_id"] == "v1" and po["order_sheet_id"] == sheet["id"]
        assert [ln["finish"] for ln in po["line_items"]] == ["Pearl polo 24020509", "2D Metalic S-12"]
        assert all(r["po_no"] == po["po_no"] for r in sheet["rows"])
        listed = await _route("/order-sheets", "GET")(user=ADMIN)
        assert [s["sheet_no"] for s in listed] == [sheet["sheet_no"]]
        assert await _route("/order-sheets", "GET")(user=OTHER) == []    # another company sees none of it
    run(go())


@needs_server
def test_editing_the_sheet_updates_the_same_po_and_keeps_its_rates(db):
    async def go():
        sheet = await _route("/order-sheets", "POST")({"vendor_id": "v1", "rows": ROWS}, user=ADMIN)
        po_id = sheet["rows"][0]["po_id"]
        po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
        lines = po["line_items"]
        lines[0]["rate"] = 250
        await db.purchase_orders.update_one({"id": po_id}, {"$set": {"line_items": lines}})
        rows = sheet["rows"]
        rows[0]["materials_text"] = "Pearl polo 6kg"
        rows = rows[:1]
        out = await _route("/order-sheets/{sheet_id}", "PUT")(sheet["id"], {"rows": rows, "updated_at": sheet["updated_at"]},
                                                              user=ADMIN)
        assert out["rows"][0]["po_id"] == po_id
        po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
        assert len(po["line_items"]) == 1 and po["line_items"][0]["qty"] == 6 and po["line_items"][0]["rate"] == 250
        with pytest.raises(HTTPException) as e:                       # an old copy of the sheet is refused
            await _route("/order-sheets/{sheet_id}", "PUT")(sheet["id"], {"rows": rows, "updated_at": sheet["updated_at"]},
                                                            user=ADMIN)
        assert e.value.status_code == 409
    run(go())


@needs_server
def test_a_po_of_another_vendor_or_a_received_po_is_refused_with_nothing_changed(db):
    async def go():
        await db.purchase_orders.insert_many([
            {"id": "p2", "tenant_id": TENANT, "type": "purchase", "po_no": "AF/26-27/235", "vendor_id": "v2",
             "status": "Draft", "line_items": [], "received_qty": []},
            {"id": "p3", "tenant_id": TENANT, "type": "purchase", "po_no": "AF/26-27/236", "vendor_id": "v1",
             "status": "Issued", "line_items": [{"description": "x", "qty": 1}], "received_qty": [1]},
        ])
        create = _route("/order-sheets", "POST")
        for number, code in (("AF/26-27/235", 400), ("AF/26-27/236", 409)):
            with pytest.raises(HTTPException) as e:
                await create({"vendor_id": "v1", "rows": [{**ROWS[0], "po_no": number}]}, user=ADMIN)
            assert e.value.status_code == code
        assert await db.order_sheets.count_documents({}) == 0
        assert await db.purchase_orders.count_documents({}) == 2
    run(go())


@needs_server
def test_rows_on_an_existing_po_join_its_lines_and_deleting_the_sheet_takes_them_off(db):
    async def go():
        await db.purchase_orders.insert_one(
            {"id": "p1", "tenant_id": TENANT, "type": "purchase", "po_no": "AF/26-27/236", "vendor_id": "v1",
             "status": "Draft", "by_user": "Admin", "date": "2026-12-01",
             "line_items": [{"description": "Freight", "qty": 1, "rate": 500}], "received_qty": [0]})
        sheet = await _route("/order-sheets", "POST")(
            {"vendor_id": "v1", "rows": [{**ROWS[0], "po_no": "AF/26-27/236"}, ROWS[1]]}, user=ADMIN)
        po = await db.purchase_orders.find_one({"id": "p1"}, {"_id": 0})
        assert [ln["description"] for ln in po["line_items"]][0] == "Freight" and len(po["line_items"]) == 2
        new_po = next(r["po_id"] for r in sheet["rows"] if r["po_id"] != "p1")
        await _route("/order-sheets/{sheet_id}", "DELETE")(sheet["id"], user=ADMIN)
        po = await db.purchase_orders.find_one({"id": "p1"}, {"_id": 0})
        assert [ln["description"] for ln in po["line_items"]] == ["Freight"]
        raised = await db.purchase_orders.find_one({"id": new_po}, {"_id": 0})
        assert raised["status"] == "Cancelled" and raised["line_items"] == []
        assert await db.order_sheets.count_documents({}) == 0
    run(go())


@needs_server
def test_the_sheet_downloads_as_excel(db):
    async def go():
        sheet = await _route("/order-sheets", "POST")({"vendor_id": "v1", "rows": ROWS}, user=ADMIN)
        res = await _route("/order-sheets/{sheet_id}/xlsx", "GET")(sheet["id"], user=ADMIN)
        assert res.body[:2] == b"PK" and "spreadsheetml" in res.media_type
    run(go())


@needs_server
def test_clearing_a_rows_po_number_moves_it_to_a_new_po(db):
    async def go():
        sheet = await _route("/order-sheets", "POST")({"vendor_id": "v1", "rows": ROWS}, user=ADMIN)
        first = sheet["rows"][0]["po_id"]
        rows = [{**r} for r in sheet["rows"]]
        rows[1]["po_no"] = ""
        out = await _route("/order-sheets/{sheet_id}", "PUT")(sheet["id"], {"rows": rows}, user=ADMIN)
        assert out["rows"][0]["po_id"] == first and out["rows"][1]["po_id"] != first
        po = await db.purchase_orders.find_one({"id": first}, {"_id": 0})
        assert len(po["line_items"]) == 1
    run(go())


# ---------- Excel in: a sheet typed in Excel read back into rows ----------
def _sheet_cells(raw: bytes):
    import po_reader
    return po_reader.sheet_rows(raw, po_reader.sniff_sheet(raw, "s.xlsx"))[0]


def test_the_crms_own_excel_reads_back_into_the_same_rows():
    pytest.importorskip("openpyxl")
    rows = osheet.clean_rows(ROWS + [{"finish": "Silcol", "colour": "8301", "materials_text": "80sft",
                                      "po_no": "AF/26-27/235", "remarks": "urgent"}])
    raw = osheet.xlsx({"sheet_no": "OS-1", "vendor_name": "ZZ", "note": "Send stainer separately", "rows": rows}, "ZZ Co")
    got = osheet.rows_from_sheet(_sheet_cells(raw))
    assert got["layout"] == "sheet" and got["note"] == "Send stainer separately"
    assert [r["finish"] for r in got["rows"]] == ["Pearl polo 24020509", "2D Metalic S-12", "Silcol"]
    assert got["rows"][0]["materials"] == [{"name": "Pearl polo", "qty": 4, "unit": "kg"}, {"name": "ABC", "qty": 2, "unit": "kg"}]
    assert (got["rows"][2]["po_no"], got["rows"][2]["remarks"]) == ("AF/26-27/235", "urgent")
    assert all("id" not in r for r in got["rows"])


def test_a_plain_item_list_becomes_one_material_a_row():
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Material request, site 4"])
    ws.append([])
    ws.append(["Sl", "Item Description", "Quantity", "UOM", "PO"])
    ws.append([1, "White plaster 25kg bag", 40, "bags", ""])
    ws.append([2, "Primer", 6.5, "L", "af / 26-27 / 9"])
    ws.append([3, "", "", "", ""])
    buf = io.BytesIO()
    wb.save(buf)
    got = osheet.rows_from_sheet(_sheet_cells(buf.getvalue()))
    assert got["layout"] == "items" and len(got["rows"]) == 2
    assert got["rows"][0]["materials"] == [{"name": "White plaster 25kg bag", "qty": 40, "unit": "bags"}]
    assert got["rows"][1]["po_no"] == "AF/26-27/9" and got["rows"][1]["materials_text"] == "Primer 6.5l"
    assert osheet.rows_from_sheet([["just", "text"], ["no", "headings"]])["rows"] == []


@needs_server
def test_the_read_route_and_the_po_excel(db):
    pytest.importorskip("openpyxl")
    import openpyxl
    from starlette.datastructures import UploadFile

    async def go():
        raw = osheet.xlsx({"rows": osheet.clean_rows(ROWS)})
        got = await _route("/order-sheets/read", "POST")(UploadFile(io.BytesIO(raw), filename="s.xlsx"), user=ADMIN)
        assert len(got["rows"]) == 2
        with pytest.raises(HTTPException) as bad:
            await _route("/order-sheets/read", "POST")(UploadFile(io.BytesIO(b"%PDF-1.4 x"), filename="s.pdf"), user=ADMIN)
        assert bad.value.status_code == 415
        sheet = await _route("/order-sheets", "POST")({"vendor_id": "v1", "rows": ROWS}, user=ADMIN)
        po_id = (await server.db.purchase_orders.find_one({"tenant_id": TENANT}, {"_id": 0, "id": 1}))["id"]
        await server.db.purchase_orders.update_one({"id": po_id}, {"$set": {"line_items.0.rate": 500}})
        res = await _route("/purchase-orders/{po_id}/xlsx", "GET")(po_id, user=ADMIN)
        ws = openpyxl.load_workbook(io.BytesIO(res.body)).active
        values = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
        assert "Description" in values and 500 in values and any(str(v).startswith("=ROUND(") for v in values)
        with pytest.raises(HTTPException):
            await _route("/purchase-orders/{po_id}/xlsx", "GET")(po_id, user=OTHER)
        assert sheet["rows"]
    run(go())


def test_words_that_look_like_formulas_open_as_plain_text():
    pytest.importorskip("openpyxl")
    import openpyxl
    import po_excel

    trap = '=HYPERLINK("http://example.invalid","x")'
    po = {"po_no": "PO-1", "vendor_name": trap, "remarks": trap,
          "line_items": [{"description": trap, "hsn": "=1+1", "unit": "@SUM(1)", "qty": 2, "rate": 10}]}
    ws = openpyxl.load_workbook(io.BytesIO(po_excel.xlsx(po, company="=cmd"))).active
    formulas = [c.value for row in ws.iter_rows() for c in row if c.data_type == "f"]
    assert formulas and all(str(f).startswith("=ROUND(D") for f in formulas)
    texts = [c.value for row in ws.iter_rows() for c in row if c.data_type == "s"]
    assert trap in texts and "=1+1" in texts

    sheet = {"sheet_no": "=1", "rows": [{"finish": trap, "colour": "=2", "materials": [], "po_no": "", "remarks": trap}],
             "note": "x"}
    ws = openpyxl.load_workbook(io.BytesIO(osheet.xlsx(sheet))).active
    assert not [c for row in ws.iter_rows() for c in row if c.data_type == "f"]
    assert trap in [c.value for row in ws.iter_rows() for c in row]


@needs_server
def test_a_role_that_may_only_edit_sheets_can_still_read_an_upload(db):
    pytest.importorskip("openpyxl")
    from starlette.datastructures import UploadFile

    run(db.roles.insert_one({"id": "r-edit", "tenant_id": TENANT, "name": "ZZ Edit stock", "active": True,
                             "permissions": [{"module": "inventory", "view": True, "edit": True}]}))
    run(db.roles.insert_one({"id": "r-view", "tenant_id": TENANT, "name": "ZZ View stock", "active": True,
                             "permissions": [{"module": "inventory", "view": True}]}))
    editor = {"id": "u5", "tenant_id": TENANT, "name": "E", "role": "staff", "role_id": "r-edit", "username": "e"}
    viewer = {"id": "u6", "tenant_id": TENANT, "name": "V", "role": "staff", "role_id": "r-view", "username": "v"}
    raw = osheet.xlsx({"rows": osheet.clean_rows(ROWS)})
    read = _route("/order-sheets/read", "POST")
    got = run(read(UploadFile(io.BytesIO(raw), filename="s.xlsx"), user=editor))
    assert len(got["rows"]) == 2
    with pytest.raises(HTTPException) as no:
        run(read(UploadFile(io.BytesIO(raw), filename="s.xlsx"), user=viewer))
    assert no.value.status_code == 403
