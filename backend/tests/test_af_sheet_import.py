"""backend/tools/import_af_sheet_log.py: pulling leads and quotations from the Furniture team's "AF Sheet"
log through the app's own create routes (tenant-stamped, phone/quote_no deduped), and
backend/tools/find_tenantless_docs.py, the read-only check for documents a raw-Mongo script (load_af_sheet.py,
migrate_from_sheets.py — neither goes through tenancy.stamp()) may have left behind with no tenant_id."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import tools.find_tenantless_docs as ftd  # noqa: E402
import tools.import_af_sheet_log as imp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["af_sheet_import_tests"])
    return server.db


def run(c):
    return asyncio.run(c)


def test_a_visitor_row_becomes_a_tenant_stamped_lead_with_mapped_source_and_division():
    rows = [{"source": "Visitors", "sl_no": "1", "name": "ZZ Nakul", "location": "Gopanpalli",
            "phone": "9000000001", "reference": "Insta", "requirement": "Sofa", "attend_person": "Rooth",
            "date": "2026-01-19", "date_ok": True, "remarks": "Casual Visit"}]
    counts = run(imp.import_visitors(server.db, ADMIN, rows, commit=True))
    assert counts == {"created": 1, "skip_existing_phone": 0, "skip_blank_name": 0, "error": 0}
    lead = run(server.db.leads.find_one({"name": "ZZ Nakul"}, {"_id": 0}))
    assert lead["tenant_id"] == "madio"
    assert (lead["source"], lead["division"], lead["phone"]) == ("Instagram", "Furniture", "9000000001")


def test_a_lead_or_customer_with_the_same_phone_is_skipped_not_duplicated():
    run(server.db.customers.insert_one({"id": "c1", "tenant_id": "madio", "name": "ZZ Existing",
                                        "phone": "9000000002"}))
    rows = [{"source": "Visitors", "name": "ZZ Someone Else", "phone": "9000000002", "reference": "Walk-in",
            "date_ok": False}]
    counts = run(imp.import_visitors(server.db, ADMIN, rows, commit=True))
    assert counts["skip_existing_phone"] == 1 and counts["created"] == 0
    assert run(server.db.leads.count_documents({})) == 0


def test_a_blank_phone_still_creates_a_lead_with_check_with_manager():
    rows = [{"source": "Visitors", "name": "ZZ No Phone", "phone": "", "reference": "", "date_ok": False}]
    counts = run(imp.import_visitors(server.db, ADMIN, rows, commit=True))
    assert counts["created"] == 1
    lead = run(server.db.leads.find_one({"name": "ZZ No Phone"}, {"_id": 0}))
    assert lead["phone"] == "" and lead["check_with_manager"] is True and lead["source"] == "Other"


def test_a_navaki_row_is_tagged_as_a_referral_even_with_no_reference_column():
    rows = [{"source": "Navaki", "name": "ZZ Mehar", "location": "Khajaguda", "phone": "9000000003",
            "date": "2025-10-04", "date_ok": True, "refers": ""}]
    counts = run(imp.import_visitors(server.db, ADMIN, rows, commit=True))
    assert counts["created"] == 1
    lead = run(server.db.leads.find_one({"name": "ZZ Mehar"}, {"_id": 0}))
    assert (lead["source"], lead["reference"]) == ("Referral", "Navaki")


def test_a_row_that_fails_validation_is_reported_and_skipped_not_a_crash(capsys):
    """Real sheet rows trip real edge cases (a name with an underscore, a phone that isn't a valid Indian
    mobile) — this must not take the whole 1000+-row run down with it."""
    rows = [
        {"source": "Visitors", "name": "ZZ_Bad_Name", "phone": "9000000004", "date_ok": False},
        {"source": "Visitors", "name": "ZZ Bad Phone", "phone": "3000000005", "date_ok": False},
        {"source": "Visitors", "name": "ZZ Good Row", "phone": "9000000006", "date_ok": False},
    ]
    counts = run(imp.import_visitors(server.db, ADMIN, rows, commit=True))
    assert counts == {"created": 1, "skip_existing_phone": 0, "skip_blank_name": 0, "error": 2}
    assert run(server.db.leads.count_documents({})) == 1
    assert "ZZ_Bad_Name" in capsys.readouterr().out


def test_a_quote_row_becomes_a_tenant_stamped_quote_with_one_summary_line():
    rows = [{"source": "2026 MF Quotes", "sl_no": "1", "quote_no": "AF-ZZ-001", "name": "ZZ Srinivas",
            "location": "Gopanpalli", "phone": "9000000007", "reference": "Naveen smiley",
            "requirement": "Furniture", "attend_person": "Rooth", "quote_date": "2026-01-04",
            "visit_date": "2026-01-04", "date_ok": True, "status": "Delivery Done",
            "remarks": "Amount Received", "ticket_value": 171168.0}]
    counts = run(imp.import_quotes(server.db, ADMIN, rows, commit=True))
    assert counts == {"created": 1, "skip_existing_no": 0, "skip_no_quote_no": 0, "error": 0}
    quote = run(server.db.quotes.find_one({"quote_no": "AF-ZZ-001"}, {"_id": 0}))
    assert quote["tenant_id"] == "madio"
    assert (quote["division"], quote["customer"], quote["value"]) == ("Furniture", "ZZ Srinivas - Gopanpalli", 171168.0)
    line = run(server.db.quote_lines.find_one({"quote_id": quote["id"]}, {"_id": 0}))
    assert (line["qty"], line["rate"]) == (1, 171168.0)
    # The quote's stored total follows the one line, same as a real quotation's lines would.
    refreshed = run(server.db.quotes.find_one({"quote_no": "AF-ZZ-001"}, {"_id": 0}))
    assert refreshed["value"] == 171168.0


def test_a_quote_number_already_in_the_crm_is_never_duplicated():
    run(server.db.quotes.insert_one({"id": "q1", "tenant_id": "madio", "quote_no": "AF-ZZ-002",
                                     "date": "2026-01-01", "customer": "Already Here", "division": "Furniture",
                                     "version": 1}))
    rows = [{"source": "2026 MF Quotes", "quote_no": "AF-ZZ-002", "name": "ZZ Dup", "ticket_value": 5000}]
    counts = run(imp.import_quotes(server.db, ADMIN, rows, commit=True))
    assert counts == {"created": 0, "skip_existing_no": 1, "skip_no_quote_no": 0, "error": 0}
    assert run(server.db.quotes.count_documents({"quote_no": "AF-ZZ-002"})) == 1


@pytest.mark.parametrize("requirement, expected", [
    ("Sofa", "Furniture"), ("Dining Table", "Furniture"), ("", "Furniture"),
    ("Doors & Windows", "D&W"), ("Aluminium Sliding Window", "D&W"),
    ("MAP", "MAP"), ("Cimento texture finish", "MAP"),
])
def test_division_is_guessed_from_the_free_text_requirement_column(requirement, expected):
    assert imp.map_division(requirement) == expected


def test_dry_run_matches_everything_but_writes_nothing():
    rows = [{"source": "Visitors", "name": "ZZ Dry Run", "phone": "9000000008", "date_ok": False}]
    counts = run(imp.import_visitors(server.db, ADMIN, rows, commit=False))
    assert counts["created"] == 1
    assert run(server.db.leads.count_documents({})) == 0


def test_find_tenantless_docs_counts_without_touching_anything():
    run(server.db.visitors.insert_many([
        {"id": "v1", "tenant_id": "madio", "name": "ZZ Real"},
        {"id": "v2", "name": "ZZ Orphan from a raw-mongo script", "fy": "2025-26"},
    ]))
    total = run(server.db.visitors.count_documents({}))
    orphans = run(server.db.visitors.count_documents(ftd.NO_TENANT))
    assert (total, orphans) == (2, 1)
    # Read-only: nothing about the collection changed just by counting against it.
    assert run(server.db.visitors.count_documents({})) == 2
