"""Vendor Orders rebuilt from the Doors & Windows tracking sheet (docs/VENDOR_ORDERS.md): half billing, the sheet's
settlement status, the new stages, paying a vendor oldest order first, the record page's read, the activity timeline,
loading the sheet, and the Vendor Orders module (its own Role row, falling back to Stock)."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import csv_engine  # noqa: E402
import permissions as perm  # noqa: E402
import role_access  # noqa: E402
import tenancy  # noqa: E402
import vendor_order_import as voi  # noqa: E402
from models import (  # noqa: E402
    MO_COMMITTED_STATUSES, ManufacturerOrderCreate, ManufacturerPayment, VendorPaymentIn, manufacturer_order_totals,
    mask_manufacturer_order,
)

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER_TENANT = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["vo_test"])
    monkeypatch.setattr(csv_engine, "db", server.db, raising=False)
    yield


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path}")


create_order = _route("/api/manufacturer-orders", "POST")
update_order = _route("/api/manufacturer-orders/{item_id}", "PUT")
list_orders = _route("/api/manufacturer-orders")


async def _vendor(vid="v1", name="AlDoor", user=ADMIN):
    doc = {"id": vid, "name": name, "code": f"VEN-{vid}", "created_at": "2026-01-01T00:00:00+00:00"}
    tenancy.stamp(doc, "vendors", user)
    await server.db.vendors.insert_one(dict(doc))


async def _order(actual=544483.01, pct=50, status="Confirmed", date="2026-07-01", vid="v1", **kw):
    return await create_order(ManufacturerOrderCreate(
        vendor_id=vid, division="D&W", actual_amount=actual, tax_rate=18, billing_pct=pct, status=status, date=date,
        site_location=kw.pop("site", "Bidar"), **kw), user=ADMIN)


async def _read(oid):
    return await server.db.manufacturer_orders.find_one({"id": oid}, {"_id": 0})


# ── half billing: the sheet's arithmetic ──────────────────────────────────────────────────────────────────────────────
def test_half_billing_matches_the_sheet():
    """Bidar on the sheet: Actual 5,44,483.01 → Add 9% 49,003.47, Final 5,93,486.48, Cash 2,72,241.51, BT 3,21,244.98."""
    t = manufacturer_order_totals({"actual_amount": 544483.01, "tax_rate": 18, "billing_pct": 50})
    assert t["tax_amount"] == 49003.47
    assert t["final_total"] == 593486.48
    assert t["other_part"] == 272241.5 or t["other_part"] == 272241.51
    assert round(t["bank_part"] + t["other_part"], 2) == t["final_total"]


def test_full_billing_and_older_orders_keep_their_arithmetic():
    assert manufacturer_order_totals({"actual_amount": 1000, "tax_rate": 18})["final_total"] == 1180
    t = manufacturer_order_totals({"actual_amount": 1000, "tax_rate": 18, "billing_pct": 100})
    assert (t["final_total"], t["bank_part"], t["other_part"]) == (1180, 1180, 0)


def test_a_new_half_billed_order_has_both_legs_due_and_is_unpaid():
    async def run():
        await _vendor()
        o = await _order()
        assert o["bank_due"] == o["bank_part"] and o["other_due"] == o["other_part"]
        assert o["total_balance_due"] == o["final_total"]
        assert (o["settlement_status"], o["pct_settled"]) == ("Unpaid", 0)
    asyncio.run(run())


def test_settlement_status_follows_payments_like_the_sheet():
    async def run():
        await _vendor()
        o = await _order(actual=100000)                  # final 109000: bank 59000, cash 50000
        await server.record_manufacturer_payment(o["id"], ManufacturerPayment(mode="OTHER", amount=50000),
                                                 mask_other=False, user=ADMIN)
        got = await _read(o["id"])
        assert got["settlement_status"] == "Partially Settled" and got["other_due"] == 0
        await server.record_manufacturer_payment(o["id"], ManufacturerPayment(mode="BANK_TRANSFER", amount=59000),
                                                 mask_other=False, user=ADMIN)
        got = await _read(o["id"])
        assert (got["settlement_status"], got["pct_settled"], got["total_balance_due"]) == ("Fully Settled", 1, 0)
    asyncio.run(run())


def test_an_order_without_an_amount_is_unbilled_and_quoted_cancelled_say_so():
    async def run():
        await _vendor()
        assert (await _order(actual=0, site="Kokapet"))["settlement_status"] == "Unbilled"
        assert (await _order(status="Quoted", site="A"))["settlement_status"] == "Quoted"
        assert (await _order(status="Cancelled", site="B"))["settlement_status"] == "Cancelled"
    asyncio.run(run())


def test_changing_the_amount_after_a_payment_keeps_what_was_paid():
    async def run():
        await _vendor()
        o = await _order(actual=100000)
        await server.record_manufacturer_payment(o["id"], ManufacturerPayment(mode="OTHER", amount=20000),
                                                 mask_other=False, user=ADMIN)
        out = await update_order(o["id"], {"actual_amount": 200000}, mask_other=False, user=ADMIN)
        assert out["other_part"] == 100000 and out["other_due"] == 80000
        assert out["total_paid"] == 20000 and len(out["payments"]) == 1
    asyncio.run(run())


def test_the_privacy_mask_hides_the_cash_share_of_a_half_billed_order():
    """Tax on a half-billed order gives the billed share back (and so the cash part): it goes under the mask too."""
    async def run():
        await _vendor()
        o = await _order(actual=100000)
        rows = await list_orders(mask_other=True, user=ADMIN)
        row = rows[0]
        for f in ("other_due", "other_part", "bank_part", "billing_pct", "tax_amount", "final_total",
                  "settlement_status"):
            assert row[f] is None, f
        assert "50000" not in str(rows)
        assert row["actual_amount"] == 100000
        full = mask_manufacturer_order({**o, "billing_pct": 100})
        assert full["final_total"] == o["final_total"]          # fully billed: the total gives nothing away
    asyncio.run(run())


# ── stages ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_sheet_stages_are_vendor_order_stages():
    for s in ("Quoted", "Confirmed", "In Production", "Ready", "Delivered", "Cancelled"):
        ManufacturerOrderCreate(vendor_id="v1", status=s)
    assert "Ready" in MO_COMMITTED_STATUSES and "Installed" in MO_COMMITTED_STATUSES
    assert "Cancelled" not in MO_COMMITTED_STATUSES


def test_a_cancelled_order_is_not_project_cost():
    async def run():
        doc = {"id": "p1", "project_no": "PRJ-1", "customer": "Acme", "value": 900000, "stage": "Execution",
               "created_at": "2026-01-01T00:00:00+00:00"}
        tenancy.stamp(doc, "projects", ADMIN)
        await server.db.projects.insert_one(doc)
        await _vendor()
        await _order(actual=100000, status="Cancelled", project_id="p1")
        row = (await csv_engine.compute_project_pnl(server.db, ADMIN))["projects"][0]
        assert row["material_cost"] == 0
    asyncio.run(run())


# ── pay a vendor, oldest order first ──────────────────────────────────────────────────────────────────────────────────
def test_a_vendor_payment_fills_the_oldest_order_first():
    async def run():
        await _vendor()
        old = await _order(actual=100000, date="2026-01-03", site="Villa 40")     # bank leg 59000
        new = await _order(actual=100000, date="2026-05-19", site="Ravi")         # bank leg 59000
        await _order(actual=100000, date="2026-01-01", status="Quoted", site="Q")  # a quote takes nothing
        out = await server.record_vendor_payment(VendorPaymentIn(vendor_id="v1", amount=80000, reference_no="UTR1"),
                                                 mask_other=False, user=ADMIN)
        assert [(a["order_id"], a["amount"]) for a in out["allocations"]] == [(old["id"], 59000), (new["id"], 21000)]
        assert (await _read(old["id"]))["bank_due"] == 0
        n = await _read(new["id"])
        assert n["bank_due"] == 38000 and n["payments"][0]["batch_id"] == out["batch_id"]
    asyncio.run(run())


def test_a_vendor_payment_larger_than_what_is_due_is_refused_and_saves_nothing():
    async def run():
        await _vendor()
        o = await _order(actual=100000)
        with pytest.raises(HTTPException) as e:
            await server.record_vendor_payment(VendorPaymentIn(vendor_id="v1", mode="OTHER", amount=60000),
                                               mask_other=False, user=ADMIN)
        assert e.value.status_code == 400
        assert (await _read(o["id"]))["payments"] == []
    asyncio.run(run())


def test_a_preview_shows_the_split_and_saves_nothing():
    async def run():
        await _vendor()
        o = await _order(actual=100000)
        out = await server.record_vendor_payment(VendorPaymentIn(vendor_id="v1", amount=1000, preview=True),
                                                 mask_other=False, user=ADMIN)
        assert out["preview"] and out["allocations"][0]["amount"] == 1000
        assert (await _read(o["id"]))["payments"] == []
    asyncio.run(run())


def test_a_vendor_payment_never_reaches_another_company():
    async def run():
        await _vendor()
        await _vendor(vid="v2", user=OTHER_TENANT)
        await _order(actual=100000)
        with pytest.raises(HTTPException) as e:
            await server.record_vendor_payment(VendorPaymentIn(vendor_id="v1", amount=10), mask_other=False,
                                               user=OTHER_TENANT)
        assert e.value.status_code == 404
    asyncio.run(run())


# ── the record page and its activity ─────────────────────────────────────────────────────────────────────────────────
def test_the_context_read_brings_the_links_and_the_vendors_other_orders():
    async def run():
        await _vendor()
        q = {"id": "q1", "quote_no": "AF-2607-124", "stage": "Won", "grand_total": 600000, "customer": "Kiran"}
        tenancy.stamp(q, "quotes", ADMIN)
        await server.db.quotes.insert_one(q)
        o = await _order(actual=100000, quote_id="q1")
        other = await _order(actual=5000, site="Kokapet")
        ctx = await server.manufacturer_order_context(o["id"], mask_other=False, user=ADMIN)
        assert ctx["order"]["id"] == o["id"] and ctx["quote"]["quote_no"] == "AF-2607-124"
        assert [x["id"] for x in ctx["other_orders"]] == [other["id"]]
        assert ctx["vendor"]["name"] == "AlDoor"
        with pytest.raises(HTTPException) as e:
            await server.manufacturer_order_context(o["id"], user=OTHER_TENANT)
        assert e.value.status_code == 404
    asyncio.run(run())


def test_a_vendor_order_has_an_activity_timeline_with_notes_and_stage_moves():
    async def run():
        await _vendor()
        o = await _order(actual=100000)
        await server.append_log("vendor_order", o["id"], {"text": "Glass arrives Monday"}, user=ADMIN)
        out = await server.record_activity_timeline("vendor_order", o["id"], user=ADMIN)
        assert any(i["type"] == "note" and i["text"] == "Glass arrives Monday" for i in out["items"])
    asyncio.run(run())


# ── the Vendor Orders module ──────────────────────────────────────────────────────────────────────────────────────────
def _role(perms, **kw):
    return {"id": "r1", "name": kw.get("name", "Store"), "permissions": perms, "divisions": kw.get("divisions", [])}


def test_a_role_without_a_vendor_orders_row_reads_its_stock_row():
    user = {"id": "u", "role": "user", "role_id": "r1"}
    stock = [{"module": "inventory", "view": True, "edit": True, "scope": "all"}]
    assert perm.can(user, [_role(stock)], "vendor-orders", "edit")
    own = stock + [{"module": "vendor-orders", "view": True, "edit": False, "scope": "all"}]
    assert perm.can(user, [_role(own)], "vendor-orders", "view")
    assert not perm.can(user, [_role(own)], "vendor-orders", "edit")      # its own row wins
    assert not perm.can(user, [_role([])], "vendor-orders", "view")


def test_turning_vendor_orders_on_gives_accounts_and_dw_roles_keep_and_managers_read():
    accounts, changes = role_access.open_vendor_orders(_role([], name="Accounts"))
    row = next(p for p in accounts if p["module"] == "vendor-orders")
    assert row["view"] and row["create"] and row["edit"] and not row["delete"] and row["scope"] == "all"
    assert changes
    mgr, _ = role_access.open_vendor_orders(_role([], name="Sales Manager"))
    row = next(p for p in mgr if p["module"] == "vendor-orders")
    assert row["view"] and not row["create"]
    dw, _ = role_access.open_vendor_orders(_role([], name="Associate", divisions=["D&W"]))
    assert next(p for p in dw if p["module"] == "vendor-orders")["edit"]
    other, none = role_access.open_vendor_orders(_role([], name="Receptionist"))
    assert other == [] and none == []
    again, more = role_access.open_vendor_orders({**_role(accounts, name="Accounts")})
    assert more == []                                            # running it again changes nothing


# ── loading the sheet ─────────────────────────────────────────────────────────────────────────────────────────────────
def _sheet() -> bytes:
    import openpyxl
    from datetime import datetime
    wb = openpyxl.Workbook()
    wb.active.title = "Dashboard"
    ws = wb.create_sheet("Orders")
    ws.append([None, "ORDERS — Master Ledger"])
    ws.append([None, "Add one row per order."])
    ws.append(["Image", "Order ID", "Order Date", "Group", "Site", "Client / Party", "Project / Description",
               "Actual (₹)", "GST 18% (ref)", "Add 9% (₹)", "Final Total (₹)", "Cash Due (₹)", "BT Due (₹)", "Status",
               "Quote No", "PO No", "Notes"])
    ws.append([None, "ORD-009", datetime(2026, 1, 3), "NHPC", "Villa 40", "Villa 40", "Villa 40", 606431.67,
               109157.7, 54578.85, 661010.52, 303215.84, 357794.69, "Delivered", None, None, "NHPC fabrication"])
    ws.append([None, "ORD-004", None, "AlDoor", "Bidar", None, "Villa Project", 544483.01, 98006.94, 49003.47,
               593486.48, 272241.51, 321244.98, "Confirmed", "AF-2607-124", None, None])
    ws.append([None, "ORD-005", datetime(2026, 11, 2), "AlDoor", "Kokapet, Hyderabad", None, "Kokapet", None, 0, 0, 0,
               0, 0, "Confirmed", "AF-2609-168", None, None])
    ws.append([None, "ORD-010"] + [None] * 15)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_reading_the_sheet_finds_the_filled_orders_only():
    book = voi.read_book(_sheet())
    assert [o["ref"] for o in book["orders"]] == ["ORD-009", "ORD-004", "ORD-005"]
    assert voi.billing_pct_of(book["orders"][0]) == 50
    with pytest.raises(voi.BookError):
        voi.read_book(b"not a workbook")


def test_loading_the_sheet_adds_orders_and_vendors_once():
    async def run():
        await _vendor(vid="v1", name="AlDoor")
        c = {"id": "c1", "name": "Kiran", "phone": "9876543210", "created_at": "2026-01-01T00:00:00+00:00"}
        tenancy.stamp(c, "customers", ADMIN)
        await server.db.customers.insert_one(c)
        q = {"id": "q1", "quote_no": "AF-2607-124", "stage": "Won", "customer_id": "c1"}
        tenancy.stamp(q, "quotes", ADMIN)
        await server.db.quotes.insert_one(q)
        plan = await server._mo_import_plan(_sheet(), ADMIN)
        assert plan["summary"]["new"] == 3 and plan["summary"]["new_vendors"] == ["NHPC"]

        class F:
            def __init__(self, raw): self.raw = raw
        orig = server._read_capped

        async def fake(f, cap): return f.raw
        server._read_capped = fake
        try:
            out = await server.mo_import_apply(F(_sheet()), user=ADMIN)
            again = await server.mo_import_apply(F(_sheet()), user=ADMIN)
        finally:
            server._read_capped = orig
        assert len(out["added"]) == 3 and out["vendors_added"] == ["NHPC"]
        assert again["added"] == [] and again["already_there"] == 3
        bidar = await server.db.manufacturer_orders.find_one({"import_ref": "ORD-004"}, {"_id": 0})
        assert bidar["final_total"] == 593486.48 and bidar["billing_pct"] == 50 and bidar["division"] == "D&W"
        assert bidar["quote_id"] == "q1" and bidar["customer_id"] == "c1"
        villa = await server.db.manufacturer_orders.find_one({"import_ref": "ORD-009"}, {"_id": 0})
        assert villa["status"] == "Delivered" and villa["date"] == "2026-01-03" and villa["client_name"] == "Villa 40"
        kokapet = await server.db.manufacturer_orders.find_one({"import_ref": "ORD-005"}, {"_id": 0})
        assert kokapet["settlement_status"] == "Unbilled"
    asyncio.run(run())
