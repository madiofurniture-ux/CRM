"""People extras on customers and architects: birthday / anniversary / special dates, profile photo, links between
people, and the upcoming-dates calendar. HTTP-level, real app, in-memory database, synthetic data."""
import asyncio
import base64
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import people  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
T, OTHER = server.DEFAULT_TENANT, "other-co"
NOW = "2026-10-01T00:00:00+00:00"
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def grant(module, *actions):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": "all"}


def _user(uid, username, role="user", tenant=T, **extra):
    return {"id": uid, "tenant_id": tenant, "username": username, "name": username.title(), "role": role,
            "pin_hash": "x", "icon": "XX", "color": "#333", "pages": None, "created_at": NOW, **extra}


WHO = {"boss": ("adm", "admin"), "viewer": ("vw", "user"), "archonly": ("ao", "user"), "outsider": ("out", "admin")}


@pytest.fixture()
def world(monkeypatch):
    db = AsyncMongoMockClient()["people"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)

    async def seed():
        await db.users.insert_many([_user("adm", "boss", "admin"), _user("vw", "viewer", role_id="r-view"),
                                    _user("ao", "archonly", role_id="r-arch"),
                                    _user("out", "outsider", "admin", tenant=OTHER)])
        await db.roles.insert_many([
            {"id": "r-view", "tenant_id": T, "name": "Viewer", "permissions": [grant("customers", "view"), grant("architects", "view")]},
            {"id": "r-arch", "tenant_id": T, "name": "Architects", "permissions": [grant("architects", "view", "edit")]},
        ])
        await db.customers.insert_many([
            {"id": "c1", "public_id": "pc1", "tenant_id": T, "name": "Ravi Kumar", "phone": "9876543210", "created_at": NOW},
            {"id": "c2", "public_id": "pc2", "tenant_id": T, "name": "Sita Kumar", "phone": "9876543211", "created_at": NOW},
            {"id": "cx", "tenant_id": OTHER, "name": "Elsewhere", "phone": "9876543212", "created_at": NOW},
        ])
        await db.architects.insert_one({"id": "a1", "tenant_id": T, "name": "Ar. Meera", "firm": "Studio M", "created_at": NOW})
    asyncio.run(seed())
    return TestClient(server.app), db


def call(client, who, method, path, body=None):
    uid, role = WHO[who]
    h = {"Authorization": "Bearer " + auth.create_token(uid, who, role)}
    return client.request(method, f"/api{path}", headers=h, **({"json": body} if body is not None else {}))


def test_dates_are_saved_checked_and_survive_a_normal_form_save(world):
    client, db = world
    body = {"birth_date": "1985-03-14", "anniversary": "2012-11-25",
            "special_dates": [{"label": "House warming", "date": "2024-02-10"}, {"label": "", "date": ""}]}
    r = call(client, "boss", "PUT", "/people/customer/c1/dates", body)
    assert r.status_code == 200 and r.json()["special_dates"] == [{"label": "House warming", "date": "2024-02-10"}]
    assert call(client, "boss", "PUT", "/people/customer/c1/dates", {"birth_date": "1985-02-30"}).status_code == 400
    assert call(client, "boss", "PUT", "/people/customer/c1/dates",
                {"special_dates": [{"label": "", "date": "2024-01-01"}]}).status_code == 400
    # A full customer save from the normal form does not know these fields and must not wipe them.
    cust = call(client, "boss", "GET", "/customers").json()[0]
    call(client, "boss", "PUT", f"/customers/{cust['id']}", {**{k: v for k, v in cust.items()
                                                               if k not in ("birth_date", "anniversary", "special_dates")},
                                                            "remarks": "VIP"})
    prof = call(client, "boss", "GET", "/people/customer/c1/profile").json()
    assert prof["birth_date"] == "1985-03-14" and prof["anniversary"] == "2012-11-25"


def test_who_may_read_and_change(world):
    client, _ = world
    assert call(client, "viewer", "GET", "/people/customer/c1/profile").status_code == 200
    assert call(client, "viewer", "PUT", "/people/customer/c1/dates", {"birth_date": "1990-01-01"}).status_code == 403
    assert call(client, "archonly", "GET", "/people/customer/c1/profile").status_code == 403
    assert call(client, "archonly", "PUT", "/people/architect/a1/dates", {"birth_date": "1980-06-01"}).status_code == 200
    assert call(client, "boss", "GET", "/people/customer/cx/profile").status_code == 404      # another company
    assert call(client, "outsider", "GET", "/people/customer/c1/profile").status_code == 404
    assert call(client, "boss", "GET", "/people/vendor/c1/profile").status_code == 404


