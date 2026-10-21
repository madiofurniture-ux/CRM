"""SEED_MODE=clean: a new customer's install starts with one admin for the
owner company and no sample data (seed.seed_clean)."""
import asyncio
import sys
from pathlib import Path

import pytest
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from auth import verify_pin  # noqa: E402
import seed  # noqa: E402


def run(c):
    return asyncio.run(c)


def test_clean_install_creates_only_the_owner_admin(monkeypatch):
    monkeypatch.setenv("OWNER_ADMIN_USER", "Owner")
    monkeypatch.setenv("OWNER_ADMIN_PIN", "246810")

    async def go():
        db = AsyncMongoMockClient()["clean_seed"]
        out = await seed.seed_clean(db, "acme")
        assert out == {"username": "owner", "pin_generated": False}
        users = await db.users.find({}).to_list(10)
        assert len(users) == 1 and users[0]["tenant_id"] == "acme" and users[0]["role"] == "admin"
        assert verify_pin("246810", users[0]["pin_hash"])
        for coll in ("visitors", "inventory", "leads", "quotes", "sales", "projects"):
            assert await db[coll].count_documents({}) == 0, coll
        assert await seed.seed_clean(db, "acme") is None          # idempotent
        assert await db.users.count_documents({}) == 1
    run(go())


def test_clean_install_generates_a_pin_when_none_is_given(monkeypatch, capsys):
    monkeypatch.delenv("OWNER_ADMIN_USER", raising=False)
    monkeypatch.delenv("OWNER_ADMIN_PIN", raising=False)

    async def go():
        db = AsyncMongoMockClient()["clean_seed2"]
        out = await seed.seed_clean(db, "acme")
        assert out == {"username": "admin", "pin_generated": True}
    run(go())
    assert "PIN:" in capsys.readouterr().out


def test_bad_owner_pin_is_refused(monkeypatch):
    monkeypatch.setenv("OWNER_ADMIN_PIN", "12")
    with pytest.raises(ValueError):
        run(seed.seed_clean(AsyncMongoMockClient()["clean_seed3"], "acme"))
