"""A Role can be limited to one or several divisions (docs/ROLE_DIVISIONS.md).

The limit covers the sales records: visitors, leads, quotations and sales orders. A Role with no division ticked,
an administrator and (while the bridge is on) an account without a Role see every division. A record that has no
division yet is open to everyone, so someone can pick it up. Another division's record reads as "not found"
everywhere it can be opened or changed, and none can be made in, or moved to, a division the Role doesn't work in.
"""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import permissions as perm  # noqa: E402
import server  # noqa: E402
from models import QuoteCreate, QuoteLineCreate, RoleCreate  # noqa: E402

T = "madio"
ADMIN = {"id": "a", "tenant_id": T, "name": "Admin", "role": "admin", "username": "admin"}
MAP_REP = {"id": "m", "tenant_id": T, "name": "GK", "role": "user", "role_id": "r-map"}
FURN_MAP = {"id": "f", "tenant_id": T, "name": "Rooth", "role": "user", "role_id": "r-fm"}
EVERY = {"id": "e", "tenant_id": T, "name": "Asha", "role": "user", "role_id": "r-all"}
ELSEWHERE = {"id": "x", "tenant_id": "studio", "name": "S", "role": "admin", "username": "s"}

_ALL_ACTIONS = {a: True for a in perm.ACTIONS}
_GRANTS = [{"module": m, **_ALL_ACTIONS, "scope": "all"} for m in ("visitors", "leads", "quotes", "sales")]


def run(c):
    return asyncio.run(c)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


lists = {m: _route(f"/api/{m}") for m in ("visitors", "leads", "quotes", "sales")}
create_quote = _route("/api/quotes", "POST")
update_quote = _route("/api/quotes/{item_id}", "PUT")
update_lead = _route("/api/leads/{item_id}", "PUT")
delete_lead = _route("/api/leads/{item_id}", "DELETE")
create_line = _route("/api/quote-lines", "POST")
create_role = _route("/api/roles", "POST")
update_role = _route("/api/roles/{item_id}", "PUT")


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["role_divisions"])
    run(_seed())


async def _seed():
    db = server.db
    await db.roles.insert_many([
        {"id": "r-map", "tenant_id": T, "name": "MAP sales", "active": True, "permissions": _GRANTS, "divisions": ["MAP"]},
        {"id": "r-fm", "tenant_id": T, "name": "Furniture + MAP", "active": True, "permissions": _GRANTS,
         "divisions": ["Furniture", "MAP"]},
        {"id": "r-all", "tenant_id": T, "name": "Everyone's", "active": True, "permissions": _GRANTS, "divisions": []},
    ])
    for coll, owner in (("quotes", "by_user"), ("sales", "by_user")):
        await db[coll].insert_many([
            {"id": f"{coll}-{d or 'none'}", "tenant_id": T, "division": d, owner: "Someone", "customer": f"ZZ {d}",
             "date": "2026-11-10", "quote_no": f"AF-{i}", "sale_no": f"SO-{i}", "stage": "Quoted", "version": 1,
             "created_at": f"2026-11-0{i + 1}"}
            for i, d in enumerate(("Furniture", "MAP", "D&W", ""))])
    for coll in ("leads", "visitors"):
        await db[coll].insert_many([
            {"id": f"{coll}-furn", "tenant_id": T, "name": "ZZ F", "phone": "9000000001", "division": "Furniture",
             "divisions": ["Furniture"], "stage": "New", "date": "2026-11-10", "created_at": "1"},
            {"id": f"{coll}-map", "tenant_id": T, "name": "ZZ M", "phone": "9000000002", "division": "MAP",
             "divisions": ["MAP"], "stage": "New", "date": "2026-11-10", "created_at": "2"},
            {"id": f"{coll}-dw", "tenant_id": T, "name": "ZZ D", "phone": "9000000003", "division": "D&W",
             "divisions": ["D&W"], "stage": "New", "date": "2026-11-10", "created_at": "3"},
            # wants Doors & Windows first and MAP as well
            {"id": f"{coll}-both", "tenant_id": T, "name": "ZZ B", "phone": "9000000004", "division": "D&W",
             "divisions": ["D&W", "MAP"], "stage": "New", "date": "2026-11-10", "created_at": "4"},
            # nobody has said which division yet (a WhatsApp enquiry, an import)
            {"id": f"{coll}-none", "tenant_id": T, "name": "ZZ N", "phone": "9000000005", "division": "",
             "divisions": [], "stage": "New", "date": "2026-11-10", "created_at": "5"},
        ])


