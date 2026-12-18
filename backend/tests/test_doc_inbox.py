"""Document inbox (docs/DOCUMENT_INBOX.md): doc_inbox.py and the /documents/inbox routes. The AI reader is replaced by
a stub; synthetic data only."""
import asyncio
import io
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import doc_inbox as di  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

STRICT_ROLES = True
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


ROLES = {"accounts": [grant("cashbook", "view", "create", "edit"), grant("sales", "view")],
         "reader": [grant("cashbook", "view")]}
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
PROMOTER = {"id": "u2", "tenant_id": "madio", "name": "Kiran", "role": "user", "role_id": "role-accounts",
            "username": "kiran", "special_access": ["view_cash", "view_supplier_names", "view_cost"]}
ACCOUNTS = {"id": "u3", "tenant_id": "madio", "name": "Asha", "role": "user", "role_id": "role-accounts",
            "username": "asha", "special_access": []}
READER = {"id": "u5", "tenant_id": "madio", "name": "Mo", "role": "user", "role_id": "role-reader", "username": "mo"}
ROLELESS = {"id": "u6", "tenant_id": "madio", "name": "New", "role": "user", "username": "new"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}

PDF = b"%PDF-1.4 bill one"
PDF2 = b"%PDF-1.4 payment"
PDF3 = b"%PDF-1.4 cash bill"
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 20


def reading(**kw):
    base = {"kind": "vendor_invoice", "party_name": "Sri Timber Pvt Ltd", "party_gstin": "36ABCDE1234F1Z5",
            "party_phone": "", "document_no": "ST/101", "date": "2026-12-10", "po_reference": "PO-001",
            "order_reference": "", "payment_mode": "", "payment_reference": "", "mentions_cash": False,
            "lines": [{"description": "Ply 18mm", "hsn": "4412", "qty": 10, "unit": "Nos", "rate": 1000,
                       "discount_pct": 0, "gst_pct": 18, "amount": 10000}],
            "subtotal": 10000, "tax_total": 1800, "grand_total": 11800, "notes": []}
    base.update(kw)
    return di.clean(base)


# ---------------------------------------------------------------- pure rules
def test_clean_keeps_known_values_only():
    r = di.clean({"kind": "spam", "payment_mode": "Crypto", "date": "10/12/2026", "party_gstin": "bad",
                  "party_phone": "+91 98480-12345", "grand_total": "1,23,456.00",
                  "lines": [{"description": ""}, {"description": "Sofa", "qty": "2"}]})
    assert r["kind"] == "other" and r["payment_mode"] == "" and r["date"] == "" and r["party_gstin"] == ""
    assert r["party_phone"] == "+919848012345" and r["grand_total"] == 123456
    assert [ln["description"] for ln in r["lines"]] == ["Sofa"]


def test_cash_documents():
    assert di.is_cash(reading(kind="payment_proof", payment_mode="cash"))
    assert di.is_cash(reading(mentions_cash=True))
    assert not di.is_cash(reading())


POS = [{"id": "PO1", "po_no": "PO-001", "status": "Issued", "vendor_id": "V1", "vendor_name": "Sri Timber",
        "grand_total": 11800, "date": "2026-12-01"},
       {"id": "PO2", "po_no": "PO-002", "status": "Received", "vendor_id": "V1", "vendor_name": "Sri Timber",
        "grand_total": 5000, "date": "2026-12-02"},
       {"id": "PO3", "po_no": "PO-003", "status": "Issued", "vendor_id": "V2", "vendor_name": "Glassworks",
        "grand_total": 11800, "date": "2026-12-03"},
       {"id": "PO4", "po_no": "PO-004", "status": "Draft", "vendor_id": "V1", "grand_total": 11800}]


def test_suggest_pos_ranks_number_vendor_total():
    s = di.suggest_pos(reading(), {"id": "V1"}, POS)
    assert [x["id"] for x in s] == ["PO1", "PO2"]                       # PO-004 is a draft; PO-003 another vendor
    assert "its PO number is on the document" in s[0]["why"] and "same total" in s[0]["why"]
    s = di.suggest_pos(reading(po_reference=""), None, POS)
    assert s == []                                                      # a total alone is not enough


