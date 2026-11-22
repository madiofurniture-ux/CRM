"""Website leads (docs/WEBSITE_LEADS.md): key issue / revoke, the public intake, dedupe onto an open lead,
resend idempotency, tenant isolation, and the pure payload cleaning."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import website_leads as wl  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "Globex", "role": "admin"}
STAFF = {"id": "u2", "tenant_id": "acme", "name": "Sales", "role": "user"}


@pytest.fixture(autouse=True)
def _mongomock_db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["website_leads_test"])
    server._WEBSITE_LEAD_RATE.clear()
    yield


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path}")


key_create = _route("/api/leads/website-key", "POST")
key_status = _route("/api/leads/website-key")
key_revoke = _route("/api/leads/website-key", "DELETE")
intake = _route("/api/public/website-leads", "POST")


def run(c):
    return asyncio.run(c)


ENQUIRY = {
    "name": "Ravi Kumar", "phone": "98765 43210", "location": "Kokapet, Hyderabad", "division": "Doors & Windows",
    "interest": "Sliding Windows & Doors", "project_stage": "Under construction", "form": "ads-landing hero",
    "page": "/lp/doors-windows", "email": "ravi@example.com",
    "tracking": {"utm_source": "google", "utm_campaign": "Hyd_DW_Search", "gclid": "abc", "evil": "x"},
    "submission_id": "sub-1",
}


def test_only_admin_manages_the_key():
    with pytest.raises(HTTPException) as e:
        run(key_create(user=STAFF))
    assert e.value.status_code == 403


def test_intake_creates_a_website_lead_in_the_keys_company():
    async def go():
        key = (await key_create(user=ADMIN))["key"]
        assert key.startswith("mwl_")
        out = await intake(dict(ENQUIRY), x_website_key=key)
        assert out["created"] is True
        lead = await server.db.leads.find_one({"id": out["lead_id"]}, {"_id": 0})
        assert lead["tenant_id"] == "acme"
        assert lead["source"] == "Website"
        assert lead["phone"] == "9876543210"
        assert lead["division"] == "D&W" and lead["divisions"] == ["D&W"]
        assert lead["reference"] == "Google: Hyd_DW_Search"
        assert "Sliding Windows & Doors" in lead["requirement"]
        assert lead["email"] == "ravi@example.com"
        assert "gclid: abc" in lead["remarks"] and "evil" not in lead["remarks"]
        status = await key_status(user=ADMIN)
        assert status["key"]["last_used_at"] and "key_hash" not in status["key"]
        assert status["recent"][0]["lead_id"] == out["lead_id"]
        # Another company sees nothing.
        assert (await key_status(user=OTHER))["recent"] == []
    run(go())


def test_resend_of_the_same_submission_writes_nothing():
    async def go():
        key = (await key_create(user=ADMIN))["key"]
        first = await intake(dict(ENQUIRY), x_website_key=key)
        again = await intake(dict(ENQUIRY), x_website_key=key)
        assert again["lead_id"] == first["lead_id"] and again["duplicate_submission"] is True
        assert await server.db.leads.count_documents({}) == 1
    run(go())


def test_open_lead_on_the_same_number_gets_a_note_not_a_duplicate():
    async def go():
        key = (await key_create(user=ADMIN))["key"]
        first = await intake(dict(ENQUIRY), x_website_key=key)
        second = await intake({**ENQUIRY, "submission_id": "sub-2", "interest": "Casement Windows"}, x_website_key=key)
        assert second == {"lead_id": first["lead_id"], "created": False}
        assert await server.db.leads.count_documents({}) == 1
        lead = await server.db.leads.find_one({"id": first["lead_id"]}, {"_id": 0})
        assert any("Casement Windows" in e["text"] for e in lead["log"])
        # A different division is a different enquiry.
        third = await intake({**ENQUIRY, "submission_id": "sub-3", "division": "Furniture"}, x_website_key=key)
        assert third["created"] is True
    run(go())


def test_bad_revoked_or_missing_key_is_refused():
    async def go():
        for bad in ("", "nope", "mwl_wrong"):
            with pytest.raises(HTTPException) as e:
                await intake(dict(ENQUIRY), x_website_key=bad)
            assert e.value.status_code == 401
        old = (await key_create(user=ADMIN))["key"]
        new = (await key_create(user=ADMIN))["key"]          # issuing a new key revokes the old one
        with pytest.raises(HTTPException):
            await intake(dict(ENQUIRY), x_website_key=old)
        assert (await intake(dict(ENQUIRY), x_website_key=new))["created"]
        await key_revoke(user=ADMIN)
        with pytest.raises(HTTPException):
            await intake({**ENQUIRY, "submission_id": "x"}, x_website_key=new)
    run(go())


def test_missing_name_or_bad_phone_is_422():
    async def go():
        key = (await key_create(user=ADMIN))["key"]
        for payload in ({**ENQUIRY, "name": ""}, {**ENQUIRY, "phone": ""}, {**ENQUIRY, "phone": "12345"}):
            with pytest.raises(HTTPException) as e:
                await intake(payload, x_website_key=key)
            assert e.value.status_code == 422
        assert await server.db.leads.count_documents({}) == 0
    run(go())


def test_bad_email_never_loses_the_enquiry():
    async def go():
        key = (await key_create(user=ADMIN))["key"]
        out = await intake({**ENQUIRY, "email": "not-an-email"}, x_website_key=key)
        lead = await server.db.leads.find_one({"id": out["lead_id"]}, {"_id": 0})
        assert lead["email"] == "" and "not-an-email" in lead["remarks"]
    run(go())


def test_rate_limit_per_key():
    async def go():
        key = (await key_create(user=ADMIN))["key"]
        rec = await server._website_key_record(key)
        server._WEBSITE_LEAD_RATE[rec["id"]] = [server._time.time()] * wl.RATE_LIMIT
        with pytest.raises(HTTPException) as e:
            await intake(dict(ENQUIRY), x_website_key=key)
        assert e.value.status_code == 429
    run(go())


def test_clean_and_reference():
    c = wl.clean({"name": "  A\x00 B ", "phone": "+91 98765 43210", "x": "dropped", "message": "m" * 9000,
                  "tracking": "not a dict"})
    assert c["name"] == "A B" and "x" not in c and len(c["message"]) == 4000 and c["tracking"] == {}
    assert c["phone_country_code"] == "+91" and c["division"] == ""
    assert wl.division_of("MAP") == "MAP" and wl.division_of("doors-windows") == "D&W"
    assert wl.reference({"tracking": {"gclid": "x"}}) == "Google Ads"
    assert wl.reference({"form": "contact"}) == "Website: contact"
    with pytest.raises(wl.WebsiteLeadError):
        wl.clean(["not", "a", "dict"])
