"""Walk-in → lead → quotation, end to end, as the sales team works it (docs/VISITOR_TO_LEAD.md "The chain"):
a salesperson logs a walk-in, corrects it, makes the lead and the quotation, and every record points at the others
(visitor.converted_lead_id, lead.visitor_id, quotation.lead_id, one customer on all three). Synthetic data."""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import role_access  # noqa: E402
import server  # noqa: E402

STRICT_ROLES = True
T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
REP = {"Authorization": "Bearer " + auth.create_token("u2", "ravi", "user")}


def _role(name, rows):
    acts = ("view", "create", "edit", "delete", "approve", "export")
    return {"id": f"r-{name}", "tenant_id": T, "name": name, "permissions": [
        {"module": m, **{a: a in granted for a in acts}, "scope": scope} for m, granted, scope in rows]}


# A sales Role after Roles & Permissions → "Open up sales access": walk-ins could be viewed and logged, not edited.
SALES_OPENED = _role("Sales Executive", [
    ("leads", ("view", "create", "edit"), "all"), ("quotes", ("view", "create", "edit"), "all"),
    ("customers", ("view", "create", "edit"), "all"), ("visitors", ("view", "create"), "all")])


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["walkin_chain"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.roles.insert_one(dict(SALES_OPENED)))
    asyncio.run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "u2", "tenant_id": T, "username": "ravi", "name": "Ravi", "role": "user", "role_id": "r-Sales Executive"}]))
    return TestClient(server.app), db


def walk_in(c, headers, **extra):
    body = {"date": "2026-12-06", "first_name": "Surya", "surname": "Prakash", "name": "Surya Prakash",
            "phone": "9885162668", "phone_country_code": "+91", "location": "Kondapur", "source": "Walk-in",
            "visit_type": "regular", "requirement": "Sofa", "divisions": ["Furniture"], **extra}
    r = c.post("/api/visitors", headers=headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("headers", [ADMIN, REP], ids=["admin", "sales-role"])
def test_walk_in_to_lead_to_quotation_is_one_chain(ctx, headers):
    c, db = ctx
    asyncio.run(server.grant_sales_walkin_edit())       # start-up: sales Roles that log walk-ins may edit them
    v = walk_in(c, headers)
    r = c.put(f"/api/visitors/{v['id']}", headers=headers, json={**v, "location": "Gachibowli", "requirement": "Sofa + bed"})
    assert r.status_code == 200, r.text
    r = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=headers)
    assert r.status_code == 200, r.text
    lead = r.json()
    assert lead["visitor_id"] == v["id"] and lead["location"] == "Gachibowli"
    r = c.post(f"/api/convert/lead-to-quote/{lead['id']}", headers=headers)
    assert r.status_code == 200, r.text
    quote = r.json()
    visitor = asyncio.run(db.visitors.find_one({"id": v["id"]}, {"_id": 0}))
    lead = asyncio.run(db.leads.find_one({"id": lead["id"]}, {"_id": 0}))
    assert visitor["converted_lead_id"] == lead["id"] and visitor["stage"] == "Qualified"
    assert quote["lead_id"] == lead["id"]
    assert lead["customer_id"] and quote["customer_id"] == lead["customer_id"] == visitor["customer_id"]


def test_make_lead_needs_only_walk_in_view(ctx):
    """Before the start-up grant the sales Role can't edit a walk-in, yet Make lead still works (it only marks it Qualified)."""
    c, db = ctx
    v = walk_in(c, REP)
    assert c.put(f"/api/visitors/{v['id']}", headers=REP, json={**v, "location": "X"}).status_code == 403
    r = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=REP)
    assert r.status_code == 200, r.text
    visitor = asyncio.run(db.visitors.find_one({"id": v["id"]}, {"_id": 0}))
    assert visitor["converted_lead_id"] == r.json()["id"]


