"""Architect portal over HTTP (docs/STUDIO_PORTAL.md): a staff member makes a link for an architect; the architect sees
Published kits with selling prices, downloads pictures, and shares a kit with a client; the client's enquiry becomes a
lead with the architect as its Reference. Nothing an outsider reads holds landing cost, margin or supplier."""
import asyncio
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402
import studio_portal as sp  # noqa: E402
from test_architect_studio import OTHER, TENANT, _do, grant  # noqa: E402
from test_studio_kits import LEAKS, SLOTS, _make, _publish, kits  # noqa: E402,F401
from test_architect_studio import world  # noqa: E402,F401

STRICT_ROLES = True
MORE_LEAKS = (*LEAKS, "Secret Supplier", "margin", "unit_cost", "cost_amount", "vendor")


def _leaks(text: str) -> list:
    return [x for x in MORE_LEAKS if re.search(r"(?<![\w.])" + re.escape(x) + r"(?![\w])", text)]


@pytest.fixture()
def portal(kits):
    client, db = kits
    asyncio.run(db.architects.insert_many([
        {"id": "a1", "tenant_id": TENANT, "name": "Asha Rao", "firm": "Rao Studio", "phone": "9800000001"},
        {"id": "a9", "tenant_id": OTHER, "name": "Other Co Architect"},
    ]))
    asyncio.run(db.roles.insert_one({"id": "r-arch", "tenant_id": TENANT, "name": "Architects",
                                     "permissions": [grant("architects", "view")]}))
    asyncio.run(db.users.update_one({"id": "lo"}, {"$set": {"role_id": "r-arch"}}))
    k = _make(client)
    _publish(client, k["id"])
    draft = _make(client, name="Still a draft")
    return client, db, k, draft


def _link(client, **body):
    r = _do(client, "boss", "POST", "/api/studio/partner-links", {"architect_id": "a1", **body})
    assert r.status_code == 200, r.text
    return r.json()


def test_staff_make_list_and_switch_off_links(portal):
    client, db, _, _ = portal
    link = _link(client)
    assert link["token"].startswith("stp_") and link["path"] == f"/sp/{link['token']}" and link["state"] == "active"
    assert link["share_pct"] == 10 and link["architect_name"] == "Asha Rao"
    assert _do(client, "boss", "POST", "/api/studio/partner-links", {"architect_id": "a9"}).status_code == 400   # other company
    assert _do(client, "boss", "POST", "/api/studio/partner-links", {"architect_id": "a1", "share_pct": 45}).status_code == 400
    assert _do(client, "boss", "POST", "/api/studio/partner-links", {"architect_id": "a1", "days": 0}).status_code == 400
    # architects view may list, not make; no architects grant: nothing
    assert _do(client, "leadsonly", "GET", "/api/studio/partner-links").status_code == 200
    assert _do(client, "leadsonly", "POST", "/api/studio/partner-links", {"architect_id": "a1"}).status_code == 403
    for who in ("rep1", "viewer", "stockonly", "outsider"):
        r = _do(client, who, "GET", "/api/studio/partner-links")
        assert r.status_code == 403 or not r.json()["links"], who
    assert _do(client, "outsider", "DELETE", f"/api/studio/partner-links/{link['id']}").status_code == 404
    off = _do(client, "boss", "DELETE", f"/api/studio/partner-links/{link['id']}")
    assert off.status_code == 200 and off.json()["state"] == "revoked"
    assert client.get(f"/api/public/studio/{link['token']}").status_code == 404


def test_the_architect_sees_published_kits_with_selling_prices_only(portal):
    client, db, k, draft = portal
    link = _link(client)
    r = client.get(f"/api/public/studio/{link['token']}")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["architect"]["name"] == "Asha Rao" and d["share_pct"] == 10
    assert [x["id"] for x in d["kits"]] == [k["id"]]                    # the draft is not offered
    assert d["kits"][0]["price"] == k["card"]["price"] and d["kits"][0]["cover"]
    assert not _leaks(r.text)
    one = client.get(f"/api/public/studio/{link['token']}/kits/{k['id']}")
    assert one.status_code == 200, one.text
    kv = one.json()
    assert kv["card"]["price"] == k["card"]["price"] and set(kv["products"]) == {"MV-0001", "ST-1", "MV-0005"}
    assert kv["products"]["MV-0001"]["pictures"] == 2 and not _leaks(one.text)
    sofa = next(s for s in kv["slots"] if s["label"] == "Sofa")
    swapped = client.get(f"/api/public/studio/{link['token']}/kits/{k['id']}",
                         params={"selections": '{"%s": "MV-0001"}' % sofa["id"]})
    assert swapped.status_code == 200 and swapped.json()["card"]["price"] != kv["card"]["price"]
    assert client.get(f"/api/public/studio/{link['token']}/kits/{draft['id']}").status_code == 404
    assert db is not None and asyncio.run(db.studio_partner_links.find_one({"id": link["id"]}))["views"] == 1


