"""Every quotation belongs to a lead (docs/QUOTE_LEADS.md). Synthetic data only.

jags (2026-12-01): when someone starts with a quotation instead of a lead, the quotation should still end up on a lead,
either made automatically or by insisting on a lead first. Salesforce: a Quote always sits on an Opportunity, so a
quotation saved without a lead joins the customer's open lead or gets one made; older ones are tied up by an admin run.
"""
import asyncio

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

import auth
import quote_lead
import server

T = "zzqlead"


@pytest.fixture
def world(monkeypatch):
    db = AsyncMongoMockClient()["quote_leads"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "zzboss", "name": "ZZ Boss", "role": "admin"},
        {"id": "o1", "tenant_id": "zzother", "username": "zzother", "name": "ZZ Other", "role": "admin"}]))
    return db, TestClient(server.app)


def hdr(uid="a1", name="zzboss", role="admin"):
    return {"Authorization": "Bearer " + auth.create_token(uid, name, role)}


def run(c):
    return asyncio.run(c)


def _quote(c, **kw):
    body = {"quote_no": "", "customer": "ZZ Meera", "phone": "9000000501", "division": "Furniture", "date": "2026-12-01",
            "subtotal": 1000, "value": 1000, **kw}
    r = c.post("/api/quotes", headers=hdr(), json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_quotation_started_without_a_lead_gets_one_made_from_its_details(world):
    db, c = world
    q = _quote(c)
    assert q["lead_id"]
    lead = run(db.leads.find_one({"id": q["lead_id"]}, {"_id": 0}))
    assert lead["tenant_id"] == T and lead["name"] == "ZZ Meera" and lead["phone"].endswith("9000000501")
    assert lead["division"] == "Furniture" and lead["divisions"] == ["Furniture"]
    assert lead["stage"] == "Quoted" and lead["origin"] == "quotation" and lead["origin_quote_id"] == q["id"]
    assert lead["customer_id"] and lead["customer_id"] == q["customer_id"]       # same customer card as the quote
    assert lead["assigned_to"] == "ZZ Boss"                                       # owned by who prepared it
    assert lead["source"] == "Other"
    # The lead's page lists the quotation.
    ctx = c.get(f"/api/leads/{lead['id']}/context", headers=hdr()).json()
    assert q["id"] in [r["id"] for r in (ctx.get("records") or {}).get("quotes", [])]


def test_a_second_quotation_joins_the_open_lead_instead_of_making_another(world):
    db, c = world
    q1 = _quote(c)
    q2 = _quote(c, value=2000)
    assert q2["lead_id"] == q1["lead_id"]
    assert run(db.leads.count_documents({})) == 1
    # Another division is another enquiry.
    q3 = _quote(c, division="MAP")
    assert q3["lead_id"] != q1["lead_id"] and run(db.leads.count_documents({})) == 2


def test_an_existing_open_lead_is_used_and_a_closed_one_is_not(world):
    db, c = world
    r = c.post("/api/leads", headers=hdr(), json={"date": "2026-12-01", "name": "ZZ Ravi", "phone": "9000000502", "division": "Furniture",
                                                  "source": "Walk-in", "reference": "Walk-in"})
    assert r.status_code == 200, r.text
    lead = r.json()
    q = _quote(c, customer="ZZ Ravi", phone="9000000502")
    assert q["lead_id"] == lead["id"]
    run(db.leads.update_one({"id": lead["id"]}, {"$set": {"stage": "Lost"}}))
    q2 = _quote(c, customer="ZZ Ravi", phone="9000000502")
    assert q2["lead_id"] and q2["lead_id"] != lead["id"]


def test_a_name_only_quotation_still_gets_a_lead_and_never_joins_by_name(world):
    db, c = world
    q1 = _quote(c, customer="ZZ Name Only", phone="")
    q2 = _quote(c, customer="ZZ Name Only", phone="")
    assert q1["lead_id"] and q2["lead_id"] and q1["lead_id"] != q2["lead_id"]
    lead = run(db.leads.find_one({"id": q1["lead_id"]}, {"_id": 0}))
    assert lead["name"] == "ZZ Name Only" and not lead["phone"] and not lead.get("customer_id")


def test_a_named_lead_must_exist_and_an_edit_never_takes_the_quote_off_its_lead(world):
    db, c = world
    r = c.post("/api/quotes", headers=hdr(), json={"quote_no": "", "date": "2026-12-01", "customer": "ZZ X", "phone": "9000000503", "division": "Furniture",
                                                   "lead_id": "nope"})
    assert r.status_code == 400 and "lead" in r.text.lower()
    q = _quote(c)
    r = c.put(f"/api/quotes/{q['id']}", headers=hdr(), json={"lead_id": "", "notes": "x"})
    assert r.status_code == 200, r.text
    assert run(db.quotes.find_one({"id": q["id"]}))["lead_id"] == q["lead_id"]
    r = c.put(f"/api/quotes/{q['id']}", headers=hdr(), json={"lead_id": "nope"})
    assert r.status_code == 400


def test_lead_first_still_works_and_makes_no_extra_lead(world):
    db, c = world
    lead = c.post("/api/leads", headers=hdr(), json={"date": "2026-12-01", "name": "ZZ Lead First", "phone": "9000000504",
                                                     "division": "Furniture", "source": "Walk-in",
                                                     "reference": "Walk-in"}).json()
    q = _quote(c, customer="ZZ Lead First", phone="9000000504", lead_id=lead["id"])
    assert q["lead_id"] == lead["id"] and run(db.leads.count_documents({})) == 1


def test_a_quote_on_a_project_takes_the_projects_lead(world):
    db, c = world
    lead = c.post("/api/leads", headers=hdr(), json={"date": "2026-12-01", "name": "ZZ Proj", "phone": "9000000505", "division": "Furniture",
                                                     "source": "Walk-in", "reference": "Walk-in"}).json()
    run(db.leads.update_one({"id": lead["id"]}, {"$set": {"stage": "Won"}}))     # closed, but it is the project's
    run(db.projects.insert_one({"id": "P1", "tenant_id": T, "name": "ZZ Proj site", "lead_id": lead["id"],
                                "customer_id": lead.get("customer_id", "")}))
    q = _quote(c, customer="ZZ Proj", phone="9000000505", project_id="P1")
    assert q["lead_id"] == lead["id"]


# ── older quotations: admin run ──────────────────────────────────────────────

def _old_quote(db, qid, **kw):
    doc = {"id": qid, "tenant_id": T, "quote_no": f"Q-{qid}", "customer": "ZZ Old", "phone": "9000000601",
           "division": "Furniture", "by_user": "ZZ Sales", "date": "2026-10-01", "created_at": "2026-10-01T00:00:00",
           "stage": "Quoted", "status": "Sent", "lead_id": "", **kw}
    run(db.quotes.insert_one(doc))
    return doc


def test_admin_run_previews_then_ties_up_old_quotations_and_can_be_undone(world):
    db, c = world
    run(db.leads.insert_one({"id": "L9", "tenant_id": T, "name": "ZZ Has Lead", "phone": "9000000609",
                             "division": "Furniture", "stage": "New", "created_at": "2026-09-01T00:00:00"}))
    _old_quote(db, "q1")
    _old_quote(db, "q2", date="2026-10-05")                                  # same customer + division: one lead
    _old_quote(db, "q3", customer="ZZ Has Lead", phone="9000000609")         # joins the lead already there
    _old_quote(db, "q4", customer="ZZ Sold", phone="9000000602")             # became an order → Won lead
    _old_quote(db, "q5", customer="ZZ Gone", phone="9000000603", stage="Lost", status="Lost",
               lost_reason="Price too high")
    _old_quote(db, "q6", customer="ZZ Name", phone="")
    run(db.sales.insert_one({"id": "S4", "tenant_id": T, "quote_id": "q4", "lead_id": "", "project_id": "P4"}))
    run(db.projects.insert_one({"id": "P4", "tenant_id": T, "lead_id": "", "sale_id": "S4"}))
    run(db.quotes.insert_one({"id": "other", "tenant_id": "zzother", "customer": "ZZ Elsewhere", "lead_id": ""}))

    pre = c.get("/api/admin/quote-leads", headers=hdr()).json()
    assert run(db.leads.count_documents({})) == 1                            # preview writes nothing
    assert pre["quotes"] == 6 and pre["join_existing"] == 1 and pre["new_leads"] == 4
    assert pre["by_outcome"] == {"open": 2, "won": 1, "lost": 1}

    out = c.post("/api/admin/quote-leads", headers=hdr()).json()
    assert out["quotes"] == 6 and out["made"] == 4 and out["sales"] == 1 and out["projects"] == 1
    q = {d["id"]: d for d in run(db.quotes.find({"tenant_id": T}, {"_id": 0}).to_list(50))}
    assert q["q3"]["lead_id"] == "L9"
    assert q["q1"]["lead_id"] == q["q2"]["lead_id"]
    leads = {d["id"]: d for d in run(db.leads.find({}, {"_id": 0}).to_list(50))}
    assert leads[q["q1"]["lead_id"]]["date"] == "2026-10-01" and leads[q["q1"]["lead_id"]]["stage"] == "Quoted"
    assert leads[q["q1"]["lead_id"]]["assigned_to"] == "ZZ Sales"
    assert leads[q["q4"]["lead_id"]]["stage"] == "Won"
    assert leads[q["q5"]["lead_id"]]["stage"] == "Lost" and leads[q["q5"]["lead_id"]]["lost_reason"] == "Price too high"
    assert run(db.sales.find_one({"id": "S4"}))["lead_id"] == q["q4"]["lead_id"]
    assert run(db.projects.find_one({"id": "P4"}))["lead_id"] == q["q4"]["lead_id"]
    assert run(db.quotes.find_one({"id": "other"}))["lead_id"] == ""          # another company untouched
    assert c.get("/api/admin/quote-leads", headers=hdr()).json()["quotes"] == 0

    undo = c.post("/api/admin/quote-leads/undo", headers=hdr()).json()
    assert undo["restored"] == 6 and undo["removed"] == 4
    assert run(db.leads.count_documents({})) == 1
    assert all(not d["lead_id"] for d in run(db.quotes.find({"tenant_id": T}, {"_id": 0}).to_list(50)))
    assert run(db.sales.find_one({"id": "S4"}))["lead_id"] == ""


def test_the_admin_run_is_admin_only(world):
    _db, c = world
    tok = {"Authorization": "Bearer " + auth.create_token("u2", "zzsales", "user")}
    run(_db.users.insert_one({"id": "u2", "tenant_id": T, "username": "zzsales", "name": "ZZ Sales", "role": "user"}))
    assert c.get("/api/admin/quote-leads", headers=tok).status_code == 403
    assert c.post("/api/admin/quote-leads", headers=tok).status_code == 403


def test_source_follows_who_brought_it_in_the_companys_own_list():
    assert quote_lead.source_for({"reference_type": "architect"}, ["Walk-in", "Architect", "Other"]) == "Architect"
    assert quote_lead.source_for({"reference_type": "customer"}, ["Referral", "Other"]) == "Referral"
    assert quote_lead.source_for({}, ["Walk-in", "Other"]) == "Other"
    assert quote_lead.source_for({}, ["Walk-in"]) == ""
