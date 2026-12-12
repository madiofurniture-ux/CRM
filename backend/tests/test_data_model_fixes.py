"""Go-live data model fixes 1-4 (docs/DATA_MODEL_FIXES.md):

1. Payments & Tax Invoices receipts reach the customer-receipt ledger (order paid / balance, invoices).
2. A vendor order linked to a committed PO is costed once.
3. Document numbers are handed out once (atomic counter, unique indexes).
4. Record owners kept by account: owner id stamped, same names refused, renames move records.
"""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import csv_engine  # noqa: E402,F401
import finance_lineage as fl  # noqa: E402
import record_owners  # noqa: E402
import server  # noqa: E402
from models import BankTransferComponent, OtherComponent, SplitPaymentCreate, UserUpdate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["data_model_fixes"])
    yield


def run(coro):
    return asyncio.run(coro)


async def _sale(sale_id="s1", value=100000, **kw):
    doc = {"id": sale_id, "tenant_id": "acme", "sale_no": "MF 001", "date": "2026-12-01", "customer": "Ravi",
           "customer_id": "c1", "division": "Furniture", "value": value, "paid": 0, "balance": value,
           "status": "PENDING", "stage": "Confirmed", "project_id": "p1", **kw}
    await server.db.customers.insert_one({"id": "c1", "tenant_id": "acme", "name": "Ravi", "phone": "9885162668"})
    await server.db.sales.insert_one(dict(doc))
    await server.db.projects.insert_one({"id": "p1", "tenant_id": "acme", "project_no": "PRJ-2612-001",
                                         "customer": "Ravi", "customer_id": "c1", "sale_id": sale_id,
                                         "division": "Furniture", "value": value})
    return doc


# ── 1. One ledger for customer money ─────────────────────────────────────────

def test_split_receipt_reaches_the_order_balance():
    async def go():
        await _sale()
        payload = SplitPaymentCreate(project_id="p1", payment_mode="SPLIT", receipt_date="2026-12-05",
                                     bank_transfer_component=BankTransferComponent(taxable_amount=10000, gst_rate=18,
                                                                                   utr_reference="UTR9"),
                                     other_component=OtherComponent(other_amount=5000))
        split = await server.create_split_payment(payload, user=ADMIN)
        rows = await server.db.payments.find({"finance_payment_id": split["id"]}, {"_id": 0}).to_list(10)
        assert sorted((r["mode"], r["amount"]) for r in rows) == [("Bank", 11800), ("Other", 5000)]
        assert all(r["against_sale_id"] == "s1" and r["project_id"] == "p1" and r["customer_id"] == "c1" for r in rows)
        sale = await server.db.sales.find_one({"id": "s1"})
        assert sale["paid"] == 16800 and sale["balance"] == 100000 - 16800
        stored = await server.db.finance_payments.find_one({"id": split["id"]})
        assert sorted(stored["ledger_payment_ids"]) == sorted(r["id"] for r in rows)
    run(go())


def test_split_other_leg_is_linked_to_its_wallet_entry_not_banked_twice():
    async def go():
        await _sale()
        await server.db.cashbooks.insert_one({"id": "b1", "tenant_id": "acme", "book_name": "Counter", "status": "ACTIVE",
                                              "current_balance": 0, "initial_balance": 0})
        payload = SplitPaymentCreate(project_id="p1", payment_mode="OTHER", receipt_date="2026-12-05",
                                     other_component=OtherComponent(other_amount=2000, wallet_id="b1"))
        split = await server.create_split_payment(payload, user=ADMIN)
        entries = await server.db.cashbook_entries.find({"cashbook_id": "b1"}, {"_id": 0}).to_list(10)
        assert len(entries) == 1
        row = await server.db.payments.find_one({"finance_payment_id": split["id"]})
        assert row["cashbook_entry_id"] == entries[0]["id"]
        assert entries[0]["customer_payment_id"] == row["id"]
        assert (await server.db.cashbooks.find_one({"id": "b1"}))["current_balance"] == 2000
    run(go())


