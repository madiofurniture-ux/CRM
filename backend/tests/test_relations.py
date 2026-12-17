"""One connected record graph: customer_id / project_id on every record.

Covers relations.link through the real routes (auto-fill from the chain,
contradiction refusal, Prospect customers), live vs snapshot propagation
on a customer edit, the order joining the project its quotation was made
on, and the one-time backfill (phone + chain, idempotent).
"""
import asyncio
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import relations as rel  # noqa: E402
import server  # noqa: E402
from models import (  # noqa: E402
    CustomerCreate, LeadCreate, MeetCreate, PaymentCreate, ProjectCreate, QuoteCreate, TaskCreate,
)

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin", "username": "g"}
TODAY = date.today().isoformat()


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    mock = AsyncMongoMockClient()["relations_test"]
    monkeypatch.setattr(server, "db", mock)
    return mock


def run(coro):
    return asyncio.run(coro)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


create_customer = _route("/api/customers", "POST")
update_customer = _route("/api/customers/{item_id}", "PUT")
create_lead = _route("/api/leads", "POST")
create_quote = _route("/api/quotes", "POST")
update_quote = _route("/api/quotes/{item_id}", "PUT")
create_meet = _route("/api/meets", "POST")
create_task = _route("/api/tasks", "POST")
create_project = _route("/api/projects", "POST")
quote_to_sale = _route("/api/convert/quote-to-sale/{quote_id}", "POST")
lead_to_quote = _route("/api/convert/lead-to-quote/{lead_id}", "POST")
create_payment = _route("/api/payments", "POST")


async def _customer(name="Ravi Kumar", phone="9876543210", user=ADMIN):
    return await create_customer(CustomerCreate(name=name, phone=phone), user=user)


async def _project(customer, user=ADMIN, **extra):
    return await create_project(ProjectCreate(project_no="", customer="", customer_id=customer["id"],
                                              project_name=extra.pop("name", "Villa"), **extra), user=user)


async def _quote(user=ADMIN, **fields):
    fields.setdefault("customer", "")
    fields.setdefault("quote_no", "")
    return await create_quote(QuoteCreate(date=TODAY, **fields), user=user)


def test_customer_gets_a_code():
    c = run(_customer())
    assert c["code"] == "C-0001"
    c2 = run(_customer("Asha", "9000000001"))
    assert c2["code"] == "C-0002"


def test_customer_gets_an_unguessable_public_id_that_never_changes():
    async def go():
        c = await _customer()
        assert c["public_id"] and c["public_id"] != c["id"]
        assert len(c["public_id"]) == 11 and c["public_id"].isalnum() and c["public_id"].islower()
        # Doesn't walk sequentially like `code` does, and an edit never reassigns it.
        c2 = await _customer("Asha", "9000000001")
        assert c2["public_id"] != c["public_id"]
        edited = await update_customer(c["id"], {"name": "Ravi K."}, user=ADMIN)
        assert edited["public_id"] == c["public_id"]
    run(go())


def test_workflow_customer_project_meeting_quote_order():
    async def go():
        c = await _customer()
        p = await _project(c)
        assert p["customer_id"] == c["id"]
        assert p["customer"] == "Ravi Kumar" and p["phone"] == "9876543210"   # auto-filled from the customer
        m = await create_meet(MeetCreate(title="Site visit", date=TODAY, project_id=p["id"]), user=ADMIN)
        assert m["customer_id"] == c["id"]
        q = await _quote(project_id=p["id"], value=100000)                    # from the project page (priced: a ₹0 quote can't be converted)
        assert q["customer_id"] == c["id"] and q["customer"] == "Ravi Kumar" and q["phone"] == "9876543210"
        sale = await quote_to_sale(q["id"], user=ADMIN)
        assert sale["customer_id"] == c["id"] and sale["project_id"] == p["id"]
        # The order joined the project the quotation was made on — no second project.
        projects = await server.db.projects.find({}, {"_id": 0}).to_list(10)
        assert len(projects) == 1 and projects[0]["sale_id"] == sale["id"]
        pay = await create_payment(PaymentCreate(date=TODAY, amount=1000, against_sale_id=sale["id"]), user=ADMIN)
        assert pay["customer_id"] == c["id"] and pay["project_id"] == p["id"]
    run(go())


