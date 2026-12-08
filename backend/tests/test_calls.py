"""Call log: validation, tenancy, and convert-to-lead (idempotent, dedupes by phone)."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import csv_engine  # noqa: E402
import tenancy  # noqa: E402
from models import CallCreate  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin"}


@pytest.fixture(autouse=True)
def _mongomock_db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["calls_test"])
    monkeypatch.setattr(csv_engine, "db", server.db, raising=False)
    yield


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path}")


create_call = _route("/api/calls", "POST")
list_calls = _route("/api/calls")
update_call = _route("/api/calls/{item_id}", "PUT")


def run(c):
    return asyncio.run(c)


def test_call_validation():
    with pytest.raises(ValidationError):
        CallCreate(phone="")
    with pytest.raises(ValidationError):
        CallCreate(phone="9876543210", outcome="Maybe")
    assert CallCreate(phone="9876543210").call_type == "Cold call"


def test_create_stamps_caller_date_and_tenant_and_refuses_a_made_up_lead():
    async def go():
        with pytest.raises(HTTPException) as e:
            await create_call(CallCreate(phone="98765 43210", name="Suresh", outcome="Interested", lead_id="forged"),
                              user=ADMIN)
        assert e.value.status_code == 400
        out = await create_call(CallCreate(phone="98765 43210", name="Suresh", outcome="Interested"), user=ADMIN)
        assert out["phone"] == "9876543210"
        assert out["by_user"] == "Admin" and out["date"]
        assert out["lead_id"] == ""
        assert out["tenant_id"] == "acme"
        assert await list_calls(user=OTHER) == []
        with pytest.raises(HTTPException):
            await update_call(out["id"], {"outcome": "Callback"}, user=OTHER)
        upd = await update_call(out["id"], {"lead_id": "forged", "outcome": "Callback"}, user=ADMIN)
        assert upd["lead_id"] == "" and upd["outcome"] == "Callback"
    run(go())


def test_convert_creates_a_lead_once_then_links():
    async def go():
        call = await create_call(CallCreate(phone="9876543210", name="Suresh Rao",
                                            outcome="Interested", notes="Wants wardrobes",
                                            callback_date="2026-10-05"), user=ADMIN)
        first = await server.convert_call_to_lead(call["id"], user=ADMIN)
        assert first["created"] is True
        lead = await server.db.leads.find_one({"id": first["lead_id"]}, {"_id": 0})
        assert lead["source"] == "Cold Call" and lead["name"] == "Suresh Rao"
        assert lead["tenant_id"] == "acme" and lead["assigned_to"] == "Admin"
        assert lead["stage_history"][0]["to"] == lead["stage"]

        again = await server.convert_call_to_lead(call["id"], user=ADMIN)
        assert again == {**again, "lead_id": first["lead_id"], "created": False}
        assert await server.db.leads.count_documents({}) == 1

        # A second call to the same number links to the existing lead.
        call2 = await create_call(CallCreate(phone="9876543210", name="Suresh"), user=ADMIN)
        linked = await server.convert_call_to_lead(call2["id"], user=ADMIN)
        assert linked["created"] is False and linked["lead_id"] == first["lead_id"]
        assert await server.db.leads.count_documents({}) == 1
    run(go())


def test_convert_needs_a_name_and_respects_tenancy():
    async def go():
        call = await create_call(CallCreate(phone="9876543211"), user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await server.convert_call_to_lead(call["id"], user=ADMIN)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException) as e:
            await server.convert_call_to_lead(call["id"], user=OTHER)
        assert e.value.status_code == 404
    run(go())


def test_calls_are_a_tenant_collection():
    assert tenancy.scope({}, "calls", ADMIN)["tenant_id"] == "acme"


def test_new_modules_appear_for_tenants_with_a_saved_module_list():
    """A tenant that saved enabled_modules before Calls/Analytics existed must
    see them switched on, and still keep modules it deliberately turned off."""
    saved = [m for m in server.MODULES_BEFORE_SEEN_TRACKING if m != "inventory"] + ["requirements"]
    eff = server.effective_enabled_modules({"enabled_modules": saved})
    assert "calls" in eff and "analytics" in eff
    assert "inventory" not in eff
    assert "requirements" not in eff
    # Once the tenant saves with seen_modules recorded, switching Calls off sticks.
    eff2 = server.effective_enabled_modules({
        "enabled_modules": [m for m in server.ALL_MODULE_IDS if m != "calls"],
        "seen_modules": list(server.ALL_MODULE_IDS)})
    assert "calls" not in eff2
    assert server.effective_enabled_modules({}) == list(server.ALL_MODULE_IDS)


def test_saving_modules_drops_retired_ids_instead_of_failing():
    async def go():
        await server.db.tenants.insert_one({"id": "acme", "name": "Acme"})
        out = await server.tenant_update_config(
            {"enabled_modules": ["leads", "requirements", "configurator", "calls"]}, user=ADMIN)
        assert out["enabled_modules"] == ["leads", "calls"]
    run(go())


# ---- Calls on the deal (docs/ANALYTICS_AND_CALLS.md "Calls on the deal") ----

async def _seed(coll, doc, user=ADMIN):
    await server.db[coll].insert_one(dict(tenancy.stamp(dict(doc), coll, user)))


def test_a_call_on_the_number_links_its_open_lead_walk_in_and_only_quotation():
    async def go():
        await _seed("visitors", {"id": "v1", "name": "ZZ Deal", "phone": "9000000031", "date": "2026-11-01"})
        await _seed("leads", {"id": "l1", "name": "ZZ Deal", "phone": "9000000031", "stage": "New",
                              "visitor_id": "v1", "created_at": "2026-11-01T10:00:00+00:00"})
        await _seed("quotes", {"id": "q1", "lead_id": "l1", "quote_no": "AF-2611-901"})
        out = await create_call(CallCreate(phone="90000 00031", name="ZZ Deal", call_type="Follow-up",
                                           outcome="Interested"), user=ADMIN)
        assert (out["lead_id"], out["quote_id"], out["visitor_id"]) == ("l1", "q1", "v1")
        # A second quotation on the lead: which one was the call about? Not guessed.
        await _seed("quotes", {"id": "q2", "lead_id": "l1", "quote_no": "AF-2611-902"})
        out = await create_call(CallCreate(phone="9000000031", name="ZZ Deal"), user=ADMIN)
        assert out["lead_id"] == "l1" and out["quote_id"] == ""
    run(go())


def test_a_call_logged_on_a_quotation_carries_it_and_its_lead():
    async def go():
        await _seed("leads", {"id": "l2", "name": "ZZ Q", "phone": "9000000032", "stage": "Won"})
        await _seed("quotes", {"id": "q3", "lead_id": "l2", "quote_no": "AF-2611-903", "customer_id": ""})
        out = await create_call(CallCreate(phone="9000000032", name="ZZ Q", quote_id="q3"), user=ADMIN)
        assert out["quote_id"] == "q3" and out["lead_id"] == "l2"
    run(go())


def test_closed_leads_architects_and_other_companies_are_never_linked():
    async def go():
        await _seed("leads", {"id": "l3", "name": "ZZ Closed", "phone": "9000000033", "stage": "Lost"})
        await _seed("visitors", {"id": "v3", "name": "ZZ Ar", "phone": "9000000033", "visit_kind": "architect"})
        await _seed("leads", {"id": "lx", "name": "ZZ Theirs", "phone": "9000000034", "stage": "New"}, user=OTHER)
        a = await create_call(CallCreate(phone="9000000033", name="ZZ Closed"), user=ADMIN)
        assert (a["lead_id"], a["visitor_id"]) == ("", "")
        b = await create_call(CallCreate(phone="9000000034", name="ZZ Mine"), user=ADMIN)
        assert b["lead_id"] == ""
        with pytest.raises(HTTPException):
            await create_call(CallCreate(phone="9000000034", name="ZZ Mine", lead_id="lx"), user=ADMIN)
    run(go())


def test_links_are_kept_on_edit():
    async def go():
        await _seed("leads", {"id": "l4", "name": "ZZ Keep", "phone": "9000000035", "stage": "New"})
        out = await create_call(CallCreate(phone="9000000035", name="ZZ Keep"), user=ADMIN)
        upd = await update_call(out["id"], {"lead_id": "", "quote_id": "x", "outcome": "Callback"}, user=ADMIN)
        assert upd["lead_id"] == "l4" and upd["quote_id"] == ""
    run(go())


# ---- Log a call: who is this number (GET /calls/lookup) ----

call_lookup = _route("/api/calls/lookup")


def test_lookup_fills_the_person_and_shows_what_the_call_links_to():
    async def go():
        await _seed("customers", {"id": "c1", "name": "ZZ Known", "phone": "9000000041", "code": "C-9001"})
        await _seed("visitors", {"id": "v1", "name": "ZZ Known", "phone": "9000000041", "date": "2026-11-20",
                                 "location": "Kondapur", "divisions": ["Furniture", "MAP"], "division": "Furniture"})
        await _seed("leads", {"id": "l1", "name": "ZZ Known", "phone": "9000000041", "stage": "New",
                              "created_at": "2026-11-20T10:00:00+00:00", "customer_id": "c1"})
        await _seed("quotes", {"id": "q1", "lead_id": "l1", "quote_no": "AF-2611-911", "stage": "Quoted"})
        out = await call_lookup(phone="+91 90000 00041", user=ADMIN)
        assert out["person"]["name"] == "ZZ Known" and out["person"]["customer_id"] == "c1"
        assert out["person"]["location"] == "Kondapur"
        assert (out["lead"]["id"], out["quote"]["quote_no"], out["visitor"]["id"]) == ("l1", "AF-2611-911", "v1")
        # Writes nothing.
        assert await server.db.calls.count_documents({}) == 0
    run(go())


def test_lookup_is_empty_for_an_unknown_or_short_number_and_other_companies():
    async def go():
        await _seed("leads", {"id": "lx", "name": "ZZ Theirs", "phone": "9000000042", "stage": "New"}, user=OTHER)
        empty = {"person": None, "lead": None, "quote": None, "visitor": None}
        assert await call_lookup(phone="90000", user=ADMIN) == empty
        assert await call_lookup(phone="9000000042", user=ADMIN) == empty
    run(go())


# ---- Follow-up from the call (docs/ANALYTICS_AND_CALLS.md "Follow-up from the call") ----

def test_follow_up_on_a_lead_moves_its_follow_up_task():
    async def go():
        await _seed("leads", {"id": "l5", "name": "ZZ Lead FU", "phone": "9000000051", "stage": "New",
                              "assigned_to": "Admin"})
        out = await create_call(CallCreate(phone="9000000051", name="ZZ Lead FU", outcome="Interested",
                                           follow_up_date="2026-12-10"), user=ADMIN)
        lead = await server.db.leads.find_one({"id": "l5"})
        assert lead["follow_up_date"] == "2026-12-10"
        task = await server.db.tasks.find_one({"ref": "l5", "ref_type": "lead", "category": "Follow-up"})
        assert task["due_date"] == "2026-12-10" and not task["done"]
        saved = await server.db.calls.find_one({"id": out["id"]})
        assert saved["task_id"] == task["id"]
        assert await server.db.tasks.count_documents({}) == 1
    run(go())


def test_follow_up_without_a_lead_makes_a_call_back_task_for_the_caller():
    async def go():
        out = await create_call(CallCreate(phone="9000000052", name="ZZ Cold", outcome="Callback",
                                           follow_up_date="2026-12-08", notes="Wants a quotation"), user=ADMIN)
        assert out["callback_date"] == "2026-12-08"
        task = await server.db.tasks.find_one({"title": "Call back ZZ Cold"})
        assert task["due_date"] == "2026-12-08" and task["assigned_to"] == out["by_user"]
        assert task["tenant_id"] == ADMIN["tenant_id"] and "Wants a quotation" in task["notes"]
        assert (await server.db.calls.find_one({"id": out["id"]}))["task_id"] == task["id"]
        # Editing the call never makes a second task.
        await update_call(out["id"], {"notes": "edited", "follow_up_date": "2026-12-20"}, user=ADMIN)
        assert await server.db.tasks.count_documents({}) == 1
    run(go())


def test_no_follow_up_no_task_and_old_callback_date_still_books_one():
    async def go():
        await create_call(CallCreate(phone="9000000053", name="ZZ None", outcome="Not interested"), user=ADMIN)
        assert await server.db.tasks.count_documents({}) == 0
        out = await create_call(CallCreate(phone="9000000054", name="ZZ Old", outcome="Callback",
                                           callback_date="2026-12-09"), user=ADMIN)
        assert out["follow_up_date"] == "2026-12-09"
        assert await server.db.tasks.count_documents({"due_date": "2026-12-09"}) == 1
    run(go())
