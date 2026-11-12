"""tenant_cache.py: a few seconds' memory of a company's Roles and hide rules, dropped when this server changes them.
The user's own record is never remembered."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import server  # noqa: E402
import tenant_cache as tc  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "acme", "name": "Admin", "role": "admin", "username": "admin"}
OTHER = {"id": "u9", "tenant_id": "globex", "name": "G", "role": "admin", "username": "g"}


@pytest.fixture(autouse=True)
def _on(monkeypatch):
    monkeypatch.setenv("TENANT_CACHE_SECONDS", "10")
    monkeypatch.setattr(server, "db", AsyncMongoMockClient()["cache_test"])
    tc.drop()
    yield
    tc.drop()


def run(c):
    return asyncio.run(c)


def test_loads_once_within_the_time_and_again_after_it(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(tc.time, "monotonic", lambda: clock[0])
    calls = []

    async def loader():
        calls.append(1)
        return {"n": len(calls)}

    async def go():
        db = object()
        assert (await tc.get(db, "acme", "roles", loader)) == {"n": 1}
        assert (await tc.get(db, "acme", "roles", loader)) == {"n": 1}
        clock[0] += 9.9
        assert (await tc.get(db, "acme", "roles", loader)) == {"n": 1}
        clock[0] += 0.2
        assert (await tc.get(db, "acme", "roles", loader)) == {"n": 2}
        assert len(calls) == 2
    run(go())


def test_each_company_name_and_database_has_its_own_entry():
    async def go():
        a, b = object(), object()

        async def mk(v):
            return v
        assert await tc.get(a, "acme", "roles", lambda: mk(1)) == 1
        assert await tc.get(a, "globex", "roles", lambda: mk(2)) == 2
        assert await tc.get(a, "acme", "fy", lambda: mk(3)) == 3
        assert await tc.get(b, "acme", "roles", lambda: mk(4)) == 4
        assert await tc.get(a, "acme", "roles", lambda: mk(99)) == 1
        tc.drop("acme", "roles")
        assert await tc.get(a, "acme", "roles", lambda: mk(5)) == 5
        assert await tc.get(a, "globex", "roles", lambda: mk(99)) == 2          # another company untouched
        tc.drop()
        assert await tc.get(a, "globex", "roles", lambda: mk(6)) == 6
    run(go())


def test_callers_get_their_own_copy_and_zero_switches_it_off(monkeypatch):
    async def go():
        db = object()

        async def mk():
            return [{"a": 1}]
        first = await tc.get(db, "t", "roles", mk)
        first[0]["a"] = 99
        again = await tc.get(db, "t", "roles", mk)
        assert again == [{"a": 1}]
        again[0]["a"] = 5
        assert (await tc.get(db, "t", "roles", mk)) == [{"a": 1}]
        monkeypatch.setenv("TENANT_CACHE_SECONDS", "0")
        n = []

        async def count():
            n.append(1)
            return len(n)
        assert (await tc.get(db, "t", "x", count), await tc.get(db, "t", "x", count)) == (1, 2)
    run(go())


def _route(path, method):
    return next(r.endpoint for r in server.api.routes if getattr(r, "path", None) == path and method in r.methods)


def test_role_edits_show_at_once_but_a_direct_database_change_waits_for_the_time():
    async def go():
        from models import RoleCreate
        create, update, delete = (_route("/api/roles", "POST"), _route("/api/roles/{item_id}", "PUT"),
                                  _route("/api/roles/{item_id}", "DELETE"))
        assert await server._roles_for(ADMIN) == []
        await server.db.roles.insert_one({"id": "direct", "tenant_id": "acme", "name": "Direct", "permissions": []})
        assert await server._roles_for(ADMIN) == []                       # remembered: written behind the server's back
        made = await create(RoleCreate(name="ZZ Sales", permissions=[{"module": "leads", "view": True}]), user=ADMIN)
        names = {r["name"] for r in await server._roles_for(ADMIN)}
        assert names == {"Direct", "ZZ Sales"}                            # the server's own write dropped the memory
        await update(made["id"], {"name": "ZZ Sales 2", "permissions": [{"module": "leads", "view": False}]}, user=ADMIN)
        assert {r["name"] for r in await server._roles_for(ADMIN)} == {"Direct", "ZZ Sales 2"}
        sales = next(r for r in await server._roles_for(ADMIN) if r["name"] == "ZZ Sales 2")
        assert not any(p.get("view") for p in sales["permissions"] if p["module"] == "leads")
        await delete(made["id"], user=ADMIN)
        assert {r["name"] for r in await server._roles_for(ADMIN)} == {"Direct"}
        assert await server._roles_for(OTHER) == []                       # another company never sees acme's
    run(go())


def test_changing_the_hide_rules_shows_at_once():
    async def go():
        assert (await server.visibility_settings(ADMIN))["hidden_fys"] == []
        await server._save_fy_settings({"hidden_fys": ["2023-24"]}, ADMIN)
        assert (await server.visibility_settings(ADMIN))["hidden_fys"] == ["2023-24"]
        assert (await server.visibility_settings(OTHER))["hidden_fys"] == []
    run(go())


def test_a_deactivated_account_is_refused_at_once_even_with_the_memory_on():
    async def go():
        from starlette.requests import Request
        await server.db.users.insert_one({"id": "u5", "tenant_id": "acme", "username": "zz", "name": "ZZ", "role": "user",
                                          "active": True})
        server.app.state.db = server.db
        token = auth.create_token("u5", "zz", "user")

        def req():
            return Request({"type": "http", "headers": [(b"authorization", f"Bearer {token}".encode())], "path": "/api/x",
                            "app": server.app, "method": "GET", "query_string": b""})
        assert (await auth.get_current_user(req()))["id"] == "u5"
        await server.db.users.update_one({"id": "u5"}, {"$set": {"active": False}})
        with pytest.raises(Exception) as e:
            await auth.get_current_user(req())
        assert getattr(e.value, "status_code", None) == 401
    run(go())
