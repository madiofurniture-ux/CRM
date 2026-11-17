"""Purchase order import (po_import.py, docs/PO_IMPORT.md): the Purchase Order book is added to a company that already
has data, nothing replaced; plus the company's own PO numbering carrying on after it. Made-up book in the real layout."""
import asyncio
import io
import sys
from datetime import date
from pathlib import Path

import openpyxl
import pytest
from fastapi import HTTPException, UploadFile
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import po_import as pi  # noqa: E402
import server  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}

HEAD = [None, "DATE", "PO  - NUMBER", "Quotation Number", "CUSTOMER / STOCK", "VENDOR", "PRODUCT DETAILS", "QTY",
        "VALUE", "INVOICE NO", "INVOICE DATE", "Receive Date"]
ROWS = [
    [1, "30-4-26", "ZZ/26-27/101", None, "STOCK", "ZZ Acme Traders Pvt LTD", "Hinges", "10 NOS", "12,000", None, None, None],
    [2, "2/5/26", "ZZ/26-27/102", None, "STOCK", "ZZ Beta Hardware", "Handles", "5 NOS", 5000.0, None, None, None],
    [None, None, None, None, None, None, "Screws", "100 NOS", 1500.0, None, None, None],            # a line of 102
    [3, "9-5-26", "ZZ/26-27/103", None, "STOCK", "ZZ Beta Hardware", "Paint", "4 cont", 250000.0, "INV/9", "9/5/26", None],
    [4, "10-5-26", "ZZ/26-27/104", None, "STOCK", "ZZ ACME TRADERS PVT LTD.", "Channels", "2 NOS", 800.0, None, None, None],
]


def book(rows=ROWS, with_stock=True, title="Purchase Order") -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    ws.append(HEAD)
    for r in rows:
        ws.append(r)
    if with_stock:
        st = wb.create_sheet("Sheet2")
        st.append([None, "MAP STOCK LIST"])
        st.append([None, "sl.No", "Po Number", "Product Name", "Cust", "Batch Number", "Inflow", "Out flow", "Qty", "Cont"])
        st.append([None, 1, None, "ZZ Marbre", None, None, None, None, "20kg", 1])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def upload(raw: bytes) -> UploadFile:
    return UploadFile(filename="book.xlsx", file=io.BytesIO(raw))


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["po_import_test"])


def run(c):
    return asyncio.run(c)


async def _pos(tenant="acme"):
    return await server.db.purchase_orders.find({"tenant_id": tenant}, {"_id": 0}).to_list(100)


# ── numbering ───────────────────────────────────────────────────────────────
def test_numbering_carries_on_the_company_series_and_is_unchanged_without_one():
    assert lc.next_po_no([]).startswith("PO-")                                   # nothing imported: as before
    assert lc.next_po_no([{"po_no": "PO-2611-004"}], date(2026, 11, 12)) == "PO-2611-005"
    pos = [{"po_no": "AF/25-26/174"}, {"po_no": "AF/26-27/178"}, {"po_no": "AF/24-25/027/2"},
           {"po_no": "A/24-25/999x"}, {"po_no": "AF/2506/74/3"}, {"po_no": "PO-2611-009"}]
    assert lc.next_po_no(pos, date(2026, 11, 12)) == "AF/26-27/179"             # one running number, this year's label
    assert lc.next_po_no(pos, date(2027, 4, 1)) == "AF/27-28/179"                # a new financial year keeps counting
    assert lc.next_po_no([{"po_no": "A/24-25/017"}, {"po_no": "AF/26-27/178"}], date(2026, 5, 1)) == "AF/26-27/179"
    assert lc.fin_year_short(date(2027, 3, 31)) == "26-27" and lc.fin_year_short(date(2027, 4, 1)) == "27-28"


def test_a_new_po_made_on_screen_gets_the_next_number_after_an_import():
    async def go():
        await server.po_import_apply(upload(book()), user=ADMIN)
        create = next(r.endpoint for r in server.api.routes
                      if getattr(r, "path", None) == "/api/purchase-orders" and "POST" in r.methods)
        from models import PurchaseOrderCreate
        po = await create(PurchaseOrderCreate(vendor_name="ZZ Beta Hardware", line_items=[
            {"description": "x", "qty": 1, "rate": 100}]), user=ADMIN)
        assert po["po_no"] == f"ZZ/{lc.fin_year_short()}/105"
    run(go())