def test_project_identifies_customer_and_contradiction_is_refused():
    async def go():
        a = await _customer()
        b = await _customer("Asha", "9000000001")
        pa = await _project(a, name="Villa")
        await _project(a, name="Office")                                     # many projects per customer
        q = await _quote(project_id=pa["id"])
        assert q["customer_id"] == a["id"]
        with pytest.raises(HTTPException) as e:
            await _quote(project_id=pa["id"], customer_id=b["id"])
        assert e.value.status_code == 400 and "different customer" in e.value.detail
        with pytest.raises(HTTPException):
            await _quote(project_id="nope")
    run(go())


def test_typed_phone_links_existing_customer_and_new_one_becomes_prospect():
    async def go():
        c = await _customer()
        q = await _quote(customer="R Kumar", phone="+91 98765 43210")
        assert q["customer_id"] == c["id"]
        assert q["customer"] == "Ravi Kumar"                                 # first link fills the customer's name
        lead = await create_lead(LeadCreate(date=TODAY, name="New Person", phone="9111111111", source="Walk-in",
                                            reference="Showroom", division="Furniture"), user=ADMIN)
        assert lead["customer_id"]
        cust = await server.db.customers.find_one({"id": lead["customer_id"]}, {"_id": 0})
        assert cust["stage"] == "Prospect" and cust["phone"] == "9111111111" and cust["code"]
        # Converting the lead carries the link.
        q2 = await lead_to_quote(lead["id"], user=ADMIN)
        assert q2["customer_id"] == lead["customer_id"]
    run(go())


def test_customer_edit_updates_live_copies_but_not_issued_documents():
    async def go():
        c = await _customer()
        p = await _project(c)
        q = await _quote(project_id=p["id"])
        await update_customer(c["id"], {"name": "Ravi K", "phone": "9876500000"}, user=ADMIN)
        p2 = await server.db.projects.find_one({"id": p["id"]}, {"_id": 0})
        q2 = await server.db.quotes.find_one({"id": q["id"]}, {"_id": 0})
        assert p2["customer"] == "Ravi K" and p2["phone"] == "9876500000"   # live
        assert q2["customer"] == "Ravi Kumar" and q2["phone"] == "9876543210"  # snapshot as issued
        assert q2["customer_id"] == c["id"]                                 # still the same customer
    run(go())


def test_blank_customer_id_on_edit_keeps_the_link():
    async def go():
        c = await _customer()
        q = await _quote(customer_id=c["id"])
        out = await update_quote(q["id"], {"customer_id": "", "remarks": "x"}, user=ADMIN)
        assert out["customer_id"] == c["id"]
    run(go())


def test_task_on_project_takes_its_customer():
    async def go():
        c = await _customer()
        p = await _project(c)
        t = await create_task(TaskCreate(title="Measure", project_id=p["id"]), user=ADMIN)
        assert t["customer_id"] == c["id"]
    run(go())


