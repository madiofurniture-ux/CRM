"""Email campaigns to architects through Brevo (email_campaigns.py, brevo_client.py, server.py "Email campaigns").
The real route functions on mongomock with Brevo's HTTP faked, as in test_whatsapp_campaigns.py."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import brevo_client  # noqa: E402
import email_campaigns as emc  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Jags Admin", "role": "admin"}
OTHER = {"id": "u9", "tenant_id": "other", "name": "Other admin", "role": "admin"}
STAFF = {"id": "u2", "tenant_id": "acme", "name": "Sales Rep", "role": "sales", "role_id": "r1"}

CAMPAIGN = {"name": "New plaster finishes", "subject": "Three new wall finishes for your projects",
            "preview_text": "Samples at our Kondapur showroom",
            "blocks": [{"type": "heading", "text": "New finishes"},
                       {"type": "text", "text": "We have three new finishes.\n\nVisit us for samples."},
                       {"type": "button", "label": "See the finishes", "url": "https://madio.in/finishes"}]}


# ---------- the rules (pure) ----------

def test_emails_are_checked_and_names_shortened():
    assert emc.normalize_email(" Ravi@Studio.IN ") == "ravi@studio.in"
    assert emc.normalize_email("ravi@studio") == "" and emc.normalize_email("a..b@x.in") == ""
    assert emc.first_name("Ar. Ravi Kumar") == "Ravi"
    assert emc.first_name("PRIYA SHAH") == "Priya"
    assert emc.first_name("") == ""


def test_audience_keeps_partners_with_good_unique_unblocked_emails():
    rows = {"architects": [
        {"id": "a1", "name": "Ravi Kumar", "type": "Architect", "email": "ravi@studio.in", "location": "Kondapur"},
        {"id": "a2", "name": "Ravi again", "type": "Designer", "email": "RAVI@studio.in", "location": "Kondapur"},
        {"id": "a3", "name": "Vendor Co", "type": "Vendor", "email": "sales@vendor.in"},
        {"id": "a4", "name": "No mail", "type": "Builder", "email": ""},
        {"id": "a5", "name": "Bad mail", "type": "Builder", "email": "bad@"},
        {"id": "a6", "name": "Left us", "type": "Architect", "email": "left@x.in"},
        {"id": "a7", "name": "Far away", "type": "Architect", "email": "far@x.in", "location": "Vizag"},
    ], "customers": [{"id": "c1", "name": "A customer", "email": "c@x.in"}]}
    audience = {"sources": ["architects", "customers"], "locations": ["kondapur", "gachibowli"]}
    recips, skipped = emc.shape_recipients(rows, audience, ["LEFT@x.in"], allow_customers=False)
    assert [r["email"] for r in recips] == ["ravi@studio.in"]
    assert recips[0]["first_name"] == "Ravi"
    assert skipped["duplicate"] == 1 and skipped["not_partner"] == 1
    assert skipped["needs_permission"] == 1            # customers need the admin's switch
    # Without a location filter, the no-email / bad / opted-out rows are counted for what they are.
    recips, skipped = emc.shape_recipients(rows, {"sources": ["architects"]}, ["left@x.in"], allow_customers=False)
    assert skipped["no_email"] == 1 and skipped["bad_email"] == 1 and skipped["opted_out"] == 1
    assert {r["email"] for r in recips} == {"ravi@studio.in", "far@x.in"}


def test_private_words_stop_a_campaign():
    blocks = emc.clean_blocks([{"type": "text", "text": "Landing price is 1,200 a sqft"}])
    assert "landing price" in emc.blocked_phrases("Hello", "", blocks)
    assert emc.blocked_phrases("Cash discount this week", "", []) == ["cash"]
    assert emc.blocked_phrases("Our cashback offer", "", []) == []
    assert any("landing price" in p for p in emc.problems({"subject": "Hi", "blocks": blocks}))
    assert emc.problems({**CAMPAIGN, "blocks": emc.clean_blocks(CAMPAIGN["blocks"])}) == []


def test_html_escapes_typed_text_and_only_keeps_https_links():
    blocks = emc.clean_blocks([{"type": "text", "text": "<script>x</script> & more"},
                               {"type": "button", "label": "Go", "url": "javascript:alert(1)"},
                               {"type": "image", "url": "http://plain.in/a.jpg"},
                               {"type": "bogus", "text": "x"}])
    assert [b["type"] for b in blocks] == ["text", "button", "image"]
    assert blocks[1]["url"] == "" and blocks[2]["url"] == ""
    html = emc.render_html({"subject": "s", "blocks": blocks})
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "{{ unsubscribe }}" in html and "contact.FIRSTNAME" in html
    preview = emc.render_html({"subject": "s", "blocks": blocks}, preview_name="Priya")
    assert "Dear Priya," in preview and "{{ unsubscribe }}" not in preview


def test_events_only_move_forward_and_counts_add_up():
    assert emc.apply_event("sent", "delivered") == "delivered"
    assert emc.apply_event("clicked", "opened") is None
    assert emc.apply_event("opened", "unsubscribe") == "unsubscribed"
    assert emc.apply_event("sent", "nonsense") is None
    c = emc.summarize([{"status": "queued"}, {"status": "sent"}, {"status": "clicked"}, {"status": "bounced"}])
    assert c == {**c, "total": 4, "queued": 1, "sent": 3, "opened": 1, "clicked": 1, "delivered": 1, "bounced": 1}
    assert emc.remaining_today(300, 280) == 20 and emc.remaining_today(300, 400) == 0


# ---------- the routes, with Brevo faked ----------

class FakeBrevo:
    def __init__(self):
        self.calls = []
        self.fail = {}
        self.next_id = 100

    def _resp(self, code, body):
        return SimpleNamespace(status_code=code, text=str(body), json=lambda: body)

    def post(self, url, headers=None, json=None, timeout=None, params=None):
        path = url.replace(brevo_client.BASE, "")
        self.calls.append(("POST", path, json, headers))
        for key, code in self.fail.items():
            if key in path:
                return self._resp(code, {"code": "x", "message": "failed on purpose"})
        self.next_id += 1
        if path in ("/contacts/folders", "/contacts/lists", "/emailCampaigns"):
            return self._resp(201, {"id": self.next_id})
        if path == "/contacts":
            return self._resp(201, {"id": self.next_id})
        if path.endswith("/sendNow"):
            return self._resp(204, {})
        if path == "/smtp/email":
            return self._resp(201, {"messageId": "m1"})
        return self._resp(404, {"message": "unknown"})

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append(("GET", url.replace(brevo_client.BASE, ""), params, headers))
        return self._resp(200, {"status": "sent", "statistics": {"globalStats": {
            "sent": 2, "delivered": 2, "uniqueViews": 1, "uniqueClicks": 1, "unsubscriptions": 0,
            "hardBounces": 0, "softBounces": 0, "complaints": 0}}})


@pytest.fixture()
def brevo(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["email_campaign_test"])
    monkeypatch.setenv("BREVO_API_KEY", "xkeysib-test")
    monkeypatch.setenv("BREVO_SENDER_EMAIL", "sales@madio.in")
    monkeypatch.setenv("BREVO_SENDER_NAME", "MADIO")
    monkeypatch.setenv("BREVO_WEBHOOK_SECRET", "hook-secret")
    fake = FakeBrevo()
    monkeypatch.setattr(brevo_client.requests, "post", fake.post)
    monkeypatch.setattr(brevo_client.requests, "get", fake.get)
    started = []
    monkeypatch.setattr(server, "_email_start", lambda t, c: started.append((t, c)))
    fake.started = started
    return fake


async def _seed_architects():
    await server.db.architects.insert_many([
        {"id": "a1", "tenant_id": "acme", "name": "Ravi Kumar", "firm": "Studio R", "type": "Architect",
         "email": "ravi@studio.in", "location": "Kondapur", "landing_price": 999},
        {"id": "a2", "tenant_id": "acme", "name": "Priya Shah", "type": "Designer", "email": "priya@design.in"},
        {"id": "a3", "tenant_id": "acme", "name": "Vendor", "type": "Vendor", "email": "v@vendor.in"},
        {"id": "a4", "tenant_id": "other", "name": "Other co", "type": "Architect", "email": "o@other.in"},
    ])


def test_only_admin_and_promoters_open_it(brevo):
    async def run():
        with pytest.raises(HTTPException) as e:
            await server.email_campaigns_list(user=STAFF)
        assert e.value.status_code == 403
        assert await server.email_campaigns_list(user=ADMIN) == []
    asyncio.run(run())


def test_send_needs_a_yes_and_goes_out_through_brevo(brevo):
    async def run():
        await _seed_architects()
        camp = await server.email_campaign_create(CAMPAIGN, user=ADMIN)
        prev = await server.email_audience_preview({"audience": camp["audience"]}, user=ADMIN)
        assert prev["count"] == 2 and prev["skipped"]["not_partner"] == 1        # the other company's isn't seen
        with pytest.raises(HTTPException):
            await server.email_campaign_send(camp["id"], {}, user=ADMIN)       # no confirm, nothing goes
        with pytest.raises(HTTPException) as e:
            await server.email_campaign_send(camp["id"], {"confirm": True, "expected_count": 5}, user=ADMIN)
        assert e.value.status_code == 409
        assert not [c for c in brevo.calls if c[0] == "POST"]
        got = await server.email_campaign_send(camp["id"], {"confirm": True, "expected_count": 2}, user=ADMIN)
        assert got["status"] == "sending" and brevo.started == [("acme", camp["id"])]
        out = await server._email_run("acme", camp["id"])
        assert out == {"done": True}
        paths = [c[1] for c in brevo.calls]
        assert paths.count("/contacts") == 2 and "/emailCampaigns" in paths
        assert any(p.endswith("/sendNow") for p in paths)
        create = next(c for c in brevo.calls if c[1] == "/emailCampaigns")
        assert create[3]["api-key"] == "xkeysib-test"
        assert create[2]["sender"] == {"name": "MADIO", "email": "sales@madio.in"}
        assert "999" not in create[2]["htmlContent"] and "landing" not in create[2]["htmlContent"].lower()
        contact = next(c for c in brevo.calls if c[1] == "/contacts")
        assert set(contact[2]) == {"email", "listIds", "updateEnabled", "attributes"}    # no blocklist change
        done = await server.email_campaign_get(camp["id"], user=ADMIN)
        assert done["status"] == "sent" and done["counts"]["sent"] == 2
        with pytest.raises(HTTPException):
            await server.email_campaign_update(camp["id"], {"subject": "changed"}, user=ADMIN)
    asyncio.run(run())


def test_daily_limit_splits_a_big_list_over_days(brevo):
    async def run():
        await _seed_architects()
        await server.email_save_settings({"daily_cap": 1}, user=ADMIN)
        camp = await server.email_campaign_create(CAMPAIGN, user=ADMIN)
        await server.email_campaign_send(camp["id"], {"confirm": True}, user=ADMIN)
        assert await server._email_run("acme", camp["id"]) == {"more": 1}
        assert await server._email_run("acme", camp["id"]) == {"waiting": True}
        doc = await server.email_campaign_get(camp["id"], user=ADMIN)
        assert doc["status"] == "sending" and "tomorrow" in doc["waiting_note"]
        assert doc["counts"]["sent"] == 1 and doc["counts"]["queued"] == 1
        # "Tomorrow": yesterday's sends no longer count.
        await server.db.email_campaign_recipients.update_many({}, {"$set": {"sent_on": "2000-01-01"}})
        assert await server._email_run("acme", camp["id"]) == {"done": True}
        doc = await server.email_campaign_get(camp["id"], user=ADMIN)
        assert len(doc["parts"]) == 2 and doc["status"] == "sent"
    asyncio.run(run())


def test_brevo_failure_puts_people_back_in_the_queue(brevo):
    async def run():
        await _seed_architects()
        camp = await server.email_campaign_create(CAMPAIGN, user=ADMIN)
        await server.email_campaign_send(camp["id"], {"confirm": True}, user=ADMIN)
        brevo.fail = {"/emailCampaigns": 400}
        out = await server._email_run("acme", camp["id"])
        assert "failed on purpose" in out["failed"]
        doc = await server.email_campaign_get(camp["id"], user=ADMIN)
        assert doc["status"] == "failed" and doc["counts"]["queued"] == 2 and doc["parts"] == []
        brevo.fail = {}
        await server.email_campaign_retry(camp["id"], user=ADMIN)
        assert await server._email_run("acme", camp["id"]) == {"done": True}
    asyncio.run(run())


def test_events_update_people_and_unsubscribes_block_them(brevo):
    async def run():
        await _seed_architects()
        camp = await server.email_campaign_create(CAMPAIGN, user=ADMIN)
        await server.email_campaign_send(camp["id"], {"confirm": True}, user=ADMIN)
        await server._email_run("acme", camp["id"])
        brevo_id = (await server.email_campaign_get(camp["id"], user=ADMIN))["parts"][0]["brevo_campaign_id"]

        class Req:
            def __init__(self, body):
                self.body = body

            async def json(self):
                return self.body
        with pytest.raises(HTTPException):
            await server.email_brevo_events("wrong", Req({}))
        got = await server.email_brevo_events("hook-secret", Req([
            {"event": "click", "email": "Ravi@studio.in", "camp_id": brevo_id, "URL": "https://madio.in/finishes"},
            {"event": "unsubscribe", "email": "priya@design.in", "camp_id": str(brevo_id)},
            {"event": "opened", "email": "stranger@x.in", "camp_id": brevo_id}]))
        assert got == {"handled": 2}
        doc = await server.email_campaign_get(camp["id"], user=ADMIN)
        by = {r["email"]: r["status"] for r in doc["recipients"]}
        assert by == {"ravi@studio.in": "clicked", "priya@design.in": "unsubscribed"}
        assert doc["counts"]["clicked"] == 1 and doc["counts"]["unsubscribed"] == 1
        assert [o["email"] for o in await server.email_optouts_list(user=ADMIN)] == ["priya@design.in"]
        # The next campaign leaves her out.
        nxt = await server.email_campaign_create(CAMPAIGN, user=ADMIN)
        prev = await server.email_audience_preview({"audience": nxt["audience"]}, user=ADMIN)
        assert prev["count"] == 1 and prev["skipped"]["opted_out"] == 1
    asyncio.run(run())


def test_test_send_goes_to_the_person_and_counts_toward_the_limit(brevo):
    async def run():
        await server.db.users.insert_one({"id": "u1", "tenant_id": "acme", "email": "care@example.in"})
        camp = await server.email_campaign_create(CAMPAIGN, user=ADMIN)
        assert await server.email_campaign_test(camp["id"], None, user=ADMIN) == {"sent_to": "care@example.in"}
        sent = next(c for c in brevo.calls if c[1] == "/smtp/email")[2]
        assert sent["to"] == [{"email": "care@example.in"}] and sent["subject"].startswith("[Test] ")
        assert "Dear Jags," in sent["htmlContent"]
        assert (await server.email_status(user=ADMIN))["sent_today"] == 1
    asyncio.run(run())


def test_nothing_is_sent_while_brevo_is_not_connected(brevo, monkeypatch):
    async def run():
        monkeypatch.delenv("BREVO_API_KEY")
        await _seed_architects()
        camp = await server.email_campaign_create(CAMPAIGN, user=ADMIN)
        assert (await server.email_status(user=ADMIN))["connected"] is False
        with pytest.raises(HTTPException) as e:
            await server.email_campaign_send(camp["id"], {"confirm": True}, user=ADMIN)
        assert "not connected" in e.value.detail
        assert brevo.calls == []
    asyncio.run(run())


def test_private_words_block_the_send(brevo):
    async def run():
        await _seed_architects()
        camp = await server.email_campaign_create(
            {**CAMPAIGN, "blocks": [{"type": "text", "text": "Our landing price is low, pay in cash"}]}, user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await server.email_campaign_send(camp["id"], {"confirm": True}, user=ADMIN)
        assert "landing price" in e.value.detail and "cash" in e.value.detail
    asyncio.run(run())


def test_another_company_cannot_see_or_send_it(brevo):
    async def run():
        camp = await server.email_campaign_create(CAMPAIGN, user=ADMIN)
        with pytest.raises(HTTPException) as e:
            await server.email_campaign_get(camp["id"], user=OTHER)
        assert e.value.status_code == 404
    asyncio.run(run())
