# Opening up the sales team's Roles (2026-11-12)

## What was wrong
The Roles the staff import made (Sales Executive, Associate, Manager) are copies of the stock Salesperson / Sales Manager
grants. Three things hid work from the sales team:

1. **"Own" scope.** A lead, quotation, order, visitor or call shows to a salesperson only when its owner name (`assigned_to`,
   `by_user`, `attended_by`) is **exactly** their login name. Records loaded from MADIO's sheets carry names such as
   "Nenmu" or "Raghu MF" that match no login, so they showed to nobody (only unassigned leads, the team's pool, did).
2. **"Team" scope with no teams.** A Manager's scope was "team", and a team is the people sharing a `team_id`; nobody had
   been put in a team, so "team" meant just themselves.
3. **Screens never granted.** Stock, Catalogues and the WhatsApp Inbox are Role modules the sales Roles didn't include, so
   the screens (and picking products from Stock when quoting) were closed.

## What it does now
**Roles & Permissions → Open up sales access** (administrators) shows each sales Role, how many people are in it and exactly
what would change, then applies it:

- Sales Executive, Associate, Manager, Salesperson and Sales Manager see **everyone's** Leads, Customers, Quotations, Sales
  Orders, Visitors, Architects, Call Log, Contacts and Projects (scope "all"). A Manager's Analytics is everyone's too.
- They are **added** to Stock (view only: cost stays hidden unless the person has `can_view_cost`), Catalogues (view and
  create, to share a link) and the WhatsApp Inbox (view, create, edit).
- Nothing is taken away. No one gets delete, approve or export. **Tasks and Meet Plans stay personal.** A Role limited to
  certain divisions keeps that limit; only the people in those Roles are affected; other Roles (Accounts, Receptionist,
  Finance Executive …) are never touched.
- It only ever widens, so running it again changes nothing. People see it on their next page load (the server remembers
  Roles for up to 10 seconds, and drops it as soon as they change).
- Stock view also opens the screens that ride the Stock grant: Stock Ledger, Purchase Orders, Goods Receipts, Stock Counts
  and Vendor Orders, read-only for these Roles.
- The staff import now makes new Sales Executive / Associate / Manager Roles open from the start (`staff_import._sales_open`).
  An existing Role is never rewritten by an import.

**Trade-off:** scope applies to editing as well as seeing, so a salesperson can also change a colleague's lead or quotation.
That is the same as the shared MF / MAP logins always worked. A narrower choice (see everyone's, edit only your own) needs a
second scope in the permission model and isn't built.

## Where
`backend/role_access.py` (pure), the "Open up the sales Roles" routes in `server.py`
(`GET /api/admin/role-access/sales`, `POST /api/admin/role-access/sales/apply`, admin only),
`frontend/src/components/SalesAccessDialog.jsx`, the button on `pages/RolesPermissions.jsx`.
Tests: `backend/tests/test_role_access.py`.