def test_backfill_links_by_chain_and_unique_phone_and_is_idempotent():
    async def go():
        db = server.db
        await db.customers.insert_many([
            {"id": "c1", "tenant_id": "acme", "name": "Ravi", "phone": "9876543210", "created_at": "1"},
            {"id": "c2", "tenant_id": "acme", "name": "Twin A", "phone": "9000000009", "created_at": "2"},
            {"id": "c3", "tenant_id": "acme", "name": "Twin B", "phone": "+91 9000000009", "created_at": "3"},
        ])
        await db.quotes.insert_many([
            {"id": "q1", "tenant_id": "acme", "customer": "Ravi", "phone": "98765 43210"},
            {"id": "q2", "tenant_id": "acme", "customer": "Twin", "phone": "9000000009"},   # ambiguous
            {"id": "q3", "tenant_id": "acme", "customer": "Walk In", "phone": "9222222222", "date": "2026-01-01"},
        ])
        await db.sales.insert_one({"id": "s1", "tenant_id": "acme", "quote_id": "q1", "customer": "Ravi"})
        await db.projects.insert_one({"id": "p1", "tenant_id": "acme", "sale_id": "s1", "quote_id": "q1"})
        await db.meets.insert_one({"id": "m1", "tenant_id": "acme", "project_id": "p1"})
        await db.quotes.insert_one({"id": "qx", "tenant_id": "globex", "customer": "Ravi", "phone": "9876543210"})
        report = await rel.backfill(db, ADMIN)
        q = {r["id"]: r for r in await db.quotes.find({}, {"_id": 0}).to_list(10)}
        assert q["q1"]["customer_id"] == "c1" and q["q1"]["project_id"] == "p1"
        assert not q["q2"].get("customer_id")                               # two customers share it: left alone
        prospect = await db.customers.find_one({"phone": "9222222222"}, {"_id": 0})
        assert prospect["stage"] == "Prospect" and q["q3"]["customer_id"] == prospect["id"]
        assert not q["qx"].get("customer_id")                               # other tenant untouched
        assert (await db.sales.find_one({"id": "s1"}))["customer_id"] == "c1"
        assert (await db.sales.find_one({"id": "s1"}))["project_id"] == "p1"
        assert (await db.projects.find_one({"id": "p1"}))["customer_id"] == "c1"
        assert (await db.meets.find_one({"id": "m1"}))["customer_id"] == "c1"
        assert q["q1"]["customer"] == "Ravi" and q["q1"]["phone"] == "98765 43210"   # typed text untouched
        assert report.get("customer numbers assigned") == 3
        assert report.get("customer public ids assigned") == 3
        c1 = await db.customers.find_one({"id": "c1"}, {"_id": 0})
        assert c1["public_id"] and c1["public_id"] != c1["id"]
        again = await rel.backfill(db, ADMIN)
        assert not any(k for k in again if "linked" in k or "created" in k)
        assert await db.customers.count_documents({"tenant_id": "acme"}) == 4
    run(go())


def test_customer_pages_open_by_public_id_and_heal_legacy_rows():
    async def go():
        c = await _customer()
        # The URL-facing routes resolve by public_id (what a link now carries)...
        cc = await customer_context(c["public_id"], user=ADMIN)
        assert cc["customer"]["id"] == c["id"]
        ov = await customer_overview(c["public_id"], user=ADMIN)
        assert ov["customer"]["id"] == c["id"]
        # ...and still resolve by the real id, so an old link kept working too.
        cc2 = await customer_context(c["id"], user=ADMIN)
        assert cc2["customer"]["id"] == c["id"]
        # A legacy row from before this field existed gets one assigned the first time it's opened.
        await server.db.customers.update_one({"id": c["id"]}, {"$unset": {"public_id": ""}})
        legacy = await server.db.customers.find_one({"id": c["id"]}, {"_id": 0})
        assert not legacy.get("public_id")
        healed = await customer_context(c["id"], user=ADMIN)
        assert healed["customer"]["public_id"]
        stored = await server.db.customers.find_one({"id": c["id"]}, {"_id": 0})
        assert stored["public_id"] == healed["customer"]["public_id"]
        # Another tenant's customer can't be reached by guessing a public_id either way.
        other = await _customer("Ravi", "9876543210", user=OTHER)
        with pytest.raises(HTTPException):
            await customer_context(other["public_id"], user=ADMIN)
    run(go())


def test_links_never_cross_tenants():
    async def go():
        c = await _customer()
        other = await _customer("Ravi", "9876543210", user=OTHER)
        q = await _quote(user=OTHER, customer="Ravi", phone="9876543210")
        assert q["customer_id"] == other["id"] != c["id"]
        with pytest.raises(HTTPException):
            await _quote(user=OTHER, customer_id=c["id"])                   # another company's customer
    run(go())


customer_context = _route("/api/customers/{customer_id}/context")
customer_overview = _route("/api/customers/{customer_id}/overview")
project_context = _route("/api/projects/{project_id}/context")
project_search = _route("/api/projects/search")
customer_duplicates = _route("/api/customers/duplicates")
customer_search = _route("/api/customers/search")


