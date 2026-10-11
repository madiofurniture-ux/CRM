"""Prove staging shares nothing with production, without ever printing a secret.

Run it once inside each environment (the Render shell, or locally with that environment's variables exported):

    python tools/isolation_check.py --out staging.json           # on staging
    python tools/isolation_check.py --out production.json --production   # on production (read-only: it only reads environment variables)
    python tools/isolation_check.py --out staging.json --compare production.json

It reports non-secret values (environment name, database name, storage backend and folder), whether each
integration variable is SET (true/false, never its value), and a short fingerprint (the first 10 characters of a
SHA-256) of the values that must differ between environments: the database host and user, the signing key, the
SharePoint app and secret, the WhatsApp token. Equal fingerprints in two environments mean the two share that
value. A fingerprint cannot be turned back into the secret. Keep the JSON files out of the repository anyway.

Exit code 0 only when every check passes (and, with --compare, nothing is shared).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from urllib.parse import urlparse

PROD_FOLDER = "CRM Images and content"
MESSAGING = ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_TENANT_ID", "WHATSAPP_VERIFY_TOKEN")
SET_FLAGS = MESSAGING + ("SHAREPOINT_TENANT_ID", "SHAREPOINT_CLIENT_ID", "SHAREPOINT_CLIENT_SECRET", "SHEETS_API_KEY",
                         "TALLY_CONNECTOR_KEY", "SEED_PINS", "JWT_SECRET", "MONGO_URL")


def fp(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:10] if value else ""


def _mongo_parts(url: str) -> tuple[str, str]:
    try:
        u = urlparse(url)
        return (u.hostname or ""), (u.username or "")
    except ValueError:
        return "", ""


def collect(env=None) -> dict:
    e = env if env is not None else os.environ
    get = lambda k: (e.get(k) or "").strip()                                   # noqa: E731
    host, user = _mongo_parts(get("MONGO_URL"))
    out = {
        "environment": get("APP_ENV").lower() or "production",
        "db_name": get("DB_NAME"),
        "storage_backend": (get("STORAGE_BACKEND") or "local").lower(),
        "sharepoint_folder": get("SHAREPOINT_FOLDER"),
        "sharepoint_site": get("SHAREPOINT_SITE_URL"),
        "cors_origins": get("CORS_ORIGINS"),
        "roleless_bridge_on": get("ALLOW_ROLELESS_ACCOUNTS").lower() in ("1", "true", "yes", "on"),
        "is_set": {k: bool(get(k)) for k in SET_FLAGS},
        "fingerprints": {
            "mongo_host": fp(host), "mongo_user": fp(user), "mongo_host_and_user": fp(f"{host}|{user}"),
            "jwt_secret": fp(get("JWT_SECRET")),
            "sharepoint_client_id": fp(get("SHAREPOINT_CLIENT_ID")), "sharepoint_client_secret": fp(get("SHAREPOINT_CLIENT_SECRET")),
            "whatsapp_token": fp(get("WHATSAPP_TOKEN")),
        },
    }
    return out


def staging_checks(r: dict) -> list:
    """(name, ok, why) for an environment that is supposed to be staging."""
    storage_ok = r["storage_backend"] == "local" and not r["is_set"].get("SHAREPOINT_CLIENT_SECRET") or (
        r["storage_backend"] == "sharepoint" and bool(r["sharepoint_folder"]) and r["sharepoint_folder"] != PROD_FOLDER)
    return [
        ("APP_ENV is staging", r["environment"] == "staging", r["environment"]),
        ("database name contains 'staging'", "staging" in r["db_name"].lower(), r["db_name"] or "(unset)"),
        ("a database connection is configured", r["is_set"]["MONGO_URL"], ""),
        ("its own signing key is set", r["is_set"]["JWT_SECRET"], ""),
        ("storage: uploads refused, or a separate SharePoint folder", storage_ok,
         f"{r['storage_backend']} / folder {r['sharepoint_folder'] or '(none)'}"),
        ("no WhatsApp variable is set (nothing can be sent, webhook off)", not any(r["is_set"][k] for k in MESSAGING),
         ", ".join(k for k in MESSAGING if r["is_set"][k]) or ""),
        ("the Role-less bridge is off", not r["roleless_bridge_on"], ""),
        ("no Sheets or Tally key", not (r["is_set"]["SHEETS_API_KEY"] or r["is_set"]["TALLY_CONNECTOR_KEY"]), ""),
    ]


def shared_with(r: dict, other: dict) -> list:
    """What staging has in common with production (each item is a failure)."""
    shared = []
    for k, v in r["fingerprints"].items():
        if v and v == other["fingerprints"].get(k):
            shared.append(f"{k} is identical")
    if r["db_name"] and r["db_name"] == other["db_name"]:
        shared.append("database name is identical")
    if r["sharepoint_folder"] and r["sharepoint_folder"] == other["sharepoint_folder"]:
        shared.append("SharePoint folder is identical")
    return shared


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", help="write the report here (JSON); keep it out of the repository")
    ap.add_argument("--compare", help="the other environment's report (production's), to detect shared values")
    ap.add_argument("--production", action="store_true", help="only record this environment (run it on production); do not judge it as staging")
    args = ap.parse_args(argv)
    r = collect()
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(r, f, indent=1, sort_keys=True)
    print(json.dumps({k: v for k, v in r.items() if k != "cors_origins"}, indent=1, sort_keys=True))
    ok = True
    if not args.production:
        print("\nStaging checks:")
        for name, good, why in staging_checks(r):
            ok = ok and good
            print(f"  {'PASS' if good else 'FAIL'}  {name}" + (f"   ({why})" if why and not good else ""))
    if args.compare:
        with open(args.compare, encoding="utf-8") as f:
            other = json.load(f)
        shared = shared_with(r, other)
        print("\nShared with the other environment:")
        for s in shared:
            print(f"  FAIL  {s}")
        if not shared:
            print("  PASS  nothing shared (database host/user, signing key, SharePoint app/secret, WhatsApp token, names, folder)")
        ok = ok and not shared
        if other.get("environment") == r["environment"]:
            print("  FAIL  both reports say the same environment; did you run it in both places?")
            ok = False
    print("\nISOLATION PASS" if ok else "\nISOLATION FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
