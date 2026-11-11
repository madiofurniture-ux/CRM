"""Landing cost of purchased stock (docs/PURCHASE_RECEIPT.md, docs/PO_INVOICES.md): vendors usually bill a share of the
real price (half) with GST on that share; transport, packing, loading ... and costs paid outside the bill are spread
over the products so each stock item carries its real landing price. None of it changes the PO's money. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lifecycle as lc  # noqa: E402
import po_reader  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
STORE = {"Authorization": "Bearer " + auth.create_token("s1", "store", "user")}    # stock rights, no landing price


@pytest.fixture()
def api(monkeypatch, tmp_path):
    db = AsyncMongoMockClient()["po_landing"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(server.storage, "UPLOAD_ROOT", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "s1", "tenant_id": T, "username": "store", "name": "Store", "role": "user", "role_id": "r-store"}])
        grant = {"view": True, "create": True, "edit": True, "delete": False, "approve": False, "scope": "all"}
        await db.roles.insert_one({"id": "r-store", "tenant_id": T, "name": "Store", "active": True,
                                   "permissions": [{"module": "inventory", **grant}]})
        await db.vendors.insert_one({"id": "v1", "tenant_id": T, "name": "Demo Mobilia", "code": "V-01"})
    asyncio.run(seed())
    return TestClient(server.app), db


# ── the arithmetic ────────────────────────────────────────────────────────
def _po(split=None, extra=(), billing=50):
    """Billed at 50%: A 2 x 10,000 (real 40,000), B 1 x 30,000 (real 60,000), and transport billed 5,000 (real 10,000)."""
    return {"billing_pct": billing, "cost_split": split, "extra_costs": [{"label": "Unloading", "amount": a} for a in extra],
            "line_items": [{"description": "A", "qty": 2, "rate": 10000, "tax_pct": 18},
                           {"description": "B", "qty": 1, "rate": 30000, "tax_pct": 18},
                           {"description": "Transport", "qty": 1, "rate": 5000, "tax_pct": 18, "is_charge": True}]}


def test_without_charges_the_landing_cost_is_the_billed_rate_grossed_up_by_the_share():
    po = {"billing_pct": 50, "line_items": [{"qty": 2, "rate": 10000, "discount_pct": 10}, {"qty": 1, "rate": 300}]}
    assert lc.po_landing_units(po) == [18000.0, 600.0]                      # 9,000 billed after discount, x 2
    assert lc.po_landing_units({**po, "billing_pct": 100}) == [9000.0, 300.0]
    assert lc.po_landing_units({**po, "billing_pct": None}) == [9000.0, 300.0]       # an older PO is fully billed


def test_charges_and_extra_costs_are_spread_by_value_by_default():
    po = _po(extra=[2000])
    units = lc.po_landing_units(po)
    # pool = transport 5,000 x 2 + 2,000 = 12,000; A has 40% of the products' real value, B 60%.
    assert units == [22400.0, 67200.0, 0.0]
    assert lc.po_spread_pool(po) == 12000.0 and lc.po_extra_total(po) == 2000.0
    assert units[0] * 2 + units[1] == 112000.0 == 40000 + 60000 + 10000 + 2000   # every rupee lands on a product


def test_spreading_by_quantity_or_equally():
    assert lc.po_landing_units(_po("qty", [2000])) == [24000.0, 64000.0, 0.0]        # 12,000 over 3 units
    assert lc.po_landing_units(_po("equal", [2000])) == [23000.0, 66000.0, 0.0]      # 6,000 to each product line
    assert lc.po_landing_units(_po("nonsense", [2000])) == lc.po_landing_units(_po("value", [2000]))
    for split in lc.COST_SPLITS:
        u = lc.po_landing_units(_po(split, [2000]))
        assert abs(u[0] * 2 + u[1] - 112000) < 0.01


def test_a_full_bill_adds_the_charges_as_they_are():
    units = lc.po_landing_units(_po(billing=100, extra=[1000]))                 # pool 5,000 + 1,000; A 40%, B 60% of 50,000
    assert units == [11200.0, 33600.0, 0.0]
    assert units[0] * 2 + units[1] == 20000 + 30000 + 5000 + 1000


def test_odd_cases_do_not_divide_by_zero_or_lose_money():
    assert lc.po_landing_units({"line_items": []}) == []
    only_charges = {"billing_pct": 50, "line_items": [{"qty": 1, "rate": 100, "is_charge": True}]}
    assert lc.po_landing_units(only_charges) == [200.0]                                # nothing to spread over: stays a line
    free = {"line_items": [{"qty": 4, "rate": 0}, {"qty": 1, "rate": 0}, {"qty": 1, "rate": 50, "is_charge": True}]}
    assert lc.po_landing_units(free) == [10.0, 10.0, 0.0]                              # no value to go by: by quantity
    thirds = {"billing_pct": 50, "extra_costs": [{"label": "x", "amount": 100}],
              "line_items": [{"qty": 3, "rate": 111.11}, {"qty": 7, "rate": 7.77}, {"qty": 1, "rate": 1}]}
    units = lc.po_landing_units(thirds)
    paid = sum(ln["qty"] * ln["rate"] * 2 for ln in thirds["line_items"]) + 100
    assert abs(sum(u * ln["qty"] for u, ln in zip(units, thirds["line_items"])) - paid) < 0.05


# ── the PO ────────────────────────────────────────────────────────────────
def _body(**kw):
    return {"vendor_id": "v1", "billing_pct": 50, "status": "Draft", "line_items": _po()["line_items"], **kw}


def test_saving_a_po_with_extra_costs_changes_no_money(api):
    client, db = api
    plain = client.post("/api/purchase-orders", headers=ADMIN, json=_body()).json()
    po = client.post("/api/purchase-orders", headers=ADMIN, json=_body(
        cost_split="qty", extra_costs=[{"label": "  Unloading  labour ", "amount": 1500.255}, {"label": "", "amount": 0},
                                      {"label": "Cart", "amount": 500}])).json()
    assert po["extra_costs"] == [{"label": "Unloading labour", "amount": 1500.26}, {"label": "Cart", "amount": 500.0}]
    assert po["cost_split"] == "qty" and po["extra_total"] == 2000.26
    for k in ("subtotal", "tax_total", "grand_total", "cash_part", "landing_total", "payable_total"):
        assert po[k] == plain[k], k                                           # the PO's own money is untouched
    assert po["stock_cost_total"] == round(po["landing_total"] + 2000.26, 2)
    assert plain["extra_costs"] == [] and plain["extra_total"] == 0 and plain["stock_cost_total"] == plain["landing_total"]


def test_extra_costs_are_checked(api):
    client, db = api
    for bad, msg in (({"extra_costs": [{"label": "x", "amount": -5}]}, "0 or more"),
                     ({"extra_costs": [{"label": str(i), "amount": 1} for i in range(21)]}, "up to 20"),
                     ({"cost_split": "by weight"}, "value, quantity or equally")):
        r = client.post("/api/purchase-orders", headers=ADMIN, json=_body(**bad))
        assert r.status_code == 400 and msg in r.text, (bad, r.text)


def test_only_landing_price_holders_see_or_set_them(api):
    client, db = api
    po = client.post("/api/purchase-orders", headers=ADMIN, json=_body(
        cost_split="equal", extra_costs=[{"label": "Cart", "amount": 700}])).json()
    seen = next(p for p in client.get("/api/purchase-orders", headers=STORE).json() if p["id"] == po["id"])
    for k in ("extra_costs", "cost_split", "extra_total", "stock_cost_total", "billing_pct"):
        assert k not in seen, k
    # Their save keeps what is there; what they send is ignored.
    r = client.put(f"/api/purchase-orders/{po['id']}", headers=STORE, json={
        "remarks": "checked", "extra_costs": [{"label": "Mine", "amount": 99999}], "cost_split": "qty"})
    assert r.status_code == 200, r.text
    kept = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}))
    assert kept["extra_costs"] == [{"label": "Cart", "amount": 700.0}] and kept["cost_split"] == "equal"
    assert kept["extra_total"] == 700.0 and kept["remarks"] == "checked"
    assert store_plan(client, po)["lines"][0].get("landing_cost") is None


def store_plan(client, po):
    return client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=STORE).json()


# ── receiving ─────────────────────────────────────────────────────────────
def test_receiving_gives_each_new_item_its_landing_cost_and_charges_are_not_stock(api):
    client, db = api
    po = client.post("/api/purchase-orders", headers=ADMIN, json=_body(
        extra_costs=[{"label": "Unloading", "amount": 2000}])).json()
    assert po["approval"] == "pending"                                          # over the approval amount, as for any PO
    assert client.post(f"/api/purchase-orders/{po['id']}/approve", headers=ADMIN, json={"approved": True}).status_code == 200
    assert client.put(f"/api/purchase-orders/{po['id']}", headers=ADMIN, json={"status": "Issued"}).status_code == 200
    plan = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=ADMIN).json()
    a, b, transport = plan["lines"]
    assert (a["landing_cost"], b["landing_cost"], transport["landing_cost"]) == (22400.0, 67200.0, 0.0)
    assert plan["spread_total"] == 12000.0 and plan["cost_split"] == "value"
    assert transport["is_charge"] is True and transport["remaining"] == 0 and a["remaining"] == 2
    assert transport["new_item"]["sku"] == ""                                  # no stock code for a charge
    r = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN, json={"lines": [
        {"index": 0, "qty": 2, "new_item": {"sku": "N-1", "name": "A", "mrp": 60000}},
        {"index": 1, "qty": 1, "new_item": {"sku": "N-2", "name": "B", "mrp": 150000}}]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "Received"                                    # every product arrived: no need to "receive" the charge
    assert asyncio.run(db.inventory.find_one({"sku": "N-1"}))["cost"] == 22400.0
    assert asyncio.run(db.inventory.find_one({"sku": "N-2"}))["cost"] == 67200.0
    bad = client.post(f"/api/purchase-orders/{po['id']}/receive", headers=ADMIN, json={"lines": [{"index": 2, "qty": 1}]})
    assert bad.status_code == 400
    assert asyncio.run(db.inventory.count_documents({"tenant_id": T, "sku": {"$in": ["N-1", "N-2"]}})) == 2


# ── the vendor's invoice ──────────────────────────────────────────────────
GSTIN = "27AAACD1234E1Z5"
INVOICE_CSV = ("Tax Invoice\nInvoice No: DM/NOV/4\nDate: 04/11/2026\nGSTIN: " + GSTIN + "\n"
               "Description,HSN,Qty,Rate,GST %,Amount\n"
               "10115021 Dining Chair,94018000,2,5000,18,10000\n"
               "15211034/110 Dining Table,94032090,1,15000,18,15000\n"
               "Transportation Charges,996511,1,2500,18,2500\n"
               "Total,,,,,27500\n").encode()


def _real_price_po(client):
    """Raised at the real prices (as on the vendor's quotation): the invoice then bills half of them."""
    return client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "billing_pct": 100, "status": "Issued", "line_items": [
        {"description": "10115021 Dining Chair", "qty": 2, "rate": 10000, "tax_pct": 18},
        {"description": "15211034/110 Dining Table", "qty": 1, "rate": 30000, "tax_pct": 18}]}).json()