def test_quote_from_project_shows_on_customer_and_project_pages():
    async def go():
        c = await _customer()
        p1 = await _project(c, name="Villa")
        p2 = await _project(c, name="Office")
        q = await _quote(project_id=p1["id"])
        await create_meet(MeetCreate(title="Design review", date=TODAY, project_id=p1["id"]), user=ADMIN)
        cc = await customer_context(c["id"], user=ADMIN)
        assert {x["id"] for x in cc["records"]["projects"]} == {p1["id"], p2["id"]}
        assert [x["id"] for x in cc["records"]["quotes"]] == [q["id"]]
        assert cc["records"]["meets"] and cc["totals"]["quotes"] == 1
        assert any(t["entity"] == "quote" and t["entity_id"] == q["id"] for t in cc["timeline"])
        pc = await project_context(p1["id"], user=ADMIN)
        assert pc["customer"]["id"] == c["id"] and pc["customer"]["code"] == c["code"]
        assert [x["id"] for x in pc["records"]["quotes"]] == [q["id"]]
        pc2 = await project_context(p2["id"], user=ADMIN)
        assert pc2["records"]["quotes"] == [] and pc2["records"]["meets"] == []
        # Cascade: the customer's projects; and a project search finds its customer.
        assert {x["id"] for x in await project_search(customer_id=c["id"], user=ADMIN)} == {p1["id"], p2["id"]}
        found = await project_search(q="Office", user=ADMIN)
        assert found[0]["customer_id"] == c["id"]
    run(go())


def test_context_respects_personal_records_and_tenants():
    async def go():
        c = await _customer()
        p = await _project(c)
        rep = {"id": "u3", "tenant_id": "acme", "name": "Rep", "role": "user", "role_id": "", "username": "rep"}
        other_rep = {**rep, "id": "u4", "name": "Other Rep", "username": "rep2"}
        await create_task(TaskCreate(title="Private reminder", project_id=p["id"]), user=rep)
        mine = await project_context(p["id"], user=rep)
        theirs = await project_context(p["id"], user=other_rep)
        assert len(mine["records"]["tasks"]) == 1
        assert theirs["records"]["tasks"] == []                  # someone else's personal task
        with pytest.raises(HTTPException):
            await customer_context(c["id"], user=OTHER)
        with pytest.raises(HTTPException):
            await project_context(p["id"], user=OTHER)
    run(go())


def test_duplicate_warning_and_search_by_code_email_company():
    async def go():
        c = await create_customer(CustomerCreate(name="Ravi Kumar", phone="9876543210", email="ravi@x.in",
                                                 company="RK Builders"), user=ADMIN)
        d = await customer_duplicates(phone="+91 98765-43210", user=ADMIN)
        assert d[0]["id"] == c["id"] and d[0]["strong"] and "same phone" in d[0]["match"]
        d = await customer_duplicates(name="ravi kumar", user=ADMIN)
        assert d[0]["id"] == c["id"] and not d[0]["strong"]
        assert await customer_duplicates(phone="9876543210", exclude_id=c["id"], user=ADMIN) == []
        assert await customer_duplicates(phone="9876543210", user=OTHER) == []
        for term in (c["code"], "ravi@x", "RK Build", "98765 43210"):
            assert [x["id"] for x in await customer_search(q=term, user=ADMIN)] == [c["id"]], term
    run(go())


def test_quote_numbers_are_assigned_and_unique():
    async def go():
        a = await _quote(customer="A", phone="9000000011")
        b = await _quote(customer="B", phone="9000000012")
        assert a["quote_no"] and b["quote_no"] and a["quote_no"] != b["quote_no"]
        # A typed number is never used: the quotation gets the next one (auto-number).
        c = await _quote(customer="C", phone="9000000013", quote_no=a["quote_no"])
        assert c["quote_no"] not in (a["quote_no"], b["quote_no"])
        # Editing a quotation that keeps its number is fine; changing it is not.
        await update_quote(a["id"], {"quote_no": a["quote_no"], "remarks": "x"}, user=ADMIN)
        for other in (b["quote_no"], "MY-OWN-1"):
            with pytest.raises(HTTPException) as e:
                await update_quote(a["id"], {"quote_no": other}, user=ADMIN)
            assert e.value.status_code == 400
    run(go())