def test_older_split_receipts_preview_add_and_undo():
    async def go():
        await _sale()
        await server.db.finance_payments.insert_many([
            {"id": "f1", "tenant_id": "acme", "project_id": "p1", "payment_mode": "OTHER", "receipt_date": "2026-12-02",
             "other_component": {"other_amount": 3000}, "total_collected": 3000, "created_at": "2026-12-02"},
            {"id": "f2", "tenant_id": "acme", "project_id": "p1", "payment_mode": "OTHER", "receipt_date": "2026-12-03",
             "other_component": {"other_amount": 7000}, "total_collected": 7000, "created_at": "2026-12-03"},
        ])
        # f2 was also typed in through Record payment: it should start unticked.
        await server.db.payments.insert_one({"id": "pp", "tenant_id": "acme", "against_sale_id": "s1", "amount": 7000,
                                             "date": "2026-12-04", "direction": "In"})
        preview = await server.split_ledger_preview(user=ADMIN)
        flags = {r["id"]: r["may_be_recorded"] for r in preview["rows"]}
        assert flags == {"f1": False, "f2": True}
        out = await server.split_ledger_apply({"ids": ["f1"]}, user=ADMIN)
        assert [a["id"] for a in out["added"]] == ["f1"]
        assert (await server.db.sales.find_one({"id": "s1"}))["paid"] == 3000
        assert [r["id"] for r in (await server.split_ledger_preview(user=ADMIN))["rows"]] == ["f2"]
        again = await server.split_ledger_apply({"ids": ["f1"]}, user=ADMIN)       # already added: nothing twice
        assert again["added"] == []
        undone = await server.split_ledger_undo({"ids": ["f1"]}, user=ADMIN)
        assert undone["removed"] == 1
        assert (await server.db.sales.find_one({"id": "s1"}))["paid"] == 0
    run(go())


def test_split_ledger_retry_reuses_a_leg_already_written():
    """A run that stopped after the bank leg (or two admins adding at once) never credits the order twice."""
    async def go():
        await _sale()
        await server.db.finance_payments.insert_one(
            {"id": "f3", "tenant_id": "acme", "project_id": "p1", "payment_mode": "SPLIT", "receipt_date": "2026-12-02",
             "bank_transfer_component": {"taxable_amount": 1000, "gst_rate": 0, "total_bt_amount": 1000},
             "other_component": {"other_amount": 500}, "total_collected": 1500, "created_at": "2026-12-02"})
        split = server.normalize_settlement(await server.db.finance_payments.find_one({"id": "f3"}, {"_id": 0}))
        first = await server._split_to_ledger(split, ADMIN)
        await server.db.finance_payments.update_one({"id": "f3"}, {"$unset": {"ledger_payment_ids": ""}})
        second = await server._split_to_ledger(split, ADMIN)
        assert sorted(first) == sorted(second)
        assert await server.db.payments.count_documents({"finance_payment_id": "f3"}) == 2
        assert (await server.db.sales.find_one({"id": "s1"}))["paid"] == 1500
    run(go())


# ── 2. A vendor order costed through its PO is counted once ─────────────────

def test_vendor_order_linked_to_committed_po_counts_once():
    po = {"id": "po1", "status": "Issued", "subtotal": 50000, "grand_total": 59000, "line_items": []}
    linked = {"id": "mo1", "po_id": "po1", "status": "Confirmed", "final_total": 59000, "gst_amount": 9000}
    alone = {"id": "mo2", "po_id": "", "status": "Confirmed", "final_total": 11800, "gst_amount": 1800}
    assert [m["id"] for m in fl.counted_mos([po], [linked, alone])] == ["mo2"]
    assert fl.vendor_cost([po], [linked, alone]) == round(
        server.lc.po_net(po) + server.lc.mo_net(alone), 2)


