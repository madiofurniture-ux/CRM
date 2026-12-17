"""Leads one page at a time (docs/LEADS_PAGING.md): GET /leads?page=… answers {rows, total, value_total}, with search,
list views, chips, column filters, custom fields, sort and the board's per-stage counts on the server, inside the
caller's own scope. Without `page` the full list answers as before. Synthetic data only (ZZ names, 90000000xx)."""
import asyncio
import json
import sys
from pathlib import Path
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import lead_paging  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}
REP = {"Authorization": "Bearer " + auth.create_token("rep", "rep", "user")}
ACTIONS = ("view", "create", "edit", "delete", "approve", "export")


def run(coro):
    return asyncio.run(coro)


def grant(module, *actions, scope="all"):
    return {"module": module, **{a: a in actions for a in ACTIONS}, "scope": scope}


def lead(n, **x):
    base = {"id": f"L{n:03d}", "tenant_id": T, "lead_id": f"LD-{n:04d}", "date": f"2026-11-{(n % 28) + 1:02d}",
            "created_at": f"2026-11-01T00:00:{n % 60:02d}+00:00", "name": f"ZZ Lead {n}",
            "phone": f"90000{n:05d}", "stage": "New", "division": "Furniture", "value": 0,
            "assigned_to": "Boss", "assigned_to_id": "a1", "remarks_history": []}
    base.update(x)
    return base


@pytest.fixture
def ctx(monkeypatch):
    db = AsyncMongoMockClient()["leads_paging"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    run(db.users.insert_many([
        {"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss", "role": "admin"},
        {"id": "rep", "tenant_id": T, "username": "rep", "name": "Rep One", "role": "user", "role_id": "r-own"},
    ]))
    run(db.roles.insert_one({"id": "r-own", "tenant_id": T, "name": "ZZ Own sales", "active": True,
                             "permissions": [grant("leads", "view", "create", "edit", scope="own")]}))
    return TestClient(server.app), db


def page(c, headers=ADMIN, **params):
    for k in ("columns", "custom"):
        if k in params:
            params[k] = json.dumps(params[k])
    r = c.get("/api/leads?" + urlencode({"page": 1, **params}), headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def ids(body):
    return [r["id"] for r in body["rows"]]


def test_pages_cover_every_lead_once_in_list_order_and_unpaged_list_is_unchanged(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(n, value=n * 100) for n in range(1, 121)]))
    run(db.leads.insert_one(lead(999, tenant_id="other-co")))          # another company's lead never shows
    full = c.get("/api/leads", headers=ADMIN).json()
    assert isinstance(full, list) and len(full) == 120
    seen = []
    for p in (1, 2, 3):
        body = page(c, page=p, size=50)
        assert body["total"] == 120 and body["page"] == p and body["size"] == 50
        assert body["value_total"] == sum(n * 100 for n in range(1, 121))
        seen += ids(body)
    assert len(seen) == 120 and len(set(seen)) == 120
    assert seen == [r["id"] for r in full]                             # the same order as the full list
    assert page(c, page=4, size=50)["rows"] == []


def test_size_is_capped_and_bad_paging_is_refused(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(n) for n in range(1, 6)]))
    assert page(c, size=5000)["size"] == lead_paging.MAX_SIZE
    for bad in ("page=0", "page=x", "page=1&size=0", "page=1&sort=password", "page=1&view=everyone",
                "page=1&columns=" + json.dumps({"tenant_id": "x"}), "page=1&columns=notjson",
                "page=1&custom=" + json.dumps({"$where": "1"})):
        r = c.get("/api/leads?" + bad, headers=ADMIN)
        assert r.status_code == 400, (bad, r.text)


def test_search_matches_name_remarks_email_location_and_phone_by_digits(ctx):
    c, db = ctx
    run(db.leads.insert_many([
        lead(1, name="ZZ Kavya Rao"),
        lead(2, remarks_history=[{"text": "wants a teak wardrobe"}]),
        lead(3, remarks="old flat remark: sofa"),
        lead(4, email="zz.buyer@example.com"),
        lead(5, location="Jubilee Hills"),
        lead(6, phone="+91 98851 62668"),
        lead(7),
    ]))
    assert ids(page(c, q="kavya")) == ["L001"]
    assert ids(page(c, q="WARDROBE")) == ["L002"]
    assert ids(page(c, q="sofa")) == ["L003"]
    assert ids(page(c, q="zz.buyer")) == ["L004"]
    assert ids(page(c, q="jubilee")) == ["L005"]
    assert ids(page(c, q="9885162668")) == ["L006"]              # typed without spaces, stored with them
    assert ids(page(c, q="+91 98851")) == ["L006"]
    assert page(c, q="a.b*c(")["total"] == 0                     # typed symbols are text, not a pattern


