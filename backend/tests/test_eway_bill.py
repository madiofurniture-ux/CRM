"""E-way bills (docs/EWAY_BILL.md): the rules in eway_bill.py and the /invoices/{id}/eway-bill routes."""
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import eway_bill as ewb  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}
IST = timezone(timedelta(hours=5, minutes=30))
GSTIN = "36ACDFA4831E1ZR"          # a valid Telangana GSTIN
BUYER = "29AABCS1234F1ZN"          # a valid Karnataka GSTIN


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["eway"])


def run(c):
    return asyncio.run(c)


def _route(path, method):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in r.methods:
            return r.endpoint
    raise AssertionError(path)


get_e = _route("/api/invoices/{invoice_id}/eway-bill", "GET")
extend_e = _route("/api/invoices/{invoice_id}/eway-bill/extend", "POST")
renew_e = _route("/api/invoices/{invoice_id}/eway-bill/renew", "POST")
put_e = _route("/api/invoices/{invoice_id}/eway-bill", "PUT")
export_e = _route("/api/invoices/{invoice_id}/eway-bill/export", "POST")
gen_e = _route("/api/invoices/{invoice_id}/eway-bill/generated", "POST")
cancel_e = _route("/api/invoices/{invoice_id}/eway-bill/cancel", "POST")
list_e = _route("/api/eway-bills", "GET")
put_office = _route("/api/settings/office", "PUT")

PLACE = {"id": "main", "name": "Main Store", "address1": "Plot 25, Road 1", "address2": "Kondapur",
         "place": "Hyderabad", "pincode": "500084", "state": "Telangana", "gstin": ""}
OFFICE = {"key": "office", "name": "MADIO", "legal_name": "MADIO FURNITURE", "gstin": GSTIN, "home_state": "Telangana",
          "invoice_prefix": "MAD", "dispatch_places": [PLACE], "eway_threshold": 50000}


def _invoice(**kw):
    inv = {"id": "I1", "invoice_no": "MAD/26-27/0007", "date": "2026-12-10", "customer": "Anita Interiors",
           "gstin": BUYER, "billing_address": "12 MG Road, Bengaluru", "place_of_supply": "Karnataka",
           "is_igst": True, "status": "Sent", "subtotal": 100000, "igst": 18000, "cgst": 0, "sgst": 0,
           "round_off": 0, "total": 119180,
           "line_items": [
               {"description": "Wardrobe", "qty": 2, "rate": 50000, "hsn": "9403", "tax_pct": 18, "unit": "pcs"},
               {"description": "Freight", "qty": 1, "rate": 1000, "hsn": "9965", "tax_pct": 18, "unit": "pcs"}]}
    inv.update(kw)
    return inv


EWAY = {"dispatch_place_id": "main", "ship_to": {"pincode": "560001", "state": "Karnataka", "place": "Bengaluru"},
        "trans_mode": "Road", "distance_km": 570, "vehicle_no": "TS09AB1234", "vehicle_type": "Regular"}


async def _seed(inv=None, office=None):
    await server.db.settings.insert_one(tenancy.stamp(dict(office or OFFICE), "settings", ADMIN))
    await server.db.invoices.insert_one(tenancy.stamp(dict(inv or _invoice()), "invoices", ADMIN))


# ── rules ─────────────────────────────────────────────────────────

def test_gstin_check_character_and_state():
    assert ewb.gstin_problem(GSTIN) == ""
    assert ewb.gstin_problem("36ACDFA4831E1ZQ")          # wrong check character
    assert ewb.gstin_problem("36ACDFA4831")              # too short
    assert ewb.state_code("telangana") == 36 and ewb.state_name(29) == "Karnataka"


def test_pin_and_vehicle_numbers():
    assert ewb.pin_problem("500084") == "" and ewb.pin_problem("05008") and ewb.pin_problem("012345")
    assert ewb.vehicle_problem("TS 09 AB 1234") == "" and ewb.vehicle_problem("22BH1234AB") == ""
    assert ewb.vehicle_problem("X1")


def test_requirement_counts_goods_only_and_skips_cancelled():
    r = ewb.requirement(_invoice(), 50000)
    assert r["required"] and r["value"] == pytest.approx(118000) and r["interstate"]
    small = _invoice(total=40000, line_items=[{"qty": 1, "rate": 33898, "hsn": "9403", "tax_pct": 18}])
    assert not ewb.requirement(small, 50000)["required"]
    assert not ewb.requirement(_invoice(status="Cancelled"), 50000)["required"]


