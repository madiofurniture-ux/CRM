# Roles, permission sets and special access

## How access is decided (2026-11-20)
Access used to be decided in four places that did not know about each other: the account type ("accountant" quietly
carried landing prices, supplier names, payroll and attendance), the old page ticks on each person, the Role matrix, and
ticks on the person ("Can see landing price"). It now reads like Salesforce, in this order:

| Layer | Salesforce name | Where | What it decides |
|---|---|---|---|
| Account type | System Administrator | Users → Account type | `admin` = everything, and the only one that runs Setup. `accountant` = its Role **plus** the five original special accesses (unchanged from before; not `convert_quotes`). `user` = only its Role and sets. |
| Role | Profile | Roles & permission sets | One per person. Modules (view / create / edit / delete / approve / export), record scope per module (own / team / all), the divisions it works in, special access. |
| Permission sets | Permission sets | Roles & permission sets | Given to individual people on top of their Role. Only add: an action any of them ticks is granted, the widest scope wins. Never carry divisions. Count only on top of a working Role. |
| Special access | System / field permissions | On a Role or a permission set | `view_cost` (landing price, margin), `view_supplier_names`, `view_project_money` (project cost, margin, incentive, petty-cash budget), `run_payroll`, `manage_attendance`, `convert_quotes` (Convert to sale on a quotation). |
| Other pages | Tab settings | Users → Other pages | Only the pages no Role module covers (Dashboard, Reports, Daily Planner, …). With a Role, the module pages follow the Role and these ticks are hidden. |
| Record visibility | Sharing | Role scope + Teams + divisions | Unchanged: own = owner name is theirs, team = their team's names, all = everyone's; leads also show unassigned ones; divisions limit visitors, leads, quotations, sales orders. |

Code: `permissions.py` (`effective_permission`, `grants_for`, `permission_sets_for`, `special_access`, `has_special`,
`SPECIAL_ACCESS`, `ACCOUNT_TYPE_SPECIAL`); permission sets are `roles` rows with `kind: "permission_set"` (one cached read
serves both), given through `users.permission_set_ids`. Every signed-in request carries the person's `special_access`
(worked out on the server from account type, Role and sets by `auth.USER_ENRICHERS`; a value stored on the account is
ignored), which `_can_see_cost_prices`, `_can_see_vendor_names`, `_can_run_payroll`, `_attendance_manager`,
`_may_see_project_financials` and `api_hr._can_hr` read. Screens: `lib/access.js` (the one module list,
`effectiveGrant`, `specialAccess`; `AuthContext` uses it, and `hasSpecial` / `canSeeCost` come from it),
`components/AccessTabs.jsx` (Users · Roles & permission sets · Teams), `pages/RoleManager.jsx` (Users),
`pages/RolesPermissions.jsx`, `components/AccessPanel.jsx`. Routes: `GET /access/catalog`,
`POST /admin/access/permission-sets/assign` (`{user_ids, set_id, remove}`); Roles CRUD takes `kind`, `description`,
`special` (kind is fixed once made). Tests: `tests/test_permission_sets.py`, `src/lib/access.test.js`.

**Nobody's access narrows.** Every existing person keeps their Role, account type, page ticks and "Can see landing
price"; the accountant keeps all five special accesses; sets and special access can only add. No data migration runs.

## Screens on a Role (2026-12-16)

Every menu screen can now be given to a Role or a permission set, not only to one person at a time. 47 screens have
no module row of their own (`backend/screens.py`, `frontend/src/lib/screens.js`; `tests/test_screens.py` keeps both
lists equal to the menu):

* **Riding screens** (24) open through another module's row: Deals and Store Walk ride Quotations, Goods Receipts
  rides Stock, Catalogues rides Documents & Catalogues. On a Role each one is "As today" or "Hide"; a permission set
  can tick "Show" to bring it back for its holders. The module row still decides, so a tick never opens more.
* **Person screens** (23) used to open only through each person's own "Other pages" ticks on Users: Dashboard,
  Follow-Up Alerts, Items to Approve, Quotation Board, Profit & Loss, Reports, Attendance and the rest. On a Role each
  is "As today", "On" or "Off"; a permission set can tick "Add". Pages that read another module's data (Stock Ledger
  needs View on Stock, `PAGE_MODULES`) still need that row.

