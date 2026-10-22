"""Live Tally link: the connector's always-on mode (heartbeat, Tally open / closed, change counters, "Refresh now"),
supplier (Sundry Creditors) balances and Tally purchase bills as a read-only copy. Synthetic Tally XML only."""
import asyncio
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "tools" / "tally_connector"))

import madio_tally_connector as tc  # noqa: E402
import server  # noqa: E402
import tally_import as ti  # noqa: E402

COMPANIES_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<COMPANY NAME="MADIO Furniture"><ALTMSTID>812</ALTMSTID><ALTVCHID>4410</ALTVCHID></COMPANY>
<COMPANY NAME="Lucente Kitchens"><ALTMSTID>5</ALTMSTID><ALTVCHID>9</ALTVCHID></COMPANY>
</COLLECTION></DATA></BODY></ENVELOPE>"""

CREDITORS_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<LEDGER NAME="Teakwood Industries"><PARENT>Sundry Creditors</PARENT><CLOSINGBALANCE>250000.00</CLOSINGBALANCE>
 <PARTYGSTIN>36AABCT1111A1Z1</PARTYGSTIN><LEDGERMOBILE>9000000001</LEDGERMOBILE></LEDGER>
<LEDGER NAME="Office Rent"><PARENT>Sundry Creditors</PARENT><CLOSINGBALANCE>40000.00</CLOSINGBALANCE></LEDGER>
</COLLECTION></DATA></BODY></ENVELOPE>"""

PURCHASE_XML = """<ENVELOPE><BODY><DATA><COLLECTION>
<VOUCHER VCHTYPE="Purchase"><GUID>p-1</GUID><VOUCHERNUMBER>12</VOUCHERNUMBER><DATE>20261005</DATE>
 <PARTYLEDGERNAME>Teakwood Industries</PARTYLEDGERNAME><PARTYGSTIN>36AABCT1111A1Z1</PARTYGSTIN>
 <REFERENCE>TW/889</REFERENCE><REFERENCEDATE>20261003</REFERENCEDATE><ISCANCELLED>No</ISCANCELLED>
 <ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>Teak Chair</STOCKITEMNAME><RATE>5000.00/Nos</RATE>
   <BILLEDQTY> 10 Nos</BILLEDQTY><AMOUNT>-50000.00</AMOUNT></ALLINVENTORYENTRIES.LIST>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Teakwood Industries</LEDGERNAME><AMOUNT>59000.00</AMOUNT></ALLLEDGERENTRIES.LIST>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Input CGST 9%</LEDGERNAME><AMOUNT>-4500.00</AMOUNT></ALLLEDGERENTRIES.LIST>
 <ALLLEDGERENTRIES.LIST><LEDGERNAME>Input SGST 9%</LEDGERNAME><AMOUNT>-4500.00</AMOUNT></ALLLEDGERENTRIES.LIST>
</VOUCHER></COLLECTION></DATA></BODY></ENVELOPE>"""

EMPTY_XML = "<ENVELOPE><BODY><DATA><COLLECTION></COLLECTION></DATA></BODY></ENVELOPE>"
ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "o1", "tenant_id": "othercorp", "name": "OC", "role": "admin", "username": "oc"}


def _root(xml):
    return ET.fromstring(tc.clean_xml(xml))


def test_parse_companies_and_purchases():
    assert tc.parse_companies(_root(COMPANIES_XML))[0] == {"name": "MADIO Furniture", "alt_mst": "812", "alt_vch": "4410"}
    ET.fromstring(tc.company_state_request())
    body = tc.purchases_request("MADIO", date(2026, 9, 1), date(2026, 10, 2))
    ET.fromstring(body)
    assert "$$IsPurchase:$VoucherTypeName" in body
    p = tc.parse_purchases(_root(PURCHASE_XML))[0]
    assert (p["reference"], p["total"], p["cgst"], p["sgst"], p["subtotal"]) == ("TW/889", 59000.0, 4500.0, 4500.0, 50000.0)
    rec = ti.purchase_voucher(p)
    assert (rec["supplier_ref"], rec["supplier_ref_date"], rec["lines"][0]["amount"]) == ("TW/889", "2026-10-03", 50000.0)