def test_moving_a_quote_to_another_customer_and_project():
    async def go():
        a = await _customer()
        b = await _customer("Asha", "9000000001")
        pa = await _project(a)
        pb = await _project(b)
        q = await _quote(project_id=pa["id"])
        out = await update_quote(q["id"], {"customer_id": b["id"], "project_id": ""}, user=ADMIN)
        assert out["customer_id"] == b["id"] and not out.get("project_id")
        out = await update_quote(q["id"], {"project_id": pb["id"]}, user=ADMIN)
        assert out["project_id"] == pb["id"]
        with pytest.raises(HTTPException):                       # a's project under b's quotation
            await update_quote(q["id"], {"project_id": pa["id"]}, user=ADMIN)
    run(go())


def test_context_money_counts_order_paid_and_timeline_has_loaded_records():
    async def go():
        c = await _customer()
        await server.db.sales.insert_one({"id": "s9", "tenant_id": "acme", "customer_id": c["id"], "sale_no": "MF 9",
                                          "date": "2026-01-05", "value": 100000, "paid": 40000, "stage": "Confirmed"})
        await server.db.payments.insert_one({"id": "p9", "tenant_id": "acme", "customer_id": c["id"], "date": "2026-01-06",
                                             "amount": 5000, "direction": "In"})     # an advance against no order
        cc = await customer_context(c["id"], user=ADMIN)
        assert cc["totals"]["order_value"] == 100000 and cc["totals"]["received"] == 45000
        assert cc["totals"]["pending"] == 55000
        notes = [t.get("note", "") for t in cc["timeline"]]
        assert any("Order MF 9" in n for n in notes) and any("Payment" in n for n in notes)
    run(go())


create_vendor = _route("/api/vendors", "POST")
list_vendors = _route("/api/vendors")
update_project = _route("/api/projects/{project_id}", "PUT")
list_projects = _route("/api/projects")
REP = {"id": "u5", "tenant_id": "acme", "name": "Rep", "role": "user", "role_id": "", "username": "rep5"}


def test_project_partner_applicator_for_map_supplier_otherwise():
    async def go():
        from models import ProjectUpdate, VendorCreate
        app = await create_vendor(VendorCreate(name="Ravi Painters", vendor_type="applicator", division="MAP"), user=ADMIN)
        sup = await create_vendor(VendorCreate(name="Teak House", vendor_type="Supplier"), user=ADMIN)
        assert app["vendor_type"] == "Applicator" and app["code"]
        with pytest.raises(HTTPException):
            await create_vendor(VendorCreate(name="X", vendor_type="Painter"), user=ADMIN)
        c = await _customer()
        pm = await _project(c, division="MAP", partner_id=app["id"])
        assert pm["partner_role"] == "Applicator" and pm["partner_name"] == "Ravi Painters"
        pf = await _project(c, name="Villa 2", partner_id=sup["id"])
        assert pf["partner_role"] == "Supplier" and pf["partner_code"] == sup["code"]
        # Supplier names stay admin/accounting-only; applicators are shown.
        rows = {r["id"]: r for r in await list_projects(user=REP)}
        assert rows[pm["id"]]["partner_name"] == "Ravi Painters"
        assert rows[pf["id"]]["partner_name"] == "" and rows[pf["id"]]["partner_code"] == sup["code"]
        names = {v.get("code"): v.get("name") for v in await list_vendors(user=REP)}
        assert names[app["code"]] == "Ravi Painters" and names[sup["code"]] is None
        out = await update_project(pf["id"], ProjectUpdate(partner_id=""), user=ADMIN)
        assert out["partner_id"] == "" and out["partner_name"] == ""
        with pytest.raises(HTTPException):
            await update_project(pf["id"], ProjectUpdate(partner_id="nope"), user=ADMIN)
    run(go())


