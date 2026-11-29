# Divisions on a Role

A Role can be limited to one division or to several (a team that sells Furniture and MAP, say). Set it in
Admin → Roles & Permissions: **Divisions this role works in**. With none ticked the Role sees every division,
which is how every Role behaved before and how existing Roles stay until someone ticks one.

## What the limit covers

The sales records: **visitors, leads, quotations and sales orders**. For a person whose Role is limited:

- **Lists** show only records in the Role's divisions. **Walk-ins are the exception** (2026-11-29, Salesforce
  "Public Read Only"): everyone with the walk-ins grant sees and opens every walk-in, whatever its division
  (`server.DIVISION_READ_OPEN`), so the sales team knows who is in the store; changing, deleting or converting one still
  needs its division. "Open up sales access" also gives the sales Roles walk-ins view + create.
- **Opening, changing or deleting** another division's record answers "not found" (404), the same as a record
  outside an own / team scope. That includes a quotation's workspace, PDF, totals, revisions and lines, a
  lead's timeline and shortlist, documents attached to one, and the visitor → lead and lead → quotation
  conversions.
- **Making** a record in a division the Role doesn't work in is refused (403), and so is **moving** one there.
  The New Quotation form and the division picker on leads and visitors offer only the Role's divisions.
- **A record with no division yet** (a WhatsApp enquiry, an imported lead) is open to everyone, so it can be
  picked up. A quotation made from such a lead takes the first division its maker's Role works in.
- **A lead or walk-in that wants several divisions** is visible to a Role that works in any one of them.
- Follow-ups, Going cold, the dashboard counts, the customer page's lists, the customer journey, CSV export
  and the lead / walk-in picker follow the same limit. CSV **import** is refused for a limited Role (a file can
  carry any division and any record's id), so an administrator imports.

Administrators are never limited. The limit sits beside the own / team / all scope and the module grants: a
person needs the grant, the scope and the division.

## What it does not cover

Projects, tasks, service tickets, delivery challans, invoices and payments, stock, purchasing, and the
Analytics / Sales Tracker totals are **not** limited by a Role's divisions. Give those modules only to Roles
that should see every division's figures.

## How it works

- `roles.divisions` (list, the company's own division names; `normalize_role` checks them).
- `permissions.divisions_for(user, roles)` → the list, or `None` for every division;
  `division_query` (Mongo filter) and `division_ok` (a record in hand) are the one rule.
- `server._division_clause` / `_division_ok` / `_require_division` apply it for the modules in
  `DIVISION_LIMITED`. It rides the existing scope chokepoints (`_in_scope`, `_visible_rows`, `make_crud`), plus
  the handful of routes that check the own / team scope by hand.
- The screens read `allowedDivisions` from `AuthContext` only to offer the right choices; the server decides.

Tests: `backend/tests/test_role_divisions.py`.