def test_vendor_order_counts_when_its_po_is_only_a_draft():
    po = {"id": "po1", "status": "Draft", "subtotal": 50000}
    mo = {"id": "mo1", "po_id": "po1", "status": "Confirmed", "final_total": 59000}
    assert [m["id"] for m in fl.counted_mos([po], [mo])] == ["mo1"]


# ── 3. Numbers are handed out once ──────────────────────────────────────────

def test_series_numbers_never_repeat_when_saved_together():
    async def go():
        await server.db.record_counters.create_index([("tenant_id", 1), ("key", 1)], unique=True)
        nos = await asyncio.gather(*[server._claim_series_no("invoices", "invoice_no", "INV/26-27/0001", ADMIN)
                                     for _ in range(8)])
        assert sorted(nos) == [f"INV/26-27/{i:04d}" for i in range(1, 9)]
    run(go())


def test_series_counter_starts_after_numbers_already_used():
    async def go():
        no = await server._claim_series_no("sales", "sale_no", "MF 118", ADMIN)
        assert no == "MF 118"
        # A typed / imported number further on: the next candidate says 205, so the counter jumps past it.
        assert await server._claim_series_no("sales", "sale_no", "MF 205", ADMIN) == "MF 205"
        # A stale read (candidate behind the counter) still gets the next free number.
        assert await server._claim_series_no("sales", "sale_no", "MF 119", ADMIN) == "MF 206"
    run(go())


def test_invoice_number_unique_index_ignores_tally_vouchers():
    async def go():
        result = await server.ensure_integrity_indexes()
        assert result["invoices.invoice_no"] == "ok"
        await server.db.invoices.insert_one({"id": "i1", "tenant_id": "acme", "invoice_no": "INV/26-27/0001"})
        with pytest.raises(Exception):
            await server.db.invoices.insert_one({"id": "i2", "tenant_id": "acme", "invoice_no": "INV/26-27/0001"})
        # Tally vouchers keep their own numbers, even one equal to a CRM invoice's.
        await server.db.invoices.insert_one({"id": "t1", "tenant_id": "acme", "invoice_no": "INV/26-27/0001",
                                             "source": "tally", "tally_guid": "g1"})
        await server.db.invoices.insert_one({"id": "t2", "tenant_id": "acme", "invoice_no": "INV/26-27/0001",
                                             "source": "tally", "tally_guid": "g2"})
    run(go())


def test_integrity_report_lists_new_number_rules():
    async def go():
        report = await server.admin_integrity(user=ADMIN)
        fields = {(r["collection"], r["field"]) for r in report["rules"]}
        for pair in (("invoices", "invoice_no"), ("credit_notes", "credit_note_no"), ("sales", "sale_no"),
                     ("projects", "project_no"), ("purchase_orders", "po_no")):
            assert pair in fields
    run(go())


# ── 4. Owners are accounts ──────────────────────────────────────────────────

PEOPLE = [{"id": "u1", "name": "Admin"}, {"id": "u2", "name": "Priya Sharma"}, {"id": "u3", "name": "Ravi K"}]


def test_owner_id_from_name():
    assert record_owners.owner_id_for("priya  sharma", PEOPLE) == "u2"
    assert record_owners.owner_id_for("Nobody", PEOPLE) == ""
    twins = PEOPLE + [{"id": "u9", "name": "Ravi K"}]
    assert record_owners.owner_id_for("Ravi K", twins) == ""                      # ambiguous: no guess
    assert record_owners.owner_id_for("Ravi K", twins, me={"id": "u9", "name": "Ravi K"}) == "u9"


