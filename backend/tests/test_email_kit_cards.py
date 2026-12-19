"""Kit cards in email campaigns (docs/EMAIL_CAMPAIGNS.md, "Kit cards"): a Published kit's picture, name and facts
with a button to each architect's own portal link, so Brevo's click report shows who opened which kit. Never a
landing cost, margin or supplier; the picture comes from a signed public address on this server."""
import asyncio
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import brevo_client  # noqa: E402
import email_campaigns as emc  # noqa: E402
from test_architect_studio import OTHER, TENANT, _do  # noqa: E402
from test_architect_studio import world  # noqa: E402,F401
from test_studio_kits import LEAKS, _make, _publish, kits  # noqa: E402,F401
from test_email_campaigns import FakeBrevo  # noqa: E402

STRICT_ROLES = True
MORE_LEAKS = (*LEAKS, "Secret Supplier", "margin", "unit_cost", "cost_amount", "vendor")


def _leaks(text: str) -> list:
    return [x for x in MORE_LEAKS if re.search(r"(?<![\w.])" + re.escape(x) + r"(?![\w])", text)]


class KitBrevo(FakeBrevo):
    def post(self, url, headers=None, json=None, timeout=None, params=None):
        if "/contacts/attributes/" in url:
            self.calls.append(("POST", url.replace(brevo_client.BASE, ""), json, headers))
            return self._resp(201, {})
        return super().post(url, headers=headers, json=json, timeout=timeout, params=params)


@pytest.fixture()
def mail(kits, monkeypatch):
    client, db = kits
    for k, v in {"BREVO_API_KEY": "xkeysib-test", "BREVO_SENDER_EMAIL": "sales@madio.in",
                 "PUBLIC_APP_URL": "https://crm.madio.in", "PUBLIC_API_URL": "https://api.madio.in"}.items():
        monkeypatch.setenv(k, v)
    fake = KitBrevo()
    monkeypatch.setattr(brevo_client.requests, "post", fake.post)
    monkeypatch.setattr(brevo_client.requests, "get", fake.get)
    monkeypatch.setattr(server, "_email_start", lambda t, c: None)
    asyncio.run(db.architects.insert_many([
        {"id": "a1", "tenant_id": TENANT, "name": "Asha Rao", "firm": "Rao Studio", "type": "Architect",
         "email": "asha@rao.in"},
        {"id": "a2", "tenant_id": TENANT, "name": "Vikram Das", "type": "Designer", "email": "vikram@das.in"},
        {"id": "a9", "tenant_id": OTHER, "name": "Other Co Architect", "type": "Architect", "email": "x@other.in"},
    ]))
    k = _make(client)
    _publish(client, k["id"])
    draft = _make(client, name="Still a draft")
    return client, db, fake, k, draft


def _campaign(client, kit_id, **extra):
    body = {"name": "December kits", "subject": "New furniture kits for your flats",
            "blocks": [{"type": "text", "text": "Here are this month's kits."},
                       {"type": "kit", "kit_id": kit_id, "note": "Fits most 2BHK plans.", "show_price": True}],
            "audience": {"sources": ["architects"]}, **extra}
    r = _do(client, "boss", "POST", "/api/email/campaigns", body)
    assert r.status_code == 200, r.text
    return r.json()


# ---------- the rules (pure) ----------

def test_a_kit_card_keeps_only_whitelisted_facts():
    kit = {"id": "k1", "name": "Lotus 3BHK", "flat_type": "3BHK", "range": "Premium", "description": "Teak and cane.",
           "discount_pct": 12, "combo": "Secret Supplier", "kit_price": 400000}
    card = {"price": 525000.0, "pieces": 14, "cost": 300000, "margin_pct": 40}
    view = emc.email_kit(kit, card, "https://api.madio.in/x.jpg")
    assert set(view) == {"id", "code", "name", "flat_type", "range", "description", "pieces", "price", "picture_url"}
    assert view["price"] == 525000 and view["pieces"] == 14
    assert emc.email_kit(kit, card, "javascript:alert(1)")["picture_url"] == ""
    camp = {"blocks": emc.clean_blocks([{"type": "kit", "kit_id": "k1", "show_price": False}])}
    html = emc.render_html(camp, kits={"k1": view})
    assert "{{ contact.MADIO_PORTAL }}?kit=k1" in html and "Lotus 3BHK" in html and "3BHK · Premium range · 14 pieces" in html
    assert "5,25,000" not in html                                  # price only when ticked
    shown = emc.render_html({"blocks": [{**camp["blocks"][0], "show_price": True}]}, kits={"k1": view},
                            preview_name="Asha", portal_link="https://crm.madio.in/sp/stp_x")
    assert "₹5,25,000</b> + GST" in shown and "https://crm.madio.in/sp/stp_x?kit=k1" in shown
    words = re.sub(r'(style|width)="[^"]*"', "", html)              # the email's own CSS says margin
    for leak in ("300000", "400000", "Secret Supplier", "margin", "12"):
        assert leak not in words, leak
    assert emc.inr(12345678) == "₹1,23,45,678"


