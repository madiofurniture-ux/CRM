"""Turn a Role-migration preview into a readable report. Read-only: it changes nothing anywhere.

    # the real accounts: an administrator signs in and saves the preview (a GET, nothing is applied)
    #   GET /api/admin/role-migration            (or ?without_delete=true)
    python tools/role_migration_report.py preview.json > report.md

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
    args = ap.parse_args(argv)
    if args.seeded:
        print(render(seeded_plan(args.without_delete), "Role migration preview: the seeded shared logins"))
    elif args.preview:
        print(render(json.loads(Path(args.preview).read_text(encoding="utf-8"))))
    else:
        ap.error("give a preview.json or --seeded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
