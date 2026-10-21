# Every non-admin account needs a Role (F14)

**What changed.** An account with no Role used to be able to view, create, edit and delete on every
module through the API; only the screens its `pages` list showed stood in the way. Now an account
without a valid Role (none assigned, the Role was deleted, belongs to another company, or is switched
off) can sign in and open **nothing**. It sees "No Role assigned". Administrators are unaffected.
Approving and exporting never came with a page and are not granted by the migration.

## Before you deploy this (so nobody is locked out)

Pick one:

**A. Migrate first (recommended).** After the deploy, before staff arrive:
1. Sign in as an administrator.
2. `GET /api/admin/role-migration` lists every account that needs a Role, the Role it would get
   (named `Migrated: leads, quotes, ...`: view/create/edit/delete on the modules its `pages` map to,
   all records, no approve/export) and which accounts **need review** (had unrestricted pages, or pages
   with no matching module).
3. `POST /api/admin/role-migration` with `{"apply": true}` creates those Roles and assigns them.
   Accounts that need review are skipped. Add `"include_review": true` to include them, or
   `"user_ids": ["..."]` to move specific people. Each change is in the audit trail and the previous
   Role id is kept on the account (`migrated_from_role_id`).
4. Open Role Manager and tighten the migrated Roles (own/team scope, remove delete, rename).

**Choosing what the migration grants.** Add `?without_delete=true` to the preview and `"without_delete": true` to the apply to grant
view/create/edit only (recommended: tick Delete back in Role Manager where a job needs it). Each proposal lists `flags` where the
Role would reach beyond the account's screens (a mapped page opening a whole module, delete on money or stock modules,
all records, receipts). `python backend/tools/role_migration_report.py preview.json` turns the saved preview into a readable report;
`docs/ROLE_MIGRATION_PREVIEW.md` is that report for the seeded logins. Payroll and leave are never granted by an unrestricted
page list or with delete, and analytics is view-only.

**B. Bridge.** Set `ALLOW_ROLELESS_ACCOUNTS=1` on Render before the deploy. Accounts with no Role keep
the old access. The server logs a warning at start-up and `/api/ready` shows `"roleless_access": true`.
Run option A while it is on, then **remove the setting**. A Role that is missing or switched off is
never treated as unrestricted, with or without the setting.

## Rules the server now enforces
- A new non-admin account cannot be created without a Role, and its Role must be one of the company's own and switched on.
- A Role cannot be taken away from a non-admin, and an administrator cannot be demoted into "no Role".
- Editing other details (phone, name) of a Role-less account still works, so the migration can be done in any order.
- Payroll, other people's attendance and leave: administrator, accountant, or a Role that grants `payroll` /
  `leave` (both are now rows in Role Manager). The Payroll *page* alone no longer makes someone HR.
- `GET /api/data-centre/collections` (company-wide record counts) is administrator-only, like the export and import beside it.

## Seeded shared logins
`promoter` and `admin` are administrators. `mf`, `map`, `mdw`, `accounting`, `reception` are ordinary accounts
without a Role until migrated. On a brand-new install run the migration once after first start-up.

## Undo
Assign a different Role in Role Manager, or set `ALLOW_ROLELESS_ACCOUNTS=1` while you fix things.

## Generating the report from the live accounts (read-only)
Only an administrator you approve can do this; I do not hold production credentials. On your machine:
```bash
cd backend
export CRM_ADMIN_USER=...  CRM_ADMIN_PASSWORD=...   # in your shell only; never in a file, the repository or chat
python tools/role_migration_report.py --fetch https://<production-api> --without-delete > role-migration-live.md
```
It signs in, makes one `GET /api/admin/role-migration` request and prints the report. It applies nothing and changes no data. The report
lists usernames and display names, so keep it out of the repository. Send it to me (or read it yourself) before approving the apply.