def test_kit_cards_need_a_kit_architects_only_and_the_crm_address():
    blocks = [{"type": "text", "text": "Hi"}, {"type": "kit", "kit_id": ""}]
    camp = {"subject": "s", "blocks": emc.clean_blocks(blocks), "audience": {"sources": ["architects", "leads"]}}
    found = " ".join(emc.problems(camp, {}, ""))
    assert "Pick the kit" in found and "architects and partners only" in found and "PUBLIC_APP_URL" in found
    camp["blocks"][1]["kit_id"] = "gone"
    camp["audience"] = {"sources": ["architects"]}
    assert emc.problems(camp, {}, "https://crm.madio.in") == ["A kit card's kit isn't published any more; pick another."]
    assert emc.clean_blocks([{"type": "kit", "kit_id": "../x"}])[0]["kit_id"] == ""
    camp["blocks"][1]["note"] = "Ask about the landing price"
    assert any("landing price" in p for p in emc.problems(camp))


# ---------- over the API ----------

def test_the_kit_list_preview_and_problems(mail):
    client, db, _, k, draft = mail
    r = _do(client, "boss", "GET", "/api/email/kits")
    assert r.status_code == 200 and [x["id"] for x in r.json()] == [k["id"]]          # drafts are not offered
    assert _do(client, "rep1", "GET", "/api/email/kits").status_code == 403
    camp = _campaign(client, k["id"])
    assert camp["blocks"][1] == {"type": "kit", "kit_id": k["id"], "label": "Open this kit",
                                 "note": "Fits most 2BHK plans.", "show_price": True}
    got = _do(client, "boss", "GET", f"/api/email/campaigns/{camp['id']}").json()
    assert got["problems"] == []
    prev = _do(client, "boss", "POST", f"/api/email/campaigns/{camp['id']}/preview", {}).json()
    assert prev["problems"] == [] and "2BHK Value" in prev["html"] and "Fits most 2BHK plans." in prev["html"]
    assert "+ GST" in prev["html"] and not _leaks(re.sub(r'style="[^"]*"', "", prev["html"]))
    bad = _campaign(client, draft["id"])
    got = _do(client, "boss", "GET", f"/api/email/campaigns/{bad['id']}").json()
    assert got["problems"] == ["A kit card's kit isn't published any more; pick another."]


def test_sending_makes_missing_portal_links_only_on_a_yes_and_gives_brevo_each_link(mail):
    client, db, fake, k, _ = mail
    existing = _do(client, "boss", "POST", "/api/studio/partner-links", {"architect_id": "a1"}).json()
    camp = _campaign(client, k["id"])
    aud = _do(client, "boss", "POST", "/api/email/audience", {"audience": camp["audience"], "kit_cards": True}).json()
    assert aud["count"] == 2 and aud["portal_links"] == {"have": 1, "missing": 1}
    r = _do(client, "boss", "POST", f"/api/email/campaigns/{camp['id']}/send", {"confirm": True, "expected_count": 2})
    assert r.status_code == 409 and "portal link" in r.text
    assert asyncio.run(db.studio_partner_links.count_documents({})) == 1               # nothing made without the yes
    r = _do(client, "boss", "POST", f"/api/email/campaigns/{camp['id']}/send",
            {"confirm": True, "expected_count": 2, "make_links": True})
    assert r.status_code == 200, r.text
    links = asyncio.run(db.studio_partner_links.find({}, {"_id": 0}).to_list(10))
    made = next(x for x in links if x["architect_id"] == "a2")
    assert made["share_pct"] == 10 and made["tenant_id"] == TENANT and not made["revoked"]
    out = asyncio.run(server._email_run(TENANT, camp["id"]))
    assert out == {"done": True}, out
    assert any(c[1] == "/contacts/attributes/normal/MADIO_PORTAL" for c in fake.calls)
    contacts = {c[2]["email"]: c[2]["attributes"] for c in fake.calls if c[1] == "/contacts"}
    assert contacts["asha@rao.in"]["MADIO_PORTAL"] == f"https://crm.madio.in/sp/{existing['token']}"
    assert contacts["vikram@das.in"]["MADIO_PORTAL"] == f"https://crm.madio.in/sp/{made['token']}"
    html = next(c[2]["htmlContent"] for c in fake.calls if c[1] == "/emailCampaigns")
    assert "{{ contact.MADIO_PORTAL }}?kit=" + k["id"] in html
    pic = re.search(r'src="(https://api\.madio\.in/api/public/email/kit-picture/[^"]+)"', html)
    assert pic, html
    assert not _leaks(re.sub(r'style="[^"]*"', "", html)) and "stp_" not in html                                  # links travel as Brevo attributes
    # The picture's address works without signing in; a changed signature or another company's id doesn't.
    path = pic.group(1).replace("https://api.madio.in", "")
    got = client.get(path)
    assert got.status_code == 200 and got.headers["content-type"] == "image/jpeg" and got.content[:3] == b"\xff\xd8\xff"
    assert client.get(path.replace(".jpg", "0.jpg")).status_code == 404
    assert client.get(path.replace(f"/{TENANT}/", f"/{OTHER}/")).status_code == 404


def test_kit_cards_refuse_customers_and_leads(mail):
    client, _, _, k, _ = mail
    camp = _campaign(client, k["id"], audience={"sources": ["architects", "leads"]})
    r = _do(client, "boss", "POST", f"/api/email/campaigns/{camp['id']}/send",
            {"confirm": True, "make_links": True})
    assert r.status_code == 400 and "architects and partners only" in r.text


def test_without_the_crm_address_kit_cards_wait(mail, monkeypatch):
    client, _, _, k, _ = mail
    monkeypatch.delenv("PUBLIC_APP_URL")
    camp = _campaign(client, k["id"])
    got = _do(client, "boss", "GET", f"/api/email/campaigns/{camp['id']}").json()
    assert any("PUBLIC_APP_URL" in p for p in got["problems"])
