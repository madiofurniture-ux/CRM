"""Deploy pipeline helpers (tools/render_deploy.py, tools/post_deploy_check.py): HTTP is faked, nothing leaves the test."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import post_deploy_check as pdc  # noqa: E402
import render_deploy as rd  # noqa: E402

SHA = "a" * 40
HOOK = "https://api.render.com/deploy/srv-x?key=SECRETKEY"


def fake(routes, calls=None):
    """routes: {(method, url-prefix): [responses...]}; the last response repeats."""
    def http(method, url, headers=None, timeout=60):
        if calls is not None:
            calls.append((method, url, headers or {}))
        for (m, prefix), answers in routes.items():
            if m == method and url.startswith(prefix):
                return answers.pop(0) if len(answers) > 1 else answers[0]
        raise AssertionError(f"unexpected {method} {url}")
    return http


def test_hook_carries_the_exact_commit_and_keeps_its_key():
    url = rd.hook_url(HOOK, SHA)
    assert url.startswith("https://api.render.com/deploy/srv-x?") and "key=SECRETKEY" in url and f"ref={SHA}" in url
    with pytest.raises(rd.DeployError):
        rd.hook_url("http://evil.example/deploy", SHA)


def test_full_deploy_waits_for_live_then_checks_environment(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(rd, "http", fake({
        ("POST", "https://api.render.com/deploy/"): [(200, {"deploy": {"id": "dep-1"}})],
        ("GET", "https://api.render.com/v1/services/srv-s/deploys/dep-1"):
            [(200, {"status": "build_in_progress"}), (200, {"status": "live"})],
        ("GET", "https://stg.example/api/health"): [(200, {"environment": "staging"})],
    }, calls))
    monkeypatch.setattr(rd.time, "sleep", lambda s: None)
    monkeypatch.setenv("RENDER_DEPLOY_HOOK", HOOK)
    monkeypatch.setenv("RENDER_API_KEY", "rk")
    assert rd.main(["--commit", SHA, "--api", "https://stg.example/", "--expect-env", "staging",
                    "--service-id", "srv-s"]) == 0
    out = capsys.readouterr().out
    assert "SECRETKEY" not in out                                   # the hook's key is never printed
    assert calls[1][2]["Authorization"] == "Bearer rk"


def test_failed_build_and_wrong_environment_fail(monkeypatch):
    monkeypatch.setattr(rd.time, "sleep", lambda s: None)
    monkeypatch.setattr(rd, "http", fake({("GET", "https://api.render.com/v1/"): [(200, {"status": "build_failed"})]}))
    with pytest.raises(rd.DeployError, match="build_failed"):
        rd.wait_render("srv", "dep", "k", 60)
    monkeypatch.setattr(rd, "http", fake({("GET", "https://x/api/health"): [(200, {"environment": "production"})]}))
    with pytest.raises(rd.DeployError, match="wrong server"):
        rd.check_env("https://x", "staging")


def test_without_api_key_it_waits_for_the_commit_on_ready(monkeypatch):
    monkeypatch.setattr(rd.time, "sleep", lambda s: None)
    monkeypatch.setattr(rd, "http", fake({("GET", "https://x/api/ready"):
                                          [(200, {"commit": "b" * 12}), (200, {"commit": SHA[:12]})]}))
    rd.wait_commit("https://x", SHA, "tok", 600)
    ticks = iter(range(0, 10_000, 100))
    monkeypatch.setattr(rd, "http", fake({("GET", "https://x/api/ready"): [(200, {"commit": "b" * 12})]}))
    with pytest.raises(rd.DeployError, match="still runs"):
        rd.wait_commit("https://x", SHA, "tok", 300, clock=lambda: next(ticks))


def test_refuses_without_hook_or_without_a_way_to_confirm(monkeypatch):
    monkeypatch.delenv("RENDER_DEPLOY_HOOK", raising=False)
    assert rd.main(["--commit", SHA, "--api", "https://x", "--expect-env", "staging"]) == 1
    monkeypatch.setenv("RENDER_DEPLOY_HOOK", HOOK)
    monkeypatch.delenv("RENDER_API_KEY", raising=False)
    monkeypatch.delenv("READY_TOKEN", raising=False)
    monkeypatch.setattr(rd, "http", fake({("POST", "https://api.render.com/"): [(200, {"deploy": {"id": "d"}})]}))
    assert rd.main(["--commit", SHA, "--api", "https://x", "--expect-env", "staging"]) == 1
    assert rd.main(["--commit", "abc", "--api", "https://x", "--expect-env", "staging"]) == 1


def test_site_check_passes_on_the_right_build_and_api(monkeypatch):
    monkeypatch.setattr(pdc, "http", fake({
        ("GET", "https://s.example/version.json"): [(200, {"commit": "c" * 40}), (200, {"commit": SHA})],
        ("GET", "https://s.example/api/health"): [(503, {"detail": "no API"}), (200, {"environment": "staging"})],
        ("GET", "https://s.example/"): [(200, '<div id="root"></div>')],
    }))
    assert pdc.check("https://s.example/", SHA, "staging", sleep=lambda s: None) == ["page", "version", "api"]


def test_site_check_fails_fast_when_staging_reaches_production(monkeypatch):
    monkeypatch.setattr(pdc, "http", fake({
        ("GET", "https://s.example/version.json"): [(200, {"commit": SHA})],
        ("GET", "https://s.example/api/health"): [(200, {"environment": "production"})],
        ("GET", "https://s.example/"): [(200, '<div id="root"></div>')],
    }))
    with pytest.raises(rd.DeployError, match="production"):
        pdc.check("https://s.example", SHA, "staging", sleep=lambda s: None)


def test_site_check_reports_an_old_build(monkeypatch):
    monkeypatch.setattr(pdc, "http", fake({
        ("GET", "https://s.example/version.json"): [(200, {"commit": "c" * 40})],
        ("GET", "https://s.example/api/health"): [(200, {"environment": "production"})],
        ("GET", "https://s.example/"): [(200, '<div id="root"></div>')],
    }))
    with pytest.raises(rd.DeployError, match="version.json has cccccccccccc"):
        pdc.check("https://s.example", SHA, "production", tries=2, sleep=lambda s: None)
