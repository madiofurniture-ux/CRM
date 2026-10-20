"""Two companies under one roof (MADIO and Lucente Kitchens): separate data, linked accounts, the company switcher,
and Lucente's own quotation format. HTTP-level, real app, in-memory database, synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402

MADIO = server.DEFAULT_TENANT
NOW = "2026-10-01T00:00:00+00:00"


def _user(uid, username, tenant, role="admin", **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333", "pages": None, "created_at": NOW, **extra}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["linked_companies"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_many([_user("own", "owner", MADIO), _user("pm", "promoter.madio", MADIO),
                                      _user("rcp", "reception", MADIO, shared_login=True)]))
    client = TestClient(server.app)
    r = call(client, "own", "POST", "/tenants", {"name": "Lucente Kitchens", "slug": "lucente", "admin_username": "lucente-admin",
                                                 "admin_pin": "4821", "display_name": "Lucente Kitchens",
                                                 "primary_color": "#2B2B2B", "secondary_color": "#C9A55C",
                                                 "divisions": [{"name": "Lucente Kitchens", "slug": "Kitchens"},
                                                               {"name": "Lucente Wardrobes", "slug": "Wardrobes"}]})
    assert r.status_code == 200, r.text
    asyncio.run(db.users.insert_one(_user("pl", "promoter.lucente", "lucente")))
    return client, db


def token(uid):
    u = {"own": "owner", "pm": "promoter.madio", "pl": "promoter.lucente", "rcp": "reception"}.get(uid, uid)
    return auth.create_token(uid, u, "admin")


def call(client, who, method, path, body=None, tok=None):
    h = {"Authorization": "Bearer " + (tok or token(who))}
    return client.request(method, f"/api{path}", headers=h, **({"json": body} if body is not None else {}))


def test_onboarding_sets_branding_and_divisions(world):
    client, db = world
    lu_admin = asyncio.run(db.users.find_one({"username": "lucente-admin"}))
    me = call(client, None, "GET", "/tenants/me", tok=auth.create_token(lu_admin["id"], "lucente-admin", "admin")).json()
    assert (me["id"], me["display_name"], me["primary_color"]) == ("lucente", "Lucente Kitchens", "#2B2B2B")
    prof = call(client, None, "GET", "/settings/business-profile", tok=auth.create_token(lu_admin["id"], "lucente-admin", "admin")).json()
    assert [d["slug"] for d in prof["divisions"]] == ["Kitchens", "Wardrobes"]


def test_only_the_platform_owner_links_and_only_real_people_of_two_companies(world):
    client, db = world
    lu_admin = asyncio.run(db.users.find_one({"username": "lucente-admin"}))
    body = {"username_a": "promoter.madio", "username_b": "promoter.lucente"}
    assert call(client, None, "POST", "/platform/account-links", body,
                tok=auth.create_token(lu_admin["id"], "lucente-admin", "admin")).status_code == 403
    assert call(client, "own", "POST", "/platform/account-links",
                {"username_a": "owner", "username_b": "promoter.madio"}).status_code == 400        # same company
    assert call(client, "own", "POST", "/platform/account-links",
                {"username_a": "reception", "username_b": "promoter.lucente"}).status_code == 400   # shared login
    assert call(client, "own", "POST", "/platform/account-links", body).status_code == 200
    assert len(call(client, "own", "GET", "/platform/account-links").json()) == 1


def test_switching_signs_in_to_the_linked_account_and_its_company_only(world):
    client, db = world
    call(client, "own", "POST", "/platform/account-links", {"username_a": "promoter.madio", "username_b": "promoter.lucente"})
    asyncio.run(db.quotes.insert_many([
        {"id": "qm", "tenant_id": MADIO, "quote_no": "AF-1", "customer": "Madio client", "date": "2026-10-01", "created_at": NOW},
        {"id": "ql", "tenant_id": "lucente", "quote_no": "LK-1", "customer": "Lucente client", "date": "2026-10-01", "created_at": NOW}]))
    linked = call(client, "pm", "GET", "/auth/linked-accounts").json()
    assert [(a["user_id"], a["company"], a["color"]) for a in linked] == [("pl", "Lucente Kitchens", "#2B2B2B")]
    r = call(client, "pm", "POST", "/auth/switch/pl")
    assert r.status_code == 200 and r.json()["user"]["tenant_id"] == "lucente"
    tok = r.json()["token"]
    assert [q["quote_no"] for q in call(client, None, "GET", "/quotes", tok=tok).json()] == ["LK-1"]
    assert [q["quote_no"] for q in call(client, "pm", "GET", "/quotes").json()] == ["AF-1"]     # the old account still MADIO
    back = call(client, None, "POST", "/auth/switch/pm", tok=tok)
    assert back.status_code == 200 and back.json()["user"]["tenant_id"] == MADIO
    audit = asyncio.run(db.audit_log.find({"action": {"$regex": "^account.switched"}}, {"_id": 0}).to_list(10))
    assert {a["tenant_id"] for a in audit} == {MADIO, "lucente"}


def test_no_switch_without_a_mutual_link_or_to_an_inactive_account(world):
    client, db = world
    assert call(client, "pm", "POST", "/auth/switch/pl").status_code == 403                    # not linked
    asyncio.run(db.users.update_one({"id": "pm"}, {"$set": {"linked_user_ids": ["pl"]}}))         # one-sided
    assert call(client, "pm", "GET", "/auth/linked-accounts").json() == []
    assert call(client, "pm", "POST", "/auth/switch/pl").status_code == 403
    call(client, "own", "POST", "/platform/account-links", {"username_a": "promoter.madio", "username_b": "promoter.lucente"})
    asyncio.run(db.users.update_one({"id": "pl"}, {"$set": {"active": False}}))
    assert call(client, "pm", "POST", "/auth/switch/pl").status_code == 403
    asyncio.run(db.users.update_one({"id": "pl"}, {"$set": {"active": True}}))
    assert call(client, "own", "DELETE", "/platform/account-links/pm/pl").status_code == 200
    assert call(client, "pm", "POST", "/auth/switch/pl").status_code == 403


def test_lucente_quotation_format(world):
    client, db = world
    tok = auth.create_token("pl", "promoter.lucente", "admin")
    q = call(client, None, "POST", "/quotes", {"quote_no": "", "date": "2026-10-19", "customer": "Kitchen client",
                                              "phone": "9876500051", "division": "Kitchens", "stage": "Quoted"}, tok=tok).json()
    call(client, None, "POST", "/quote-lines", {"quote_id": q["id"], "description": "Base unit with drawers", "qty": 2,
                                               "rate": 50000, "specs": {"size": "900 × 560 × 720"}}, tok=tok)
    ws = call(client, None, "GET", f"/quotes/{q['id']}/workspace", tok=tok).json()
    assert ws["totals"]["grand_total"] == pytest.approx(118000)                                  # per unit, + 18% GST
    assert [s["pct"] for s in ws["payment_schedule"]] == [50, 40, 10]
    pdf = call(client, None, "GET", f"/quotes/{q['id']}/pdf", tok=tok)
    import io
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(pdf.content))
    text = "".join(p.extract_text() for p in reader.pages)
    assert "900 × 560 × 720" in text and "material readiness" in text
    assert reader.pages[0].images                                                    # Lucente's logo heads the page
    assert "Madhapur" in text and "www.lucentekitchens.com" in text and "The Art Of Contemporary Living" in text
