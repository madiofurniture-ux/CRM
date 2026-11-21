"""Converting a walk-in to a lead carries everything the walk-in told us (location, reference, requirement, who
attended, notes, enquiry date …); Reference can be linked to a record through the Reference picker; Data check fills
older leads from their walk-in without changing anything a person typed. Synthetic data, real app, in-memory database."""
import asyncio
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import visitor_lead  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


def _client():
    db = AsyncMongoMockClient()["visitor_lead_fields"]
    server.db = db
    server.app.state.db = db
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"}))
    asyncio.run(db.users.insert_one({"id": "s1", "tenant_id": T, "username": "ravi", "name": "Ravi Teja", "role": "user"}))
    asyncio.run(db.users.insert_one({"id": "x1", "tenant_id": "other", "username": "zed", "name": "Ravi Other", "role": "user"}))
    return TestClient(server.app), db


WALK_IN = {"date": "2026-11-18", "first_name": "Himavarsh", "surname": "Reddy", "name": "Himavarsh Reddy",
           "phone": "8885801101", "location": "Kondapur", "source": "Referral", "referred_by": "Navaki",
           "requirement": "3 seater sofa and dining", "attend_person": "Ravi Teja", "attend_person_id": "s1",
           "ticket_value": 250000, "site_visit": "Saturday", "division": "Furniture",
           "remarks": [{"text": "Liked the walnut finish", "at": "2026-11-18T10:00:00+00:00"}]}


def test_conversion_carries_every_walk_in_detail():
    c, _ = _client()
    v = c.post("/api/visitors", headers=ADMIN, json=WALK_IN)
    assert v.status_code == 200, v.text
    lead = c.post(f"/api/convert/visitor-to-lead/{v.json()['id']}", headers=ADMIN).json()
    assert lead["first_name"] == "Himavarsh" and lead["surname"] == "Reddy"
    assert lead["location"] == "Kondapur"
    assert lead["reference"] == "Navaki" and lead["reference_type"] == "partner"
    assert lead["requirement"] == "3 seater sofa and dining"
    assert lead["attended_by"] == "Ravi Teja" and lead["assigned_to_id"] == "s1"
    assert lead["date"] == "2026-11-18"                      # the walk-in day, not the convert day
    assert lead["phone_country_code"] == "+91"
    assert lead["value"] == 250000
    texts = [e["text"] for e in lead["remarks_history"]]
    assert "Liked the walnut finish" in texts and "Site visit: Saturday" in texts
    assert all(e.get("id") for e in lead["remarks_history"])


def test_an_architect_reference_comes_across_linked():
    c, db = _client()
    asyncio.run(db.architects.insert_one({"id": "ar1", "tenant_id": T, "name": "Ar. Kiran", "division": "Furniture"}))
    v = c.post("/api/visitors", headers=ADMIN, json={"date": "2026-11-18", "name": "Sita", "phone": "9876500011",
                                                     "reference": "Ar. Kiran", "reference_id": "ar1"}).json()
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    assert lead["source"] == "Architect"
    assert (lead["reference"], lead["reference_type"], lead["reference_id"]) == ("Ar. Kiran", "architect", "ar1")
    assert lead["architect_id"] == "ar1"


def test_joining_an_existing_lead_fills_only_its_blanks():
    c, db = _client()
    asyncio.run(db.leads.insert_one({"id": "L1", "tenant_id": T, "name": "Himavarsh", "phone": "8885801101",
                                     "date": "2026-11-01", "source": "Google", "reference": "", "location": "",
                                     "requirement": "Wardrobe", "stage": "New"}))
    v = c.post("/api/visitors", headers=ADMIN, json=WALK_IN).json()
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    assert lead["id"] == "L1"
    stored = asyncio.run(db.leads.find_one({"id": "L1"}, {"_id": 0}))
    assert stored["location"] == "Kondapur" and stored["reference"] == "Navaki"
    assert stored["requirement"] == "Wardrobe"              # never overwritten
    assert stored["source"] == "Google"
    assert stored["visitor_id"] == v["id"]


