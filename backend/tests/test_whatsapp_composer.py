"""WhatsApp composer and quotation links (wa_compose.py, docs/WHATSAPP.md "Composer and quotation links").

The real server.py route functions on mongomock, synthetic data only. No WhatsApp account is involved: the
composer opens the staff member's own WhatsApp, the CRM only fills the message and writes what was sent."""
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import activity  # noqa: E402
import operations as ops  # noqa: E402
import server  # noqa: E402
import wa_compose as wac  # noqa: E402
from tenancy import stamp  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "ZZ Admin", "role": "admin"}
OTHER = {"id": "u3", "tenant_id": "globex", "name": "ZZ Globex Admin", "role": "admin"}
ORIGIN = "https://crm.example.test"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["wa_compose_test"])
    yield


def run(c):
    return asyncio.run(c)


async def _company():
    await server.db.tenants.insert_one({"id": "acme", "name": "acme", "display_name": "ZZ Acme Interiors"})
    # The company's own division names (Business Settings): messages are signed with these.
    await server.db.business_profiles.insert_one(stamp({"divisions": [
        {"id": "f", "name": "ZZ Acme Furniture", "slug": "Furniture"},
        {"id": "m", "name": "ZZ Acme Plasters", "slug": "MAP"}]}, "business_profiles", ADMIN))


async def _quote(qid="q1", user=ADMIN, **fields):
    doc = {"quote_no": f"ZZ-{qid}", "date": "2026-11-01", "customer": "Mr. ZZ Ravi Kumar", "division": "Furniture",
           "by_user": user["name"], "validity_days": 15, **fields}
    await server.normalize_quote_template(doc, None, user)
    doc.update(id=qid, version=1, created_at="2026-11-01T00:00:01", grand_total=125000)
    stamp(doc, "quotes", user)
    await server.db.quotes.insert_one(dict(doc))
    await server.db.quote_lines.insert_one({"id": f"l-{qid}", "tenant_id": user["tenant_id"], "quote_id": qid,
                                            "version": 1, "description": "ZZ Sofa", "qty": 1, "rate": 50000})
    return doc


async def _lead(lid="l1", user=ADMIN, **fields):
    doc = {"id": lid, "name": "ZZ Priya", "phone": "9000000022", "phone_country_code": "+91", "stage": "New",
           "division": "MAP", "assigned_to": user["name"], "created_at": "2026-11-01T00:00:00", **fields}
    stamp(doc, "leads", user)
    await server.db.leads.insert_one(dict(doc))
    return doc


# ── pure helpers ────────────────────────────────────────────────────────────
def test_fill_drops_a_sentence_whose_field_is_empty_and_never_shows_braces():
    text = "Hi {first_name}, this is {staff}. Your {division} order is ready. Valid until {valid_until}. Thanks!"
    out = wac.fill(text, {"first_name": "Ravi", "staff": "Anu", "division": "", "valid_until": ""})
    assert out == "Hi Ravi, this is Anu. Thanks!"
    assert "{" not in out


def test_numbers_open_whatsapp_only_when_usable():
    assert wac.wa_number("98765 43210") == "919876543210"
    assert wac.wa_number("+91 98765 43210", "+91") == "919876543210"
    assert wac.wa_number("09876543210") == "919876543210"
    assert wac.wa_number("5551234567", "+1") == "15551234567"
    assert wac.wa_number("12345") == "" and wac.wa_number("") == ""
    assert wac.money_text(12500000) == "1,25,00,000" and wac.first_name("Mr. Ravi Kumar") == "Ravi"


def test_saved_messages_are_checked():
    with pytest.raises(wac.ComposeError, match="can't"):
        wac.clean_templates([{"name": "Bad", "text": "Hi {nickname}"}])
    with pytest.raises(wac.ComposeError, match="needs a name"):
        wac.clean_templates([{"name": "", "text": "Hi"}])
    rows = wac.clean_templates([{"name": "Hello", "text": "Hi {first_name}", "for": ["lead"]},
                                {"name": "Hello", "text": "Hi again"}])
    assert [r["id"] for r in rows] == ["hello", "hello-2"] and rows[1]["for"] == []