def test_stamp_believes_a_matching_picker_id_and_ignores_a_wrong_one():
    doc = {"assigned_to": "Priya Sharma", "assigned_to_id": "u2"}
    record_owners.stamp("leads", doc, PEOPLE)
    assert doc["assigned_to_id"] == "u2"
    doc = {"assigned_to": "Priya Sharma", "assigned_to_id": "u3"}               # id of someone else
    record_owners.stamp("leads", doc, PEOPLE)
    assert doc["assigned_to_id"] == "u2"
    edit = {"remarks": "x", "assigned_to_id": "u3"}                              # no name in the save: id kept as stored
    record_owners.stamp("leads", edit, PEOPLE, existing={"assigned_to": "Priya Sharma", "assigned_to_id": "u2"})
    assert "assigned_to_id" not in edit


def test_crud_save_stamps_owner_id():
    async def go():
        await server.db.users.insert_many([{**p, "tenant_id": "acme"} for p in PEOPLE])
        doc = {"by_user": "Priya Sharma"}
        await server._stamp_owner_id("quotes", doc, ADMIN)
        assert doc["by_user_id"] == "u2"
    run(go())


def test_same_name_refused_on_create_and_rename():
    async def go():
        await server.db.users.insert_many([{**p, "tenant_id": "acme", "username": p["id"]} for p in PEOPLE])
        with pytest.raises(HTTPException) as e:
            await server._refuse_same_name(" priya sharma ", "acme")
        assert e.value.status_code == 409
        await server._refuse_same_name("Priya Sharma", "acme", except_id="u2")       # their own name: fine
        await server._refuse_same_name("Priya Sharma", "globex")                     # another company: fine
        with pytest.raises(HTTPException):
            await server.update_user("u3", UserUpdate(name="Priya Sharma"), user=ADMIN)
    run(go())


def test_rename_moves_owned_records():
    async def go():
        await server.db.users.insert_many([{**p, "tenant_id": "acme", "username": p["id"]} for p in PEOPLE])
        await server.db.quotes.insert_many([
            {"id": "q1", "tenant_id": "acme", "by_user": "Priya Sharma", "by_user_id": "u2"},
            {"id": "q2", "tenant_id": "acme", "by_user": "Priya Sharma"},                 # saved before owner ids
            {"id": "q3", "tenant_id": "globex", "by_user": "Priya Sharma"},               # another company
        ])
        await server.db.leads.insert_one({"id": "l1", "tenant_id": "acme", "assigned_to": "Priya Sharma",
                                          "assigned_to_id": ""})
        await server.db.projects.insert_one({"id": "p1", "tenant_id": "acme", "sales_rep_id": "Priya Sharma"})
        await server.update_user("u2", UserUpdate(name="Priya S. Rao"), user=ADMIN)
        q = {d["id"]: d async for d in server.db.quotes.find({}, {"_id": 0})}
        assert q["q1"]["by_user"] == q["q2"]["by_user"] == "Priya S. Rao"
        assert q["q2"]["by_user_id"] == "u2"
        assert q["q3"]["by_user"] == "Priya Sharma"
        lead = await server.db.leads.find_one({"id": "l1"})
        assert lead["assigned_to"] == "Priya S. Rao" and lead["assigned_to_id"] == "u2"
        assert (await server.db.projects.find_one({"id": "p1"}))["sales_rep_id"] == "Priya S. Rao"
    run(go())


def test_fill_ids_only_for_names_one_account_holds():
    async def go():
        people = PEOPLE + [{"id": "u9", "name": "Ravi K"}]
        await server.db.sales.insert_many([
            {"id": "s1", "tenant_id": "acme", "by_user": "Priya Sharma"},
            {"id": "s2", "tenant_id": "acme", "by_user": "Ravi K"},
            {"id": "s3", "tenant_id": "acme", "by_user": "Admin", "by_user_id": "u1"},
        ])
        done = await record_owners.fill_ids(server.db, "acme", people)
        rows = {d["id"]: d async for d in server.db.sales.find({}, {"_id": 0})}
        assert rows["s1"]["by_user_id"] == "u2"
        assert not rows["s2"].get("by_user_id")
        assert done == {"sales": 1}
    run(go())