Nothing changes on the day this ships: every Role starts with no ticks, which means "as today". A Role's "On" or "Off"
for a person screen applies to everyone with that Role at once.

**Moving people's own ticks.** People & access → "People's own screen ticks" lists everyone with a Role who still opens
person screens through their own ticks, and one button (`POST /admin/access/screens/move`, preview with `GET`) gives
each a permission set "Screens: <name>" holding exactly the person screens they open today, and marks them
`screens_in_sets`. From then on their Role and sets decide those screens and their own ticks are no longer read (they
are kept, not deleted). Nobody gains or loses a screen. A backup is made first, and putting it back clears
`screens_in_sets`, so the own ticks decide again. Administrators are never moved or limited. Running it again moves
only people added since.

**Who can open this.** People & access → "Who can open a screen": pick any screen and see every active account that has
it in their menu and what gives it (Administrator, the Role's module row, a permission set, a Role tick, or their own
tick). It is worked out by the same function the menu uses (`lib/pageAccess.js` `pageAccess` / `screenOpen`), so the
list and each person's menu agree.

How Salesforce and Dynamics do it: Salesforce gives tabs and apps through profiles and permission sets ("Tab settings":
Default on / Default off / Hidden), and Dynamics 365 shows or hides areas and forms by security role. Ours is the same
idea: a screen is given to a group, the record rows still guard the data, and a permission set only adds.

Code: `backend/screens.py` (lists, `clean_screens`, `move_plan`), `normalize_role` cleans `screens` on every Role save,
backups keep `screens` and `screens_in_sets` (`access_review.py`). Frontend: `lib/screens.js` (`screenTick`),
`lib/pageAccess.js` (what `canAccess`, the new `canOpen(item)` and `screenHidden(id)` in `AuthContext` call),
`components/ScreenTicks.jsx` (the Role editor's Screens section), `components/ScreensMove.jsx`,
`components/WhoCanOpen.jsx`; menus call `canOpen(item)`, `ProtectedRoute` closes a hidden riding screen's routes.
Tests: `backend/tests/test_screens.py`, `src/lib/screens.test.js`.

## Role ticks the server honours (2026-12-11)

Before this, some ticks on the Role matrix did nothing and some screens showed buttons the server then refused:

| Tick | Before | Now |
|---|---|---|
| Quotations → approve | Discount approval (`POST /quotes/{id}/approve`) was admin-only; the screen said "Awaiting an admin". | An admin, or a Role with Quotations "approve", approves within the quotes it can see (scope and divisions). Nobody but an admin approves a quotation they own (`_owns_quote`: `by_user_id`, `created_by_id`, or `by_user` name when no id). Default Roles with it: Sales Manager, Management. |
| Projects → delete | `DELETE /projects/{id}` was admin-only. | A Role with Projects "delete", within its project scope. The child-record guards and recycle bin are unchanged. Only Administrator has it by default. |
| Leads / Customers → export | Export CSV showed to everyone and failed for most. | The button shows only with the module's "export" tick (the server already required it). |

Screens now hide add / edit / delete buttons the person's Role does not allow (`canDo(module, action)`), matching the
server's guard for each call: Projects (projects; also the stage path and Move to stage), Service tickets (projects
create / edit), Invoices (invoice-gen; Record payment needs a create tick on sales, invoice-gen or cashbook), Tasks
(tasks), Stock Ledger (inventory edit to record a movement, delete to remove), D&W Site Surveys (quotes), Discussions
(channel posts need discussions create; direct messages stay open). Admin-only screens stay route-gated. Catalogue and
virtual-item delete stay admin-only on both sides. Tests: `tests/test_role_ticks_honoured.py`.

## Convert quotations to sales (2026-11-29)