def test_timeline_shows_composer_entries_as_whatsapp_and_a_customer_view_is_not_follow_up():
    rec = {"log": [{"at": "2026-11-02T10:00:00", "kind": "whatsapp", "text": "WhatsApp to +91…", "by": "ZZ"},
                   {"at": "2026-11-05T10:00:00", "kind": "quote-viewed", "text": "Customer opened", "by": "Customer"}],
           "date": "2026-11-01"}
    items = activity.build(rec)["items"]
    assert items[1]["type"] == "whatsapp" and items[1]["title"] == "WhatsApp sent"
    assert items[0]["title"] == "Customer opened the quotation"
    assert ops.record_activity(rec)[1] == "WhatsApp" and str(ops.record_activity(rec)[0]) == "2026-11-02"


# ── composing ───────────────────────────────────────────────────────────────
def test_a_quotation_message_carries_a_link_and_composing_again_reuses_it():
    async def go():
        await _company()
        await _quote("q1", phone="9000000011")
        req = server.WhatsAppCompose(record_type="quote", record_id="q1", origin=ORIGIN + "/")
        out = await server.whatsapp_compose(req, user=ADMIN)
        assert out["phone"] == "9000000011" and out["phone_country_code"] == "+91"
        link = out["share"]["url"]
        assert link.startswith(ORIGIN + "/q/qt_")
        first = next(t for t in out["templates"] if t["id"] == "quote")["filled"]
        assert first.startswith("Hi ZZ, thank you for your time with ZZ Acme Furniture.")
        assert "₹1,25,000" in first and link in first and "16 Nov 2026" in first and "{" not in first
        again = await server.whatsapp_compose(req, user=ADMIN)
        assert again["share"]["token"] == out["share"]["token"]
        assert await server.db.quote_shares.count_documents({}) == 1
    run(go())


def test_a_quotation_with_no_phone_still_composes_for_a_number_typed_in():
    async def go():
        await _company()
        await _quote("q2")                           # saved with a name only
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="q2"), user=ADMIN)
        assert out["phone"] == "" and out["templates"]
        sent = await server.whatsapp_composer_sent(server.WhatsAppSent(
            record_type="quote", record_id="q2", phone="9000000033", text="Hi there", template_name="Send quotation"),
            user=ADMIN)
        assert sent["logged"] == "WhatsApp to +919000000033 (Send quotation): Hi there"
        log = (await server.db.quotes.find_one({"id": "q2"}))["log"]
        assert log[-1]["kind"] == "whatsapp" and log[-1]["by"] == "ZZ Admin"
        n = await server.db.notification_logs.find_one({"ref_id": "q2"})
        assert n["status"] == "Opened in WhatsApp" and n["tenant_id"] == "acme"
    run(go())


def test_a_lead_message_goes_on_the_lead_and_a_bad_number_is_refused():
    async def go():
        await _company()
        await _lead()
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="lead", record_id="l1"), user=ADMIN)
        assert out["share"] is None and all(t["for"] == [] or "lead" in t["for"] for t in out["templates"])
        follow = next(t for t in out["templates"] if t["id"] == "follow-up")["filled"]
        assert follow.startswith("Hi ZZ, this is ZZ Admin from ZZ Acme Plasters.") and "MAP" in follow
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_composer_sent(server.WhatsAppSent(
                record_type="lead", record_id="l1", phone="123456", text="x"), user=ADMIN)
        assert e.value.status_code == 400
        await server.whatsapp_composer_sent(server.WhatsAppSent(
            record_type="lead", record_id="l1", phone="9000000022", text=follow), user=ADMIN)
        assert (await server.db.leads.find_one({"id": "l1"}))["log"][-1]["kind"] == "whatsapp"
    run(go())