def test_vendor_keeps_its_gstin_and_hides_it_with_the_name():
    async def go():
        from models import VendorCreate
        sup = await create_vendor(VendorCreate(name="Heuristic Formulations", vendor_type="Manufacturer", division="MAP",
                                               gstin=" 27aagfh5872h1z3 "), user=ADMIN)
        assert sup["gstin"] == "27AAGFH5872H1Z3"
        row = {v["code"]: v for v in await list_vendors(user=REP)}[sup["code"]]
        assert "gstin" not in row and "name" not in row          # a supplier's GSTIN names it as well
    run(go())


def test_quantity_price_breaks_and_landing_price_permission():
    import lifecycle as lc
    from models import InventoryCreate, QuoteLineCreate
    assert lc.tier_price(1180, [{"min_qty": 10, "price": 1062}, {"min_qty": 5, "price": 1121}], 7) == 1121
    assert lc.tier_price(1180, [{"min_qty": 10, "price": 1062}], 12) == 1062
    assert lc.tier_price(1180, [{"min_qty": 1, "price": 5}, {"min_qty": 0, "price": 1}], 3) == 1180

    async def go():
        create_item = _route("/api/inventory", "POST")
        lookup = _route("/api/inventory/lookup")
        create_line = _route("/api/quote-lines", "POST")
        update_line = _route("/api/quote-lines/{item_id}", "PUT")
        await create_item(InventoryCreate(sku="SOFA-1", name="Sofa", vendor_code="V1", mrp=11800, cost=6000, gst_pct=18, qty=50,
                                          price_tiers=[{"min_qty": 10, "price": 10620}, {"min_qty": "x"}]), user=ADMIN)
        q = await _quote(customer="A", phone="9000000021", tax_pct=18)
        line = await create_line(QuoteLineCreate(quote_id=q["id"], sku="SOFA-1", qty=1, rate=1, price_auto=True), user=ADMIN)
        assert line["rate"] == 11800                       # the MRP as it stands: stock prices are before GST
        line = await update_line(line["id"], {**line, "qty": 12}, user=ADMIN)
        assert line["rate"] == 10620                       # the 10+ break, before GST too
        line = await update_line(line["id"], {**line, "rate": 8500, "price_auto": False}, user=ADMIN)
        assert line["rate"] == 8500                        # typed by hand: stays
        rep = {"id": "u7", "tenant_id": "acme", "name": "Rep", "role": "admin", "username": "rep7"}
        manager = {"id": "u8", "tenant_id": "acme", "name": "Furniture Manager", "role": "user", "role_id": "",
                   "username": "fm", "special_access": ["view_cost"]}      # holds the "Landing prices and cash" set
        floor = {**manager, "id": "u9", "username": "fl", "special_access": [], "can_view_cost": True}   # the old tick alone
        assert (await lookup(q="Sofa", user=manager))[0]["cost"] == 6000
        assert "cost" not in (await lookup(q="Sofa", user=floor))[0]
        assert (await lookup(q="Sofa", user=floor))[0]["price_tiers"] == [{"min_qty": 10.0, "price": 10620.0}]
        assert server._can_see_cost_prices(rep)
    run(go())


def test_starter_flows_switch_on_once_for_a_company_with_none(monkeypatch):
    monkeypatch.setenv("GO_LIVE_SHAREPOINT_TENANT", "acme")
    async def go():
        first = await server.go_live_auto_starter_flows()
        assert len(first["added"]) >= 5
        n = await server.db.flows.count_documents({"tenant_id": "acme"})
        assert n == len(first["added"])
        again = await server.go_live_auto_starter_flows()
        assert "skipped" in again and await server.db.flows.count_documents({"tenant_id": "acme"}) == n
    run(go())


def test_new_user_keeps_team_role_and_access_flags():
    from models import UserCreate
    async def go():
        await server.db.roles.insert_one({"id": "r1", "tenant_id": ADMIN["tenant_id"], "name": "Furniture", "permissions": []})
        u = await server.create_user(UserCreate(username="FM1", name="Furniture Manager", pin="1234", role="user",
                                                team_id="t1", role_id="r1", can_view_cost=True), user=ADMIN)
        stored = await server.db.users.find_one({"id": u["id"]})
        assert (stored["team_id"], stored["role_id"], stored["can_view_cost"], stored["shared_login"]) == ("t1", "r1", True, False)
        # The old personal tick is kept on the account but no longer shows landing prices (Dec 16 2026, audits);
        # it keeps the catalogue work it used to open.
        assert not server._can_see_cost_prices(stored) and server._can_do_catalogue_work(stored)
    run(go())


