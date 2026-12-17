"""GST details on quotations and sales orders (gst_details.py, docs/GST_DETAILS.md): the buyer's GST type, GSTIN,
name as per GST and place of supply; CGST + SGST or IGST; the customer card as the default; the details travelling
quotation → order → invoice; the converted order's value lock (PR 114) untouched. Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gst_details as gstd  # noqa: E402
import quote_pdf  # noqa: E402
import server  # noqa: E402
import tenancy  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
MH = "27AAPFU0939F1ZV"                     # a well-formed Maharashtra GSTIN (passes the check character)


def run(c):
    return asyncio.run(c)


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    db = AsyncMongoMockClient()["gst_details"]
    monkeypatch.setattr(server, "db", db)
    return db


def _ts36():
    """A Telangana GSTIN with the right check character, made from a synthetic PAN."""
    head = "36ABCDE1234F1Z"
    return head + gstd.gstin_check_char(head)


# ---------------------------------------------------------------- pure part

def test_gstin_is_checked_for_shape_state_and_check_character():
    assert gstd.gstin_problem(MH) == ""
    assert gstd.gstin_problem(" 27aapfu0939f1zv ") == ""              # spaces and case don't matter
    assert "15 characters" in gstd.gstin_problem("27AAPFU0939F1Z")
    assert "isn't a GSTIN" in gstd.gstin_problem("27AAPFU09391FZV")
    assert "state code" in gstd.gstin_problem("99AAPFU0939F1ZV")
    assert "mistyped" in gstd.gstin_problem("27AAPFU0939F1ZW")
    assert gstd.state_of_gstin(MH) == "Maharashtra" and gstd.state_of_gstin(_ts36()) == "Telangana"
    assert gstd.state_of_gstin("28AAAAA0000A1Z5") == "Andhra Pradesh"   # the old AP code reads as AP


@pytest.mark.parametrize("typed,want", [("36", "Telangana"), ("36-Telangana", "Telangana"), ("telangana", "Telangana"),
                                        ("Orissa", "Odisha"), ("  karnataka ", "Karnataka"), ("", "")])
def test_place_of_supply_is_read_as_one_state_name(typed, want):
    assert gstd.state_name(typed) == want


def test_a_made_up_place_is_refused():
    with pytest.raises(gstd.GstError):
        gstd.state_name("Atlantis")


def test_shape_fills_type_and_place_from_the_gstin_and_picks_igst():
    d = {"gstin": MH.lower()}
    gstd.shape(d, None, "Telangana")
    assert d == {"gstin": MH, "gst_type": "Registered", "gst_legal_name": "", "place_of_supply": "Maharashtra",
                 "is_igst": True}
    d = {"gstin": _ts36()}
    gstd.shape(d, None, "Telangana")
    assert d["place_of_supply"] == "Telangana" and d["is_igst"] is False
    d = {}
    gstd.shape(d, None, "Telangana")
    assert d["gst_type"] == "Unregistered" and d["place_of_supply"] == "" and d["is_igst"] is False


def test_billed_to_one_state_delivered_to_another():
    d = {"gstin": MH, "place_of_supply": "36"}            # registered in Maharashtra, goods go to Hyderabad
    gstd.shape(d, None, "Telangana")
    assert d["place_of_supply"] == "Telangana" and d["is_igst"] is False


def test_sez_and_export_are_igst_wherever_they_are():
    d = {"gst_type": "SEZ", "gstin": _ts36()}
    gstd.shape(d, None, "Telangana")
    assert d["place_of_supply"] == "Telangana" and d["is_igst"] is True
    d = {"gst_type": "export"}
    gstd.shape(d, None, "Telangana")
    assert d["gst_type"] == "Export" and d["place_of_supply"] == "Other Country" and d["is_igst"] is True


@pytest.mark.parametrize("doc,words", [
    ({"gst_type": "Registered"}, "needs their GSTIN"),
    ({"gst_type": "Composition"}, "needs their GSTIN"),
    ({"gst_type": "Unregistered", "gstin": MH}, "unregistered buyer has no GSTIN"),
    ({"gst_type": "Export", "gstin": MH}, "export buyer has no Indian GSTIN"),
    ({"place_of_supply": "Other Country"}, "for an export only"),
    ({"gst_type": "Wholesale"}, "GST type must be"),
    ({"gstin": "27AAPFU0939F1ZW"}, "mistyped"),
])
def test_what_cannot_be_saved_is_said_in_words(doc, words):
    with pytest.raises(gstd.GstError) as e:
        gstd.shape(doc, None, "Telangana")
    assert words in str(e.value)


def test_an_edit_without_gst_fields_leaves_stored_details_alone():
    prev = {"gstin": "bad", "gst_type": "Registered"}
    d = {"remarks": "call first"}
    gstd.shape(d, prev, "Telangana")
    assert d == {"remarks": "call first"}


def test_split_and_printed_rows():
    assert gstd.split(1800, False) == {"cgst": 900.0, "sgst": 900.0, "igst": 0.0}
    assert gstd.split(1800.01, False) == {"cgst": 900.0, "sgst": 900.01, "igst": 0.0}
    assert gstd.split(1800, True) == {"cgst": 0.0, "sgst": 0.0, "igst": 1800.0}
    assert gstd.tax_label_rows(1800, 18, False) == [("CGST @ 9%", 900.0), ("SGST @ 9%", 900.0)]
    assert gstd.tax_label_rows(1800, 18, True) == [("IGST @ 18%", 1800.0)]
    assert gstd.tax_label_rows(1800, 18, False, mixed=True) == [("CGST", 900.0), ("SGST", 900.0)]


def test_quotation_pdf_rows_split_once_the_place_of_supply_is_known():
    totals = {"subtotal": 10000, "value": 10000, "tax_total": 1800, "grand_total": 11800}
    plain = quote_pdf.totals_rows({"tax_pct": 18}, totals, {})
    assert ("GST @ 18%", 1800, False) in plain                       # no GST details: printed as before
    local = quote_pdf.totals_rows({"tax_pct": 18, "place_of_supply": "Telangana", "is_igst": False}, totals, {})
    assert ("CGST @ 9%", 900.0, False) in local and ("SGST @ 9%", 900.0, False) in local
    other = quote_pdf.totals_rows({"tax_pct": 18, "gstin": MH, "place_of_supply": "Maharashtra", "is_igst": True},
                                  totals, {"gst_extra": True})
    assert ("IGST @ 18%", 1800.0, False) in other


# ------------------------------------------------------------ server part

def test_new_quotation_takes_the_gstin_on_the_customer_card(_db):
    run(_db.customers.insert_one(tenancy.stamp({"id": "C1", "name": "Anita", "phone": "9876543210", "gstin": MH},
                                               "customers", ADMIN)))
    doc = {"customer": "Anita", "customer_id": "C1", "date": "2026-12-12", "gstin": "", "gst_type": "",
           "place_of_supply": ""}
    run(server._shape_gst_details(doc, None, ADMIN, "quotes"))
    assert doc["gstin"] == MH and doc["gst_type"] == "Registered" and doc["is_igst"] is True


def test_a_gstin_typed_on_a_quotation_goes_on_a_card_that_has_none(_db):
    run(_db.customers.insert_one(tenancy.stamp({"id": "C2", "name": "Ravi", "phone": "9000000001", "gstin": ""},
                                               "customers", ADMIN)))
    doc = {"customer": "Ravi", "phone": "9000000001", "gstin": _ts36()}
    run(server._shape_gst_details(doc, None, ADMIN, "quotes"))
    card = run(_db.customers.find_one({"id": "C2"}))
    assert card["gstin"] == _ts36() and doc["is_igst"] is False


def test_a_bad_gstin_is_a_400_in_words(_db):
    with pytest.raises(HTTPException) as e:
        run(server._shape_gst_details({"customer": "X", "gstin": "27AAPFU0939F1ZW"}, None, ADMIN, "quotes"))
    assert e.value.status_code == 400 and "mistyped" in e.value.detail


def test_home_state_comes_from_settings(_db):
    run(_db.settings.insert_one(tenancy.stamp({"key": "office", "home_state": "Maharashtra"}, "settings", ADMIN)))
    doc = {"customer": "Y", "gstin": MH}
    run(server._shape_gst_details(doc, None, ADMIN, "quotes"))
    assert doc["is_igst"] is False


def _converted(db, **quote_gst):
    run(db.quotes.insert_one(tenancy.stamp(
        {"id": "Q1", "quote_no": "AF-1", "date": "2026-10-01", "customer": "Anita", "phone": "9876543210",
         "tax_pct": 18, "version": 1, "stage": "Quoted", **quote_gst}, "quotes", ADMIN)))
    run(db.quote_lines.insert_one(tenancy.stamp(
        {"id": "L1", "quote_id": "Q1", "version": 1, "description": "Sofa", "qty": 1, "rate": 50000,
         "unit": "pcs", "hsn": "9403", "created_at": "2026-10-01T00"}, "quote_lines", ADMIN)))
    run(server.quote_approve("Q1", {"approved": True}, user=ADMIN))      # signs off only
    return run(server.quote_to_sale("Q1", user=ADMIN))


def test_the_order_and_its_invoice_carry_the_quotations_gst_details(_db):
    sale = _converted(_db, gst_type="Registered", gstin=MH, gst_legal_name="Rao Interiors LLP",
                      place_of_supply="Maharashtra", is_igst=True)
    stored = run(_db.sales.find_one({"id": sale["id"]}, {"_id": 0}))
    assert stored["gstin"] == MH and stored["place_of_supply"] == "Maharashtra" and stored["is_igst"] is True
    assert stored["gst_legal_name"] == "Rao Interiors LLP"
    inv = run(server.invoice_from_sale(sale["id"], user=ADMIN))
    assert inv["gstin"] == MH and inv["place_of_supply"] == "Maharashtra" and inv["is_igst"] is True
    assert inv["igst"] == 9000 and inv["cgst"] == 0 and inv["gst_legal_name"] == "Rao Interiors LLP"


def test_an_order_without_gst_details_is_invoiced_in_the_home_state_as_before(_db):
    sale = _converted(_db)
    inv = run(server.invoice_from_sale(sale["id"], user=ADMIN))
    assert inv["place_of_supply"] == "Telangana" and inv["is_igst"] is False
    assert inv["cgst"] == 4500 and inv["sgst"] == 4500


def test_a_converted_quotations_gst_details_are_changed_on_the_order(_db):
    _converted(_db)
    existing = run(_db.quotes.find_one({"id": "Q1"}, {"_id": 0}))
    with pytest.raises(HTTPException) as e:
        run(server.normalize_quote_template({"gstin": MH}, existing, ADMIN))
    assert e.value.status_code == 409 and "on the order" in e.value.detail


def test_gst_details_change_on_a_converted_order_but_its_value_stays_locked(_db):
    sale = _converted(_db)
    existing = run(_db.sales.find_one({"id": sale["id"]}, {"_id": 0}))
    doc = {"gstin": MH, "gst_legal_name": "Rao Interiors LLP"}
    run(server.normalize_sale(doc, existing, ADMIN))
    assert doc["place_of_supply"] == "Maharashtra" and doc["is_igst"] is True and "value" not in doc
    with pytest.raises(HTTPException) as e:                                  # PR 114: value moves by Amend order only
        run(server.normalize_sale({"gstin": MH, "value": lc_money(existing["value"]) + 1}, existing, ADMIN))
    assert e.value.status_code == 409 and "Amend order" in e.value.detail


def lc_money(v):
    return float(v or 0)


def test_a_draft_invoice_follows_the_orders_gst_details_an_issued_one_does_not(_db):
    sale = _converted(_db)
    inv = run(server.invoice_from_sale(sale["id"], user=ADMIN))
    assert inv["is_igst"] is False
    upd = {**run(_db.sales.find_one({"id": sale["id"]}, {"_id": 0})), "gstin": MH, "gst_type": "Registered",
           "place_of_supply": "Maharashtra", "is_igst": True}
    run(server._sync_draft_invoice_gst(upd, ADMIN))
    draft = run(_db.invoices.find_one({"id": inv["id"]}, {"_id": 0}))
    assert draft["gstin"] == MH and draft["is_igst"] is True and draft["igst"] == 9000 and draft["cgst"] == 0
    assert draft["total"] == inv["total"]                                     # the GST is the same, only split anew
    run(_db.invoices.update_one({"id": inv["id"]}, {"$set": {"status": "Sent"}}))
    run(server._sync_draft_invoice_gst({**upd, "place_of_supply": "Telangana", "is_igst": False}, ADMIN))
    assert run(_db.invoices.find_one({"id": inv["id"]}))["is_igst"] is True   # issued: stays as it went out


def test_an_sez_invoice_is_igst_even_in_the_home_state(_db):
    doc = {"date": "2026-12-12", "customer": "SEZ unit", "gst_type": "SEZ", "place_of_supply": "Telangana",
           "line_items": [{"qty": 1, "rate": 1000, "tax_pct": 18}]}
    run(server.normalize_invoice(doc, None, ADMIN))
    assert doc["is_igst"] is True and doc["igst"] == 180


def test_an_issued_invoices_name_as_per_gst_stays_as_issued(_db):
    sale = _converted(_db, gst_type="Registered", gstin=MH, gst_legal_name="Rao Interiors LLP")
    inv = run(server.invoice_from_sale(sale["id"], user=ADMIN))
    run(_db.invoices.update_one({"id": inv["id"]}, {"$set": {"status": "Sent"}}))
    issued = run(_db.invoices.find_one({"id": inv["id"]}, {"_id": 0}))
    with pytest.raises(HTTPException) as e:
        run(server.normalize_invoice({"gst_legal_name": "Someone Else Pvt Ltd"}, issued, ADMIN))
    assert e.value.status_code == 409
    resend = {"gst_legal_name": "Rao Interiors LLP"}                         # resending it unchanged is fine
    run(server.normalize_invoice(resend, issued, ADMIN))
    assert "gst_legal_name" not in resend


def test_a_blank_place_of_supply_means_the_gstins_state():
    # The card offers blank as "Same as GSTIN (state)" when there is a GSTIN, "Home state" when there isn't.
    doc = {"gstin": MH, "place_of_supply": ""}
    gstd.shape(doc, {}, "Telangana")
    assert doc["place_of_supply"] == "Maharashtra" and doc["is_igst"] is True
    doc = {"gstin": MH, "place_of_supply": "Telangana"}                      # billed there, delivered here
    gstd.shape(doc, {}, "Telangana")
    assert doc["is_igst"] is False
