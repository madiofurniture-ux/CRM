"""Per-tenant feature flags (feature_flags.py, settings key "feature_flags").

Covers: unknown-flag rejection, default resolution, per-tenant isolation,
admin-only write, and the audit trail on toggle.
"""
import asyncio
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import feature_flags as ff  # noqa: E402
import server  # noqa: E402

ADMIN = {"id": "u1", "tenant_id": "madio", "name": "Admin", "role": "admin", "username": "admin"}
STAFF = {"id": "u2", "tenant_id": "madio", "name": "Staff", "role": "staff", "username": "staff"}
OTHER_ADMIN = {"id": "u9", "tenant_id": "lucent", "name": "Lucent Admin", "role": "admin", "username": "ladmin"}

TEST_FLAGS = {
    "custom_quote_terms": ("Custom quote terms", False, "Lets a tenant override default quote wording."),
    "always_on_demo_flag": ("Always-on demo flag", True, "Exists to prove defaults flow through."),
}


def run(coro):
    return asyncio.run(coro)


def _route(path, method="GET"):
    for r in server.api.routes:
        if getattr(r, "path", None) == path and method in getattr(r, "methods", ()):
            return r.endpoint
    raise AssertionError(f"no {method} {path} route")


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    mock = AsyncMongoMockClient()["feature_flags_test"]
    monkeypatch.setattr(server, "db", mock)
    monkeypatch.setattr(ff, "FEATURE_FLAGS", TEST_FLAGS)
    return mock


def test_resolve_flags_is_pure_and_defaults_unset_keys():
    assert ff.resolve_flags(None) == {"custom_quote_terms": False, "always_on_demo_flag": True}
    assert ff.resolve_flags({"custom_quote_terms": True}) == {
        "custom_quote_terms": True, "always_on_demo_flag": True,
    }
    # A key no longer in the registry is dropped, not carried forward.
    assert ff.resolve_flags({"retired_flag": True}) == {
        "custom_quote_terms": False, "always_on_demo_flag": True,
    }


def test_has_feature_fails_closed_on_unknown_key():
    assert ff.has_feature({"custom_quote_terms": True}, "custom_quote_terms") is True
    assert ff.has_feature({}, "nope_not_registered") is False
    assert ff.has_feature(None, "custom_quote_terms") is False


def test_feature_flag_routes_end_to_end():
    get_flags = _route("/api/feature-flags")
    put_flag = _route("/api/feature-flags/{key}", "PUT")

    async def go():
        out = await get_flags(user=ADMIN)
        assert out["custom_quote_terms"]["enabled"] is False
        assert out["always_on_demo_flag"]["enabled"] is True
        assert out["custom_quote_terms"]["label"] == "Custom quote terms"

        # Any authenticated user can read (frontend gates UI on this).
        assert (await get_flags(user=STAFF))["custom_quote_terms"]["enabled"] is False

        # Unknown flag key is refused.
        with pytest.raises(HTTPException) as e:
            await put_flag("does_not_exist", {"enabled": True}, user=ADMIN)
        assert e.value.status_code == 404

        # Admin toggles it on.
        updated = await put_flag("custom_quote_terms", {"enabled": True}, user=ADMIN)
        assert updated["enabled"] is True
        assert (await get_flags(user=ADMIN))["custom_quote_terms"]["enabled"] is True

        # Write requires admin.
        route = next(r for r in server.api.routes if getattr(r, "path", "") == "/api/feature-flags/{key}")
        assert any(d.call is server.require_admin for d in route.dependant.dependencies)

        # Other tenant never sees MADIO's toggle.
        assert (await get_flags(user=OTHER_ADMIN))["custom_quote_terms"]["enabled"] is False

        # Audit trail recorded the change.
        logs = await server.db.audit_log.find({"action": "feature_flag_changed"}).to_list(None)
        assert logs and "Custom quote terms: on" in logs[0]["detail"]
    run(go())