# ── reading and planning ────────────────────────────────────────────────────
def test_preview_reads_the_book_and_changes_nothing():
    async def go():
        out = await server.po_import_preview(upload(book()), user=ADMIN)
        s = out["summary"]
        assert (s["in_book"], s["new"], s["already_there"]) == (4, 4, 0)
        assert s["new_vendors"] == ["ZZ Acme Traders Pvt Ltd", "ZZ Beta Hardware"]       # the two spellings are one vendor
        assert s["new_status"] == {"Issued": 3, "Received": 1}
        assert s["first_date"] == "2026-04-30" and s["last_date"] == "2026-05-10"
        assert s["new_value"] == 12000 + 6500 + 250000 + 800
        assert s["next_number"] == "ZZ/%s/105" % lc.fin_year_short()
        rows = {r["po_no"]: r for r in out["rows"]}
        assert rows["ZZ/26-27/102"]["lines"] == 2 and rows["ZZ/26-27/103"]["status"] == "Received"
        assert await _pos() == [] and await server.db.vendors.count_documents({}) == 0
    run(go())


def test_apply_adds_the_pos_and_vendors_and_leaves_stock_alone():
    async def go():
        out = await server.po_import_apply(upload(book()), user=ADMIN)
        assert out["added"] == 4 and sorted(out["vendors_added"]) == ["ZZ Acme Traders Pvt Ltd", "ZZ Beta Hardware"]
        pos = {p["po_no"]: p for p in await _pos()}
        assert set(pos) == {"ZZ/26-27/101", "ZZ/26-27/102", "ZZ/26-27/103", "ZZ/26-27/104"}
        p = pos["ZZ/26-27/102"]
        assert p["tenant_id"] == "acme" and len(p["line_items"]) == 2
        assert p["vendor_name"] == "ZZ Beta Hardware" and p["vendor_code"].startswith("VEN-")
        assert p["source"] == "po import" and p["by_user"] == "Admin" and p["status"] == "Issued"
        big = pos["ZZ/26-27/103"]                                                       # over ₹1,00,000: carries its sign-off
        assert big["status"] == "Received" and big["approval"] == "approved"
        vendors = await server.db.vendors.find({"tenant_id": "acme"}, {"_id": 0}).to_list(10)
        assert len({v["code"] for v in vendors}) == 2
        assert pos["ZZ/26-27/101"]["vendor_id"] == pos["ZZ/26-27/104"]["vendor_id"]     # same vendor, both spellings
        assert await server.db.inventory.count_documents({}) == 0                       # the stock sheet is ignored
        assert await server.db.goods_receipts.count_documents({}) == 0                  # no receipts or tasks made here
        assert await server.db.tasks.count_documents({}) == 0
    run(go())


def test_running_it_again_adds_nothing_and_existing_pos_are_never_touched():
    async def go():
        await server.po_import_apply(upload(book()), user=ADMIN)
        await server.db.purchase_orders.update_one({"po_no": "ZZ/26-27/101"}, {"$set": {"remarks": "edited by hand", "paid": 5}})
        again = await server.po_import_apply(upload(book()), user=ADMIN)
        assert again["added"] == 0 and again["already_there"] == 4 and again["vendors_added"] == []
        assert len(await _pos()) == 4 and await server.db.vendors.count_documents({}) == 2
        kept = await server.db.purchase_orders.find_one({"po_no": "ZZ/26-27/101"})
        assert kept["remarks"] == "edited by hand" and kept["paid"] == 5
        pre = await server.po_import_preview(upload(book()), user=ADMIN)
        assert {r["state"] for r in pre["rows"]} == {"exists"}
    run(go())


def test_a_po_number_typed_with_other_spacing_or_case_counts_as_there():
    async def go():
        await server.db.purchase_orders.insert_one({"id": "x", "tenant_id": "acme", "po_no": "zz / 26-27 / 101"})
        out = await server.po_import_apply(upload(book()), user=ADMIN)
        assert out["added"] == 3 and out["already_there"] == 1
    run(go())


def test_vendors_already_in_master_data_are_reused_and_new_codes_follow_theirs():
    async def go():
        await server.db.vendors.insert_many([
            {"id": "v1", "tenant_id": "acme", "name": "ZZ Beta Hardware", "code": "VEN-007", "active": True},
            {"id": "v2", "tenant_id": "acme", "name": "Someone Else", "code": "VEN-020", "active": True}])
        pre = await server.po_import_preview(upload(book()), user=ADMIN)
        assert pre["summary"]["new_vendors"] == ["ZZ Acme Traders Pvt Ltd"]
        await server.po_import_apply(upload(book()), user=ADMIN)
        pos = {p["po_no"]: p for p in await _pos()}
        assert pos["ZZ/26-27/102"]["vendor_id"] == "v1" and pos["ZZ/26-27/102"]["vendor_code"] == "VEN-007"
        assert pos["ZZ/26-27/101"]["vendor_code"] == "VEN-021"
        assert await server.db.vendors.count_documents({"tenant_id": "acme"}) == 3
    run(go())


