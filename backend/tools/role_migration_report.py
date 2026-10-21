"""Turn a Role-migration preview into a readable report. Read-only: it changes nothing anywhere.

    # the real accounts: an administrator signs in and saves the preview (a GET, nothing is applied)
    #   GET /api/admin/role-migration            (or ?without_delete=true)
    python tools/role_migration_report.py preview.json > report.md

    # or in one step, straight from a running server (signs in, then makes ONE read-only GET; applies nothing)
    export CRM_ADMIN_USER=...  CRM_ADMIN_PASSWORD=...   # an administrator you approve for this; never put them in a file or in chat
    python tools/role_migration_report.py --fetch https://<api> --without-delete > report.md

    # the accounts the code itself seeds (mf, map, mdw, accounting, reception), as a stand-in
    python tools/role_migration_report.py --seeded [--without-delete] > report.md

The preview JSON holds usernames, display names and page lists, never PINs or tokens. Keep the real report
out of the public repository: it lists who can open what.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def render(plan: dict, title: str = "Role migration preview") -> str:
    accts = plan.get("accounts", [])
    out = [f"# {title}", "",
           f"Accounts needing a Role: **{len(accts)}**. Needing a person's review before they are moved: "
           f"**{plan.get('needs_review', 0)}**. Delete is {'**left out**' if plan.get('without_delete') else 'included where the old pages allowed it'}. "
           "Nothing in this report has been applied.", "",
           "| Account | Problem | Pages now | Proposed Role | Needs review | Reaches beyond its screens? |",
           "|---|---|---|---|---|---|"]
    for a in accts:
        pages = "all (unrestricted)" if a["pages"] is None else ", ".join(a["pages"]) or "none"
        broader = "yes (see below)" if a["flags"] else "no"
        review = a["review_reason"] if a["review"] else "no"
        out.append(f"| `{a['username']}` ({a['name']}) | {a['problem']} | {pages} | {a['proposed_role']} | {review} | {broader} |")
    out += ["", "## Per account: proposed permissions and where the Role reaches further than the screens", ""]
    for a in accts:
        out += [f"### `{a['username']}` ({a['name']})", ""]
        if not a["modules"]:
            out += ["No module would be granted: the account would still open nothing. Decide its Role by hand.", ""]
        else:
            out += ["| Module | Via page(s) | Actions |", "|---|---|---|"]
            for m in a["modules"]:
                d = a["module_detail"].get(m, {})
                out.append(f"| {m} | {', '.join(d.get('pages', []))}{'' if d.get('direct') else ' (mapped)'} | "
                           f"{', '.join(a['actions'].get(m, []))} on all records |")
            out.append("")
        if a["unmapped_pages"]:
            out += [f"Pages with no matching module (not granted, decide by hand): {', '.join(a['unmapped_pages'])}", ""]
        if a["flags"]:
            out += ["**Broader than its duties may need:**", ""] + [f"- {f}" for f in a["flags"]] + [""]
    out += ["## Reading this", "",
            "* *Mapped* means the page is not itself a module: the Role opens the whole module that guards it.",
            "* Every module is granted for **all records**, because that is what the account could already do through the API.",
            "* Approve and export are never granted by the migration. Payroll and leave are never granted by an unrestricted page list, and never with delete.",
            "* To narrow anyone: apply, then edit the Role in Role Manager (own/team scope, remove Delete, remove modules).", ""]
    return "\n".join(out)


def fetch_plan(base: str, without_delete: bool) -> dict:
    """Sign in as the administrator named in the environment and read the migration preview. Read-only: the only
    requests are POST /api/auth/login and GET /api/admin/role-migration."""
    import os
    import urllib.request
    user = os.environ.get("CRM_ADMIN_USER", "")
    secret = os.environ.get("CRM_ADMIN_PASSWORD", "") or os.environ.get("CRM_ADMIN_PIN", "")
    if not user or not secret:
        raise SystemExit("Set CRM_ADMIN_USER and CRM_ADMIN_PASSWORD in the environment (not on the command line).")
    base = base.rstrip("/")

    def call(method, path, body=None, token=None):
        req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())

    signed = call("POST", "/api/auth/login", {"username": user, "password": secret})
    if signed.get("must_set_password"):
        raise SystemExit("That account must choose its password first: sign in to the CRM once, then rerun.")
    token = signed["token"]
    return call("GET", "/api/admin/role-migration" + ("?without_delete=true" if without_delete else ""), token=token)


def seeded_plan(without_delete: bool) -> dict:
    import role_migration as rm
    import seed
    import server
    users = [{"id": u["username"], "username": u["username"], "name": u["name"], "role": u["role"], "pages": u["pages"]}
             for u in seed.SEED_USERS]
    return {**rm.propose(users, [], server.ROLE_MODULES, without_delete)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("preview", nargs="?", help="JSON saved from GET /api/admin/role-migration")
    ap.add_argument("--seeded", action="store_true", help="use the accounts the code seeds instead of a saved preview")
    ap.add_argument("--without-delete", action="store_true")
    ap.add_argument("--fetch", metavar="BASE_URL", help="read the preview from a running server (needs CRM_ADMIN_USER / CRM_ADMIN_PASSWORD)")
    args = ap.parse_args(argv)
    if args.fetch:
        print(render(fetch_plan(args.fetch, args.without_delete), "Role migration preview: live accounts"))
    elif args.seeded:
        print(render(seeded_plan(args.without_delete), "Role migration preview: the seeded shared logins"))
    elif args.preview:
        print(render(json.loads(Path(args.preview).read_text(encoding="utf-8"))))
    else:
        ap.error("give a preview.json or --seeded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
