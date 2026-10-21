"""REQUIRE_JWT_SECRET (set by docker-compose.yml) makes the API refuse to start
without a strong signing key; without it nothing changes."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import auth  # noqa: E402


def test_guard_off_by_default(monkeypatch):
    monkeypatch.delenv("REQUIRE_JWT_SECRET", raising=False)
    monkeypatch.delenv("JWT_SECRET", raising=False)
    auth.check_secret_config()


@pytest.mark.parametrize("secret", ["", "short-secret"])
def test_guard_refuses_missing_or_weak_secret(monkeypatch, secret):
    monkeypatch.setenv("REQUIRE_JWT_SECRET", "1")
    monkeypatch.setenv("JWT_SECRET", secret)
    with pytest.raises(RuntimeError):
        auth.check_secret_config()


def test_guard_accepts_strong_secret(monkeypatch):
    monkeypatch.setenv("REQUIRE_JWT_SECRET", "1")
    monkeypatch.setenv("JWT_SECRET", "x" * 48)
    auth.check_secret_config()