def _read(client, po, headers=ADMIN):
    return client.post(f"/api/purchase-orders/{po['id']}/invoice", headers=headers,
                       files={"file": ("invoice.csv", INVOICE_CSV, "text/csv")})


def test_the_reader_tells_charges_from_products():
    for text in ("Transportation Charges", "Freight", "Packing & Forwarding", "Loading and unloading", "Courier",
                 "Installation charges"):
        assert po_reader.is_charge_description(text), text
    for text in ("Dining Chair", "Sofa 3 seater", "", "Trolley", "Cabinet with loading ramp and a very long description "
                 "that goes on for far more than eighty characters in total, like a product row"):
        assert not po_reader.is_charge_description(text), text
    lines = po_reader.to_po_lines({"lines": [{"description": "Chair", "qty": 1, "rate": 1}, {"description": "Freight", "qty": 1, "rate": 1}]})
    assert [ln["is_charge"] for ln in lines] == [False, True]


def test_an_invoice_at_a_steady_fraction_suggests_the_billed_share():
    po = [{"description": "10115021 Chair", "qty": 2, "rate": 10000}, {"description": "15211034/110 Table", "qty": 1, "rate": 30000}]
    inv = [{"description": "10115021 Chair", "qty": 2, "rate": 5000}, {"description": "15211034/110 Table", "qty": 1, "rate": 15000}]
    rows = po_reader.compare_invoice(po, inv)
    assert po_reader.suggest_billing_pct(po, rows, 100) == 50
    assert po_reader.suggest_billing_pct(po, rows, None) == 50
    assert po_reader.suggest_billing_pct(po, rows, 50) is None                          # already part-billed
    uneven = po_reader.compare_invoice(po, [{**inv[0], "rate": 5000}, {**inv[1], "rate": 24000}])
    assert po_reader.suggest_billing_pct(po, uneven, 100) is None                       # 50% and 80%: no steady share
    same = po_reader.compare_invoice(po, [{**po[0]}, {**po[1]}])
    assert po_reader.suggest_billing_pct(po, same, 100) is None                         # a full bill
    odd = po_reader.compare_invoice(po, [{**inv[0], "rate": 6700}, {**inv[1], "rate": 20100}])
    assert po_reader.suggest_billing_pct(po, odd, 100) == 67
    assert po_reader.suggest_billing_pct(po, po_reader.compare_invoice(po, [{**inv[0], "qty": 3}]), 100) is None