SALES = [{"id": "S1", "sale_no": "MF-210", "customer": "Anil Kumar", "phone": "9848012345", "balance": 50000,
          "status": "Confirmed", "date": "2026-12-01"},
         {"id": "S2", "sale_no": "MF-211", "customer": "Bina", "phone": "9000000000", "balance": 20000,
          "status": "Confirmed"},
         {"id": "S3", "sale_no": "MF-212", "customer": "Anil Kumar", "balance": 9000, "status": "Cancelled"}]


def test_suggest_orders_by_note_phone_name_balance():
    pay = reading(kind="payment_proof", party_name="ANIL KUMAR", party_phone="+919848012345", grand_total=20000,
                  order_reference="mf 211", lines=[])
    s = di.suggest_orders(pay, SALES)
    assert [x["id"] for x in s] == ["S2", "S1"]                         # number on the note first; S3 cancelled
    assert "same phone" in s[1]["why"] and "same customer name" in s[1]["why"]


def test_duplicates_by_number_or_utr():
    first = {"id": "A", "status": "to_review", "reading": reading()}
    assert di.duplicate_of(reading(document_no="st 101"), [first])["id"] == "A"
    assert di.duplicate_of(reading(document_no="ST/102"), [first]) is None
    pay = {"id": "B", "status": "approved", "reading": reading(kind="payment_proof", payment_reference="UTR123")}
    assert di.duplicate_of(reading(kind="payment_proof", payment_reference="utr-123", document_no=""), [pay])["id"] == "B"
    assert di.duplicate_of(reading(), [{**first, "status": "rejected"}]) is None


def test_view_hides_purchase_cost():
    row = {"id": "A", "tenant_id": "madio", "file_hash": "h", "file_url": "local://x", "reading": reading()}
    v = di.view(row, see_cost=False)
    assert v["amounts_hidden"] and v["reading"]["grand_total"] is None and "rate" not in v["reading"]["lines"][0]
    assert "tenant_id" not in v and "file_url" not in v and v["has_file"]
    assert di.view(row, see_cost=True)["reading"]["grand_total"] == 11800
    pay = {"id": "B", "reading": reading(kind="payment_proof")}
    assert di.view(pay, see_cost=False)["reading"]["grand_total"] == 11800     # a customer's payment is not a cost


def test_cost_estimate():
    assert di.cost_inr("claude-opus-5-5", 3000, 1000) == round((3000 * 4 + 1000 * 20) / 1e6 * 86, 2)


# ---------------------------------------------------------------- routes
FILES: dict = {}
READS = {PDF: reading(), PDF2: reading(kind="payment_proof", party_name="Anil Kumar", party_phone="9848012345",
                                     document_no="", po_reference="", order_reference="MF-210", payment_mode="upi",
                                     payment_reference="UTR9", grand_total=50000, lines=[], party_gstin=""),
         PDF3: reading(document_no="G-9", party_name="Glassworks", party_gstin="", po_reference="PO-003",
                       mentions_cash=True),
         PNG: reading(kind="other", document_no="", po_reference="", lines=[], grand_total=0)}
CALLS: list = []


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["docinbox"])
    FILES.clear()
    CALLS.clear()

    async def fake_read(raw, media_type):
        CALLS.append(raw)
        return READS[raw], {"model": "claude-opus-5-5", "tokens_in": 3000, "tokens_out": 800, "cost_inr": 2.4}

    def fake_save(tenant, entity, name, data):
        url = f"mem://{tenant}/{entity}/{name}"
        FILES[url] = data
        return url

    monkeypatch.setattr(di, "read_with_claude", fake_read)
    monkeypatch.setattr(server.storage, "save", fake_save)
    monkeypatch.setattr(server.storage, "read", lambda url: FILES[url])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


list_route = _route("/api/documents/inbox", "GET")
upload_route = _route("/api/documents/inbox/upload", "POST")
review_route = _route("/api/documents/inbox/{row_id}/review", "POST")
draft_route = _route("/api/documents/inbox/{row_id}/po-invoice", "GET")
settings_route = _route("/api/documents/inbox/settings", "PUT")
file_route = _route("/api/documents/inbox/{row_id}/file", "GET")
wa_files_route = _route("/api/documents/inbox/whatsapp-files", "GET")


def up(raw, name="bill.pdf"):
    return UploadFile(filename=name, file=io.BytesIO(raw))