def test_another_company_cannot_compose_on_or_log_to_a_record():
    async def go():
        await _lead()
        await _quote("q1")
        for rt, rid in (("lead", "l1"), ("quote", "q1")):
            with pytest.raises(HTTPException) as e:
                await server.whatsapp_compose(server.WhatsAppCompose(record_type=rt, record_id=rid), user=OTHER)
            assert e.value.status_code == 404
            with pytest.raises(HTTPException) as e:
                await server.whatsapp_composer_sent(server.WhatsAppSent(
                    record_type=rt, record_id=rid, phone="9000000022", text="x"), user=OTHER)
            assert e.value.status_code == 404
    run(go())


def test_only_an_admin_changes_the_messages_and_the_company_list_replaces_the_defaults():
    async def go():
        await _lead()
        staff = {"id": "u2", "tenant_id": "acme", "name": "ZZ Staff", "role": "user"}
        with pytest.raises(HTTPException):
            await server.require_admin(staff)
        saved = await server.whatsapp_compose_templates_save(
            {"templates": [{"name": "Diwali offer", "text": "Hi {first_name}, Diwali offer at {company}!",
                            "for": ["lead"]}]}, user=ADMIN)
        assert saved["custom"] and saved["templates"][0]["id"] == "diwali-offer"
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="lead", record_id="l1"), user=ADMIN)
        assert [t["id"] for t in out["templates"]] == ["diwali-offer"]
        other = await server.whatsapp_compose_templates(user=OTHER)
        assert not other["custom"]                       # another company still sees the defaults
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_compose_templates_save({"templates": [{"name": "x", "text": "{oops}"}]}, user=ADMIN)
        assert e.value.status_code == 400
    run(go())


# ── the customer's link ─────────────────────────────────────────────────────
def test_the_link_opens_the_pdf_counts_views_and_logs_one_open_per_gap():
    async def go():
        await _company()
        await _quote("q1", phone="9000000011")
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="q1"), user=ADMIN)
        token = out["share"]["token"]
        info = await server.public_quote(token)
        assert info["company"] == "ZZ Acme Furniture" and info["grand_total"] == 125000 and "tenant_id" not in info
        resp = await server.public_quote_pdf(token)
        assert resp.body.startswith(b"%PDF") and resp.headers["cache-control"] == "no-store"
        await server.public_quote_pdf(token)
        share = await server.db.quote_shares.find_one({"token": token})
        assert share["views"] == 2
        viewed = [e for e in (await server.db.quotes.find_one({"id": "q1"}))["log"] if e["kind"] == "quote-viewed"]
        assert len(viewed) == 1                          # the second open within the gap isn't written again
        rows = await server.quote_shares_list("q1", user=ADMIN)
        assert rows[0]["views"] == 2 and rows[0]["state"] == "active"
    run(go())


def test_a_stopped_or_expired_or_made_up_link_opens_nothing():
    async def go():
        await _company()
        await _quote("q1")
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="q1"), user=ADMIN)
        token, sid = out["share"]["token"], out["share"]["id"]
        with pytest.raises(HTTPException):
            await server.quote_share_stop("q1", sid, user=OTHER)
        stopped = await server.quote_share_stop("q1", sid, user=ADMIN)
        assert stopped["state"] == "stopped"
        with pytest.raises(HTTPException) as e:
            await server.public_quote_pdf(token)
        assert e.value.status_code == 404
        # composing again makes a fresh link rather than reviving the stopped one
        again = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="q1"), user=ADMIN)
        assert again["share"]["token"] != token
        past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        await server.db.quote_shares.update_one({"token": again["share"]["token"]}, {"$set": {"expires_at": past}})
        with pytest.raises(HTTPException) as e:
            await server.public_quote(again["share"]["token"])
        assert e.value.status_code == 410
        for bad in ("qt_nope", "cat_x", "qt_" + "x" * 90):
            with pytest.raises(HTTPException) as e:
                await server.public_quote(bad)
            assert e.value.status_code == 404
    run(go())


