"""A vendor's invoice attached to an existing purchase order: read, compared line by line, kept on the PO with its
file; the PO changes only where the person ticks "use the invoice's figures" (docs/PO_INVOICES.md). Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import po_reader  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
OTHER = {"Authorization": "Bearer " + auth.create_token("o1", "oc", "admin")}
GSTIN = "27AAACD1234E1Z5"

INVOICE_CSV = ("Tax Invoice\nInvoice No: DM/OCT/9\nDate: 20/10/2026\nGSTIN: " + GSTIN + "\n"
               "Description,HSN,Qty,Rate,GST %,Amount\n"
               "10115021 Dining Chair,94018000,3,5000,18,15000\n"
               "15211034/110 Dining Table,94032090,1,10000,18,10000\n"
               "135179366 Trolley,94032090,1,6000,18,6000\n"
               "Total,,,,,31000\n").encode()


@pytest.fixture()
def api(monkeypatch, tmp_path):
    db = AsyncMongoMockClient()["po_invoice"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setattr(server.storage, "UPLOAD_ROOT", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    async def seed():
        await db.users.insert_many([
            {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
            {"id": "o1", "tenant_id": "othercorp", "username": "oc", "name": "OC", "role": "admin"}])
        await db.vendors.insert_one({"id": "v1", "tenant_id": T, "name": "Demo Mobilia", "code": "V-01", "gstin": GSTIN})
    asyncio.run(seed())
    client = TestClient(server.app)
    po = client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "line_items": [
        {"description": "10115021 Dining Chair", "qty": 2, "rate": 5000, "tax_pct": 18},
        {"description": "15211034/110 Dining Table", "qty": 1, "rate": 10000, "tax_pct": 18},
        {"description": "Sofa 3 seater", "qty": 1, "rate": 30000, "tax_pct": 18}]}).json()
    return client, db, po


def _read(client, po_id, raw=INVOICE_CSV, headers=ADMIN):
    return client.post(f"/api/purchase-orders/{po_id}/invoice", headers=headers,
                       files={"file": ("invoice.csv", raw, "text/csv")})


def test_compare_matches_by_item_code_then_words():
    po = [{"description": "10115021 Dining Chair", "qty": 2, "rate": 5000, "tax_pct": 18},
          {"description": "Teak side table", "qty": 1, "rate": 8000, "tax_pct": 18},
          {"description": "Sofa 3 seater", "qty": 1, "rate": 30000, "tax_pct": 18}]
    inv = [{"description": "Side Tables teak", "qty": 1, "rate": 8000, "gst_pct": 12},
           {"description": "10115021 - Dining Chairs", "qty": 2, "rate": 5000, "gst_pct": 18},
           {"description": "Trolley", "qty": 1, "rate": 6000, "gst_pct": 18}]
    rows = po_reader.compare_invoice(po, inv)
    assert [(r["status"], r["po_index"], r["invoice_index"], r["differences"]) for r in rows] == [
        ("same", 0, 1, []), ("different", 1, 0, ["gst"]), ("po_only", 2, None, []), ("invoice_only", None, 2, [])]


def test_read_compares_without_changing_the_po(api):
    client, db, po = api
    r = _read(client, po["id"])
    assert r.status_code == 200, r.text
    inv = r.json()
    assert (inv["invoice_no"], inv["date"], inv["status"]) == ("DM/OCT/9", "2026-10-20", "draft")
    assert [(x["status"], x["differences"]) for x in inv["rows"]] == [
        ("different", ["qty"]), ("same", []), ("po_only", []), ("invoice_only", [])]
    assert inv["po_totals"]["subtotal"] == 50000 and inv["grand_total"] == 31000
    assert inv["document_id"]                                          # the file is kept with the PO
    docs = client.get(f"/api/documents?entity_type=purchase_order&entity_id={po['id']}", headers=ADMIN).json()
    assert [d["category"] for d in docs] == ["Invoice"]
    again = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0}))
    assert [ln["qty"] for ln in again["line_items"]] == [2, 1, 1] and not again.get("vendor_invoices")
    # Reading it again replaces the unattached reading (and its file).
    second = _read(client, po["id"]).json()
    assert asyncio.run(db.po_invoices.count_documents({"po_id": po["id"]})) == 1
    assert asyncio.run(db.documents.count_documents({"entity_id": po["id"]})) == 1
    assert second["id"] != inv["id"]
    # Another company can't read against this PO.
    assert _read(client, po["id"], headers=OTHER).status_code == 404


def test_attach_applies_only_the_ticked_rows(api):
    client, db, po = api
    inv = _read(client, po["id"]).json()
    r = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=ADMIN,
                    json={"use_invoice": [0, 3]})                 # chair qty from the invoice, add the trolley
    assert r.status_code == 200, r.text
    out = r.json()["po"]
    assert [(ln["description"], ln["qty"], ln["hsn"]) for ln in out["line_items"]] == [
        ("10115021 Dining Chair", 3, "94018000"), ("15211034/110 Dining Table", 1, "94032090"),
        ("Sofa 3 seater", 1, ""), ("135179366 Trolley", 1, "94032090")]   # sofa kept: its row wasn't ticked
    assert out["subtotal"] == 15000 + 10000 + 30000 + 6000              # totals follow the lines
    summary = out["vendor_invoices"][0]
    assert (summary["invoice_no"], summary["applied"]) == ("DM/OCT/9", {"changed": 1, "added": 1, "removed": 0})
    assert client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=ADMIN,
                       json={}).status_code == 409
    listed = client.get(f"/api/purchase-orders/{po['id']}/invoices", headers=ADMIN).json()
    assert [x["invoice_no"] for x in listed] == ["DM/OCT/9"]
    # The same invoice number again is flagged.
    dup = _read(client, po["id"]).json()
    assert any("already attached" in w for w in dup["warnings"])
    # Detach: the invoice goes, the PO's lines stay as they are now.
    assert client.delete(f"/api/purchase-orders/{po['id']}/invoices/{inv['id']}", headers=ADMIN).status_code == 200
    after = asyncio.run(db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0}))
    assert after["vendor_invoices"] == [] and len(after["line_items"]) == 4


def test_removing_an_item_not_on_the_invoice(api):
    client, db, po = api
    inv = _read(client, po["id"]).json()
    asyncio.run(db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"received_qty": [0, 0, 1]}}))
    r = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=ADMIN, json={"use_invoice": [2]})
    assert r.status_code == 400 and "already been received" in r.json()["detail"]
    asyncio.run(db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"received_qty": [1, 0, 0]}}))
    r = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=ADMIN, json={"use_invoice": [2]})
    assert r.status_code == 200, r.text
    out = r.json()["po"]
    assert [ln["description"] for ln in out["line_items"]] == ["10115021 Dining Chair", "15211034/110 Dining Table"]
    assert out["received_qty"] == [1, 0]                                # still lined up with the lines


def test_invoice_from_another_vendor_is_flagged(api):
    client, db, po = api
    asyncio.run(db.vendors.insert_one({"id": "v2", "tenant_id": T, "name": "Other Traders", "code": "V-02",
                                       "gstin": "36AAACO9999E1Z1"}))
    raw = INVOICE_CSV.replace(GSTIN.encode(), b"36AAACO9999E1Z1")
    inv = _read(client, po["id"], raw).json()
    assert "Other Traders" in inv["warnings"][0]


def test_attaching_to_an_issued_po_past_the_approval_limit_says_what_to_do(api):
    """A PO already Issued can't take an invoice that lifts it past the sign-off limit: the refusal says to set it back
    to Draft, attach, get it approved, then issue it (it used to show only the bare approval rule)."""
    client, db, _ = api
    po = client.post("/api/purchase-orders", headers=ADMIN, json={"vendor_id": "v1", "line_items": [
        {"description": "Placeholder", "qty": 1, "rate": 0, "tax_pct": 0}]}).json()
    assert client.put(f"/api/purchase-orders/{po['id']}", headers=ADMIN, json={"status": "Issued"}).status_code == 200
    big = ("Tax Invoice\nDate: 20/10/2026\nGSTIN: " + GSTIN + "\nDescription,HSN,Qty,Rate,GST %,Amount\n"
           "Sofa set,94018000,1,900000,18,900000\nTotal,,,,,900000\n").encode()
    inv = _read(client, po["id"], big).json()
    r = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=ADMIN,
                    json={"use_invoice": list(range(len(inv["rows"])))})
    assert r.status_code == 400 and "back to Draft" in r.json()["detail"]
    # In Draft the same invoice attaches, and the PO then waits for sign-off.
    assert client.put(f"/api/purchase-orders/{po['id']}", headers=ADMIN, json={"status": "Draft"}).status_code == 200
    ok = client.post(f"/api/purchase-orders/{po['id']}/invoice/{inv['id']}/attach", headers=ADMIN,
                     json={"use_invoice": list(range(len(inv["rows"])))})
    assert ok.status_code == 200 and ok.json()["po"]["approval"] == "pending"
