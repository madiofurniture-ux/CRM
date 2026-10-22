"""A walk-in can want several divisions (MAP + Furniture + D&W): `divisions` in the order picked, `division` = the
first (main) one. Converting gives one lead with all of them; a lead that already exists for the phone gains the
new ones. Analytics count a walk-in in each division it wants. Synthetic data."""
import asyncio
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import analytics  # noqa: E402
import auth  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


def test_division_filter_counts_every_wanted_division():
    v = {"division": "MAP", "divisions": ["MAP", "Furniture"]}
    assert analytics._division_ok(v, "Furniture") and analytics._division_ok(v, "MAP")
    assert not analytics._division_ok(v, "D&W") and analytics._division_ok({"division": "D&W"}, "D&W")


def test_walk_in_with_several_divisions_becomes_one_lead_with_all(monkeypatch):
    db = AsyncMongoMockClient()["visitor_divisions"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    c = TestClient(server.app)

    r = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-10-22", "name": "Ravi Kumar", "phone": "9876500001",
                                                      "divisions": ["map", "Furniture", "MDW", "MAP", ""]})
    assert r.status_code == 200, r.text
    v = r.json()
    assert (v["divisions"], v["division"]) == (["MAP", "Furniture", "D&W"], "MAP")
    bad = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-10-22", "name": "X", "phone": "9876500009",
                                                        "divisions": ["Plumbing"]})
    assert bad.status_code == 400

    # Editing the main division alone keeps the others, behind it.
    e = c.put(f"/api/visitors/{v['id']}", headers=ADMIN, json={"division": "Furniture"}).json()
    assert (e["division"], e["divisions"]) == ("Furniture", ["Furniture", "MAP", "D&W"])
    e = c.put(f"/api/visitors/{v['id']}", headers=ADMIN, json={"divisions": ["MAP", "Furniture"]}).json()
    assert (e["division"], e["divisions"]) == ("MAP", ["MAP", "Furniture"])
    # An older walk-in saved with one division (no list) still works.
    old = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-10-22", "name": "Old", "phone": "9876500002",
                                                        "division": "d&w"}).json()
    assert (old["division"], old["divisions"]) == ("D&W", ["D&W"])

    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    assert (lead["division"], lead["divisions"]) == ("MAP", ["MAP", "Furniture"])
    stored = asyncio.run(db.leads.find_one({"id": lead["id"]}))
    assert stored["divisions"] == ["MAP", "Furniture"] and stored["tenant_id"] == T

    # The same customer walks in again for doors and windows: their lead gains D&W, its main division stays.
    again = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-10-23", "name": "Ravi Kumar",
                                                          "phone": "9876500001", "divisions": ["D&W"]}).json()
    same = c.post(f"/api/convert/visitor-to-lead/{again['id']}", headers=ADMIN).json()
    assert same["id"] == lead["id"] and (same["division"], same["divisions"]) == ("MAP", ["MAP", "Furniture", "D&W"])

    # Leads take the same list on their own form; an unchanged legacy value is never re-checked.
    lp = c.put(f"/api/leads/{lead['id']}", headers=ADMIN, json={"divisions": ["Furniture", "MAP"]}).json()
    assert (lp["division"], lp["divisions"]) == ("Furniture", ["Furniture", "MAP"])
    asyncio.run(db.leads.update_one({"id": lead["id"]}, {"$set": {"division": "Paints & more", "divisions": []}}))
    ok = c.put(f"/api/leads/{lead['id']}", headers=ADMIN, json={"division": "Paints & more", "next_action": "Call"})
    assert ok.status_code == 200, ok.text