def test_only_the_sender_or_a_quote_editor_switches_a_link_off():
    async def go():
        await _company()
        await _quote("q1")
        await server.db.roles.insert_one({"id": "rv", "tenant_id": "acme", "permissions": [
            {"module": "quotes", "view": True, "scope": "all"}]})
        viewer = {"id": "u9", "tenant_id": "acme", "name": "ZZ Viewer", "role": "user", "role_id": "rv"}
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="q1"), user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await server.quote_share_stop("q1", out["share"]["id"], user=viewer)
        assert e.value.status_code == 403
        assert (await server.db.quote_shares.find_one({"id": out["share"]["id"]}))["revoked"] is False
    run(go())


def test_a_link_to_a_revised_quotation_serves_the_copy_kept_when_it_was_revised(monkeypatch, tmp_path):
    import storage
    monkeypatch.setattr(storage, "UPLOAD_ROOT", tmp_path)
    for name in ("STORAGE_BACKEND", "RENDER", "REQUIRE_PERSISTENT_STORAGE"):
        monkeypatch.delenv(name, raising=False)

    async def go():
        await _company()
        await _quote("q1")
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="q1"), user=ADMIN)
        kept = await server._keep_quote_pdf("q1", ADMIN, kind="version", version=1)
        assert kept
        sent = (tmp_path / kept["file_url"][len("/uploads/"):]).read_bytes()
        await server.db.quotes.update_one({"id": "q1"}, {"$set": {"version": 2, "discount_pct": 9}})
        resp = await server.public_quote_pdf(out["share"]["token"])
        assert Path(resp.path).read_bytes() == sent
        assert (await server.db.quote_shares.find_one({"token": out["share"]["token"]}))["views"] == 1
    run(go())


# ── signed with the record's division (Madio Doors & Windows, not the company's Furniture name) ──────────────
def test_brand_name_follows_the_division_and_never_borrows_another_one():
    rows = [{"slug": "Furniture", "name": "Madio Furniture"}, {"slug": "D&W", "name": "Madio Doors & Windows"}]
    assert wac.brand_name("D&W", rows, {}, "MADIO Furniture") == "Madio Doors & Windows"
    assert wac.brand_name("MAP", rows, {"MAP": "MAP — Madio Architectural Plasters"}, "X") == \
        "MAP — Madio Architectural Plasters"
    assert wac.brand_name("Kitchens", rows, {}, "ZZ Co") == "ZZ Co"     # not set up: the company, never Furniture
    assert wac.brand_name("", rows, {}, "ZZ Co") == "ZZ Co"
    assert wac.division_word("D&W") == "Doors & Windows" and wac.division_word("MAP") == "MAP"


def test_a_doors_and_windows_quotation_is_signed_doors_and_windows_for_madio():
    madio = {"id": "m1", "tenant_id": "madio", "name": "ZZ Madio Admin", "role": "admin"}

    async def go():
        await server.db.tenants.insert_one({"id": "madio", "name": "MADIO Furniture", "display_name": "MADIO Furniture"})
        await _quote("qd", user=madio, division="MDW", phone="9000000044")
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="qd"), user=madio)
        assert out["values"]["company"] == "Madio Doors & Windows" and out["values"]["group"] == "MADIO Furniture"
        first = next(t for t in out["templates"] if t["id"] == "quote")["filled"]
        assert "Madio Doors & Windows" in first and "Furniture" not in first
        assert (await server.public_quote(out["share"]["token"]))["company"] == "Madio Doors & Windows"
        await _lead("ld", user=madio, division="D&W")
        lead = await server.whatsapp_compose(server.WhatsAppCompose(record_type="lead", record_id="ld"), user=madio)
        follow = next(t for t in lead["templates"] if t["id"] == "follow-up")["filled"]
        assert "from Madio Doors & Windows" in follow and "your Doors & Windows requirement" in follow
    run(go())