def test_reading_an_invoice_flags_the_charge_and_suggests_half(api):
    client, db = api
    po = _real_price_po(client)
    inv = _read(client, po).json()
    assert [r["status"] for r in inv["rows"]] == ["different", "different", "invoice_only"]
    assert [bool(r["invoice"]["is_charge"]) for r in inv["rows"]] == [False, False, True]
    assert inv["po_billing_pct"] == 100 and inv["suggested_billing_pct"] == 50
    assert any("look like charges" in w and "Transportation" in w for w in inv["warnings"])
    # Someone without landing-price access is told nothing about billed shares.
    other = client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "line_items": po["line_items"]}).json()
    plain = _read(client, other, STORE).json()
    assert "suggested_billing_pct" not in plain and "po_billing_pct" not in plain


def test_the_preview_shows_what_attaching_will_save(api):
    client, db = api
    po = _real_price_po(client)
    inv = _read(client, po).json()
    choices = {"use_invoice": [0, 1, 2], "billing_pct": 50, "extra_costs": [{"label": "Unloading", "amount": 2000}]}
    pre = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/preview", headers=ADMIN, json=choices)
    assert pre.status_code == 200, pre.text
    pre = pre.json()
    assert [(ln["description"][:12], ln["billed_rate"], ln["is_charge"], ln["landing_unit"]) for ln in pre["lines"]] == [
        ("10115021 Din", 5000.0, False, 11400.0), ("15211034/110", 15000.0, False, 34200.0),
        ("Transportati", 2500.0, True, 0.0)]
    assert (pre["subtotal"], pre["grand_total"], pre["cash_part"], pre["landing_total"]) == (27500.0, 32450.0, 27500.0, 55000.0)
    assert (pre["extra_total"], pre["spread_pool"], pre["stock_cost_total"], pre["payable_total"]) == (2000.0, 7000.0, 57000.0, 59950.0)
    assert asyncio.run(db.purchase_orders.find_one({"id": po["id"]}))["billing_pct"] == 100       # nothing was saved
    # The person can call the invoice's transport a product (or a product a charge) before saving.
    flipped = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/preview", headers=ADMIN,
                          json={**choices, "charge": {"2": False, "1": True}}).json()
    assert [ln["is_charge"] for ln in flipped["lines"]] == [False, True, False]
    # The preview is for landing-price holders only, and checks its inputs.
    assert client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/preview", headers=STORE, json=choices).status_code == 403
    for bad in ({"billing_pct": 0}, {"billing_pct": 150}, {"cost_split": "weight"}, {"use_invoice": [9]}, {"charge": {"9": True}}):
        assert client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/preview", headers=ADMIN, json=bad).status_code == 400