async def _seed():
    await server.db.roles.insert_many([{"id": f"role-{k}", "tenant_id": "madio", "name": k, "permissions": v}
                                       for k, v in ROLES.items()])
    for v in ({"id": "V1", "name": "Sri Timber", "code": "VEN-001", "gstin": "36ABCDE1234F1Z5"},
              {"id": "V2", "name": "Glassworks", "code": "VEN-002"}):
        await server.db.vendors.insert_one(tenancy.stamp(dict(v), "vendors", ADMIN))
    for po in (POS[0], POS[2]):
        po = {**po, "line_items": [{"description": "Ply 18mm", "qty": 10, "rate": 1000, "tax_pct": 18,
                                    "discount_pct": 0}], "cash_part": 3000 if po["id"] == "PO3" else 0}
        await server.db.purchase_orders.insert_one(tenancy.stamp(po, "purchase_orders", ADMIN))
    for s in SALES:
        await server.db.sales.insert_one(tenancy.stamp(dict(s), "sales", ADMIN))


def test_upload_reads_once_and_suggests():
    async def go():
        await _seed()
        row = await upload_route(file=up(PDF), user=ADMIN)
        assert row["status"] == "to_review" and row["suggestions"][0]["ref"] == "PO-001"
        assert row["has_file"] and row["kind_label"] == "Supplier bill"
        again = await upload_route(file=up(PDF, "copy.pdf"), user=ACCOUNTS)
        assert again["id"] == row["id"] and len(CALLS) == 1                    # the same file is not paid for twice
        with pytest.raises(HTTPException) as e:
            await upload_route(file=up(b"hello"), user=ADMIN)
        assert e.value.status_code == 400
        log = await server.db.audit_log.find_one({"action": "doc_inbox_read"})
        assert log and "ST/101" in log["detail"]
    run(go())


def test_who_sees_what():
    async def go():
        await _seed()
        await upload_route(file=up(PDF), user=ADMIN)
        await upload_route(file=up(PDF3), user=ADMIN)                         # a bill paid partly in cash
        mine = await list_route(user=PROMOTER)
        assert len(mine["rows"]) == 2 and mine["rows"][0]["reading"]["grand_total"] == 11800
        theirs = await list_route(user=ACCOUNTS)
        assert [r["reading"]["document_no"] for r in theirs["rows"]] == ["ST/101"]   # the cash one is not there
        r = theirs["rows"][0]
        assert r["amounts_hidden"] and r["reading"]["party_name"] == "VEN-001" and not r["reading"]["party_gstin"]
        assert theirs["counts"]["to_review"] == 1                              # not even counted
        with pytest.raises(HTTPException) as e:                                 # the file shows purchase prices
            await file_route(row_id=r["id"], user=ACCOUNTS)
        assert e.value.status_code == 403
        cash_id = next(x["id"] for x in mine["rows"] if x["cash"])
        with pytest.raises(HTTPException) as e:
            await review_route(row_id=cash_id, body=server.DocInboxReview(action="reject"), user=ACCOUNTS)
        assert e.value.status_code == 404
        other = await list_route(user=OTHER)
        assert other["rows"] == []                                              # another company
    run(go())


def test_gates_and_settings():
    async def go():
        await _seed()
        with pytest.raises(HTTPException) as e:
            await list_route(user=ROLELESS)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:                                 # view only: may look, not add
            await upload_route(file=up(PDF), user=READER)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:
            await settings_route(body=server.DocInboxSettings(auto_read_whatsapp=True), user=PROMOTER)
        assert e.value.status_code == 403
        out = await settings_route(body=server.DocInboxSettings(auto_read_whatsapp=True), user=ADMIN)
        assert out["auto_read_whatsapp"] and (await list_route(user=READER))["settings"]["auto_read_whatsapp"]
    run(go())