def test_reminders_list_my_timed_tasks_and_meetings():
    from datetime import date, timedelta
    from models import TaskCreate, MeetCreate
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    me = {"id": "u10", "tenant_id": "acme", "name": "Asha", "role": "user", "role_id": "", "username": "asha"}
    other = {**me, "id": "u11", "name": "Ravi", "username": "ravi"}
    reminders = _route("/api/reminders")

    async def go():
        await create_task(TaskCreate(title="Call Mr Rao", due_date=today, due_time="15:30", remind_minutes=10), user=me)
        await create_task(TaskCreate(title="Untimed", due_date=today), user=me)
        await create_task(TaskCreate(title="Someone else's", due_date=today, due_time="10:00"), user=other)
        await create_task(TaskCreate(title="Done one", due_date=today, due_time="09:00", done=True), user=me)
        await create_meet(MeetCreate(title="Site visit", date=tomorrow, start_time="11:00", end_time="12:00"), user=me)
        await create_meet(MeetCreate(title="Planning", date=today, start_time="2:30 pm", attendees=["Asha"]), user=other)
        r = await reminders(user=me)
        got = {i["title"]: i for i in r["items"]}
        assert set(got) == {"Call Mr Rao", "Untimed", "Site visit", "Planning"}
        assert got["Call Mr Rao"]["at"] == f"{today}T15:30" and got["Call Mr Rao"]["remind_minutes"] == 10
        assert got["Untimed"]["at"] == "" and got["Untimed"]["remind_minutes"] is None
        assert got["Site visit"]["remind_minutes"] == 15 and got["Site visit"]["kind"] == "meeting"
        assert got["Planning"]["time"] == "14:30"                     # attendee; "2:30 pm" read as 14:30
        assert [i["title"] for i in (await reminders(user=other))["items"]] == ["Someone else's", "Planning"] or \
            {i["title"] for i in (await reminders(user=other))["items"]} == {"Someone else's", "Planning"}
    run(go())


def test_master_data_picklists_control_form_values():
    from models import ProjectUpdate, InventoryCreate
    get_lists = _route("/api/picklists")
    put_list = _route("/api/picklists/{key}", "PUT")
    update_project = _route("/api/projects/{project_id}", "PUT")
    create_item = _route("/api/inventory", "POST")

    async def go():
        lists = await get_lists(user=ADMIN)
        assert "Villa" in lists["project_types"]["values"] and not lists["project_types"]["customised"]
        c = await _customer()
        p = await _project(c, project_type="villa")
        assert p["project_type"] == "Villa"                         # matched to the list's spelling
        with pytest.raises(HTTPException) as e:
            await update_project(p["id"], ProjectUpdate(project_type="Spaceship"), user=ADMIN)
        assert e.value.status_code == 400 and "Master Data" in e.value.detail
        out = await put_list("project_types", {"values": ["Villa", " Spaceship ", "villa", ""]}, user=ADMIN)
        assert out["values"] == ["Villa", "Spaceship"] and out["customised"]
        assert (await update_project(p["id"], ProjectUpdate(project_type="Spaceship"), user=ADMIN))["project_type"] == "Spaceship"
        route = next(r for r in server.api.routes if getattr(r, "path", "") == "/api/picklists/{key}")
        assert any(d.call is server.require_admin for d in route.dependant.dependencies)   # admins only
        # Stock categories start from what's in stock; an empty list checks nothing.
        await create_item(InventoryCreate(sku="S1", name="Sofa", vendor_code="V", category="Sofas"), user=ADMIN)
        assert (await get_lists(user=ADMIN))["inventory_categories"]["values"] == ["Sofas"]
        # Other companies keep their own lists.
        assert "Spaceship" not in (await get_lists(user=OTHER))["project_types"]["values"]
    run(go())