def test_validity_is_a_day_per_200_km_ending_at_midnight():
    at = datetime(2026, 12, 5, 10, 0, tzinfo=IST)
    assert ewb.valid_until(at, 150, "R") == datetime(2026, 12, 6, 23, 59, 59, tzinfo=IST)
    assert ewb.validity_days(401, "R") == 3 and ewb.validity_days(30, "O") == 2


def test_build_makes_the_nic_bulk_file():
    payload, errors = ewb.build(_invoice(), OFFICE, EWAY)
    assert errors == []
    bill = payload["billLists"][0]
    assert bill["userGstin"] == GSTIN and bill["fromStateCode"] == 36 and bill["toStateCode"] == 29
    assert bill["toGstin"] == BUYER and bill["docNo"] == "MAD/26-27/0007" and bill["docDate"] == "10/12/2026"
    assert bill["transMode"] == 1 and bill["vehicleNo"] == "TS09AB1234" and bill["fromPincode"] == 500084
    assert [i["hsnCode"] for i in bill["itemList"]] == [9403]          # freight is a service, not an item
    assert bill["OthValue"] == pytest.approx(1180)
    assert bill["totInvValue"] == pytest.approx(119180)


def test_build_lists_every_problem():
    bad = dict(EWAY, ship_to={"pincode": "12", "state": "Karnataka"}, vehicle_no="X1", distance_km=0)
    _, errors = ewb.build(_invoice(status="Draft"), dict(OFFICE, gstin="36XYZ"), bad)
    text = " ".join(errors)
    assert "PIN" in text and "vehicle" in text.lower() and "distance" in text.lower() and "GSTIN" in text


def test_unregistered_buyer_is_urp():
    payload, errors = ewb.build(_invoice(gstin=""), OFFICE, EWAY)
    assert errors == [] and payload["billLists"][0]["toGstin"] == "URP"


def test_dispatch_places_are_checked():
    with pytest.raises(ValueError):
        ewb.clean_dispatch_places([dict(PLACE, pincode="5000")])
    places = ewb.clean_dispatch_places([dict(PLACE, id="")])
    assert places[0]["id"] and places[0]["pincode"] == "500084"


# ── routes ────────────────────────────────────────────────────────

def test_draft_then_export_then_generated_then_cancelled(monkeypatch):
    monkeypatch.setattr(server, "_ist_now", lambda: datetime(2026, 12, 10, 12, 0, tzinfo=IST))   # 2 hours after it
    run(_seed())
    view = run(get_e("I1", user=ADMIN))
    assert view["eway_bill"]["status"] == "Draft" and view["requirement"]["required"]
    view = run(put_e("I1", server.EwayBillIn(**EWAY), user=ADMIN))
    assert view["errors"] == []
    resp = run(export_e("I1", user=ADMIN))
    assert b'"billLists"' in resp.body
    assert run(get_e("I1", user=ADMIN))["eway_bill"]["status"] == "JSON Exported"
    view = run(gen_e("I1", server.EwayGeneratedIn(ewb_no="1812 3456 7890", ewb_date="2026-12-10T10:00:00+05:30"),
                     user=ADMIN))
    assert view["eway_bill"]["status"] == "Generated" and view["eway_bill"]["ewb_no"] == "181234567890"
    assert view["eway_bill"]["valid_until"].startswith("2026-12-13T23:59:59")    # 570 km → 3 days
    rows = run(list_e(user=ADMIN))
    assert rows[0]["ewb_no"] == "181234567890"
    view = run(cancel_e("I1", server.EwayCancelIn(reason="Order cancelled"), user=ADMIN))
    assert view["eway_bill"]["status"] == "Cancelled"
    with pytest.raises(HTTPException) as e:
        run(put_e("I1", server.EwayBillIn(vehicle_no="TS09AB9999"), user=ADMIN))
    assert e.value.status_code == 409


def test_export_refused_with_problems():
    run(_seed())
    with pytest.raises(HTTPException) as e:
        run(export_e("I1", user=ADMIN))                 # no ship-to PIN, no distance yet
    assert e.value.status_code == 422 and e.value.detail["errors"]