def test_companies_are_separate():
    async def go():
        await server.po_import_apply(upload(book()), user=ADMIN)
        # The other company has none of them, so all four are new for it, and it sees none of acme's.
        pre = await server.po_import_preview(upload(book()), user=OTHER)
        assert pre["summary"]["new"] == 4 and pre["summary"]["already_there"] == 0
        await server.po_import_apply(upload(book()), user=OTHER)
        assert len(await _pos("acme")) == 4 and len(await _pos("globex")) == 4
        assert {p["vendor_id"] for p in await _pos("acme")}.isdisjoint({p["vendor_id"] for p in await _pos("globex")})
    run(go())


def test_two_imports_at_once_add_each_po_once():
    async def go():
        await asyncio.gather(server.po_import_apply(upload(book()), user=ADMIN), server.po_import_apply(upload(book()), user=ADMIN))
        assert len(await _pos()) == 4 and await server.db.vendors.count_documents({}) == 2
    run(go())


def test_files_that_are_not_the_book_are_refused_with_a_message():
    async def go():
        for raw, msg in ((b"not a workbook", "isn't an Excel"), (book(title="Something else"), "Purchase Order"),
                         (book(rows=[]), "No purchase orders")):
            with pytest.raises(HTTPException) as e:
                await server.po_import_preview(upload(raw), user=ADMIN)
            assert e.value.status_code == 400 and msg in e.value.detail
    run(go())


def test_blank_vendor_and_no_value_are_flagged_not_hidden():
    async def go():
        rows = [[1, "1-5-26", "ZZ/26-27/201", None, "STOCK", None, "Something", None, None, None, None, None]]
        out = await server.po_import_preview(upload(book(rows=rows)), user=ADMIN)
        r = out["rows"][0]
        assert "no value" in r["flags"] and "vendor not recorded" in r["flags"]
        assert out["summary"]["no_value"] == 1 and out["summary"]["vendor_not_recorded"] == 1
    run(go())


def test_the_routes_are_admin_only():
    for path in ("/api/purchase-orders/import/preview", "/api/purchase-orders/import/apply"):
        r = next(r for r in server.api.routes if getattr(r, "path", None) == path)
        assert "require_admin" in [d.call.__name__ for d in r.dependant.dependencies], path


# ── the MAP stock register's "Purchase order" sheet (a running log in its own layout) ──────────────────────────
REG_HEAD = [None, "DATE", "Q.NO", "Purchase   No", "Stock/Customer", "Vendor Details", "Product Details", "Qty",
            "Used Site", "Used QTY", "Stcok ", "Stock QTY", "Value", "Invoice No", "Invoice Date"]
REG_ROWS = [
    [None, "6-4-26", "ZQ-01", "ZZ/26-27/201", "ZZ Site A", "ZZ Aarka", "Marmarino 20 kg", 5, "ZZ Site A", 1, "Madio", 0, 81781, "ZI/88", "6-4-26"],
    [None, None, None, None, None, None, None, None, "ZZ Site B", 4, "Madio", 0, None, None, None],       # where it was used
    [None, None, None, None, None, None, "PU Gloss 1 ltr", 2, "ZZ Site A", 1, "Madio", 0, None, None, None],
    [None, "18-5-26", None, "ZZ/26-27/202", "ZZ Villa", "ZZ Windows Co", "Windows", None, None, None, None, None, None, None, None],
    [None, "15-05-26", "ZQ-01", "ZZ/25-26/201", "ZZ Site A", "ZZ Aarka", "Decor matt 1kg", 3, "ZZ Site C", 2, "Madio", 0, None, None, None],
    [None, "14/7/26", None, "ZZ/26/27/203", "Madio", "ZZ Aarka", "Pearl polo", 3, "ZZ Site D", 2, "Madio", 0, None, None, None],
    [None, " 29- 7 -26 ", None, "ZZ/26-27/204", "DISPLAY", None, "Oyester Silver 1 kg", "20kg", None, None, "Madio", "20kg", None, None, None],
    [None, None, None, None, None, None, "Cimento WS 5 kg", 3, None, None, "Madio", 3, None, None, None],
    [None, "4-6-26", None, "ZZ/26-27/205", "stock", "ZZ Sofa Makers pvt ltd", None, None, None, None, None, None, None, None, None],
    [None, "6-6-26", "ZQ-09", None, "ZZ Site E", "ZZ Aarka", "Oyester", 32, "ZZ Site E", 32, "Madio", 0, None, None, None],  # no PO number
    [None, None, None, None, None, None, "Thinner", 50, "ZZ Site E", 50, "Madio", 0, None, None, None],
    [None, "30-6-26", None, "ZZ/26-27/206", None, "ZZ Chairs Global", "Rope chair", 10, None, None, None, None, None, None, None],
    [None, None, None, None, None, "ZZ Other Maker", "End Table", 1, None, None, None, None, None, None, None],   # another vendor
]


