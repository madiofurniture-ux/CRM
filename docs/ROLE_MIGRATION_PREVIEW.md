# Role migration: preview of the affected accounts (nothing applied)

**What this is.** A preview-only report of the Role each non-admin account would be given by
`POST /api/admin/role-migration`, with the permissions it would hold and where that reaches beyond what the
account's screens suggest. **No migration has been applied anywhere.**

**Which accounts.** I cannot read production, so this report covers the five shared logins the code itself
seeds (`mf`, `map`, `mdw`, `accounting`, `reception`; `promoter` and `admin` are administrators and need no Role).
It is generated from `backend/seed.py`, so it is a stand-in: **the real list may include named staff, renamed
logins and different page lists.** To get the real report, an administrator saves the read-only preview and renders it:

```bash
# in the browser console on the signed-in admin session, or any API client with the admin token:
#   GET /api/admin/role-migration                      -> save as preview.json
#   GET /api/admin/role-migration?without_delete=true  -> the variant with Delete left out
cd backend && python tools/role_migration_report.py preview.json > role-migration-real.md   # keep it out of the repository
```

## Summary of the answer to "does anyone get more than their duties need?"
* **Nobody gets more than they could already do through the API.** Before the F14 fix, an account with no Role
  could view/create/edit/delete on every module; each account below is now *narrower* than that.
* **Against the screens each account was given, five things are broader** (details per account below):
  1. **Delete.** The old API allowed delete on every module for any page holder, and the migration keeps that
     by default. That includes `reception` deleting leads and visitors, `accounting` deleting sales and invoices,
     and the three sales logins deleting quotes, projects, sales and stock. *Recommended:* apply with
     `"without_delete": true` and tick Delete in Role Manager only where a job needs it.
  2. **Mapped pages open a whole module.** The Reports page opens the whole analytics module (company-wide
     totals, view only); Outstanding opens the whole sales module (including recording receipts); Inventory
     Analytics / Stock Ledger open all of inventory.
  3. **All records.** Every module is granted for all records, as the old access was. The default
     Salesperson Role in Role Manager is "own"; the three sales logins are shared logins, so "own" would not mean
     anything for them, but named salespeople should be moved to a scoped Role by hand.
  4. **Sales includes customer receipts**, for any order, by design of the sales module.
  5. **`accounting` is an accountant:** it also keeps the accountant designation (landing prices, payroll, HR
     routes), which is independent of any Role.
* **Narrower than before, on purpose:** unrestricted page lists (administrator-like logins that are not
  administrators) are flagged for review and skipped by default; they never receive payroll or leave; payroll and
  leave are never granted with delete; analytics is view-only.
* **Project money (F22)** is shown only to administrators, accountants, "Can see landing price" holders and Roles
  that open the Cashbook. None of the five accounts below gets the Cashbook, so none of them (except the
  accountant `accounting`) sees project cost or margin.


Accounts needing a Role: **5**. Needing a person's review before they are moved: **0**. Delete is included where the old pages allowed it. Nothing in this report has been applied.

| Account | Problem | Pages now | Proposed Role | Needs review | Reaches beyond its screens? |
|---|---|---|---|---|---|
| `mf` (MF) | no Role assigned | dashboard, alerts, pipeline, quotes, sales, visitors, calls, leads, architects, inventory, inv-analytics, projects, meetplan, tasks, attendance, reports | Migrated: analytics, architects, calls, inventory, leads, meetplan, projects, qu | no | yes (see below) |
| `map` (MAP) | no Role assigned | dashboard, alerts, pipeline, quotes, sales, visitors, calls, leads, architects, inventory, inv-analytics, projects, meetplan, tasks, attendance, reports, dwsurvey | Migrated: analytics, architects, calls, inventory, leads, meetplan, projects, qu | no | yes (see below) |
| `mdw` (MDW) | no Role assigned | dashboard, alerts, pipeline, quotes, sales, visitors, calls, leads, architects, inventory, inv-analytics, projects, meetplan, tasks, attendance, reports, dwsurvey | Migrated: analytics, architects, calls, inventory, leads, meetplan, projects, qu | no | yes (see below) |
| `accounting` (Accounting) | no Role assigned | dashboard, alerts, sales, outstanding, invoice-gen, petty, reports, tasks, data-centre, inventory, inv-analytics | Migrated: analytics, inventory, invoice-gen, petty, sales, tasks | no | yes (see below) |
| `reception` (Reception) | no Role assigned | dashboard, visitors, leads, meetplan, tasks, attendance | Migrated: leads, meetplan, tasks, visitors | no | yes (see below) |

## Per account: proposed permissions and where the Role reaches further than the screens

### `mf` (MF)

| Module | Via page(s) | Actions |
|---|---|---|
| analytics | reports (mapped) | view on all records |
| architects | architects | view, create, edit, delete on all records |
| calls | calls | view, create, edit, delete on all records |
| inventory | inventory, inv-analytics | view, create, edit, delete on all records |
| leads | pipeline, leads | view, create, edit, delete on all records |
| meetplan | meetplan | view, create, edit, delete on all records |
| projects | projects | view, create, edit, delete on all records |
| quotes | quotes | view, create, edit, delete on all records |
| sales | sales | view, create, edit, delete on all records |
| tasks | tasks | view, create, edit, delete on all records |
| visitors | visitors | view, create, edit, delete on all records |

**Broader than its duties may need:**

- analytics: reached only through the page(s) reports, but the Role opens the whole analytics module
- can delete records in: architects, inventory, leads, projects, quotes, sales, visitors
- analytics: company-wide reports and totals, not only their own
- sales: includes recording customer receipts against any order
- scope is all records on every module (as before); tighten to own/team in Role Manager if their duties are narrower