def test_after_generation_only_transport_changes():
    run(_seed())
    run(put_e("I1", server.EwayBillIn(**EWAY), user=ADMIN))
    run(gen_e("I1", server.EwayGeneratedIn(ewb_no="181234567890", ewb_date="2026-12-10T10:00:00+05:30"), user=ADMIN))
    with pytest.raises(HTTPException) as e:
        run(put_e("I1", server.EwayBillIn(dispatch_place_id="main"), user=ADMIN))
    assert e.value.status_code == 409
    view = run(put_e("I1", server.EwayBillIn(vehicle_no="ts10cd 4321"), user=ADMIN))
    assert view["eway_bill"]["vehicle_no"] == "TS10CD4321" and view["eway_bill"]["log"][-1]["event"] == "vehicle_changed"


def test_bad_number_and_unknown_dispatch_place_refused():
    run(_seed())
    with pytest.raises(HTTPException):
        run(gen_e("I1", server.EwayGeneratedIn(ewb_no="12345"), user=ADMIN))
    with pytest.raises(HTTPException) as e:
        run(put_e("I1", server.EwayBillIn(dispatch_place_id="nowhere"), user=ADMIN))
    assert e.value.status_code == 422


def test_other_tenant_cannot_see_it():
    run(_seed())
    with pytest.raises(HTTPException) as e:
        run(get_e("I1", user=OTHER))
    assert e.value.status_code == 404


def test_office_settings_check_gstin_state_and_keep_other_fields():
    run(server.db.settings.insert_one(tenancy.stamp({"key": "office", "name": "MADIO", "lat": 17.4, "lng": 78.3},
                                                    "settings", ADMIN)))
    run(put_office(server.OfficeSettings(gstin=GSTIN, home_state="Telangana", dispatch_places=[PLACE]), user=ADMIN))
    saved = run(server.db.settings.find_one({"key": "office", "tenant_id": "madio"}, {"_id": 0}))
    assert saved["gstin"] == GSTIN and saved["lat"] == 17.4 and saved["dispatch_places"][0]["pincode"] == "500084"
    with pytest.raises(HTTPException) as e:                 # a Karnataka GSTIN with Telangana as home state
        run(put_office(server.OfficeSettings(gstin=BUYER, home_state="Telangana"), user=ADMIN))
    assert e.value.status_code == 422


def test_an_old_gstin_does_not_block_an_unrelated_office_change():
    run(server.db.settings.insert_one(tenancy.stamp({"key": "office", "name": "MADIO", "gstin": "36ABCDE1234F1Z5"},
                                                    "settings", ADMIN)))
    run(put_office(server.OfficeSettings(radius_m=300), user=ADMIN))          # geofence only: no GST checks
    saved = run(server.db.settings.find_one({"key": "office", "tenant_id": "madio"}, {"_id": 0}))
    assert saved["radius_m"] == 300 and saved["gstin"] == "36ABCDE1234F1Z5"


def test_list_keeps_to_the_invoices_an_own_scope_user_can_see(monkeypatch):
    async def own(user, roles, module):
        return ["Asha"]
    run(_seed(_invoice(id="I1", by_user="Asha")))
    run(server.db.invoices.insert_one(tenancy.stamp(_invoice(id="I2", invoice_no="MAD/26-27/0008", by_user="Ravi"),
                                                    "invoices", ADMIN)))
    for iid in ("I1", "I2"):
        run(server.db.eway_bills.insert_one(tenancy.stamp({"invoice_id": iid, "status": "Draft"}, "eway_bills", ADMIN)))
    assert len(run(list_e(user=ADMIN))) == 2
    monkeypatch.setattr(server, "_scope_owners", own)
    assert [r["invoice_id"] for r in run(list_e(user=ADMIN))] == ["I1"]


# ── delivery challans, sub-types, expiry ──────────────────────────

get_c = _route("/api/delivery-challans/{dc_id}/eway-bill", "GET")
put_c = _route("/api/delivery-challans/{dc_id}/eway-bill", "PUT")
export_c = _route("/api/delivery-challans/{dc_id}/eway-bill/export", "POST")
gen_c = _route("/api/delivery-challans/{dc_id}/eway-bill/generated", "POST")