def test_tally_state_picks_the_configured_company():
    settings = {"tally_url": "http://localhost:9000", "company": "madio furniture"}
    tc_ask = tc.ask_tally
    try:
        tc.ask_tally = lambda url, body, timeout=120: _root(COMPANIES_XML)
        st = tc.tally_state(settings)
        assert (st["ok"], st["company"], st["alt_vch"]) == (True, "MADIO Furniture", "4410")
        st = tc.tally_state({**settings, "company": "Someone Else"})
        assert not st["ok"] and "not open in Tally" in st["error"] and "Lucente Kitchens" in st["error"]

        def closed(url, body, timeout=120):
            raise ConnectionRefusedError("refused")
        tc.ask_tally = closed
        st = tc.tally_state(settings)
        assert not st["ok"] and st["error"].startswith("Tally is closed, or its XML server is off")
    finally:
        tc.ask_tally = tc_ask


@pytest.fixture()
def crm(monkeypatch):
    db = AsyncMongoMockClient()["tally_live"]
    monkeypatch.setattr(server, "db", db)
    asyncio.run(db.vendors.insert_many([
        {"id": "v1", "tenant_id": "madio", "name": "Teakwood Industries Pvt Ltd", "code": "VEN-001",
         "gstin": "36AABCT1111A1Z1", "vendor_type": "Supplier"},
        {"id": "vx", "tenant_id": "othercorp", "name": "Teakwood Industries", "code": "VEN-001",
         "gstin": "36AABCT1111A1Z1"}]))
    key = asyncio.run(server.tally_connector_key_create(user=ADMIN))["key"]
    return db, key


def test_supplier_balances_and_purchases_arrive_read_only(crm, monkeypatch):
    db, key = crm
    answers = {"MadioCrmPurchases": PURCHASE_XML}

    def ask(url, body, timeout=120):
        if "<ID>MadioCrmDebtors</ID>" in body:
            return _root(CREDITORS_XML if "Sundry Creditors" in body else EMPTY_XML)
        return _root(next((x for k, x in answers.items() if f"<ID>{k}</ID>" in body), EMPTY_XML))
    monkeypatch.setattr(tc, "ask_tally", ask)
    monkeypatch.setattr(tc, "send", lambda settings, kind, items: [asyncio.run(server.tally_ingest(
        {"kind": kind, "items": items}, x_tally_key=settings["connector_key"]))])
    settings = {"crm_url": "https://x", "connector_key": key, "tally_url": "http://localhost:9000", "company": "",
                "days_back": 45, "kinds": ["vendor_ledgers", "purchase_vouchers"], "creditor_group": "Sundry Creditors"}
    out = tc.refresh(settings)
    assert (out["vendor_ledgers"][0]["updated"], out["vendor_ledgers"][0]["skipped"]) == (1, 1)   # rent: listed only
    assert out["purchase_vouchers"][0]["created"] == 1
    v1 = asyncio.run(db.vendors.find_one({"id": "v1"}))
    assert (v1["tally_payable"], v1["tally_ledger_name"]) == (250000, "Teakwood Industries")
    assert "tally_payable" not in asyncio.run(db.vendors.find_one({"id": "vx"}))               # not another company's
    assert asyncio.run(db.vendors.count_documents({})) == 2                                       # nothing added
    bal = asyncio.run(server.tally_balances(side="creditor", user=ADMIN))
    assert [(r["name"], r["balance"], r["linked_code"]) for r in bal["rows"]] == \
           [("Teakwood Industries", 250000, "VEN-001"), ("Office Rent", 40000, "")]
    pur = asyncio.run(server.tally_purchases_list(user=ADMIN))
    assert (pur["total"], pur["before_gst"], pur["rows"][0]["vendor_code"]) == (59000, 50000, "VEN-001")
    # Re-sending updates in place; nothing reaches stock or another company.
    again = tc.refresh(settings)
    assert again["purchase_vouchers"][0]["created"] == 0
    assert asyncio.run(db.inventory.count_documents({})) == 0
    assert asyncio.run(server.tally_purchases_list(user=OTHER))["rows"] == []
    assert asyncio.run(server.tally_balances(side="creditor", user=OTHER))["rows"] == []
    # Supplier balances and purchases are for admin and accounts only.
    staff = {**ADMIN, "id": "s1", "role": "manager"}
    for call in (lambda: server.tally_balances(side="creditor", user=staff), lambda: server.tally_purchases_list(user=staff)):
        with pytest.raises(HTTPException) as e:
            asyncio.run(call())
        assert e.value.status_code == 403