def test_daily_limit(monkeypatch):
    async def go():
        await _seed()
        monkeypatch.setattr(di, "DAILY_LIMIT", 1)
        await upload_route(file=up(PDF), user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await upload_route(file=up(PDF2), user=ADMIN)
        assert e.value.status_code == 429 and len(CALLS) == 1
    run(go())


def test_approve_bill_makes_the_po_invoice_draft():
    async def go():
        await _seed()
        row = await upload_route(file=up(PDF), user=ADMIN)
        with pytest.raises(HTTPException) as e:                                 # a target is needed
            await review_route(row_id=row["id"], body=server.DocInboxReview(action="approve"), user=ADMIN)
        assert e.value.status_code == 400
        out = await review_route(row_id=row["id"], body=server.DocInboxReview(action="approve", target_id="PO1"),
                                 user=ADMIN)
        assert out["status"] == "approved" and out["target"]["ref"] == "PO-001" and out["po_invoice_id"]
        inv = await server.db.po_invoices.find_one({"id": out["po_invoice_id"]})
        assert inv["status"] == "draft" and inv["invoice_no"] == "ST/101" and inv["rows"][0]["status"] == "same"
        doc = await server.db.documents.find_one({"id": inv["document_id"]})
        assert doc and doc["file_url"] != (await server.db.doc_inbox.find_one({"id": row["id"]}))["file_url"]
        got = await draft_route(row_id=row["id"], user=ADMIN)
        assert got["invoice"]["id"] == out["po_invoice_id"] and got["po"]["po_no"] == "PO-001"
        # The draft was cleared (a day passed): it is made again from the reading.
        await server.db.po_invoices.delete_many({})
        again = await draft_route(row_id=row["id"], user=ADMIN)
        assert again["invoice"]["id"] != out["po_invoice_id"]
        assert (await list_route(status="approved", user=ADMIN))["rows"][0]["target"]["po_invoice_id"] == again["invoice"]["id"]
        log = await server.db.audit_log.find_one({"action": "doc_inbox_approved"})
        assert "PO-001" in log["detail"]
        with pytest.raises(HTTPException):                                      # approved once
            await review_route(row_id=row["id"], body=server.DocInboxReview(action="approve", target_id="PO1"),
                               user=ADMIN)
    run(go())


def test_cash_po_needs_view_cash():
    async def go():
        await _seed()
        row = await upload_route(file=up(PDF), user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await review_route(row_id=row["id"], body=server.DocInboxReview(action="approve", target_id="PO3"),
                               user=ACCOUNTS)
        assert e.value.status_code == 400
    run(go())


def test_payment_proof_reject_reopen_approve():
    async def go():
        await _seed()
        row = await upload_route(file=up(PDF2), user=ACCOUNTS)
        assert row["suggestions"][0]["ref"] == "MF-210" and row["reading"]["grand_total"] == 50000
        await review_route(row_id=row["id"], body=server.DocInboxReview(action="reject", note="Old"), user=ACCOUNTS)
        assert (await list_route(status="rejected", user=ACCOUNTS))["rows"][0]["note"] == "Old"
        await review_route(row_id=row["id"], body=server.DocInboxReview(action="reopen"), user=ACCOUNTS)
        out = await review_route(row_id=row["id"], body=server.DocInboxReview(action="approve", target_ref="MF-210"),
                                 user=ACCOUNTS)
        assert out["target"] == {"type": "sales_order", "id": "S1", "ref": "MF-210", "po_invoice_id": ""}
        with pytest.raises(HTTPException):            # already approved
            await review_route(row_id=row["id"], body=server.DocInboxReview(action="approve", target_id="S1"),
                               user=ACCOUNTS)
        with pytest.raises(HTTPException) as e:
            await review_route(row_id=row["id"], body=server.DocInboxReview(action="maybe"), user=ACCOUNTS)
        assert e.value.status_code == 400
    run(go())


def test_whatsapp_files_waiting():
    async def go():
        await _seed()
        conv = {"id": "C1", "contact_name": "Sri Timber", "phone": "919848012345"}
        await server.db.whatsapp_conversations.insert_one(tenancy.stamp(conv, "whatsapp_conversations", ADMIN))
        for i, (mt, fname) in enumerate((("document", "bill.pdf"), ("image", ""), ("audio", ""))):
            await server.db.whatsapp_messages.insert_one(tenancy.stamp(
                {"id": f"M{i}", "conversation_id": "C1", "phone": "919848012345", "direction": "inbound",
                 "media_type": mt, "media_file_name": fname, "created_at": server.now_iso()},
                "whatsapp_messages", ADMIN))
        out = await wa_files_route(user=ACCOUNTS)
        assert {f["id"] for f in out["files"]} == {"M0", "M1"} and out["files"][0]["from"] == "Sri Timber"
    run(go())


def test_day_start_counts_reads_after_ist_midnight():
    """00:45 IST is still the previous day in UTC: a read then counts towards today's limit."""
    import datetime as dt
    import lifecycle as lc_mod

    class Frozen(dt.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 19)

    orig = lc_mod.date
    lc_mod.date = Frozen
    try:
        start = lc_mod.day_start_utc_iso()
    finally:
        lc_mod.date = orig
    assert start.startswith("2026-12-18T18:30:00")
    assert "2026-12-18T19:15:00+00:00" >= start