"Convert to sale" (`POST /convert/quote-to-sale/{id}`) was administrator-only, so a Sales Manager saw the button greyed
out with "Admin approval required". It is now a custom permission, special access `convert_quotes`, ticked on a Role or a
permission set (Roles & permission sets → Special access → "Convert quotations to sales"). The person converts only
quotations their quotes grant shows them (scope and divisions; others read as not found); a discount awaiting sign-off
needs an Approve from an admin or from someone whose Role has the Quotations "approve" tick, never on a quotation
they own (see "Role ticks the server honours"). Admins are unchanged. The Role named exactly "Sales Manager" (not "Manager", never a
permission set) gets it once per company at start-up (`grant_sales_manager_convert_quotes`, run key
`sales-manager-convert-quotes-1`), and `DEFAULT_ROLES` seeds it for new companies; untick it on the Role and it stays off.
A Lost quotation, or one with nothing priced, can't be converted (409; the button is hidden on a Lost one). The order
belongs to the quotation's owner (`by_user` / `by_user_id`, as Salesforce keeps the opportunity owner on the order), not to the
manager who pressed Convert; their name is kept as `converted_by` / `converted_by_id`. After converting, the page
opens the new order.
Screens: `QuotePage.jsx` / `QuoteWorkspace.jsx` show the button on `hasSpecial("convert_quotes")`. Tests:
`tests/test_convert_quotes_access.py`.

## Opening up the sales team's Roles (2026-11-12)

### What was wrong
The Roles the staff import made (Sales Executive, Associate, Manager) are copies of the stock Salesperson / Sales Manager
grants. Three things hid work from the sales team:

