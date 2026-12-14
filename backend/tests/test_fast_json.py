"""Faster responses (fast_json.py): plain dicts and lists skip FastAPI's jsonable_encoder walk, gzip runs at level 6,
and start-up upkeep runs in the background. Synthetic data only."""
import asyncio
import datetime
import decimal
import enum
import json
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from pydantic import BaseModel
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402
import fast_json  # noqa: E402
import server  # noqa: E402

T = server.DEFAULT_TENANT
ADMIN = {"Authorization": "Bearer " + auth.create_token("a1", "boss", "admin")}


class Colour(enum.Enum):
    RED = "red"


class Size(str, enum.Enum):
    BIG = "big"


class Item(BaseModel):
    name: str
    at: datetime.date


def _old_way(content) -> bytes:
    """What every response was before: jsonable_encoder, then Starlette's JSONResponse."""
    return JSONResponse(jsonable_encoder(content)).body


def _new_way(content) -> bytes:
    return server.SafeJSONResponse(fast_json.Raw(content)).body


SAMPLE = [{
    "id": "q1", "quote_no": "Q-0001", "customer": "Rāma Kṛṣṇa ₹", "grand_total": 125000.5, "qty": 3, "ok": True,
    "none": None, "date": datetime.date(2026, 12, 14), "created_at": datetime.datetime(2026, 12, 14, 9, 30, 5, 123),
    "aware": datetime.datetime(2026, 12, 14, 9, 30, tzinfo=datetime.timezone.utc), "slot": datetime.time(10, 15),
    "gap": datetime.timedelta(minutes=90), "rate": decimal.Decimal("18.50"), "whole": decimal.Decimal("7"),
    "tags": {"a"}, "uid": uuid.UUID("12345678-1234-5678-1234-567812345678"), "colour": Colour.RED,
    "size": Size.BIG, "raw": b"abc", "line_items": [{"sku": "S1", "rate": 10, "nested": {"x": [1, 2.5, "y"]}}],
    1: "int key", (): [],
} for _ in range(2)]
SAMPLE[1].pop(())     # a tuple key can't go through json.dumps: the first row tests the fallback


def test_same_bytes_as_before_for_the_types_the_crm_stores():
    rows = [SAMPLE[1], {**SAMPLE[1], "id": "q2"}]
    assert _new_way(rows) == _old_way(rows)
    assert fast_json.unwrap(fast_json.Raw(rows))[0] is not None          # really went the fast way
    assert _new_way({"rows": rows, "count": 2}) == _old_way({"rows": rows, "count": 2})


def test_unknown_values_fall_back_to_the_old_encoder():
    content = {"item": Item(name="Sofa", at=datetime.date(2026, 1, 2)), "n": 1}
    assert fast_json.unwrap(fast_json.Raw(content))[0] is None
    assert _new_way(content) == _old_way(content)
    with pytest.raises(TypeError):
        _old_way(SAMPLE)                    # a tuple key: the old way couldn't send it either
    with pytest.raises(TypeError):
        _new_way(SAMPLE)


def test_nan_still_goes_out_as_null():
    content = [{"value": float("nan"), "at": datetime.date(2026, 3, 4)}]
    assert json.loads(_new_way(content)) == [{"value": None, "at": "2026-03-04"}]


def test_every_route_answers_with_safe_json_response():
    # fast_json.install() hands unencoded content to the response class, which only SafeJSONResponse reads.
    wrong = [r.path for r in server.app.routes
             if isinstance(r, APIRoute) and r.response_class is not server.SafeJSONResponse]
    assert wrong == []


def test_routes_with_a_response_model_still_use_it():
    import fastapi.routing
    route = next(r for r in server.app.routes if isinstance(r, APIRoute) and r.path == "/api/projects"
                 and "GET" in r.methods)
    assert route.response_field is not None
    out = asyncio.run(fastapi.routing.serialize_response(field=route.response_field, response_content=[{"a": 1}]))
    assert out == [{"a": 1}] and not isinstance(out, fast_json.Raw)


@pytest.fixture
def client(monkeypatch):
    db = AsyncMongoMockClient()["fast_json"]
    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.app.state, "db", db)
    asyncio.run(db.users.insert_one({"id": "a1", "tenant_id": T, "username": "boss", "name": "Boss",
                                     "role": "admin"}))
    return TestClient(server.app), db


def test_a_real_list_comes_back_whole(client):
    c, db = client
    asyncio.run(db.customers.insert_many([
        {"id": f"c{i}", "tenant_id": T, "code": f"C{i:04d}", "name": f"ZZ Customer {i}", "phone": f"90000000{i:02d}",
         "created_at": datetime.datetime(2026, 12, 1, 10, i)} for i in range(30)]))
    r = c.get("/api/customers", headers={**ADMIN, "Accept-Encoding": "gzip"})
    assert r.status_code == 200, r.text
    assert r.headers.get("content-encoding") == "gzip"
    rows = r.json()
    assert len(rows) == 30
    assert rows[0]["created_at"].startswith("2026-12-01T10:")


def test_gzip_runs_at_level_6():
    gz = [m for m in server.app.user_middleware if m.cls is GZipMiddleware]
    assert len(gz) == 1
    assert gz[0].kwargs.get("compresslevel") == 6


def test_start_up_does_not_wait_for_upkeep(monkeypatch):
    held = {}

    async def slow_upkeep():
        held["started"] = True
        await asyncio.sleep(3600)

    async def nothing(*a, **k):
        return None

    async def uniques():
        held["uniques"] = True

    monkeypatch.setattr(server, "_startup_upkeep", slow_upkeep)
    monkeypatch.setattr(server, "_unique_indexes", uniques)
    monkeypatch.setattr(server, "_agent_task_dispatch_loop", nothing)
    monkeypatch.setattr(server, "_merge_vendor_orders", nothing)
    monkeypatch.setattr(server, "_merge_vendor_orders_later", nothing)
    monkeypatch.delitem(sys.modules, "pytest")

    async def go():
        await asyncio.wait_for(server.startup(), timeout=5)    # would hang for an hour if it waited
        await asyncio.sleep(0)
        task = server._upkeep_task
        assert held.get("uniques")                             # duplicates are blocked before anyone can save
        assert task is not None and not task.done() and held.get("started")
        task.cancel()

    asyncio.run(go())
    monkeypatch.setattr(server, "_upkeep_task", None)


def test_upkeep_errors_are_logged_not_raised(monkeypatch, caplog):
    async def broken():
        raise RuntimeError("index build failed")

    monkeypatch.setattr(server, "_startup_upkeep_steps", broken)
    asyncio.run(server._startup_upkeep())
    assert "Start-up upkeep stopped early" in caplog.text


def test_unique_indexes_exist_before_the_server_answers(monkeypatch):
    db = AsyncMongoMockClient()["fast_json_uniques"]
    monkeypatch.setattr(server, "db", db)
    asyncio.run(server._unique_indexes())
    customers = asyncio.run(db.customers.index_information())
    assert any(i.get("unique") and i["key"] == [("tenant_id", 1), ("phone", 1)] for i in customers.values())
    counters = asyncio.run(db.record_counters.index_information())
    assert any(i.get("unique") for i in counters.values())
    users = asyncio.run(db.users.index_information())
    assert any(i.get("unique") and i["key"] == [("username", 1)] for i in users.values())
