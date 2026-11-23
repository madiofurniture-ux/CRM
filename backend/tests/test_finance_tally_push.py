"""CRM → Tally: sales-invoice and receipt vouchers (paise arithmetic, balance, REMOTEID), the outbox the office connector
collects, recognising the CRM's own vouchers when they come back from Tally (no double counting), retry-safe payments
and the receivables ageing report. Synthetic data, in-memory database."""
import asyncio
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools" / "tally_connector"))

import madio_tally_connector as tc  # noqa: E402
import server  # noqa: E402
import tally  # noqa: E402
import tenancy  # noqa: E402
from models import InvoiceCreate, PaymentCreate  # noqa: E402

STRICT_ROLES = True
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}
CLERK = {"id": "u5", "tenant_id": "madio", "name": "Clerk", "role": "user", "username": "clerk", "role_id": "r-view"}

MAPPING = {"sales_ledger": "Sales", "sales_ledgers_by_rate": {"18": "Sales @18%", "12": "Sales @12%"},
           "cgst_ledger": "Output CGST", "sgst_ledger": "Output SGST", "igst_ledger": "Output IGST",
           "round_off_ledger": "Round Off", "receipt_ledgers": {"UPI": "HDFC UPI", "Cash": "Cash"},
           "default_receipt_ledger": "HDFC Bank"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["fin_tally"]
    monkeypatch.setattr(server, "db", db)
    asyncio.run(db.roles.insert_one({"id": "r-view", "tenant_id": "madio", "name": "View",
                                     "permissions": [{"module": "cashbook", "view": True, "create": False, "edit": False,
                                                      "delete": False, "approve": False, "export": False, "scope": "all"}]}))


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


def line(qty=1, rate=100000, tax=18, **k):
    return {"description": "Wardrobe", "qty": qty, "rate": rate, "tax_pct": tax, **k}


async def invoice(status="Sent", user=ADMIN, **k):
    body = InvoiceCreate(date=k.pop("date", "2026-10-01"), customer=k.pop("customer", "Test Customer"),
                         line_items=k.pop("line_items", [line()]), status=status, **k)
    return await _route("/api/invoices", "POST")(payload=body, user=user)


def amounts(xml):
    v = ET.fromstring(xml).find(".//VOUCHER")
    return v, [(e.findtext("LEDGERNAME"), e.findtext("AMOUNT"), e.findtext("ISDEEMEDPOSITIVE"))
               for e in v.findall("ALLLEDGERENTRIES.LIST")]


# ── builders ──────────────────────────────────────────────────────────────────────────────────────

def test_paise_are_exact_where_floats_drift():
    assert tally.paise(0.1 + 0.2) == 30 and tally.paise("1180.005") == 118001 and tally.paise(None) == 0
    assert tally.rupees(-123405) == "-1234.05" and tally.rupees(7) == "0.07"
    with pytest.raises(ValueError):
        tally.paise("abc")
    with pytest.raises(ValueError):
        tally.paise(float("nan"))


def test_a_sales_voucher_balances_and_carries_the_crm_id():
    inv = {"id": "inv-1", "invoice_no": "INV/26-27/0001", "date": "2026-10-01", "customer": "Anita Rao",
           "line_items": [line(qty=1, rate=256700)], "subtotal": 256700, "cgst": 23103, "sgst": 23103, "igst": 0,
           "round_off": -0.0, "total": 302906, "gstin": "36AAAPA1234A1Z5"}
    m = tally.validate_mapping(MAPPING)
    v, rows = amounts(tally.build_sales_invoice_xml(inv, m, "MADIO Furniture"))
    assert v.get("REMOTEID") == "madio-crm:invoice:inv-1" and v.get("ACTION") == "Create" and v.get("VCHTYPE") == "Sales"
    assert v.findtext("VOUCHERNUMBER") == "INV/26-27/0001" and v.findtext("DATE") == "20261001"
    assert rows[0] == ("Anita Rao", "-302906.00", "Yes")                         # party debit (Tally: negative, deemed positive)
    assert ("Sales @18%", "256700.00", "No") in rows and ("Output CGST", "23103.00", "No") in rows
    party = v.find("ALLLEDGERENTRIES.LIST")
    assert party.findtext("BILLALLOCATIONS.LIST/NAME") == "INV/26-27/0001" and party.findtext("BILLALLOCATIONS.LIST/BILLTYPE") == "New Ref"
    v2, _ = amounts(tally.build_sales_invoice_xml(inv, m, alter=True))
    assert v2.get("ACTION") == "Alter"


def test_round_off_both_ways_igst_and_split_by_rate():
    m = tally.validate_mapping(MAPPING)
    up = {"id": "a", "invoice_no": "A1", "customer": "P", "date": "2026-10-01", "line_items": [line(rate=999.5)],
          "subtotal": 999.5, "cgst": 89.96, "sgst": 89.95, "igst": 0, "round_off": 0.59, "total": 1180}
    _, rows = amounts(tally.build_sales_invoice_xml(up, m))
    assert ("Round Off", "0.59", "No") in rows
    down = {**up, "round_off": -0.41, "total": 1179, "cgst": 89.96, "sgst": 89.95, "subtotal": 999.5}
    _, rows = amounts(tally.build_sales_invoice_xml(down, m))
    assert ("Round Off", "-0.41", "Yes") in rows
    mixed = {"id": "b", "invoice_no": "B1", "customer": "P", "date": "2026-10-01",
             "line_items": [line(rate=1000, tax=18), line(rate=500, tax=12), line(rate=250, tax=5)],
             "subtotal": 1750, "cgst": 0, "sgst": 0, "igst": 252.5, "round_off": 0.5, "total": 2003}
    _, rows = amounts(tally.build_sales_invoice_xml(mixed, m))
    assert ("Sales @18%", "1000.00", "No") in rows and ("Sales @12%", "500.00", "No") in rows
    assert ("Sales", "250.00", "No") in rows and ("Output IGST", "252.50", "No") in rows      # 5% has no own ledger


def test_an_invoice_that_does_not_add_up_is_refused_not_posted():
    m = tally.validate_mapping(MAPPING)
    bad = {"id": "x", "invoice_no": "X1", "customer": "P", "date": "2026-10-01", "line_items": [line(rate=1000)],
           "subtotal": 1000, "cgst": 90, "sgst": 90, "igst": 0, "round_off": 0, "total": 1200}
    with pytest.raises(ValueError, match="does not balance"):
        tally.build_sales_invoice_xml(bad, m)
    with pytest.raises(ValueError):
        tally.build_sales_invoice_xml({**bad, "customer": ""}, m)


def test_a_receipt_goes_against_its_invoice_or_on_account_and_refunds_are_refused():
    m = tally.validate_mapping(MAPPING)
    pay = {"id": "p1", "payment_id": "PAY-0001", "date": "2026-10-02", "amount": 50000, "mode": "UPI", "direction": "In"}
    v, rows = amounts(tally.build_receipt_xml(pay, "Anita Rao", m, invoice_no="INV/26-27/0001"))
    assert v.get("REMOTEID") == "madio-crm:receipt:p1" and rows == [("HDFC UPI", "-50000.00", "Yes"), ("Anita Rao", "50000.00", "No")]
    party = v.findall("ALLLEDGERENTRIES.LIST")[1]
    assert party.findtext("BILLALLOCATIONS.LIST/BILLTYPE") == "Agst Ref"
    v, rows = amounts(tally.build_receipt_xml({**pay, "mode": "Cheque"}, "Anita Rao", m))
    assert rows[0][0] == "HDFC Bank" and v.findall("ALLLEDGERENTRIES.LIST")[1].findtext("BILLALLOCATIONS.LIST/BILLTYPE") == "On Account"
    with pytest.raises(ValueError):
        tally.build_receipt_xml({**pay, "direction": "Refund"}, "Anita Rao", m)


def test_names_with_symbols_are_escaped():
    m = tally.validate_mapping(MAPPING)
    inv = {"id": "e", "invoice_no": "E&1", "customer": "R & D <Interiors>", "date": "2026-10-01", "line_items": [line(rate=100)],
           "subtotal": 100, "cgst": 9, "sgst": 9, "igst": 0, "round_off": 0, "total": 118}
    v, rows = amounts(tally.build_sales_invoice_xml(inv, m))
    assert rows[0][0] == "R & D <Interiors>"                                     # parsed back intact, so it was escaped


def test_mapping_needs_the_core_ledgers_and_known_modes():
    with pytest.raises(tally.MappingError):
        tally.validate_mapping({**MAPPING, "cgst_ledger": ""})
    with pytest.raises(tally.MappingError):
        tally.validate_mapping({**MAPPING, "receipt_ledgers": {"Crypto": "X"}})
    with pytest.raises(tally.MappingError):
        tally.validate_mapping({**MAPPING, "sales_ledgers_by_rate": {"eighteen": "S"}})
    assert tally.validate_mapping(MAPPING)["sales_voucher_type"] == "Sales"


# ── outbox over the server ────────────────────────────────────────────────────────────────────────

async def setup_key():
    await server.set_tally_mapping({"mapping": MAPPING}, user=ADMIN)
    return (await server.tally_connector_key_create(user=ADMIN))["key"]


def test_queue_collect_and_report_marks_an_invoice_as_in_tally():
    async def go():
        k = await setup_key()
        inv = await invoice()
        out = await server.tally_outbox_queue({"kind": "invoice", "ids": [inv["id"]]}, user=ADMIN)
        assert out["counts"] == {"queued": 1}
        got = (await server.tally_outbox_collect(limit=50, x_tally_key=k))["items"]
        assert [i["kind"] for i in got] == ["ledger", "invoice"]                  # the customer's ledger first
        assert (await server.tally_outbox_collect(limit=50, x_tally_key=k))["items"] == []   # leased: not handed out twice
        await server.tally_outbox_result(got[0]["id"], {"accepted": False, "message": "Ledger 'Test Customer' already exists"}, x_tally_key=k)
        await server.tally_outbox_result(got[1]["id"], {"accepted": True, "message": "Created"}, x_tally_key=k)
        await server.tally_outbox_result(got[1]["id"], {"accepted": False, "message": "late duplicate"}, x_tally_key=k)
        row = await server.db.invoices.find_one({"id": inv["id"]})
        assert row["tally_push"]["status"] == "sent"
        listing = await server.tally_outbox_list(status="", user=ADMIN)
        assert listing["counts"] == {"sent": 2} and all("xml" not in i for i in listing["items"])
        again = await server.tally_outbox_queue({"kind": "invoice", "ids": [inv["id"]]}, user=ADMIN)
        assert again["counts"] == {"unchanged": 1}
        # An issued invoice's lines are locked (docs/CREDIT_NOTES.md); its notes still change, and feed the narration.
        await _route("/api/invoices/{item_id}", "PUT")(item_id=inv["id"], payload={"notes": "Delivered 6 Oct"}, user=ADMIN)
        changed = await server.tally_outbox_queue({"kind": "invoice", "ids": [inv["id"]]}, user=ADMIN)
        assert changed["counts"] == {"queued": 1}
        nxt = (await server.tally_outbox_collect(limit=50, x_tally_key=k))["items"]
        assert ET.fromstring(nxt[0]["xml"]).find(".//VOUCHER").get("ACTION") == "Alter"   # same voucher in Tally, not a second
    run(go())


def test_what_is_not_sent_and_why():
    async def go():
        await setup_key()
        draft = await invoice(status="Draft")
        res = (await server.tally_outbox_queue({"kind": "invoice", "ids": [draft["id"]]}, user=ADMIN))["results"][0]
        assert res["status"] == "skipped" and "issue it first" in res["message"]
        await server.db.invoices.insert_one(tenancy.stamp({"id": "t1", "invoice_no": "MF/9", "date": "2026-10-01", "customer": "X",
                                                           "status": "Sent", "source": "tally", "total": 10}, "invoices", ADMIN))
        res = (await server.tally_outbox_queue({"kind": "invoice", "ids": ["t1"]}, user=ADMIN))["results"][0]
        assert res["status"] == "skipped" and "Tally" in res["message"]
        assert await server.db.tally_outbox.count_documents({}) == 0
    run(go())


def test_a_cancelled_invoice_already_in_tally_is_flagged_for_hand_cancellation():
    async def go():
        k = await setup_key()
        inv = await invoice()
        await server.tally_outbox_queue({"kind": "invoice", "ids": [inv["id"]]}, user=ADMIN)
        for it in (await server.tally_outbox_collect(limit=50, x_tally_key=k))["items"]:
            await server.tally_outbox_result(it["id"], {"accepted": True, "message": "Created"}, x_tally_key=k)
        await server.db.invoices.update_one({"id": inv["id"]}, {"$set": {"status": "Cancelled"}})
        res = (await server.tally_outbox_queue({"kind": "invoice", "ids": [inv["id"]]}, user=ADMIN))["results"][0]
        assert res["status"] == "manual"
    run(go())


def test_queueing_needs_the_mapping_and_approve_rights_and_stays_in_the_company():
    async def go():
        with pytest.raises(HTTPException) as e:
            await server.tally_outbox_queue({"kind": "invoice", "from": "2026-01-01"}, user=ADMIN)
        assert e.value.status_code == 409
        k = await setup_key()
        with pytest.raises(HTTPException) as e:
            await server.tally_outbox_queue({"kind": "invoice", "from": "2026-01-01"}, user=CLERK)
        assert e.value.status_code == 403
        with pytest.raises(HTTPException) as e:
            await server.set_tally_mapping({"mapping": MAPPING}, user=CLERK)
        assert e.value.status_code == 403
        inv = await invoice()
        await server.tally_outbox_queue({"kind": "invoice", "from": "2026-01-01"}, user=ADMIN)
        other_key = (await server.tally_connector_key_create(user=OTHER))["key"]
        assert (await server.tally_outbox_collect(limit=50, x_tally_key=other_key))["items"] == []
        mine = (await server.tally_outbox_collect(limit=50, x_tally_key=k))["items"]
        with pytest.raises(HTTPException) as e:
            await server.tally_outbox_result(mine[0]["id"], {"accepted": True}, x_tally_key=other_key)
        assert e.value.status_code == 404
        with pytest.raises(HTTPException):
            await server.tally_outbox_collect(limit=50, x_tally_key="mtc_wrong")
        assert inv
    run(go())


def test_a_failed_item_can_be_retried():
    async def go():
        k = await setup_key()
        inv = await invoice()
        await server.tally_outbox_queue({"kind": "invoice", "ids": [inv["id"]]}, user=ADMIN)
        items = (await server.tally_outbox_collect(limit=50, x_tally_key=k))["items"]
        await server.tally_outbox_result(items[1]["id"], {"accepted": False, "message": "Ledger 'Sales @18%' does not exist"}, x_tally_key=k)
        assert (await server.db.invoices.find_one({"id": inv["id"]}))["tally_push"]["status"] == "failed"
        await server.tally_outbox_retry(items[1]["id"], user=ADMIN)
        again = (await server.tally_outbox_collect(limit=50, x_tally_key=k))["items"]
        assert [i["id"] for i in again] == [items[1]["id"]]
    run(go())


def test_receipts_are_queued_against_their_invoice():
    async def go():
        k = await setup_key()
        inv = await invoice()
        pay = await server.create_payment(PaymentCreate(date="2026-10-03", amount=50000, mode="UPI", against_invoice_id=inv["id"]), user=ADMIN)
        out = await server.tally_outbox_queue({"kind": "receipt", "ids": [pay["id"]]}, user=ADMIN)
        assert out["counts"] == {"queued": 1}
        xml = [i for i in (await server.tally_outbox_collect(limit=50, x_tally_key=k))["items"] if i["kind"] == "receipt"][0]["xml"]
        assert "Agst Ref" in xml and inv["invoice_no"] in xml
    run(go())


# ── round trip: the CRM's own vouchers coming back from Tally ─────────────────────────────────────

def test_own_invoice_and_receipt_coming_back_are_not_imported_again():
    async def go():
        k = await setup_key()
        inv = await invoice()
        pay = await server.create_payment(PaymentCreate(date="2026-10-03", amount=1000, mode="UPI", against_invoice_id=inv["id"]), user=ADMIN)
        before_inv = await server.db.invoices.count_documents({})
        before_pay = await server.db.payments.count_documents({})
        sale_back = {"guid": "g-own", "voucher_no": inv["invoice_no"], "date": "20261001", "party": "Test Customer",
                     "remote_id": f"madio-crm:invoice:{inv['id']}", "lines": [], "subtotal": "100000", "cgst": "9000",
                     "sgst": "9000", "total": "118000"}
        res = await server.tally_ingest({"kind": "sales_vouchers", "items": [sale_back]}, x_tally_key=k)
        assert res["skipped"] == 1 and res["error_count"] == 0
        rec_back = {"guid": "g-r", "voucher_no": pay["payment_id"], "date": "20261003", "party": "Test Customer",
                    "amount": "1000", "remote_id": f"madio-crm:receipt:{pay['id']}", "bill_refs": [{"name": inv["invoice_no"], "amount": "1000"}]}
        res = await server.tally_ingest({"kind": "receipts", "items": [rec_back]}, x_tally_key=k)
        assert res["skipped"] == 1
        assert await server.db.invoices.count_documents({}) == before_inv
        assert await server.db.payments.count_documents({}) == before_pay           # money not counted twice
        assert (await server.db.invoices.find_one({"id": inv["id"]}))["tally_push"]["confirmed_guid"] == "g-own"
    run(go())


def test_a_connector_too_old_to_send_remoteid_is_matched_by_number_once_sent():
    async def go():
        k = await setup_key()
        inv = await invoice()
        await server.db.invoices.update_one({"id": inv["id"]}, {"$set": {"tally_push": {"status": "sent"}}})
        back = {"guid": "g-old", "voucher_no": inv["invoice_no"], "date": "20261001", "party": "Test Customer",
                "lines": [], "total": "118000"}
        res = await server.tally_ingest({"kind": "sales_vouchers", "items": [back]}, x_tally_key=k)
        assert res["skipped"] == 1 and res["error_count"] == 0
    run(go())


def test_connector_reads_remoteid_and_tallys_reply():
    root = ET.fromstring("""<ENVELOPE><BODY><DATA><COLLECTION>
      <VOUCHER REMOTEID="madio-crm:invoice:abc" VCHTYPE="Sales"><GUID>g1</GUID><VOUCHERNUMBER>INV/1</VOUCHERNUMBER>
      <DATE>20261001</DATE><PARTYLEDGERNAME>P</PARTYLEDGERNAME>
      <ALLLEDGERENTRIES.LIST><LEDGERNAME>P</LEDGERNAME><AMOUNT>-118.00</AMOUNT></ALLLEDGERENTRIES.LIST></VOUCHER>
      </COLLECTION></DATA></BODY></ENVELOPE>""")
    sales, _ = tc.parse_vouchers(root)
    assert sales[0]["remote_id"] == "madio-crm:invoice:abc"
    assert tc.tally_import_reply("<RESPONSE><CREATED>1</CREATED><ALTERED>0</ALTERED></RESPONSE>") == (True, "Created")
    assert tc.tally_import_reply("<RESPONSE><ALTERED>1</ALTERED></RESPONSE>") == (True, "Altered")
    assert tc.tally_import_reply("<RESPONSE><LINEERROR>Ledger 'X' does not exist!</LINEERROR></RESPONSE>")[0] is False
    assert tc.tally_import_reply("<RESPONSE><CREATED>0</CREATED></RESPONSE>")[0] is False


def test_connector_push_posts_each_item_and_reports_back(monkeypatch):
    calls = []

    class Resp:
        def __init__(self, body): self.body = body
        def read(self): return self.body
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_urlopen(req, timeout=0):
        calls.append((req.get_method(), req.full_url))
        if req.full_url.endswith("/api/tally/outbox?limit=100"):
            return Resp(b'{"items": [{"id": "o1", "kind": "invoice", "ref": "INV/1", "xml": "<ENVELOPE/>"}]}')
        if req.full_url == "http://localhost:9000":
            return Resp(b"<RESPONSE><CREATED>1</CREATED></RESPONSE>")
        return Resp(b'{"status": "sent"}')
    monkeypatch.setattr(tc.urllib.request, "urlopen", fake_urlopen)
    done = tc.push_outbox({"crm_url": "https://crm.example", "connector_key": "mtc_x", "tally_url": "http://localhost:9000"})
    assert done == {"sent": 1, "failed": 0}
    assert ("POST", "https://crm.example/api/tally/outbox/o1/result") in calls


# ── payments and receivables ──────────────────────────────────────────────────────────────────────

def test_a_retried_payment_is_saved_once():
    async def go():
        inv = await invoice()
        body = PaymentCreate(date="2026-10-03", amount=1000, mode="UPI", against_invoice_id=inv["id"], request_id="try-1")
        a = await server.create_payment(body, user=ADMIN)
        b = await server.create_payment(body, user=ADMIN)
        assert a["id"] == b["id"] and await server.db.payments.count_documents({}) == 1
        assert (await server.db.invoices.find_one({"id": inv["id"]}))["paid"] == 1000
        c = await server.create_payment(PaymentCreate(date="2026-10-03", amount=1000, mode="UPI", against_invoice_id=inv["id"]), user=ADMIN)
        assert c["id"] != a["id"]                                               # no id: the old behaviour, two payments
        other = await server.create_payment(PaymentCreate(date="2026-10-03", amount=5, request_id="try-1"), user=OTHER)
        assert other["id"] != a["id"]                                           # ids are per company
    run(go())


def test_receivables_ageing_buckets_add_up_and_exclude_drafts_and_cancelled():
    async def go():
        today = "2026-12-31"
        await invoice(due_date="2027-01-15")                                   # not yet due
        await invoice(due_date="2026-12-10")                                   # 21 days
        await invoice(due_date="2026-10-15")                                   # 77 days
        await invoice(date="2026-06-01")                                       # no due date: aged from 2026-06-01, 213 days
        await invoice(status="Draft", due_date="2026-01-01")
        c = await invoice(due_date="2026-01-01")
        await server.db.invoices.update_one({"id": c["id"]}, {"$set": {"status": "Cancelled"}})
        paid = await invoice(due_date="2026-01-01")
        await server.create_payment(PaymentCreate(date="2026-10-03", amount=118000, against_invoice_id=paid["id"]), user=ADMIN)
        r = await server.receivables_ageing(basis="due", as_of=today, user=ADMIN)
        t = r["totals"]
        assert (t["current"], t["d1_30"], t["d61_90"], t["d90_plus"], t["d31_60"]) == ("118000.00", "118000.00", "118000.00", "118000.00", "0.00")
        assert t["total"] == "472000.00" and len(r["invoices"]) == 4
        assert [i["no_due_date"] for i in r["invoices"]][0] is True
        assert r["customers"][0]["invoices"] == 4 and r["customers"][0]["total"] == "472000.00"
        by_inv = await server.receivables_ageing(basis="invoice", as_of=today, user=ADMIN)
        assert by_inv["totals"]["total"] == "472000.00" and by_inv["totals"]["current"] == "0.00"
        assert (await server.receivables_ageing(basis="due", as_of=today, user=OTHER))["totals"]["total"] == "0.00"
        with pytest.raises(HTTPException):
            await server.receivables_ageing(basis="weird", as_of="", user=ADMIN)
    run(go())