def test_pictures_and_pdf_download(portal):
    client, db, k, _ = portal
    link = _link(client)
    base = f"/api/public/studio/{link['token']}/kits/{k['id']}"
    pic = client.get(f"{base}/pictures/MV-0001/0")
    assert pic.status_code == 200 and pic.headers["content-type"] == "image/png" and pic.content[:4] == b"\x89PNG"
    assert "attachment" in pic.headers["content-disposition"]
    assert client.get(f"{base}/pictures/MV-0001/5").status_code == 404
    assert client.get(f"{base}/pictures/MV-0002/0").status_code == 404          # not in this kit
    assert client.get(f"{base}/pictures/MV-0005/0").status_code == 404          # a broken picture is not served
    pdf = client.get(f"{base}/pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert b"12345" not in pdf.content
    assert asyncio.run(db.studio_partner_links.find_one({"id": link["id"]}))["downloads"] == 1


def test_bad_and_foreign_tokens(portal):
    client, db, k, _ = portal
    for bad in ("nope", "stp_short", "stc_" + "x" * 30, "stp_" + "x" * 30):
        assert client.get(f"/api/public/studio/{bad}").status_code == 404, bad
    link = _link(client)
    asyncio.run(db.studio_partner_links.update_one({"id": link["id"]}, {"$set": {"expires_at": "2020-01-01T00:00:00+00:00"}}))
    assert client.get(f"/api/public/studio/{link['token']}").status_code == 410


def test_the_client_link_and_the_enquiry_make_one_lead_for_the_architect(portal):
    client, db, k, draft = portal
    link = _link(client, share_pct=10)
    tok = link["token"]
    assert client.post(f"/api/public/studio/{tok}/client-links", json={"kit_id": k["id"]}).status_code == 400
    assert client.post(f"/api/public/studio/{tok}/client-links",
                       json={"kit_id": draft["id"], "client_name": "Ravi"}).status_code == 404
    made = client.post(f"/api/public/studio/{tok}/client-links", json={"kit_id": k["id"], "client_name": "Ravi Kumar"})
    assert made.status_code == 200, made.text
    ct = made.json()["token"]
    assert ct.startswith("stc_") and made.json()["path"] == f"/sc/{ct}"
    page = client.get(f"/api/public/studio-client/{ct}")
    assert page.status_code == 200, page.text
    pg = page.json()
    assert pg["client_name"] == "Ravi Kumar" and pg["architect"]["name"] == "Asha Rao" and pg["asked"] is False
    assert pg["kit"]["card"]["price"] == k["card"]["price"]
    assert "share_pct" not in page.text and not _leaks(page.text)          # the client never sees the architect's share
    assert client.get(f"/api/public/studio-client/{ct}/pdf").content[:4] == b"%PDF"
    assert client.post(f"/api/public/studio-client/{ct}/enquiry", json={"name": "Ravi", "phone": "123"}).status_code == 400
    ask = client.post(f"/api/public/studio-client/{ct}/enquiry",
                      json={"name": "Ravi Kumar", "phone": "+91 98765 43210", "note": "Need it by March"})
    assert ask.status_code == 200 and ask.json() == {"ok": True, "again": False}
    leads = asyncio.run(db.leads.find({"tenant_id": TENANT}, {"_id": 0}).to_list(10))
    assert len(leads) == 1
    lead = leads[0]
    assert lead["source"] == "Architect" and lead["architect_id"] == "a1" and lead["reference_id"] == "a1"
    assert lead["reference_type"] == "architect" and lead["phone"].endswith("9876543210") and lead["assigned_to"] == "Boss"
    assert lead["studio_referral_pct"] == 10 and "Need it by March" in lead["remarks"]
    again = client.post(f"/api/public/studio-client/{ct}/enquiry", json={"name": "Ravi Kumar", "phone": "9876543210"})
    assert again.json()["again"] is True
    assert asyncio.run(db.leads.count_documents({"tenant_id": TENANT})) == 1
    assert client.get(f"/api/public/studio-client/{ct}").json()["asked"] is True
    row = asyncio.run(db.studio_partner_links.find_one({"id": link["id"]}))
    assert row["client_links"] == 1 and row["enquiries"] == 1
    # switching off the architect's link stops the client's link too
    _do(client, "boss", "DELETE", f"/api/studio/partner-links/{link['id']}")
    assert client.get(f"/api/public/studio-client/{ct}").status_code == 410
    assert client.post(f"/api/public/studio-client/{ct}/enquiry", json={"name": "X", "phone": "9876543210"}).status_code == 410


def test_a_second_client_on_a_number_with_an_open_lead_adds_a_note(portal):
    client, db, k, _ = portal
    tok = _link(client)["token"]
    ct1 = client.post(f"/api/public/studio/{tok}/client-links", json={"kit_id": k["id"], "client_name": "A"}).json()["token"]
    ct2 = client.post(f"/api/public/studio/{tok}/client-links", json={"kit_id": k["id"], "client_name": "B"}).json()["token"]
    client.post(f"/api/public/studio-client/{ct1}/enquiry", json={"name": "A", "phone": "9876500000"})
    r = client.post(f"/api/public/studio-client/{ct2}/enquiry", json={"name": "A", "phone": "9876500000"})
    assert r.status_code == 200
    leads = asyncio.run(db.leads.find({"tenant_id": TENANT}, {"_id": 0}).to_list(10))
    assert len(leads) == 1 and len(leads[0]["log"]) >= 2


def test_an_open_lead_in_another_division_does_not_take_the_furniture_enquiry(portal):
    client, db, k, _ = portal
    asyncio.run(db.leads.insert_one({"id": "dw1", "tenant_id": TENANT, "name": "A", "phone": "9876511111",
                                     "stage": "New", "division": "Doors & Windows", "divisions": ["Doors & Windows"],
                                     "created_at": "2026-12-01T00:00:00+00:00", "log": []}))
    tok = _link(client)["token"]
    ct = client.post(f"/api/public/studio/{tok}/client-links", json={"kit_id": k["id"], "client_name": "A"}).json()["token"]
    assert client.post(f"/api/public/studio-client/{ct}/enquiry", json={"name": "A", "phone": "9876511111"}).json() \
        == {"ok": True, "again": False}
    mine = asyncio.run(db.leads.find_one({"tenant_id": TENANT, "source": "Architect"}, {"_id": 0}))
    assert mine and mine["division"] == "Furniture" and mine["architect_id"] == "a1"
    assert asyncio.run(db.leads.find_one({"id": "dw1"}))["log"] == []


def test_an_enquiry_left_half_saved_is_taken_again_and_a_failure_gives_the_claim_back(portal, monkeypatch):
    client, db, k, _ = portal
    tok = _link(client)["token"]
    ct = client.post(f"/api/public/studio/{tok}/client-links", json={"kit_id": k["id"], "client_name": "A"}).json()["token"]
    # a claim made a moment ago is the same enquiry being saved: no second lead
    asyncio.run(db.studio_client_links.update_one({"token": ct}, {"$set": {"lead_id": "pending",
                                                                       "claimed_at": server.now_iso()}}))
    assert client.post(f"/api/public/studio-client/{ct}/enquiry", json={"name": "A", "phone": "9876522222"}).json()["again"]
    assert client.get(f"/api/public/studio-client/{ct}").json()["asked"] is False
    # a claim left by a request that died is taken again
    asyncio.run(db.studio_client_links.update_one({"token": ct}, {"$set": {"claimed_at": "2026-01-01T00:00:00+00:00"}}))

    async def boom(*a, **kw):
        raise RuntimeError("database went away")
    real = server._portal_enquiry_save
    monkeypatch.setattr(server, "_portal_enquiry_save", boom)
    with pytest.raises(RuntimeError):
        client.post(f"/api/public/studio-client/{ct}/enquiry", json={"name": "A", "phone": "9876522222"})
    assert asyncio.run(db.studio_client_links.find_one({"token": ct}))["lead_id"] == ""      # the claim is given back
    monkeypatch.setattr(server, "_portal_enquiry_save", real)
    ok = client.post(f"/api/public/studio-client/{ct}/enquiry", json={"name": "A", "phone": "9876522222"})
    assert ok.json() == {"ok": True, "again": False}
    assert asyncio.run(db.leads.count_documents({"tenant_id": TENANT, "source": "Architect"})) == 1


def test_the_client_link_cap(portal, monkeypatch):
    client, _, k, _ = portal
    monkeypatch.setattr(sp, "CLIENT_LINKS_MAX", 1)
    tok = _link(client)["token"]
    assert client.post(f"/api/public/studio/{tok}/client-links", json={"kit_id": k["id"], "client_name": "A"}).status_code == 200
    assert client.post(f"/api/public/studio/{tok}/client-links", json={"kit_id": k["id"], "client_name": "B"}).status_code == 429


def test_pure_rules():
    assert sp.clean_phone("098765 43210") == "9876543210" and sp.clean_phone("919876543210") == "9876543210"
    with pytest.raises(sp.PortalError):
        sp.clean_phone("5876543210")
    assert sp.link_state(None) == "missing" and sp.link_state({"expires_at": "junk"}) == "expired"
    assert sp.link_state({"revoked": True, "expires_at": "2999-01-01T00:00:00+00:00"}) == "revoked"
    card = {"rows": [{"sku": "A", "unit_cost": 5, "cost_amount": 5, "name": "x"}], "margin": {"cost": 5}, "price": 9,
            "band": {"min": 1, "max": 2, "status": "above", "secret": 1}}
    pub = sp.public_card(card)
    assert "margin" not in pub and "unit_cost" not in pub["rows"][0] and "secret" not in pub["band"]
    with pytest.raises(sp.PortalError):
        sp.picture_bytes("http://example.com/a.jpg")
    assert TestClient is not None and server is not None
