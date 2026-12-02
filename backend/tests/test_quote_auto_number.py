"""Quotation numbers are auto-numbers (Salesforce Auto Number field).

The server gives every new quotation the next number of the month's series (AF-YYMM-NNN, IST) on save, whatever
the form or an API call sends; a saved number can't be changed; two saves at the same moment never share a number;
the running number carries on across months from the latest one already used (AF-2611-231 -> AF-2612-232);
each company has its own prefix (MADIO AF, Lucente LK, set in Master Data → Quotations) with its own running number. docs/QUOTATIONS.md
"Quotation numbers".
"""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lifecycle as lc  # noqa: E402
import server  # noqa: E402
from models import LeadCreate, QuoteCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "lucente", "name": "Lucente", "role": "admin", "username": "g"}
TODAY = date.today().isoformat()
PREFIX = lc.quote_no_prefix()


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    mock = AsyncMongoMockClient()["quote_no_test"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def run(coro):
    return asyncio.run(coro)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


create_quote = _route("/api/quotes", "POST")
update_quote = _route("/api/quotes/{item_id}", "PUT")
create_lead = _route("/api/leads", "POST")
lead_to_quote = _route("/api/convert/lead-to-quote/{lead_id}", "POST")


async def _quote(user=ADMIN, n=0, **fields):
    fields.setdefault("customer", f"Customer {n}")
    return await create_quote(QuoteCreate(date=TODAY, **fields), user=user)


def test_a_new_quotation_is_numbered_on_save_and_a_typed_number_is_not_used():
    async def go():
        a = await _quote()
        b = await _quote(n=1, quote_no="MY-OWN-7")             # an API call that types one
        c = await _quote(n=2, quote_no=a["quote_no"])          # or copies another's
        assert [a["quote_no"], b["quote_no"], c["quote_no"]] == [f"{PREFIX}001", f"{PREFIX}002", f"{PREFIX}003"]
        d = await create_quote(QuoteCreate(date=TODAY, customer="No number field"), user=ADMIN)
        assert d["quote_no"] == f"{PREFIX}004"
    run(go())


def test_a_saved_number_never_changes():
    async def go():
        a = await _quote()
        b = await _quote(n=1)
        out = await update_quote(a["id"], {"quote_no": a["quote_no"], "reference": "kept"}, user=ADMIN)
        assert out["quote_no"] == a["quote_no"]
        out = await update_quote(a["id"], {"quote_no": "", "reference": "blank is ignored"}, user=ADMIN)
        assert out["quote_no"] == a["quote_no"]
        for other in (b["quote_no"], "AF-9999-001"):
            with pytest.raises(HTTPException) as e:
                await update_quote(a["id"], {"quote_no": other}, user=ADMIN)
            assert e.value.status_code == 400
        saved = await server.db.quotes.find_one({"id": a["id"]})
        assert saved["quote_no"] == a["quote_no"]
    run(go())


def test_quotations_saved_at_the_same_moment_get_different_numbers():
    async def go():
        made = await asyncio.gather(*(_quote(n=i) for i in range(12)))
        nos = sorted(q["quote_no"] for q in made)
        assert nos == [f"{PREFIX}{i:03d}" for i in range(1, 13)]
    run(go())


def test_the_series_carries_on_from_the_latest_number_across_months():
    async def go():
        # Numbers already in the book: last month's running number is 231; older years are history.
        for i, no in enumerate(("AF-2611-229", "AF-2611-231", "AF-2610-182", "AF-2501-950", "AF-ZZ-001")):
            await server.db.quotes.insert_one({"id": f"old{i}", "tenant_id": "madio", "quote_no": no,
                                               "customer": "History", "date": TODAY})
        assert await server._next_quote_no(ADMIN, date(2026, 12, 2)) == "AF-2612-232"
        assert await server._next_quote_no(ADMIN, date(2026, 12, 2)) == "AF-2612-233"
        assert await server._next_quote_no(ADMIN, date(2027, 1, 1)) == "AF-2701-234"     # a new month: no restart
        assert await server._next_quote_no(OTHER, date(2026, 12, 2)) == "LK-2612-001"    # Lucente: its own series
    run(go())
    book = [{"quote_no": "AF-2611-231"}, {"quote_no": "AF-2611-230"}, {"quote_no": "AF-2501-950"}]
    assert lc.next_quote_no(book, date(2026, 12, 2)) == "AF-2612-232"
    assert lc.next_quote_no(book, date(2026, 11, 30)) == "AF-2611-232"
    assert lc.next_quote_no([], date(2026, 12, 2)) == "AF-2612-001"


def test_a_saved_quotation_continues_the_running_number():
    async def go():
        await server.db.quotes.insert_one({"id": "old", "tenant_id": "madio", "quote_no": "AF-2611-231",
                                           "customer": "History", "date": TODAY})
        a = await _quote()
        assert a["quote_no"] == f"{PREFIX}232"
    run(go())


def test_a_quotation_made_from_a_lead_is_numbered_too():
    async def go():
        first = await _quote()
        lead = await create_lead(LeadCreate(name="Lead Person", phone="9876500001", division="Furniture", date=TODAY,
                                           source="Walk-in", reference="Showroom"),
                                 user=ADMIN)
        q = await lead_to_quote(lead["id"], user=ADMIN)
        assert q["quote_no"] == f"{PREFIX}002" and first["quote_no"] == f"{PREFIX}001"
    run(go())


def test_a_history_load_keeps_the_sheet_number_and_nothing_else_can():
    async def go():
        token = server.IMPORTED_QUOTE_NO.set("AF-ZZ-001")
        try:
            kept = await _quote()
            assert kept["quote_no"] == "AF-ZZ-001"
            with pytest.raises(HTTPException) as e:                  # already used
                await _quote(n=1)
            assert e.value.status_code == 409
        finally:
            server.IMPORTED_QUOTE_NO.reset(token)
        assert (await _quote(n=2))["quote_no"] == f"{PREFIX}001"
    run(go())


def test_a_history_number_in_this_months_series_is_claimed_so_saves_skip_it():
    async def go():
        token = server.IMPORTED_QUOTE_NO.set(f"{PREFIX}005")
        try:
            assert (await _quote())["quote_no"] == f"{PREFIX}005"
        finally:
            server.IMPORTED_QUOTE_NO.reset(token)
        assert (await _quote(n=1))["quote_no"] == f"{PREFIX}006"
        token = server.IMPORTED_QUOTE_NO.set(f"{PREFIX}003")      # below what the counter has handed out
        try:
            with pytest.raises(HTTPException) as e:
                await _quote(n=2)
            assert e.value.status_code == 409
        finally:
            server.IMPORTED_QUOTE_NO.reset(token)
        token = server.IMPORTED_QUOTE_NO.set("AF-2501-002")        # an older month: history, no claim needed
        try:
            assert (await _quote(n=3))["quote_no"] == "AF-2501-002"
        finally:
            server.IMPORTED_QUOTE_NO.reset(token)
        assert (await _quote(n=4))["quote_no"] == f"{PREFIX}007"
    run(go())


get_settings = _route("/api/quote-settings", "GET")
put_settings = _route("/api/quote-settings", "PUT")


def test_each_company_numbers_in_its_own_prefix():
    async def go():
        await server.db.quotes.insert_one({"id": "old", "tenant_id": "madio", "quote_no": "AF-2611-231",
                                           "customer": "History", "date": TODAY})
        await server.db.quotes.insert_one({"id": "lk-af", "tenant_id": "lucente", "quote_no": "AF-2611-040",
                                           "customer": "Lucente history", "date": TODAY})
        assert (await _quote())["quote_no"] == f"{PREFIX}232"
        assert (await _quote(user=OTHER))["quote_no"] == f"LK-{lc.yymm()}-001"      # its AF quote stays history
        assert (await _quote(user=OTHER, n=1))["quote_no"] == f"LK-{lc.yymm()}-002"
        assert (await _quote(n=2))["quote_no"] == f"{PREFIX}233"
        acme = {"id": "u5", "tenant_id": "acme", "name": "A", "role": "admin", "username": "a"}
        assert (await _quote(user=acme))["quote_no"] == f"AC-{lc.yymm()}-001"         # a new company: its initials
        assert (await get_settings(user=OTHER))["quote_no_prefix"] == "LK"
    run(go())


def test_an_admin_can_change_the_prefix_and_each_prefix_keeps_its_count():
    async def go():
        a = await _quote()
        out = await put_settings({"quote_no_prefix": " mq "}, user=ADMIN)
        assert out["quote_no_prefix"] == "MQ"
        assert (await _quote(n=1))["quote_no"] == f"MQ-{lc.yymm()}-001"
        assert (await _quote(n=2))["quote_no"] == f"MQ-{lc.yymm()}-002"
        await put_settings({"quote_no_prefix": "AF"}, user=ADMIN)
        assert (await _quote(n=3))["quote_no"] == f"{PREFIX}002" and a["quote_no"] == f"{PREFIX}001"
        for bad in ("", "1AB", "TOOLONGX", "A/B"):
            with pytest.raises(HTTPException) as e:
                await put_settings({"quote_no_prefix": bad}, user=ADMIN)
            assert e.value.status_code == 400
        assert (await get_settings(user=OTHER))["quote_no_prefix"] == "LK"      # one company's change is its own
    run(go())


def test_prefix_helpers():
    assert lc.clean_quote_series(" lk ") == "LK" and lc.clean_quote_series("a-f") == "AF"
    assert lc.clean_quote_series("9X") is None and lc.clean_quote_series("") is None
    assert lc.default_quote_series("madio") == "AF" and lc.default_quote_series("lucente") == "LK"
    assert lc.default_quote_series("t1") == "T" and lc.default_quote_series("") == "Q"
    book = [{"quote_no": "LK-2611-007"}, {"quote_no": "AF-2611-231"}]
    assert lc.next_quote_no(book, date(2026, 12, 2), "LK") == "LK-2612-008"
    assert lc.next_quote_no(book, date(2026, 12, 2)) == "AF-2612-232"