def test_attaching_loads_the_billed_prices_and_the_landing_cost_follows(api):
    client, db = api
    po = _real_price_po(client)
    inv = _read(client, po).json()
    choices = {"use_invoice": [0, 1, 2], "billing_pct": 50, "extra_costs": [{"label": "Unloading", "amount": 2000}]}
    pre = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/preview", headers=ADMIN, json=choices).json()
    r = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=ADMIN, json=choices)
    assert r.status_code == 200, r.text
    saved = r.json()["po"]
    assert saved["billing_pct"] == 50 and saved["extra_costs"] == [{"label": "Unloading", "amount": 2000.0}]
    assert [(ln["rate"], bool(ln.get("is_charge"))) for ln in saved["line_items"]] == [(5000, False), (15000, False), (2500, True)]
    for k in ("subtotal", "tax_total", "grand_total", "cash_part", "landing_total", "payable_total", "extra_total", "stock_cost_total"):
        assert saved[k] == pre[k], k                                         # saved exactly what the preview showed
    plan = client.get(f"/api/purchase-orders/{po['id']}/receive-plan", headers=ADMIN).json()
    assert [ln["landing_cost"] for ln in plan["lines"]] == [ln["landing_unit"] for ln in pre["lines"]]
    audit = asyncio.run(db.audit_log.find_one({"action": "po_invoice_attached"}))
    assert "billed at 50%" in audit["detail"] and "extra costs 2,000.00" in audit["detail"]


def test_attaching_without_landing_choices_leaves_the_billing_alone(api):
    client, db = api
    po = _real_price_po(client)
    inv = _read(client, po).json()
    r = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=ADMIN, json={"use_invoice": [2]})
    assert r.status_code == 200, r.text
    saved = r.json()["po"]
    assert saved["billing_pct"] == 100 and saved["extra_costs"] == [] and saved["line_items"][2]["is_charge"] is True


def test_a_person_without_landing_access_cannot_set_them_through_an_invoice(api):
    client, db = api
    po = _real_price_po(client)
    inv = _read(client, po, STORE).json()
    r = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=STORE, json={
        "use_invoice": [2], "billing_pct": 10, "extra_costs": [{"label": "x", "amount": 1}], "cost_split": "qty"})
    assert r.status_code == 200, r.text
    kept = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}))
    assert kept["billing_pct"] == 100 and kept["extra_costs"] == [] and not kept.get("cost_split")
    assert len(kept["line_items"]) == 3                                      # the ticked row still applied