1. **"Own" scope.** A lead, quotation, order, visitor or call shows to a salesperson only when its owner name (`assigned_to`,
   `by_user`, `attended_by`) is **exactly** their login name. Records loaded from MADIO's sheets carry names such as
   "Nenmu" or "Raghu MF" that match no login, so they showed to nobody (only unassigned leads, the team's pool, did).
2. **"Team" scope with no teams.** A Manager's scope was "team", and a team is the people sharing a `team_id`; nobody had
   been put in a team, so "team" meant just themselves.
3. **Screens never granted.** Stock, Catalogues and the WhatsApp Inbox are Role modules the sales Roles didn't include, so
   the screens (and picking products from Stock when quoting) were closed.

### What it does now
**Roles & Permissions → Open up sales access** (administrators) shows each sales Role, how many people are in it and exactly
what would change, then applies it:

- Sales Executive, Associate, Manager, Salesperson and Sales Manager see **everyone's** Leads, Customers, Quotations, Sales
  Orders, Visitors, Architects, Call Log, Contacts and Projects (scope "all"). A Manager's Analytics is everyone's too.
- Walk-ins: view, log **and edit** (finish a walk-in's details after the first save). Edit was added 2026-12-07; Roles
  opened earlier get it once at start-up (`server.grant_sales_walkin_edit`, run key `sales-walkin-edit-1`, sales Roles that
  already view and log walk-ins, never a permission set; an admin who unticks it later keeps it unticked).
- They are **added** to Stock (view only: cost stays hidden unless the person has `can_view_cost`), Catalogues (view and
  create, to share a link) and the WhatsApp Inbox (view, create, edit).
- Nothing is taken away. No one gets delete, approve or export. **Tasks and Meet Plans stay personal.** A Role limited to
  certain divisions keeps that limit; only the people in those Roles are affected; other Roles (Accounts, Receptionist,
  Finance Executive …) are never touched.
- It only ever widens, so running it again changes nothing. People see it on their next page load.
- Stock view also opens the screens that ride the Stock grant: Stock Ledger, Purchase Orders, Goods Receipts, Stock Counts
  and Vendor Orders, read-only for these Roles.
- The staff import now makes new Sales Executive / Associate / Manager Roles open from the start (`staff_import._sales_open`).
  An existing Role is never rewritten by an import.

**Trade-off:** scope applies to editing as well as seeing, so a salesperson can also change a colleague's lead or quotation.
That is the same as the shared MF / MAP logins always worked. A narrower choice (see everyone's, edit only your own) needs a
second scope in the permission model and isn't built.

### Where
`backend/role_access.py` (pure), the "Open up the sales Roles" routes in `server.py`
(`GET /api/admin/role-access/sales`, `POST /api/admin/role-access/sales/apply`, admin only),
`frontend/src/components/SalesAccessDialog.jsx`, the button on `pages/RolesPermissions.jsx`.
Tests: `backend/tests/test_role_access.py`.

## People and access (Roles & Permissions)

Under the permission grid, for administrators (`components/AccessPanel.jsx`, `backend/access_review.py`):

- **People with this Role**: who holds the selected Role, and a tick list to give it to more people at once
  (`POST /admin/access/assign`). A person has one Role; giving a new one replaces the old. Role Manager's own
  person form still works too.
- **Check people's access** (`GET /admin/access/review`): every account with its Role, what the Role opens, and what
  stands in the way: no Role, a deleted or switched-off Role, a Role with nothing ticked, boxes ticked without View,
  scope "team" for someone in no team, two accounts with the same name. It also says where a person sees only their
  own records (scope "own"), the usual reason a Role "with every box ticked" shows an empty list.
- **Scope** is now labelled Own records only / Their team's / Everyone's.
- Admin screens (settings, Roles, imports) need the Administrator account type; no Role opens them.
- **Backups of Roles and accounts** (`access_backups`, 30 kept): Back up now keeps the Roles, teams and each
  person's Role / team / pages / landing-price flag, never a password or PIN. Download gives the same as a file.
  **Put back** restores the Roles and those four things per person, after keeping today's set-up as another backup.
  It never adds, removes or renames an account, never changes administrator / user, and leaves Roles made since.

Reception: the walk-in form's "Attended by" list no longer depends on the Architects or Leads grant.

**Finding it:** the header of Roles & Permissions has **Back up now** (one click, keeps a copy straight away) and **People &
access** (jumps to the panel). The panel itself, with the access check and the list of backups to download or put back,
is at the bottom of that page, under the permissions table.

## Landing prices and cash

The owner, Dec 16 2026: "Except the admin and promoters no one should be able to see landing prices or cash components.
Have to be cautious with exposure to Audits."

- Three special access keys are **guarded** (`permissions.GUARDED_SPECIAL`): `view_cost` (landing prices and margins),
  `view_cash` (cash amounts) and `split_payments` (set a sales order's bank / cash split).
- They come only from an administrator account, a **permission set** given to the person by name, or the switches on
  the **Promoter role** (below). Any other Role's tick, the
  Accountant account type and the person's old "Can see landing price" tick no longer grant them.
- A permission set "Landing prices and cash" with all three is made once per company at start-up; nobody is given it.
  An administrator adds it to each promoter on Users & access.
- `view_cash`: every route with the `mask_other` privacy flag keeps cash figures masked for anyone without it, whatever
  the request asks (`server.cash_masked`); the privacy PIN is refused for them. The payment split card shows nothing
  without it (`payment_split.without_cash`).
- Roles & Permissions → People & access → **Landing prices and cash** lists who sees them and what still says so but no
  longer counts (`GET /admin/access/guarded`).
- **Catalogue work** (`manage_catalogue`, the owner's choice Dec 16 2026): product pictures, product documents (datasheets),
  product details (attributes) and editing a virtual item's own fields, without landing prices. The vendor's price,
  code and markup stay hidden and cannot be changed through it. Anyone whose landing-price access stopped counting
  (a Role's tick, the old personal tick, the Accountant account type) keeps catalogue work. Importing vendor
  catalogues, vendor brochures, re-pricing, D&W vendor rates, price lists and project costing stay with landing prices.
- Not covered yet: single cash receipts on a sales order's payment list (mode Cash / Other) still show to whoever can open
  the order.

Salesforce: field-level security on cost fields, granted by permission set only. Dynamics 365: column (field) security
profiles given to named users or teams. Both keep the list of who sees a sensitive field short and named.

## Promoter role (2026-12-18)

The owner, Dec 18 2026, after finding his partners' access missing: "Promoter access with access to all the data ...
put as toggle option ... for now, give that access to that particular role. And ensure that I can disable or enable
from time to time."

- **Why access went missing:** promoter access was three pieces given separately: a Role, the "Partner analytics" set and
  the "Landing prices and cash" set. Both sets were made once per company but given to nobody, and a set counts for
  nothing on a person without a working Role. A shared role login (`promoter`) is never counted as a promoter.
- **Promoter role:** Users → **Promoter access** → *Make Promoter role* makes one Role (named "Promoter", or "Promoter
  (all data)" when the company already has a Role of that name) that opens every module (view, create, edit, approve,
  export; no delete) for everyone's records in every division, with every special access. The server flags it
  (`promoter: true`, `permissions.PROMOTER_FLAG`); no form can set or clear that flag, and a backup restore cannot
  either. Made only on an administrator's click, never at start-up, so nothing in a live company changes by itself.
- **Two switches**, only for an administrator, on Users → Promoter access: *Landing prices and margins* (`view_cost`) and
  *Cash amounts* (`view_cash` + `split_payments`). Both are on when the role is made. A switch changes access for
  everyone on the role at once (`PUT /admin/access/promoter/switches`) and is written to the change log. Editing the
  role's modules on Roles & Permissions never flips a switch: the server keeps the switches as they were.
- The Promoter role is the one Role whose landing-price and cash ticks count (`permissions.is_promoter_role`). Every
  other Role's tick still counts for nothing, and the "Landing prices and cash" report lists each promoter with
  "via Promoter role".
- **Make promoter** on a person's card puts them on the role (it replaces their Role, after a confirm). Copy access never
  copies the Promoter role. A card with no working Role shows a red **No Role: opens nothing** badge.

Salesforce: a permission set group whose cost and cash permissions the admin mutes and unmutes (muting permission set),
given to named partners. Dynamics 365: a security role for the partners plus a column security profile the admin
switches on or off for that team. Both keep the people short and named, and the sensitive fields a switch away.

## Easier access management (2026-12-18)

The owner asked for a final review of access and "smart and easy ways for managing the access". Three tools, and a
fuller change log. None of them can widen who sees landing prices or cash.

### Copy access from

Users → Edit or Add User → "Copy access from": pick someone who does the same job, and the form fills in their Role,
permission sets, team and "Works in every division". The administrator checks it and saves; nothing is saved until
then. A permission set that ticks landing prices, cash or the payment split (`GUARDED_SPECIAL`) is never copied: those
are given by name, and the form says which were left out. End dates and the account type are never copied either
(`lib/access.js copyAccessFrom`). Salesforce: clone a user; Dynamics: copy a user's security roles.

### Access until a date

A permission set can be given until a day: Users → Edit → the date next to each set, or Roles & permission sets →
People with this set → "Until (optional)". `users.permission_set_until = {set_id: "YYYY-MM-DD"}` is the last day, India
time, that the set counts; from the next day it adds nothing, without anyone having to take it away
(`permissions.permission_sets_for`, mirrored in `lib/access.js grantsFor`). No date means until it is taken away, as
before. Taking a set away, or deleting it, removes its date. A date already past is refused when it is new; one that has
already ended can stay on the form when it is saved again. Ended sets are struck through on Users, listed under "Access
that ends by itself" on People & access (with those ending in the next two weeks), and noted in the access check. The
landing prices and cash list shows each holder's end date. Backups keep end dates. Salesforce: permission set
assignment expiration; Dynamics has no built-in end date for a security role.

### Access history

Users & access → Access history (`GET /admin/access/history`, administrators): the access part of the change log on
its own, newest first, searchable by person, Role or set, and filtered by People, Roles & sets, or Sign-in. Salesforce:
Setup Audit Trail; Dynamics: auditing of security role changes.

### What the change log now records

Before, adding or deleting a user, and changing someone's account type (making them an administrator, which shows
landing prices and cash), were not logged at all; permission set changes logged only a count; Role and team changes
logged an id. Now: `user_created`, `user_deleted`, `user_account_type` (from → to), `user_role_assigned` and
`user_team_assigned` by name and only when they change, `user_permission_sets` with the sets given and taken away (and
who, for a set given to several people), `user_permission_set_until`, and `role_changed` when a Role or set is deleted.
Audit Trail files them, and the sign-in ones, under Permission and Login.