SALE = {"id": "S1", "sale_no": "SO-0042", "date": "2026-12-09", "customer": "Anita Interiors", "division": "Furniture",
        "by_user": "Admin", "value": 118000, "stage": "Confirmed", "gstin": BUYER, "place_of_supply": "Karnataka",
        "line_items": [{"id": "l1", "description": "Wardrobe", "qty": 2, "rate": 50000, "hsn": "9403", "unit": "Nos",
                        "cost": 31000, "cost_rate": 31000, "margin": 19000}]}
CHALLAN = {"id": "D1", "dc_no": "DC/26-27/0003", "date": "2026-12-11", "sale_id": "S1", "sale_no": "SO-0042",
           "customer": "Anita Interiors", "division": "Furniture", "by_user": "Admin", "status": "Dispatched",
           "delivery_address": "12 MG Road, Indiranagar, Bengaluru 560038", "vehicle_no": "TS09AB1234",
           "lines": [{"key": "l1", "description": "Wardrobe", "qty": 1, "unit": "Nos"}]}


async def _seed_challan(dc=None, sale=None):
    await server.db.settings.insert_one(tenancy.stamp(dict(OFFICE), "settings", ADMIN))
    await server.db.sales.insert_one(tenancy.stamp(dict(sale or SALE), "sales", ADMIN))
    await server.db.delivery_challans.insert_one(tenancy.stamp(dict(dc or CHALLAN), "delivery_challans", ADMIN))


def test_portal_refuses_wrong_sub_type_for_the_document():
    assert ewb.combo_problem("Outward", "Supply", "Tax Invoice") == ""
    assert ewb.combo_problem("Outward", "Job Work", "Delivery Challan") == ""
    assert ewb.combo_problem("Outward", "Supply", "Delivery Challan")
    assert ewb.combo_problem("Outward", "Job Work", "Tax Invoice")
    assert ewb.combo_problem("Inward", "Line Sales", "Delivery Challan")


def test_others_needs_a_description_and_same_pin_caps_distance():
    _, errors = ewb.build(_invoice(), OFFICE, dict(EWAY, sub_supply_type="Others", sub_supply_desc=""))
    assert any("describe" in e.lower() or "description" in e.lower() for e in errors)
    near = dict(EWAY, ship_to={"pincode": "500084", "state": "Telangana"}, distance_km=150)
    _, errors = ewb.build(_invoice(place_of_supply="Telangana", is_igst=False, gstin=""), OFFICE, near)
    assert any("100" in e for e in errors)


def test_expiry_flags():
    now = datetime(2026, 12, 13, 18, 0, tzinfo=IST)
    until = "2026-12-13T23:59:59+05:30"
    assert ewb.expiry(until, now)["state"] == "Expiring soon" and ewb.expiry(until, now)["can_extend"]
    assert ewb.expiry(until, now - timedelta(days=2))["state"] == "Valid"
    assert ewb.expiry(until, now + timedelta(days=1))["state"] == "Expired"
    assert ewb.expiry(until, now, done=True)["state"] == "Delivered"


def test_challan_is_valued_at_order_selling_rates_without_landing_price():
    priced = {"l1": {"line": {"description": "Wardrobe", "qty": 2, "rate": 50000, "hsn": "9403", "tax_pct": 18,
                              "discount_pct": 10, "cost_rate": 31000}, "ordered": 2}}
    doc, problems = ewb.challan_document(CHALLAN, {"gstin": BUYER, "place_of_supply": "Karnataka", "is_igst": True},
                                         priced)
    assert problems == [] and doc["subtotal"] == pytest.approx(45000) and doc["igst"] == pytest.approx(8100)
    assert "cost_rate" not in doc["line_items"][0]
    assert set(ewb.safe_lines([{"rate": 1, "cost": 2, "margin": 3, "unit_cost": 4}])[0]) == set(ewb.SAFE_LINE_FIELDS)
    _, problems = ewb.challan_document(CHALLAN, {}, {})
    assert problems