def test_reference_picker_links_and_typing_clears_the_link():
    c, db = _client()
    asyncio.run(db.architects.insert_one({"id": "ar1", "tenant_id": T, "name": "Ar. Kiran", "firm": "KD"}))
    asyncio.run(db.architects.insert_one({"id": "ar9", "tenant_id": "other", "name": "Ar. Elsewhere"}))
    opts = c.get("/api/leads/reference-options?q=kiran", headers=ADMIN).json()
    assert {"type": "architect", "id": "ar1", "name": "Ar. Kiran", "detail": "KD"} in opts
    assert not any(o["name"] == "Ar. Elsewhere" for o in c.get("/api/leads/reference-options?q=ar", headers=ADMIN).json())
    assert not any(o["name"] == "Ravi Other" for o in c.get("/api/leads/reference-options?q=ravi", headers=ADMIN).json())
    base = {"date": "2026-11-20", "name": "Anil", "first_name": "Anil", "phone": "9876500021", "source": "Architect",
            "location": "Gachibowli"}
    r = c.post("/api/leads", headers=ADMIN, json={**base, "reference": "Ar. Kiran", "reference_type": "architect",
                                                  "reference_id": "ar1"})
    assert r.status_code == 200, r.text
    lead = r.json()
    assert lead["reference_id"] == "ar1" and lead["architect_id"] == "ar1"
    # Another company's record is not a link: the text stays, the link goes.
    r2 = c.post("/api/leads", headers=ADMIN, json={**base, "phone": "9876500022", "reference": "Ar. Elsewhere",
                                                   "reference_type": "architect", "reference_id": "ar9"}).json()
    assert r2["reference"] == "Ar. Elsewhere" and r2["reference_id"] == "" and r2["reference_type"] == ""
    e = c.put(f"/api/leads/{lead['id']}", headers=ADMIN, json={"reference": "Instagram ad"}).json()
    assert e["reference"] == "Instagram ad" and e["reference_id"] == "" and e["reference_type"] == ""


def test_data_check_fills_old_leads_from_their_walk_in():
    c, db = _client()
    v = c.post("/api/visitors", headers=ADMIN, json=WALK_IN).json()
    # An older conversion that only took name / phone / source.
    asyncio.run(db.leads.insert_one({"id": "L9", "tenant_id": T, "name": "Himavarsh Reddy", "phone": "8885801101",
                                     "date": "2026-11-18", "source": "Referral", "reference": "", "location": "",
                                     "requirement": "", "remarks": "", "visitor_id": v["id"], "stage": "New",
                                     "attended_by": "Someone else"}))
    rep = c.get("/api/admin/data-check", headers=ADMIN).json()
    assert rep["visitor_fills_count"] == 1
    assert rep["visitor_fills"][0]["fields"]["location"] == "Kondapur"
    done = c.post("/api/admin/data-check/fix", headers=ADMIN, json={}).json()
    assert done["done"]["leads_filled_from_walk_ins"] == 1
    stored = asyncio.run(db.leads.find_one({"id": "L9"}, {"_id": 0}))
    assert stored["location"] == "Kondapur" and stored["reference"] == "Navaki" and stored["reference_type"] == "partner"
    assert stored["requirement"] == "3 seater sofa and dining" and stored["first_name"] == "Himavarsh"
    assert stored["attended_by"] == "Someone else"         # a value already there is kept
    assert len(stored["remarks_history"]) == 2
    assert done["report"]["visitor_fills_count"] == 0


def test_blank_fills_never_overwrites():
    lead = {"location": "Miyapur", "reference": "Ramesh", "requirement": "", "first_name": "A"}
    out = visitor_lead.blank_fills(lead, {"location": "Kondapur", "reference": "Other", "requirement": "Sofa",
                                          "first_name": "B", "name": "B C"})
    assert out == {"requirement": "Sofa"}


def test_a_legacy_remark_is_kept_and_walk_in_notes_follow():
    out = visitor_lead.blank_fills({"remarks": "Called once", "created_at": "2026-10-01T00:00:00+00:00"},
                                   {"remarks": [{"text": "Liked walnut", "at": "2026-11-18T10:00:00+00:00"}]})
    assert [e["text"] for e in out["remarks_history"]] == ["Called once", "Liked walnut"]
    assert "remarks" not in out
