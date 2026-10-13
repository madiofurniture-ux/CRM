"""The isolation check never prints a secret and catches anything staging shares with production."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import isolation_check as ic  # noqa: E402

SECRET = "s3cr3t-value-that-must-never-appear"
PROD = {"MONGO_URL": f"mongodb+srv://produser:{SECRET}@cluster0.prod.mongodb.net/?x=1", "DB_NAME": "madio_crm", "JWT_SECRET": SECRET + "-jwt",
        "STORAGE_BACKEND": "sharepoint", "SHAREPOINT_FOLDER": "CRM Images and content", "SHAREPOINT_CLIENT_ID": "app-id-prod",
        "SHAREPOINT_CLIENT_SECRET": SECRET + "-sp", "SHAREPOINT_TENANT_ID": "t", "WHATSAPP_TOKEN": SECRET + "-wa"}
STAGING = {"APP_ENV": "staging", "MONGO_URL": f"mongodb+srv://stageuser:{SECRET}x@cluster1.stage.mongodb.net/", "DB_NAME": "madio_crm_staging",
           "JWT_SECRET": "different-jwt", "CORS_ORIGINS": "https://staging.example"}


def _run(tmp_path, monkeypatch, env, argv=()):
    for k in list(ic.os.environ):
        if k in ic.SET_FLAGS or k in ("APP_ENV", "DB_NAME", "STORAGE_BACKEND", "SHAREPOINT_FOLDER", "SHAREPOINT_SITE_URL", "CORS_ORIGINS", "ALLOW_ROLELESS_ACCOUNTS"):
            monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return ic.main(list(argv))


def test_a_clean_staging_passes_and_no_secret_is_printed(tmp_path, monkeypatch, capsys):
    prod = tmp_path / "prod.json"
    assert _run(tmp_path, monkeypatch, PROD, ["--out", str(prod), "--production"]) == 0       # production is only recorded, not judged as staging
    out = tmp_path / "stage.json"
    rc = _run(tmp_path, monkeypatch, STAGING, ["--out", str(out), "--compare", str(prod)])
    shown = capsys.readouterr().out + out.read_text() + prod.read_text()
    assert rc == 0 and "ISOLATION PASS" in shown
    assert SECRET not in shown and "produser" not in shown and "stageuser" not in shown      # no secret, host or user name leaks
    assert "cluster0" not in shown and "cluster1" not in shown
    assert json.loads(out.read_text())["is_set"]["JWT_SECRET"] is True


def test_every_shared_value_is_caught(tmp_path, monkeypatch, capsys):
    prod = tmp_path / "prod.json"
    _run(tmp_path, monkeypatch, PROD, ["--out", str(prod), "--production"])
    capsys.readouterr()
    for label, env in (
        ("same database host and user", {**STAGING, "MONGO_URL": PROD["MONGO_URL"]}),
        ("same signing key", {**STAGING, "JWT_SECRET": PROD["JWT_SECRET"]}),
        ("same SharePoint app", {**STAGING, "SHAREPOINT_CLIENT_ID": PROD["SHAREPOINT_CLIENT_ID"], "STORAGE_BACKEND": "sharepoint", "SHAREPOINT_FOLDER": "Staging Test"}),
        ("same WhatsApp token", {**STAGING, "WHATSAPP_TOKEN": PROD["WHATSAPP_TOKEN"]}),
        ("same database name", {**STAGING, "DB_NAME": "madio_crm"}),
    ):
        assert _run(tmp_path, monkeypatch, env, ["--compare", str(prod)]) == 1, label
        assert "ISOLATION FAIL" in capsys.readouterr().out, label


def test_each_staging_rule_fails_when_broken(tmp_path, monkeypatch, capsys):
    cases = {
        "not staging": {**STAGING, "APP_ENV": "production"},
        "database not named staging": {**STAGING, "DB_NAME": "madio_crm"},
        "production's SharePoint folder": {**STAGING, "STORAGE_BACKEND": "sharepoint", "SHAREPOINT_FOLDER": ic.PROD_FOLDER},
        "WhatsApp configured": {**STAGING, "WHATSAPP_TOKEN": "x"},
        "bridge left on": {**STAGING, "ALLOW_ROLELESS_ACCOUNTS": "1"},
        "no signing key": {k: v for k, v in STAGING.items() if k != "JWT_SECRET"},
        "tally key": {**STAGING, "TALLY_CONNECTOR_KEY": "x"},
    }
    for label, env in cases.items():
        rc = _run(tmp_path, monkeypatch, env)
        out = capsys.readouterr().out
        assert rc == 1 and "FAIL" in out, label
    assert _run(tmp_path, monkeypatch, STAGING) == 0


def test_running_it_in_both_places_is_required(tmp_path, monkeypatch, capsys):
    a = tmp_path / "a.json"
    _run(tmp_path, monkeypatch, STAGING, ["--out", str(a)])
    capsys.readouterr()
    assert _run(tmp_path, monkeypatch, STAGING, ["--compare", str(a)]) == 1       # the same environment twice proves nothing