def test_a_division_the_company_has_not_named_is_signed_with_the_company_name():
    async def go():
        await _company()
        await _quote("qk", division="D&W", phone="9000000011")
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="qk"), user=ADMIN)
        assert out["values"]["company"] == "ZZ Acme Interiors"
    run(go())


def test_a_customer_message_takes_the_division_of_their_latest_quotation():
    async def go():
        await _company()
        cust = {"id": "c1", "name": "ZZ Ravi", "phone": "9000000055", "division": "Furniture",
                "created_at": "2026-11-01T00:00:00"}
        await server.db.customers.insert_one(stamp(dict(cust), "customers", ADMIN))
        await _quote("qc", customer_id="c1", division="MAP")
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="customer", record_id="c1"), user=ADMIN)
        assert out["values"]["company"] == "ZZ Acme Plasters" and out["values"]["division"] == "MAP"
    run(go())


def test_another_company_on_the_starter_division_list_is_never_signed_with_madio_names():
    async def go():
        await server.db.tenants.insert_one({"id": "acme", "name": "acme", "display_name": "ZZ Acme Interiors"})
        await _quote("qs", division="D&W", phone="9000000011")      # no business profile: the starter list
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="qs"), user=ADMIN)
        assert out["values"]["company"] == "ZZ Acme Interiors"
    run(go())


# ── sales orders, what the message covers, prices kept out ──────────────────────────────────────────────────────
def test_a_quotation_message_names_what_it_covers_without_any_price():
    async def go():
        await _company()
        await _quote("qi", phone="9000000011")
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="quote", record_id="qi"), user=ADMIN)
        assert out["values"]["items"] == "ZZ Sofa"
        first = next(t for t in out["templates"] if t["id"] == "quote")["filled"]
        assert "It covers ZZ Sofa." in first and "50,000" not in first and "50000" not in first
    run(go())


def test_items_text_reads_names_and_quantities_only():
    lines = [{"description": "ZZ Sofa", "qty": 1, "rate": 50000, "landing_cost": 21000, "cash_part": 9000},
             {"product_name": "ZZ Chair", "qty": 4, "rate": 3000}, {"description": "ZZ Bed"},
             {"description": "ZZ Lamp", "qty": 2}, {"description": "ZZ Rug"}, {"description": ""}]
    text = wac.items_text(lines)
    assert text == "ZZ Sofa, 4 × ZZ Chair, ZZ Bed, 2 × ZZ Lamp and 1 more"
    assert not any(n in text for n in ("50000", "21000", "9000", "3000"))
    assert wac.items_text([]) == "" and wac.items_text([{"description": "A"}, {"description": "B"}]) == "A and B"


def test_a_sales_order_composes_with_its_customers_number_and_logs_on_the_order():
    async def go():
        await _company()
        await server.db.customers.insert_one(stamp({"id": "c9", "name": "Mr. ZZ Suresh", "phone": "9000000066",
                                                     "created_at": "2026-11-01T00:00:00"}, "customers", ADMIN))
        sale = {"id": "s1", "sale_no": "ZZ-SO-1", "date": "2026-11-05", "customer": "Mr. ZZ Suresh",
                "customer_id": "c9", "division": "MAP", "by_user": ADMIN["name"], "value": 240000, "paid": 100000,
                "balance": 140000, "delivery_status": "Dispatched", "created_at": "2026-11-05T00:00:00",
                "line_items": [{"description": "ZZ Venetian plaster", "qty": 3, "rate": 80000, "landing_cost": 30000}]}
        await server.db.sales.insert_one(stamp(dict(sale), "sales", ADMIN))
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="sale", record_id="s1"), user=ADMIN)
        assert out["phone"] == "9000000066" and out["share"] is None
        assert out["values"]["company"] == "ZZ Acme Plasters" and out["values"]["order_no"] == "ZZ-SO-1"
        ids = [t["id"] for t in out["templates"]]
        assert ids[0] == "order-confirmed" and "order-update" in ids and "payment-reminder" in ids
        confirmed = out["templates"][0]["filled"]
        assert confirmed.startswith("Hi ZZ, thank you for your order with ZZ Acme Plasters.")
        assert "ZZ-SO-1" in confirmed and "3 × ZZ Venetian plaster" in confirmed and "₹2,40,000" in confirmed
        every = " ".join(t["filled"] for t in out["templates"])
        assert "1,40,000" not in every and "1,00,000" not in every and "30,000" not in every and "{" not in every
        update = next(t for t in out["templates"] if t["id"] == "order-update")["filled"]
        assert "Right now it has been dispatched." in update
        sent = await server.whatsapp_composer_sent(server.WhatsAppSent(
            record_type="sale", record_id="s1", phone="9000000066", text=confirmed, template_name="Order confirmed"),
            user=ADMIN)
        assert sent["logged"].startswith("WhatsApp to +919000000066 (Order confirmed): Hi ZZ")
        log = (await server.db.sales.find_one({"id": "s1"}))["log"]
        assert log[-1]["kind"] == "whatsapp"
        with pytest.raises(HTTPException) as e:
            await server.whatsapp_compose(server.WhatsAppCompose(record_type="sale", record_id="s1"), user=OTHER)
        assert e.value.status_code == 404
    run(go())