def test_challan_flow_end_to_end():
    run(_seed_challan())
    view = run(get_c("D1", user=ADMIN))
    assert view["kind"] == "challan" and view["eway_bill"]["doc_type"] == "Delivery Challan"
    ship = view["eway_bill"]["ship_to"]
    assert view["eway_bill"]["sub_supply_type"] == "Others" and ship["pincode"] == "560038"
    assert ship["place"] == "Bengaluru" and ship["address1"] == "12 MG Road" and ship["address2"] == "Indiranagar"
    assert view["document"]["subtotal"] == pytest.approx(50000)          # 1 of 2 wardrobes at the order rate
    text = repr(view)
    assert "31000" not in text and "'cost" not in text and "'margin" not in text    # landing price never shows
    view = run(put_c("D1", server.EwayBillIn(ship_to=dict(ship, state="Karnataka"), distance_km=575,
                                             doc_type="Tax Invoice"), user=ADMIN))
    assert view["eway_bill"]["doc_type"] == "Delivery Challan" and view["errors"] == []
    resp = run(export_c("D1", user=ADMIN))
    assert b'"docType": "CHL"' in resp.body or b'"docType":"CHL"' in resp.body
    view = run(gen_c("D1", server.EwayGeneratedIn(ewb_no="181234567891", ewb_date="2026-12-11T09:00:00+05:30"),
                     user=ADMIN))
    assert view["eway_bill"]["status"] == "Generated" and view["expiry"]["state"]
    rows = run(list_e(kind="challan", user=ADMIN))
    assert rows[0]["challan_id"] == "D1" and rows[0]["doc_kind"] == "challan" and rows[0]["expiry"]
    assert run(list_e(user=ADMIN)) == []                                  # the invoice list stays invoices only
    pdf = run(server._dc_pdf_bytes(run(server.db.delivery_challans.find_one({"id": "D1"}, {"_id": 0})), ADMIN))
    assert pdf[:4] == b"%PDF"


def test_one_number_cannot_sit_on_an_invoice_and_a_challan():
    run(_seed_challan())
    run(server.db.invoices.insert_one(tenancy.stamp(_invoice(), "invoices", ADMIN)))
    run(put_e("I1", server.EwayBillIn(**EWAY), user=ADMIN))
    run(gen_e("I1", server.EwayGeneratedIn(ewb_no="181234567890", ewb_date="2026-12-10T10:00:00+05:30"), user=ADMIN))
    run(put_c("D1", server.EwayBillIn(distance_km=575), user=ADMIN))
    with pytest.raises(HTTPException) as e:
        run(gen_c("D1", server.EwayGeneratedIn(ewb_no="181234567890"), user=ADMIN))
    assert e.value.status_code == 409


def test_delivered_challan_cannot_get_a_new_file_and_unpriced_lines_are_listed():
    run(_seed_challan(dc=dict(CHALLAN, status="Delivered",
                              lines=[{"key": "zz", "description": "Typed item", "qty": 1}])))
    view = run(get_c("D1", user=ADMIN))
    assert any("no price" in e for e in view["errors"])
    run(put_c("D1", server.EwayBillIn(distance_km=575), user=ADMIN))
    with pytest.raises(HTTPException) as e:
        run(export_c("D1", user=ADMIN))
    assert e.value.status_code == 422


def test_invoice_view_never_shows_landing_price():
    inv = _invoice()
    inv["line_items"][0].update(cost=31000, cost_rate=31000, margin=19000)
    run(_seed(inv))
    text = repr(run(get_e("I1", user=ADMIN)))
    assert "31000" not in text and "'margin" not in text and "'cost" not in text


# ── cancel window, extension, a new bill after cancelling, the register ──

def _generated(at="2026-12-10T10:00:00+05:30"):
    run(_seed())
    run(put_e("I1", server.EwayBillIn(**EWAY), user=ADMIN))
    run(export_e("I1", user=ADMIN))
    return run(gen_e("I1", server.EwayGeneratedIn(ewb_no="181234567890", ewb_date=at), user=ADMIN))


def test_generated_bill_cannot_be_cancelled_after_24_hours(monkeypatch):
    _generated()
    monkeypatch.setattr(server, "_ist_now", lambda: datetime(2026, 12, 11, 10, 30, tzinfo=IST))    # 24.5 hours on
    with pytest.raises(HTTPException) as e:
        run(cancel_e("I1", server.EwayCancelIn(reason="Order cancelled"), user=ADMIN))
    assert e.value.status_code == 409 and "24 hours" in e.value.detail
    monkeypatch.setattr(server, "_ist_now", lambda: datetime(2026, 12, 11, 9, 0, tzinfo=IST))      # 23 hours on
    assert run(cancel_e("I1", server.EwayCancelIn(reason="Order cancelled"), user=ADMIN))["eway_bill"]["status"] == \
        "Cancelled"