def test_heartbeat_shows_online_and_refresh_now(crm):
    db, key = crm
    hb = server.TallyHeartbeat(mode="live", version="2.0", host="TALLY-PC", interval_s=60,
                               tally={"ok": True, "company": "MADIO Furniture", "companies": ["MADIO Furniture"]},
                               last_sync={"at": "2026-10-22T05:00:00+00:00", "ok": True, "what": "full"})
    assert asyncio.run(server.tally_heartbeat(hb, x_tally_key=key))["sync_now"] is False
    st = asyncio.run(server.tally_connector_status(user=ADMIN))
    assert (st["live"]["connector_online"], st["live"]["tally_online"], st["live"]["host"]) == (True, True, "TALLY-PC")
    assert st["stale"] is False and "heartbeat" not in st["key"] and "key_hash" not in st["key"]
    assert asyncio.run(server.tally_connector_status(user=OTHER))["key"] is None
    # "Refresh now" reaches the connector once.
    asyncio.run(server.tally_sync_now(user=ADMIN))
    assert asyncio.run(server.tally_connector_status(user=ADMIN))["sync_requested"] is True
    assert asyncio.run(server.tally_heartbeat(hb, x_tally_key=key))["sync_now"] is True
    assert asyncio.run(server.tally_heartbeat(hb, x_tally_key=key))["sync_now"] is False
    with pytest.raises(HTTPException):
        asyncio.run(server.tally_heartbeat(hb, x_tally_key="mtc_wrong"))
    # Tally closed: connector online, Tally offline with the reason.
    closed = hb.model_copy(update={"tally": {"ok": False, "error": "Tally not reachable"}})
    asyncio.run(server.tally_heartbeat(closed, x_tally_key=key))
    live = asyncio.run(server.tally_connector_status(user=ADMIN))["live"]
    assert (live["connector_online"], live["tally_online"], live["tally_error"]) == (True, False, "Tally not reachable")


def test_live_status_goes_offline_when_heartbeats_stop():
    now = datetime(2026, 10, 22, 6, 0, tzinfo=timezone.utc)
    hb = {"at": (now - timedelta(seconds=150)).isoformat(), "interval_s": 60, "tally": {"ok": True}}
    assert ti.live_status(hb, now)["tally_online"] is True
    hb["at"] = (now - timedelta(minutes=10)).isoformat()
    assert ti.live_status(hb, now)["connector_online"] is False and ti.live_status(hb, now)["tally_online"] is False
    assert ti.live_status(None, now)["connector_online"] is False


def test_live_loop_refreshes_only_on_change(monkeypatch):
    states = iter([{"ok": True, "company": "M", "alt_mst": "1", "alt_vch": "10"},
                   {"ok": True, "company": "M", "alt_mst": "1", "alt_vch": "10"},     # nothing new: no refresh
                   {"ok": True, "company": "M", "alt_mst": "1", "alt_vch": "11"},     # a voucher: recent days
                   {"ok": False, "error": "Tally closed"},                             # waits, keeps heartbeating
                   {"ok": True, "company": "M", "alt_mst": "1", "alt_vch": "11"}])   # "Refresh now": full
    replies = iter([{}, {}, {}, {}, {}, {}, {"sync_now": True}, {}])
    beats, refreshes = [], []
    monkeypatch.setattr(tc, "tally_state", lambda settings: next(states))
    monkeypatch.setattr(tc, "heartbeat", lambda settings, state, last: beats.append((state["ok"], dict(last)))
                        or next(replies, {}))
    monkeypatch.setattr(tc, "refresh", lambda settings, days=None, push=True: refreshes.append(days) or {})
    settings = {"live_seconds": 60, "live_days": 3, "full_minutes": 30, "days_back": 45, "lock_port": 0,
                "push_to_tally": False}
    assert tc.live(settings, max_cycles=5, sleep=lambda s: None) == 0
    assert refreshes == [None, 3, None]                # full first, then the last 3 days, then full on request
    assert [b[0] for b in beats].count(False) == 1
    assert beats[-1][1]["ok"] is True and beats[-1][1]["what"] == "full"


def test_only_one_copy_runs(monkeypatch):
    held = tc.single_instance(0)
    port = held.getsockname()[1]
    try:
        monkeypatch.setattr(tc, "heartbeat", lambda *a: pytest.fail("a second copy must not run"))
        assert tc.live({"lock_port": port, "live_seconds": 60, "live_days": 3, "full_minutes": 30}, max_cycles=1) == 0
    finally:
        held.close()
