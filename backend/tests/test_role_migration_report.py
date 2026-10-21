"""The migration report is read-only and says plainly where a Role would reach beyond an account's screens."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import role_migration_report as rr  # noqa: E402


def test_the_seeded_accounts_report_names_each_account_and_what_it_would_get():
    md = rr.render(rr.seeded_plan(False), "T")
    for who in ("mf", "map", "mdw", "accounting", "reception"):
        assert f"### `{who}`" in md
    assert "`promoter`" not in md and "`admin`" not in md                  # administrators need no Role
    assert "Nothing in this report has been applied." in md
    assert "all records" in md and "(mapped)" in md
    assert "can delete records in:" in md                                  # the default keeps the old delete


def test_without_delete_removes_delete_from_the_report():
    md = rr.render(rr.seeded_plan(True))
    assert "can delete records in:" not in md and "(no delete)" in md
    assert not [ln for ln in md.splitlines() if "on all records" in ln and "delete" in ln]
    assert [ln for ln in rr.render(rr.seeded_plan(False)).splitlines() if "on all records" in ln and "delete" in ln]


def test_a_saved_preview_renders_and_the_cli_prints_it(tmp_path, capsys):
    f = tmp_path / "preview.json"
    f.write_text(json.dumps(rr.seeded_plan(False)))
    assert rr.main([str(f)]) == 0
    assert "Role migration preview" in capsys.readouterr().out
    assert rr.main(["--seeded"]) == 0


def test_fetch_signs_in_and_makes_only_the_read_only_preview_request(monkeypatch, capsys):
    import http.server
    import threading
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def _send(self, obj):
            body = json.dumps(obj).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)

        def do_POST(self):
            seen.append(("POST", self.path)); self.rfile.read(int(self.headers.get("Content-Length", 0))); self._send({"token": "t"})

        def do_GET(self):
            seen.append(("GET", self.path, self.headers.get("Authorization"))); self._send(rr.seeded_plan("without_delete=true" in self.path))

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    monkeypatch.setenv("CRM_ADMIN_USER", "admin"); monkeypatch.setenv("CRM_ADMIN_PIN", "0000")
    try:
        assert rr.main(["--fetch", base, "--without-delete"]) == 0
    finally:
        srv.shutdown()
    out = capsys.readouterr().out
    assert "live accounts" in out and "(no delete)" in out and "0000" not in out
    assert seen == [("POST", "/api/auth/login"), ("GET", "/api/admin/role-migration?without_delete=true", "Bearer t")]


def test_fetch_refuses_without_credentials_in_the_environment(monkeypatch):
    import pytest
    monkeypatch.delenv("CRM_ADMIN_USER", raising=False); monkeypatch.delenv("CRM_ADMIN_PIN", raising=False)
    monkeypatch.delenv("CRM_ADMIN_PASSWORD", raising=False)
    with pytest.raises(SystemExit):
        rr.main(["--fetch", "http://127.0.0.1:9"])