### `map` (MAP)

| Module | Via page(s) | Actions |
|---|---|---|
| analytics | reports (mapped) | view on all records |
| architects | architects | view, create, edit, delete on all records |
| calls | calls | view, create, edit, delete on all records |
| inventory | inventory, inv-analytics | view, create, edit, delete on all records |
| leads | pipeline, leads | view, create, edit, delete on all records |
| meetplan | meetplan | view, create, edit, delete on all records |
| projects | projects | view, create, edit, delete on all records |
| quotes | quotes, dwsurvey | view, create, edit, delete on all records |
| sales | sales | view, create, edit, delete on all records |
| tasks | tasks | view, create, edit, delete on all records |
| visitors | visitors | view, create, edit, delete on all records |

**Broader than its duties may need:**

- analytics: reached only through the page(s) reports, but the Role opens the whole analytics module
- can delete records in: architects, inventory, leads, projects, quotes, sales, visitors
- analytics: company-wide reports and totals, not only their own
- sales: includes recording customer receipts against any order
- scope is all records on every module (as before); tighten to own/team in Role Manager if their duties are narrower

### `mdw` (MDW)

| Module | Via page(s) | Actions |
|---|---|---|
| analytics | reports (mapped) | view on all records |
| architects | architects | view, create, edit, delete on all records |
| calls | calls | view, create, edit, delete on all records |
| inventory | inventory, inv-analytics | view, create, edit, delete on all records |
| leads | pipeline, leads | view, create, edit, delete on all records |
| meetplan | meetplan | view, create, edit, delete on all records |
| projects | projects | view, create, edit, delete on all records |
| quotes | quotes, dwsurvey | view, create, edit, delete on all records |
| sales | sales | view, create, edit, delete on all records |
| tasks | tasks | view, create, edit, delete on all records |
| visitors | visitors | view, create, edit, delete on all records |

**Broader than its duties may need:**

- analytics: reached only through the page(s) reports, but the Role opens the whole analytics module
- can delete records in: architects, inventory, leads, projects, quotes, sales, visitors
- analytics: company-wide reports and totals, not only their own
- sales: includes recording customer receipts against any order
- scope is all records on every module (as before); tighten to own/team in Role Manager if their duties are narrower

### `accounting` (Accounting)

| Module | Via page(s) | Actions |
|---|---|---|
| analytics | reports (mapped) | view on all records |
| inventory | inventory, inv-analytics | view, create, edit, delete on all records |
| invoice-gen | invoice-gen | view, create, edit, delete on all records |
| petty | petty | view, create, edit, delete on all records |
| sales | sales, outstanding | view, create, edit, delete on all records |
| tasks | tasks | view, create, edit, delete on all records |

**Broader than its duties may need:**

- analytics: reached only through the page(s) reports, but the Role opens the whole analytics module
- can delete records in: inventory, invoice-gen, petty, sales
- analytics: company-wide reports and totals, not only their own
- sales: includes recording customer receipts against any order
- scope is all records on every module (as before); tighten to own/team in Role Manager if their duties are narrower

### `reception` (Reception)

| Module | Via page(s) | Actions |
|---|---|---|
| leads | leads | view, create, edit, delete on all records |
| meetplan | meetplan | view, create, edit, delete on all records |
| tasks | tasks | view, create, edit, delete on all records |
| visitors | visitors | view, create, edit, delete on all records |

**Broader than its duties may need:**

- can delete records in: leads, visitors
- scope is all records on every module (as before); tighten to own/team in Role Manager if their duties are narrower

## Reading this

* *Mapped* means the page is not itself a module: the Role opens the whole module that guards it.
* Every module is granted for **all records**, because that is what the account could already do through the API.
* Approve and export are never granted by the migration. Payroll and leave are never granted by an unrestricted page list, and never with delete.
* To narrow anyone: apply, then edit the Role in Role Manager (own/team scope, remove Delete, remove modules).



---

## The same accounts with Delete left out (recommended default)


Accounts needing a Role: **5**. Needing a person's review before they are moved: **0**. Delete is **left out**. Every module is view/create/edit; Delete is added back in Role Manager where a job needs it.

| Account | Problem | Pages now | Proposed Role | Needs review | Reaches beyond its screens? |
|---|---|---|---|---|---|
| `mf` (MF) | no Role assigned | dashboard, alerts, pipeline, quotes, sales, visitors, calls, leads, architects, inventory, inv-analytics, projects, meetplan, tasks, attendance, reports | Migrated: analytics, architects, calls, inventory, leads, meetplan, projects, qu | no | yes (see below) |
| `map` (MAP) | no Role assigned | dashboard, alerts, pipeline, quotes, sales, visitors, calls, leads, architects, inventory, inv-analytics, projects, meetplan, tasks, attendance, reports, dwsurvey | Migrated: analytics, architects, calls, inventory, leads, meetplan, projects, qu | no | yes (see below) |
| `mdw` (MDW) | no Role assigned | dashboard, alerts, pipeline, quotes, sales, visitors, calls, leads, architects, inventory, inv-analytics, projects, meetplan, tasks, attendance, reports, dwsurvey | Migrated: analytics, architects, calls, inventory, leads, meetplan, projects, qu | no | yes (see below) |
| `accounting` (Accounting) | no Role assigned | dashboard, alerts, sales, outstanding, invoice-gen, petty, reports, tasks, data-centre, inventory, inv-analytics | Migrated: analytics, inventory, invoice-gen, petty, sales, tasks (no delete) | no | yes (see below) |
| `reception` (Reception) | no Role assigned | dashboard, visitors, leads, meetplan, tasks, attendance | Migrated: leads, meetplan, tasks, visitors (no delete) | no | yes (see below) |