def test_downloaded_file_can_be_dropped_any_time(monkeypatch):
    run(_seed())
    run(put_e("I1", server.EwayBillIn(**EWAY), user=ADMIN))
    run(export_e("I1", user=ADMIN))
    monkeypatch.setattr(server, "_ist_now", lambda: datetime(2027, 1, 30, 10, 0, tzinfo=IST))
    assert run(cancel_e("I1", server.EwayCancelIn(reason="Wrong vehicle"), user=ADMIN))["eway_bill"]["status"] == \
        "Cancelled"


def test_extension_records_new_validity_reason_and_vehicle():
    view = _generated()
    old_until = view["eway_bill"]["valid_until"]
    with pytest.raises(HTTPException) as e:                     # not later than now
        run(extend_e("I1", server.EwayExtendIn(valid_until="2026-12-12T23:59:59+05:30", reason="Accident"), user=ADMIN))
    assert e.value.status_code == 422
    with pytest.raises(HTTPException) as e:                     # "Others" needs a remark
        run(extend_e("I1", server.EwayExtendIn(valid_until="2026-12-14T23:59:59+05:30", reason="Others"), user=ADMIN))
    assert e.value.status_code == 422
    view = run(extend_e("I1", server.EwayExtendIn(valid_until="2026-12-14T23:59:59", reason="Accident",
                                                  remaining_km=150, vehicle_no="ts10 cd 4321"), user=ADMIN))
    bill = view["eway_bill"]
    assert bill["valid_until"].startswith("2026-12-14T23:59:59") and bill["vehicle_no"] == "TS10CD4321"
    assert bill["extensions"][0]["previous_valid_until"] == old_until and bill["extensions"][0]["remaining_km"] == 150
    assert bill["log"][-1]["event"] == "extended"
    rows = run(list_e(user=ADMIN))
    assert rows[0]["extended"] == 1 and "extensions" not in rows[0]


def test_extension_needs_a_generated_bill():
    run(_seed())
    run(put_e("I1", server.EwayBillIn(**EWAY), user=ADMIN))
    with pytest.raises(HTTPException) as e:
        run(extend_e("I1", server.EwayExtendIn(valid_until="2026-12-14T23:59:59+05:30"), user=ADMIN))
    assert e.value.status_code == 409


def test_new_bill_after_cancel_keeps_details_and_the_old_number_in_history(monkeypatch):
    monkeypatch.setattr(server, "_ist_now", lambda: datetime(2026, 12, 10, 12, 0, tzinfo=IST))
    _generated()
    with pytest.raises(HTTPException) as e:                     # only after a cancellation
        run(renew_e("I1", user=ADMIN))
    assert e.value.status_code == 409
    run(cancel_e("I1", server.EwayCancelIn(reason="Wrong vehicle"), user=ADMIN))
    view = run(renew_e("I1", user=ADMIN))
    bill = view["eway_bill"]
    assert bill["status"] == "Draft" and "ewb_no" not in bill and bill["vehicle_no"] == "TS09AB1234"
    assert bill["previous_bills"][0]["ewb_no"] == "181234567890"
    assert bill["previous_bills"][0]["cancel_reason"] == "Wrong vehicle"
    saved = run(server.db.eway_bills.find_one({"invoice_id": "I1"}, {"_id": 0}))
    assert "ewb_no" not in saved and "valid_until" not in saved and saved["status"] == "Draft"
    run(export_e("I1", user=ADMIN))
    view = run(gen_e("I1", server.EwayGeneratedIn(ewb_no="181234567891", ewb_date="2026-12-10T11:30:00+05:30"),
                     user=ADMIN))
    assert view["eway_bill"]["status"] == "Generated" and view["eway_bill"]["ewb_no"] == "181234567891"
    rows = run(list_e(user=ADMIN))
    assert rows[0]["earlier_bills"] == 1 and rows[0]["customer"] == "Anita Interiors"
    assert rows[0]["doc_no"] == "MAD/26-27/0007" and rows[0]["doc_date"] == "2026-12-10"