def register() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Purchase order"
    ws.append([None, " "])
    ws.append(REG_HEAD)
    for r in REG_ROWS:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_the_map_register_layout_is_read():
    read = pi.read_book(register())
    by_no = {p["po_no"]: p for p in read["pos"]}
    assert list(by_no) == ["ZZ/26-27/201", "ZZ/26-27/202", "ZZ/26-27/203", "ZZ/26-27/204", "ZZ/26-27/205", "ZZ/26-27/206"]
    first = by_no["ZZ/26-27/201"]
    # Its two products, plus the line typed in May under last year's label for the same order; "used at" rows add nothing.
    assert [ln["description"] for ln in first["line_items"]] == ["Marmarino 20 kg", "PU Gloss 1 ltr", "Decor matt 1kg"]
    assert first["grand_total"] == 81781 and first["status"] == "Received" and first["date"] == "2026-04-06"
    assert first["division"] == "MAP" and "ZI/88" in first["remarks"]
    assert by_no["ZZ/26-27/202"]["division"] == "D&W" and by_no["ZZ/26-27/202"]["status"] == "Issued"
    assert "ZZ/26/27/203" not in by_no                                  # the year's dash typed as a slash
    assert by_no["ZZ/26-27/204"]["date"] == "2026-07-29"                # a date typed with spaces
    assert by_no["ZZ/26-27/204"]["division"] == "MAP"                   # no vendor: judged from all its lines
    assert by_no["ZZ/26-27/204"]["status"] == "Received"                # 20 kg of it is in stock, so it arrived
    assert by_no["ZZ/26-27/204"]["line_items"][0]["qty"] == 20 and by_no["ZZ/26-27/204"]["line_items"][0]["unit"] == "kg"


def test_register_entries_without_a_po_number_are_not_glued_onto_the_po_above():
    read = pi.read_book(register())
    by_no = {p["po_no"]: p for p in read["pos"]}
    # The un-numbered paint entry dated 6-6-26 follows the sofa maker's order: neither it nor its second row is a line of it.
    assert [ln["description"] for ln in by_no["ZZ/26-27/205"]["line_items"]] == ["As per order"]
    # A row naming another vendor is not a line of the chair maker's order.
    assert [ln["description"] for ln in by_no["ZZ/26-27/206"]["line_items"]] == ["Rope chair"]
    notes = read["notes"][0]["notes"]
    assert notes["entry without a PO number (not loaded)"] == 2
    assert notes["PO number typed with last year's label, read as this year's"] == 1


def test_the_register_imports_like_the_book(monkeypatch):
    run(server.db.purchase_orders.insert_one({"id": "p0", "tenant_id": "acme", "po_no": "ZZ/26-27/201", "grand_total": 5}))
    preview = run(server.po_import_preview(upload(register()), user=ADMIN))
    assert preview["summary"]["new"] == 5 and preview["summary"]["already_there"] == 1
    done = run(server.po_import_apply(upload(register()), user=ADMIN))
    assert done["added"] == 5
    assert run(server.db.purchase_orders.count_documents({"tenant_id": "acme"})) == 6
    assert run(server.db.purchase_orders.count_documents({"tenant_id": "globex"})) == 0


def test_the_book_layout_still_attaches_a_dated_row_without_a_number():
    """The register's rule is for the register only: in the PO book a row without a number is a line of the PO above."""
    rows = ROWS[:2] + [[None, "3/5/26", None, None, None, "ZZ Beta Hardware", "Screws", "100 NOS", 1500.0, None, None, None]]
    read = pi.read_book(book(rows))
    assert [ln["description"] for ln in read["pos"][1]["line_items"]] == ["Handles", "Screws"]