def test_walk_in_edit_grant_runs_once_and_only_for_sales_roles(ctx):
    c, db = ctx
    other = _role("Accounts", [("visitors", ("view", "create"), "all")])
    pset = {**_role("Sales Executive extra", [("visitors", ("view", "create"), "all")]), "kind": "permission_set"}
    asyncio.run(db.roles.insert_many([other, pset]))
    out = asyncio.run(server.grant_sales_walkin_edit())
    assert out[T] == ["Sales Executive"]
    rows = {r["id"]: next(p for p in r["permissions"] if p["module"] == "visitors")
            for r in asyncio.run(db.roles.find({}, {"_id": 0}).to_list(10))}
    assert rows["r-Sales Executive"]["edit"] and not rows["r-Accounts"]["edit"]
    assert not rows["r-Sales Executive extra"]["edit"]
    # An administrator who unticks it later keeps it unticked: the run is remembered.
    asyncio.run(db.roles.update_one({"id": "r-Sales Executive"}, {"$set": {"permissions.3.edit": False}}))
    assert asyncio.run(server.grant_sales_walkin_edit()) == {}


def test_open_up_sales_access_includes_walk_in_edit():
    perms, changes = role_access.open_up(SALES_OPENED)
    row = next(p for p in perms if p["module"] == "visitors")
    assert row["edit"] and any("edit" in c for c in changes)


@pytest.mark.parametrize("headers", [ADMIN, REP], ids=["admin", "sales-role"])
def test_walk_in_list_shows_its_lead_and_quotations(ctx, headers):
    c, db = ctx
    v = walk_in(c, headers)
    other = walk_in(c, headers, phone="9000000001", first_name="Asha", name="Asha")
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=headers).json()
    quote = c.post(f"/api/convert/lead-to-quote/{lead['id']}", headers=headers).json()
    r = c.get("/api/visitor-links", headers=headers)
    assert r.status_code == 200, r.text
    links = r.json()
    assert links[v["id"]]["lead"]["id"] == lead["id"]
    assert [q["id"] for q in links[v["id"]]["quotes"]] == [quote["id"]]
    assert other["id"] not in links


def test_walk_in_links_without_leads_grant_show_only_the_id(ctx):
    """Reception (walk-ins only) still sees that a walk-in became a lead, never the lead's details."""
    c, db = ctx
    v = walk_in(c, ADMIN)
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    asyncio.run(db.roles.insert_one(_role("Reception", [("visitors", ("view", "create"), "all")])))
    asyncio.run(db.users.insert_one({"id": "u3", "tenant_id": T, "username": "rec", "name": "Rec", "role": "user",
                                     "role_id": "r-Reception"}))
    rec = {"Authorization": "Bearer " + auth.create_token("u3", "rec", "user")}
    links = c.get("/api/visitor-links", headers=rec).json()
    assert links[v["id"]] == {"lead_id": lead["id"], "lead": None, "quotes": []}


def test_double_tap_on_make_lead_makes_one_lead(ctx, monkeypatch):
    c, db = ctx
    v = walk_in(c, ADMIN)
    user = asyncio.run(db.users.find_one({"id": "a1"}, {"_id": 0}))
    real = server._open_leads_by_phone

    async def slow(*a, **k):            # a real database answers later: both taps read "no lead yet" before either saves
        found = await real(*a, **k)
        await asyncio.sleep(0.01)
        return found
    monkeypatch.setattr(server, "_open_leads_by_phone", slow)

    async def both():
        return await asyncio.gather(server.visitor_to_lead(v["id"], user=user), server.visitor_to_lead(v["id"], user=user))
    a, b = asyncio.run(both())
    assert a["id"] == b["id"]
    assert asyncio.run(db.leads.count_documents({"visitor_id": v["id"]})) == 1


def test_walk_in_links_leave_out_hidden_records(ctx):
    """An admin's hidden records stay hidden here too (fy_query, as on the list routes)."""
    c, db = ctx
    v = walk_in(c, ADMIN)
    lead = c.post(f"/api/convert/visitor-to-lead/{v['id']}", headers=ADMIN).json()
    quote = c.post(f"/api/convert/lead-to-quote/{lead['id']}", headers=ADMIN).json()
    asyncio.run(db.quotes.update_one({"id": quote["id"]}, {"$set": {"hidden": True}}))
    assert c.get("/api/visitor-links", headers=REP).json()[v["id"]]["quotes"] == []
    asyncio.run(db.visitors.update_one({"id": v["id"]}, {"$set": {"hidden": True}}))
    assert v["id"] not in c.get("/api/visitor-links", headers=REP).json()