async def _ids(module, user):
    return sorted(r["id"] for r in await lists[module](user=user))


def test_the_rule_itself():
    roles = [{"id": "r", "divisions": ["MAP", " "]}, {"id": "off", "divisions": ["MAP"], "active": False},
             {"id": "open", "divisions": []}]
    assert perm.divisions_for({"role": "user", "role_id": "r"}, roles) == ["MAP"]
    assert perm.divisions_for({"role": "user", "role_id": "open"}, roles) is None
    assert perm.divisions_for({"role": "admin", "role_id": "r"}, roles) is None
    assert perm.divisions_for({"role": "user", "role_id": ""}, roles) is None
    assert perm.division_query(None) == {}
    assert perm.division_ok({"division": "D&W", "divisions": ["D&W", "MAP"]}, ["MAP"])
    assert perm.division_ok({"division": ""}, ["MAP"]) and perm.division_ok({}, ["MAP"])
    assert not perm.division_ok({"division": "Furniture"}, ["MAP"])
    assert perm.division_ok({"division": "Furniture"}, None)


def test_lists_show_only_the_roles_divisions():
    async def go():
        assert await _ids("quotes", MAP_REP) == ["quotes-MAP", "quotes-none"]
        assert await _ids("sales", MAP_REP) == ["sales-MAP", "sales-none"]
        assert await _ids("leads", MAP_REP) == ["leads-both", "leads-map", "leads-none"]
        # walk-ins are public read: every division's is listed (changing / converting one still isn't allowed)
        assert len(await _ids("visitors", MAP_REP)) == len(await _ids("visitors", ADMIN))
        # a Role for two divisions sees both
        assert await _ids("quotes", FURN_MAP) == ["quotes-Furniture", "quotes-MAP", "quotes-none"]
        assert await _ids("leads", FURN_MAP) == ["leads-both", "leads-furn", "leads-map", "leads-none"]
        # no division ticked, and an administrator: everything, as before
        for user in (EVERY, ADMIN):
            assert len(await _ids("quotes", user)) == 4 and len(await _ids("leads", user)) == 5
        # the company boundary is untouched by any of this
        assert await _ids("quotes", ELSEWHERE) == []
    run(go())


def test_another_divisions_quotation_cannot_be_opened_priced_or_printed():
    async def go():
        for call in (server.quote_workspace("quotes-D&W", user=MAP_REP), server.quote_pdf("quotes-D&W", user=MAP_REP),
                     server.quote_save_total("quotes-D&W", {"discount": 0}, user=MAP_REP),
                     server.quote_revise("quotes-D&W", user=MAP_REP),
                     update_quote("quotes-D&W", {"customer": "mine now"}, user=MAP_REP),
                     create_line(QuoteLineCreate(quote_id="quotes-D&W", description="x", rate=1), user=MAP_REP)):
            with pytest.raises(HTTPException) as e:
                await call
            assert e.value.status_code == 404
        assert (await server.db.quotes.find_one({"id": "quotes-D&W"}))["customer"] == "ZZ D&W"
        assert await server.db.quote_lines.count_documents({}) == 0
        # its own division's, and one with no division yet, open as usual
        assert (await server.quote_workspace("quotes-MAP", user=MAP_REP))["quote"]["id"] == "quotes-MAP"
        assert (await server.quote_workspace("quotes-none", user=MAP_REP))["quote"]["id"] == "quotes-none"
        line = await create_line(QuoteLineCreate(quote_id="quotes-MAP", description="Wall", qty=100, rate=220), user=MAP_REP)
        assert line["quote_id"] == "quotes-MAP"
    run(go())