def test_photo_round_trip_and_limits(world):
    client, _ = world
    small = "data:image/png;base64," + base64.b64encode(b"\x89PNG fake").decode()
    assert call(client, "boss", "GET", "/people/customer/c1/photo").status_code == 404
    assert call(client, "boss", "PUT", "/people/customer/c1/photo", {"data_url": small}).status_code == 200
    assert call(client, "viewer", "GET", "/people/customer/c1/photo").json()["data_url"] == small
    assert call(client, "boss", "GET", "/people/customer/c1/profile").json()["has_photo"] is True
    big = "data:image/jpeg;base64," + base64.b64encode(b"x" * (people.MAX_PHOTO_BYTES + 1)).decode()
    assert call(client, "boss", "PUT", "/people/customer/c1/photo", {"data_url": big}).status_code == 400
    assert call(client, "boss", "PUT", "/people/customer/c1/photo", {"data_url": "data:text/html;base64,PGI+"}).status_code == 400
    assert call(client, "viewer", "PUT", "/people/customer/c1/photo", {"data_url": small}).status_code == 403
    assert call(client, "boss", "DELETE", "/people/customer/c1/photo").status_code == 200
    assert call(client, "boss", "GET", "/people/customer/c1/photo").status_code == 404


def test_links_show_on_both_sides_and_respect_access(world):
    client, _ = world
    r = call(client, "boss", "POST", "/people/customer/c1/links", {"other_kind": "customer", "other_id": "c2", "relation": "Spouse"})
    assert r.status_code == 200
    link_id = r.json()["id"]
    assert call(client, "boss", "POST", "/people/customer/c2/links",
                {"other_kind": "customer", "other_id": "c1"}).status_code == 409          # same pair, other way round
    assert call(client, "boss", "POST", "/people/customer/c1/links",
                {"other_kind": "customer", "other_id": "c1"}).status_code == 400
    assert call(client, "boss", "POST", "/people/customer/c1/links",
                {"other_kind": "customer", "other_id": "cx"}).status_code == 404          # another company
    call(client, "boss", "POST", "/people/customer/c1/links", {"other_kind": "architect", "other_id": "a1", "relation": "Referred by"})
    other_side = call(client, "boss", "GET", "/people/customer/c2/profile").json()["links"]
    assert [(x["name"], x["relation"]) for x in other_side] == [("Ravi Kumar", "Spouse")]
    arch_side = call(client, "archonly", "GET", "/people/architect/a1/profile").json()["links"]
    assert arch_side == []                       # the linked customer is in a module this Role can't open
    assert call(client, "viewer", "DELETE", f"/people/links/{link_id}").status_code == 403
    assert call(client, "boss", "DELETE", f"/people/links/{link_id}").status_code == 200
    assert call(client, "boss", "GET", "/people/customer/c2/profile").json()["links"] == []


def test_upcoming_dates_calendar(world):
    client, _ = world
    call(client, "boss", "PUT", "/people/customer/c1/dates", {"birth_date": "1985-11-03", "anniversary": "2012-12-25"})
    call(client, "boss", "PUT", "/people/architect/a1/dates",
         {"special_dates": [{"label": "Firm anniversary", "date": "2015-11-20"}]})
    r = call(client, "boss", "GET", "/people/upcoming-dates?start=2026-11-01&days=30").json()
    assert [(e["date"], e["what"], e["person"]["name"], e["years"]) for e in r["events"]] == [
        ("2026-11-03", "birthday", "Ravi Kumar", 41), ("2026-11-20", "special", "Ar. Meera", 11)]
    assert r["events"][0]["person"]["public_id"] == "pc1"
    only_arch = call(client, "archonly", "GET", "/people/upcoming-dates?start=2026-11-01&days=60").json()["events"]
    assert {e["person"]["kind"] for e in only_arch} == {"architect"}


def test_next_occurrence_rules():
    assert people.next_occurrence("2000-02-29", date(2027, 1, 1)) == date(2027, 2, 28)
    assert people.next_occurrence("1990-01-05", date(2026, 12, 31)) == date(2027, 1, 5)
    assert people.next_occurrence("bad", date(2026, 1, 1)) is None


@pytest.mark.parametrize("kind,coll,rid", [("customer", "customers", "c1"), ("architect", "architects", "a1")])
def test_a_stale_form_cannot_overwrite_the_dates(world, kind, coll, rid):
    client, _ = world
    call(client, "boss", "PUT", f"/people/{kind}/{rid}/dates", {"birth_date": "1985-03-14"})
    rec = next(x for x in call(client, "boss", "GET", f"/{coll}").json() if x["id"] == rid)
    call(client, "boss", "PUT", f"/people/{kind}/{rid}/dates", {"birth_date": "1986-04-15"})     # changed since
    r = call(client, "boss", "PUT", f"/{coll}/{rid}", {**rec, "remarks": "x"})                 # old form, old date
    assert r.status_code == 200, r.text[:200]
    assert call(client, "boss", "GET", f"/people/{kind}/{rid}/profile").json()["birth_date"] == "1986-04-15"