def test_a_saved_message_list_with_nothing_for_orders_still_offers_the_order_defaults():
    saved = [{"id": "hello", "name": "Hello", "for": ["lead"], "text": "Hi {first_name}"}]
    assert [t["id"] for t in wac.templates_for(saved, "lead")] == ["hello"]
    assert "order-confirmed" in [t["id"] for t in wac.templates_for(saved, "sale")]


def test_an_order_without_its_own_lines_names_its_quotations_products():
    async def go():
        await _company()
        await _quote("qi", phone="9000000011")
        sale = {"id": "s2", "sale_no": "ZZ-SO-2", "date": "2026-11-05", "customer": "Mr. ZZ Suresh",
                "quote_id": "qi", "phone": "9000000011", "by_user": ADMIN["name"], "value": 50000,
                "created_at": "2026-11-05T00:00:00"}
        await server.db.sales.insert_one(stamp(dict(sale), "sales", ADMIN))
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="sale", record_id="s2"), user=ADMIN)
        assert out["values"]["items"] == "ZZ Sofa"
        confirmed = next(t for t in out["templates"] if t["id"] == "order-confirmed")["filled"]
        assert "It covers ZZ Sofa." in confirmed
    run(go())


def test_quote_builder_products_are_named_on_the_quotation_and_its_order():
    async def go():
        await _company()
        quote = {"id": "qb", "quote_no": "ZZ-QB-1", "customer": "Mr. ZZ Ravi", "phone": "9000000077", "version": 1,
                 "by_user": ADMIN["name"], "created_at": "2026-11-05T00:00:00", "grand_total": 90000,
                 "sections": [{"type": "TEXT", "content": "Hello"},
                              {"type": "ITEM_GRID", "items": [{"name": "ZZ Dining table", "qty": 1, "rate": 60000},
                                                              {"name": "ZZ Chair", "qty": 6, "rate": 5000}]}]}
        await server.db.quotes.insert_one(stamp(dict(quote), "quotes", ADMIN))
        sale = {"id": "s3", "sale_no": "ZZ-SO-3", "date": "2026-11-05", "customer": "Mr. ZZ Ravi", "quote_id": "qb",
                "phone": "9000000077", "by_user": ADMIN["name"], "value": 90000, "created_at": "2026-11-05T00:00:00"}
        await server.db.sales.insert_one(stamp(dict(sale), "sales", ADMIN))
        out = await server.whatsapp_compose(server.WhatsAppCompose(record_type="sale", record_id="s3"), user=ADMIN)
        assert out["values"]["items"] == "ZZ Dining table and 6 × ZZ Chair"
        every = " ".join(t["filled"] for t in out["templates"])
        assert "60,000" not in every and "5,000" not in every
    run(go())