def test_another_divisions_lead_and_walk_in_cannot_be_changed_or_converted():
    async def go():
        for call in (update_lead("leads-furn", {"name": "taken"}, user=MAP_REP), delete_lead("leads-furn", user=MAP_REP),
                     server.visitor_to_lead("visitors-furn", user=MAP_REP),
                     server.lead_to_quote("leads-furn", user=MAP_REP)):
            with pytest.raises(HTTPException) as e:
                await call
            assert e.value.status_code == 404
        assert (await server.db.leads.find_one({"id": "leads-furn"}))["name"] == "ZZ F"
        assert (await server.db.visitors.find_one({"id": "visitors-furn"})).get("converted_lead_id") is None
        # a lead that also wants MAP is theirs to work on
        assert (await update_lead("leads-both", {"remarks": "called"}, user=MAP_REP))["remarks"] == "called"
    run(go())


def test_records_are_made_and_kept_inside_the_roles_divisions():
    async def go():
        body = {"quote_no": "", "date": "2026-11-10", "customer": "ZZ New", "phone": "9000000099"}
        with pytest.raises(HTTPException) as e:
            await create_quote(QuoteCreate(**body, division="D&W"), user=MAP_REP)
        assert e.value.status_code == 403 and "MAP" in e.value.detail
        made = await create_quote(QuoteCreate(**body, division="MAP"), user=MAP_REP)
        assert made["division"] == "MAP"
        with pytest.raises(HTTPException) as e:                     # it can't be moved out of reach either
            await update_quote(made["id"], {"division": "Furniture"}, user=MAP_REP)
        assert e.value.status_code == 403
        assert (await update_quote(made["id"], {"division": "Furniture"}, user=FURN_MAP))["division"] == "Furniture"
        # a lead with no division yet becomes a quotation in the division its maker works in
        q = await server.lead_to_quote("leads-none", user=MAP_REP)
        assert q["division"] == "MAP"
    run(go())


def test_follow_ups_and_exports_stay_inside_the_divisions():
    async def go():
        got = await server.followups_summary(user=MAP_REP)
        rows = [l["id"] for bucket in got.values() if isinstance(bucket, list) for l in bucket if isinstance(l, dict) and "id" in l]
        assert rows and not any(i in ("leads-furn", "leads-dw") for i in rows)
        resp = await server.csv_export("leads", user=MAP_REP)
        text = "".join([chunk async for chunk in resp.body_iterator])
        assert "ZZ M" in text and "ZZ B" in text and "ZZ F" not in text and "ZZ D," not in text
        with pytest.raises(HTTPException) as e:
            await server.csv_import_commit("leads", file=None, mapping="{}", user=MAP_REP)
        assert e.value.status_code == 403
    run(go())


def test_a_roles_divisions_are_the_companys_own():
    async def go():
        role = await create_role(RoleCreate(name="D&W desk", permissions=[], divisions=["mdw", "MAP", "D&W", ""]), user=ADMIN)
        assert role["divisions"] == ["D&W", "MAP"]                 # spelt the company's way, each once
        assert (await update_role(role["id"], {"divisions": []}, user=ADMIN))["divisions"] == []
        with pytest.raises(HTTPException) as e:
            await update_role(role["id"], {"divisions": ["Lighting"]}, user=ADMIN)
        assert e.value.status_code == 400
        with pytest.raises(HTTPException) as e:                     # only an administrator sets them
            await update_role("r-map", {"divisions": []}, user=MAP_REP)
        assert e.value.status_code == 403
    run(go())