def test_chips_column_filters_and_custom_fields(ctx):
    c, db = ctx
    run(db.leads.insert_many([
        lead(1, stage="", value=5000, follow_up_date="2026-12-10"),
        lead(2, stage=" quoted ", division="Interiors", reference="Instagram", value=50000),
        lead(3, stage="Quoted", division="Furniture", divisions=["Furniture", "D&W"], reference="",
             custom_fields={"budget_band": "High", "site_ready": True}),
        lead(4, stage="Won", priority="High", follow_up_date="2026-12-20T09:00", custom_fields={"floors": 3}),
    ]))
    assert ids(page(c, stage="New")) == ["L001"]                   # a lead with no stage is New
    assert sorted(ids(page(c, stage="Quoted"))) == ["L002", "L003"]  # any case, spaces ignored
    assert ids(page(c, division="D&W")) == ["L003"]                # the divisions the lead holds
    assert ids(page(c, division="Interiors")) == ["L002"]
    assert ids(page(c, columns={"reference": "Instagram"})) == ["L002"]
    assert sorted(ids(page(c, columns={"reference": "(blank)"}))) == ["L001", "L003", "L004"]
    assert ids(page(c, columns={"name": "lead 4"})) == ["L004"]
    assert ids(page(c, columns={"value": {"min": "10000", "max": ""}})) == ["L002"]
    assert sorted(ids(page(c, columns={"value": {"min": "", "max": "100"}}))) == ["L003", "L004"]
    assert sorted(ids(page(c, columns={"follow_up_date": {"from": "2026-12-01", "to": "2026-12-20"}}))) == [
        "L001", "L004"]                                           # a date with a time counts on its day
    assert ids(page(c, columns={"follow_up_date": {"from": "", "to": "2026-12-15"}})) == ["L001"]
    assert ids(page(c, custom={"budget_band": "High"})) == ["L003"]
    assert ids(page(c, custom={"site_ready": "true"})) == ["L003"]
    assert ids(page(c, custom={"floors": "3"})) == ["L004"]


def test_list_views_mine_open_not_contacted_and_recent(ctx):
    c, db = ctx
    run(db.leads.insert_many([
        lead(1, assigned_to="Boss", assigned_to_id="a1"),
        lead(2, assigned_to="boss ", assigned_to_id=""),           # older row: the name only
        lead(3, assigned_to="Boss", assigned_to_id="a1", stage="Won"),
        lead(4, assigned_to="Rep One", assigned_to_id="rep"),
        lead(5, response_due_at="2026-12-15T08:00:00+00:00"),
        lead(6, response_due_at="2026-12-15T06:00:00+00:00"),
        lead(7, response_due_at="2026-12-15T05:00:00+00:00", first_contacted_at="2026-12-15T04:00:00+00:00"),
        lead(8, response_due_at="2026-12-15T04:00:00+00:00", stage="Lost"),
    ]))
    mine = ids(page(c, view="mine_open"))
    assert "L001" in mine and "L002" in mine and "L003" not in mine and "L004" not in mine
    assert ids(page(c, view="not_contacted")) == ["L006", "L005"]   # most urgent first
    assert ids(page(c, view="recent", ids="L004,L001,L999")) == ["L004", "L001"]  # in the order opened
    assert page(c, view="recent")["total"] == 0


def test_sort_by_a_column_puts_empty_values_last(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(1, value=300), lead(2, value=None), lead(3, value=900), lead(4, value=100)]))
    assert ids(page(c, sort="value", dir="desc")) == ["L003", "L001", "L004", "L002"]
    assert ids(page(c, sort="value", dir="asc")) == ["L004", "L001", "L003", "L002"]
    run(db.leads.insert_one(lead(5, name="")))
    assert ids(page(c, sort="name", dir="asc"))[-1] == "L005"


def test_board_counts_each_stage_and_ignores_the_stage_chip(ctx):
    c, db = ctx
    run(db.leads.insert_many([
        lead(1, stage="", value=100), lead(2, stage="New", value=200), lead(3, stage="contacted", value=50),
        lead(4, stage="Won", value=1000), lead(5, stage="Old stage", value=1),
        lead(6, stage="Won", value=7, division="Interiors"),
    ]))
    body = page(c, facets="stage", stage="Won", division="Furniture", size=20)
    assert ids(body) == ["L004"]
    stages = {s["stage"]: (s["count"], s["value"]) for s in body["stages"]}
    assert stages["New"] == (2, 300) and stages["Contacted"] == (1, 50) and stages["Won"] == (1, 1000)
    assert stages["Old stage"] == (1, 1)                            # a stage the workflow dropped keeps a column
    order = [s["stage"] for s in body["stages"]]
    assert order.index("New") < order.index("Contacted") < order.index("Won") < order.index("Old stage")


def test_own_scope_role_pages_only_its_own_leads(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(1, assigned_to="Rep One", assigned_to_id="rep", value=10),
                              lead(2, assigned_to="Boss", value=99), lead(3, assigned_to="Rep One", value=5)]))
    body = page(c, headers=REP)
    assert sorted(ids(body)) == ["L001", "L003"] and body["total"] == 2 and body["value_total"] == 15
    assert page(c, headers=REP, q="Lead 2")["total"] == 0           # search can't reach past the scope
    opts = c.get("/api/leads/filter-options", headers=REP).json()
    assert opts["assigned_to"] == ["Rep One"]


def test_filter_options_list_each_select_columns_values(ctx):
    c, db = ctx
    run(db.leads.insert_many([lead(1, reference="Instagram", priority="High"), lead(2, reference="", stage=""),
                              lead(3, reference="Architect", architect_name="ZZ Arch", stage="Quoted")]))
    opts = c.get("/api/leads/filter-options", headers=ADMIN).json()
    assert opts["reference"] == ["Architect", "Instagram", "(blank)"]
    assert opts["architect_name"] == ["ZZ Arch", "(blank)"]
    assert opts["stage"] == ["New", "Quoted"]
    assert opts["division"] == ["Furniture"]
    assert set(opts) == set(lead_paging.SELECT_COLUMNS)
